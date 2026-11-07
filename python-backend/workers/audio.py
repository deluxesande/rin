import tempfile
import traceback
from pathlib import Path

from services.ai.transcription import transcribe_all
from services.audio.chunking import chunk_audio
from services.audio.encoding import encode_all
from services.jobs.update import claim_job, fail_job, finish_audio_job
from services.storage import s3
from services.storage.keys import chunk_key


def process_next() -> bool:
    # 1. Claim an audio job (None means the queue is empty)
    job = claim_job("audio")
    if job is None:
        return False
    transcript_id, seq = job["transcript_id"], job["seq"]

    # 2. Process in a throwaway folder, and keep the worker alive when one file is bad
    try:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            original = folder / f"original{Path(job['object_key']).suffix}"
            s3.download(job["object_key"], original)

            # A. Clean, cut into speech chunks, encode and transcribe
            chunks, duration_ms = chunk_audio(original)
            files = encode_all([chunk.audio for chunk in chunks], folder)
            texts = transcribe_all([chunk.audio for chunk in chunks])

            # B. Chunks go to storage before the database says the job is done
            for i, file in enumerate(files):
                s3.upload(file, chunk_key(transcript_id, seq, i), "audio/ogg")

            # C. Chunk rows, lecture text and job status in one transaction
            rows = [
                {
                    "idx": i,
                    "duration_ms": len(chunk.audio),
                    "size_bytes": file.stat().st_size,
                    "start_ms": chunk.start_ms,
                    "pause_before_ms": chunk.pause_before_ms,
                    "loudness_db": chunk.loudness_db,
                    "transcript": text,
                }
                for i, (chunk, file, text) in enumerate(zip(chunks, files, texts))
            ]
            finish_audio_job(job["id"], transcript_id, seq, duration_ms, rows)

        # 3. The original is no longer needed. Failed jobs keep theirs until they expire.
        s3.delete(job["object_key"])
    except Exception:
        # Full error stays in the worker log; the client only sees "failed"
        traceback.print_exc()
        fail_job(job["id"])
    return True
