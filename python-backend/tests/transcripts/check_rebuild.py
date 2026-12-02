import settings
from services.db.engine import close_db, open_db
from services.jobs.add import add_segment
from services.jobs.update import claim_job, finish_audio_job, mark_uploaded
from services.transcripts.add import add_transcript
from services.transcripts.get import get_note_chunks, get_transcript
from services.units.add import add_unit
from tests.testdb import test_db


def row(idx: int, start_ms: int, text: str | None) -> dict:
    return {"idx": idx, "duration_ms": 1000, "size_bytes": 1, "start_ms": start_ms, "transcript": text}


def finish(transcript_id: str, seq: int, duration_ms: int, rows: list[dict]) -> None:
    # Register, upload and claim a segment, then finish it with made-up chunks (no audio needed here)
    job = add_segment(transcript_id, seq, ".ogg")
    mark_uploaded(job["id"])
    claimed = claim_job()
    assert claimed is not None and claimed["id"] == job["id"]
    finish_audio_job(job["id"], transcript_id, seq, duration_ms, rows)


with test_db():
    open_db()
    add_unit(settings.DEV_STUDENT_ID, "CSC 2101", "Data Structures")
    transcript_id = add_transcript("CSC 2101", settings.DEV_STUDENT_ID)
    assert transcript_id is not None
    assert add_transcript("NOPE 0000", settings.DEV_STUDENT_ID) is None  # unknown unit

    # 1. Segments finish out of order: 0, then 2, then 1
    finish(transcript_id, 0, 10_000, [row(0, 500, "alpha"), row(1, 4000, ""), row(2, 6000, None)])
    finish(transcript_id, 2, 8_000, [row(0, 0, "gamma")])
    chunks = get_note_chunks(transcript_id)
    assert chunks is not None
    # No speech ("") and failed (None) chunks add no text; segment 2 has no position while segment 1 is missing
    assert [(c["seq"], c["idx"], c["start_time"]) for c in chunks] == [(0, 0, 500), (2, 0, None)]
    transcript = get_transcript(transcript_id)
    assert transcript is not None and transcript["full_text"] == "alpha gamma" and transcript["failed_chunks"] == 1

    # 2. Once segment 1 arrives, every later segment gets its place in the whole lecture
    finish(transcript_id, 1, 5_000, [row(0, 1000, "beta")])
    chunks = get_note_chunks(transcript_id)
    assert chunks is not None
    assert [(c["seq"], c["start_time"]) for c in chunks] == [(0, 500), (1, 10_000 + 1000), (2, 10_000 + 5_000 + 0)]
    transcript = get_transcript(transcript_id)
    assert transcript is not None and transcript["full_text"] == "alpha beta gamma"
    assert (transcript["segments_done"], transcript["segments_total"]) == (3, 3)
    assert transcript["audio_file_url"].endswith(f"/transcripts/{transcript_id}/")
    close_db()
print("ok")
