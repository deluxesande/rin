import traceback
from pathlib import Path

import settings
from services.audio.chunking import chunk_audio
from services.audio.encoding import encode_all
from services.jobs.queue import add_chunks, claim_job, fail_job, finish_job


def process_next() -> bool:
    # 1. Claim an audio job (None means the queue is empty)
    job = claim_job("audio")
    if job is None:
        return False
    job_id, path = job

    # 2. Process, and keep the worker alive when one file is bad
    try:
        chunks = chunk_audio(Path(path))
        out = settings.PROCESSED_DIR / job_id
        out.mkdir(parents=True, exist_ok=True)
        files = encode_all([chunk.audio for chunk in chunks], out)
        rows = [
            {
                "idx": i,
                "duration_ms": len(chunk.audio),
                "size_bytes": file.stat().st_size,
                "start_ms": chunk.start_ms,
                "pause_before_ms": chunk.pause_before_ms,
                "loudness_db": chunk.loudness_db,
            }
            for i, (chunk, file) in enumerate(zip(chunks, files))
        ]
        add_chunks(job_id, rows)
        finish_job(job_id, len(chunks))
        # The original upload is no longer needed. Failed jobs keep theirs until they expire.
        Path(path).unlink(missing_ok=True)
    except Exception:
        # Full error stays in the server log; the client only sees "failed"
        traceback.print_exc()
        fail_job(job_id)
    return True
