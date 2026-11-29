# Where each kind of object lives in the bucket: one place, so the API and the worker always agree


def upload_key(job_id: str, suffix: str) -> str:
    # The original segment, deleted once processed
    return f"uploads/{job_id}{suffix}"


def paper_key(job_id: str) -> str:
    return f"papers/{job_id}.pdf"


def transcript_prefix(transcript_id: str) -> str:
    return f"transcripts/{transcript_id}/"


def chunk_key(transcript_id: str, seq: int, idx: int) -> str:
    # e.g. transcripts/<id>/0002/0013.ogg: segment 2, chunk 13 (kept forever)
    return f"{transcript_prefix(transcript_id)}{seq:04d}/{idx:04d}.ogg"
