import tempfile
from pathlib import Path

from pydub.generators import WhiteNoise

import settings
from services.db.engine import close_db, open_db
from services.jobs.add import add_segment
from services.jobs.get import get_chunks, get_job
from services.jobs.update import mark_uploaded
from services.storage import s3
from services.storage.keys import chunk_key
from services.transcripts.add import add_transcript
from services.transcripts.get import get_note_chunks, get_transcript
from services.units.add import add_unit
from tests.testdb import test_db
from tests.teststorage import object_names, test_bucket
from workers import audio as audio_worker

# A fake stands in for Vosk (no model needed), and fails on the second chunk to prove one bad chunk never fails the job
audio_worker.transcribe_all = lambda chunks: [None if i == 1 else f"text {i}" for i in range(len(chunks))]
folder = Path(tempfile.mkdtemp())

with test_db(), test_bucket():
    open_db()
    add_unit(settings.DEV_STUDENT_ID, "CSC 2101", "Data Structures")
    transcript_id = add_transcript("CSC 2101", settings.DEV_STUDENT_ID)
    assert transcript_id is not None

    # Loud white noise stands in for speech (same as check_chunk); two bursts far enough apart for two chunks
    speech = WhiteNoise(16_000).to_audio_segment(duration=2000, volume=-10)
    silence = WhiteNoise(16_000).to_audio_segment(duration=1500, volume=-60)
    good_file = folder / "lecture.wav"
    (speech + silence + speech).export(good_file, format="wav")
    broken_file = folder / "broken.m4a"
    broken_file.write_bytes(b"not audio")

    good = add_segment(transcript_id, 0, ".wav")
    broken = add_segment(transcript_id, 1, ".m4a")
    s3.upload(good_file, good["object_key"], "audio/wav")
    s3.upload(broken_file, broken["object_key"], "audio/mp4")
    mark_uploaded(good["id"])
    mark_uploaded(broken["id"])

    # One bad file must not stop the worker: both jobs get handled
    assert audio_worker.process_next() and audio_worker.process_next()
    assert audio_worker.process_next() is False  # queue is empty

    # The good segment: chunks in storage, rows in the database, text in the lecture, original removed
    done = get_job(good["id"])
    assert done is not None and done["status"] == "done" and done["chunks"] >= 1
    rows = get_chunks(good["id"])
    stored = object_names()
    assert [chunk_key(transcript_id, 0, r["idx"]) for r in rows] == [n for n in stored if n.startswith("transcripts/")]
    assert all(r["size_bytes"] < r["duration_ms"] * 32 / 5 for r in rows)  # WAV is 32 bytes per ms; at least 5x smaller
    assert [r["transcript"] for r in rows] == audio_worker.transcribe_all(rows)  # saved in chunk order, None kept as NULL
    assert good["object_key"] not in stored

    notes = get_note_chunks(transcript_id)
    assert notes is not None and [n["content"] for n in notes] == [t for t in audio_worker.transcribe_all(rows) if t]
    transcript = get_transcript(transcript_id)
    assert transcript is not None and transcript["full_text"].startswith("text 0")

    # The broken segment failed and keeps its upload until it expires
    failed = get_job(broken["id"])
    assert failed is not None and failed["status"] == "failed" and broken["object_key"] in stored
    close_db()
print("ok")
