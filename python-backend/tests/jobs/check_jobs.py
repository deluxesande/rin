from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import insert

import settings
from services.db.engine import close_db, connection, open_db
from services.db.models import Job
from services.jobs.add import add_segment
from services.jobs.get import get_job
from services.jobs.update import claim_job, fail_job, mark_uploaded
from services.transcripts.add import add_transcript
from services.units.add import add_unit
from tests.testdb import test_db

with test_db():
    open_db()
    add_unit(settings.DEV_STUDENT_ID, "CSC 2101", "Data Structures")
    transcript_id = add_transcript("CSC 2101", settings.DEV_STUDENT_ID)
    assert transcript_id is not None

    # 1. A segment waits for its upload: never handed to a worker before the client confirms
    first = add_segment(transcript_id, 0, ".m4a")
    assert first["status"] == "uploading" and first["object_key"] == f"uploads/{first['id']}.m4a"
    assert claim_job() is None
    assert add_segment(transcript_id, 0, ".wav") == first  # a retried seq gets the same job back
    assert mark_uploaded(first["id"]) and not mark_uploaded(first["id"])  # confirmed once only

    # 2. 20 jobs, 8 workers claiming at once: each job is handed out exactly once
    ids = {first["id"]}
    for seq in range(1, 20):
        job = add_segment(transcript_id, seq, ".m4a")
        mark_uploaded(job["id"])
        ids.add(job["id"])
    with ThreadPoolExecutor(8) as pool:
        claims = list(pool.map(lambda _: claim_job(), range(30)))
    claimed = [c["id"] for c in claims if c]
    assert len(claimed) == 20 and set(claimed) == ids  # no duplicates, none missed
    assert claims.count(None) == 10  # the extra 10 find an empty queue

    fail_job(claimed[0])
    failed = get_job(claimed[0])
    assert failed is not None and failed["status"] == "failed"

    # 3. Other job kinds are kept apart
    with connection() as db:
        db.execute(insert(Job).values(kind="paper", object_key="papers/p.pdf", status="queued"))
    assert claim_job("audio") is None
    close_db()
print("ok")
