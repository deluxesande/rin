import tempfile
from pathlib import Path

from pydub.generators import WhiteNoise

import settings
from workers import audio as audio_worker
from services.jobs import queue as jobs
from services.db.engine import close_db, open_db
from tests.testdb import test_db

folder = Path(tempfile.mkdtemp())
settings.PROCESSED_DIR = folder / "processed"

# A fake stands in for Vosk (no model needed), and fails on the second chunk to prove one bad chunk never fails the job
audio_worker.transcribe_all = lambda chunks: [None if i == 1 else f"text {i}" for i in range(len(chunks))]

with test_db():
    open_db()

    # Loud white noise stands in for speech (same as check_chunk)
    speech = WhiteNoise(16_000).to_audio_segment(duration=2000, volume=-10)
    silence = WhiteNoise(16_000).to_audio_segment(duration=1500, volume=-60)
    good = folder / "lecture.wav"
    (speech + silence + speech).export(good, format="wav")
    broken = folder / "broken.m4a"
    broken.write_bytes(b"not audio")

    good_id, broken_id = jobs.add_job(good), jobs.add_job(broken)

    # One bad file must not stop the worker: both jobs get handled
    assert audio_worker.process_next() and audio_worker.process_next()
    assert audio_worker.process_next() is False  # queue is empty

    done = jobs.get_job(good_id)
    assert done is not None and done["status"] == "done" and done["chunks"] >= 1
    files = sorted((settings.PROCESSED_DIR / good_id).glob("*.ogg"))
    assert len(files) == done["chunks"]

    # Chunk metadata is saved, and each file is far smaller than the 16 kHz mono WAV it came from
    rows = jobs.get_chunks(good_id)
    assert [r["idx"] for r in rows] == list(range(len(files)))
    for row, file in zip(rows, files):
        assert row["size_bytes"] == file.stat().st_size
        assert row["size_bytes"] < row["duration_ms"] * 32 / 5
    assert rows[0]["start_ms"] < 300 and rows[0]["pause_before_ms"] < 300  # first chunk starts at the beginning
    assert [r["transcript"] for r in rows] == audio_worker.transcribe_all(files)  # saved in chunk order, None kept as NULL
    assert all(row["loudness_db"] < 0 for row in rows)  # WAV is 32 bytes per ms; require at least 5x smaller
    assert jobs.get_job(broken_id) == {"status": "failed", "chunks": 0}
    assert not good.exists() and broken.exists()  # finished upload removed, failed one kept
    close_db()
print("ok")
