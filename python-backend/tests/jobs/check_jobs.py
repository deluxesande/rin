from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from services.jobs import queue as jobs
from services.db.engine import close_db, open_db
from tests.testdb import test_db

with test_db():
    open_db()

    # 20 jobs, 8 workers claiming at once: each job is handed out exactly once
    ids = {jobs.add_job(Path(f"/tmp/{i}.wav")) for i in range(20)}
    with ThreadPoolExecutor(8) as pool:
        claims = list(pool.map(lambda _: jobs.claim_job(), range(30)))

    claimed = [c[0] for c in claims if c]
    assert len(claimed) == 20 and set(claimed) == ids  # no duplicates, none missed
    assert claims.count(None) == 10  # the extra 10 find an empty queue

    jobs.finish_job(claimed[0], 3)
    assert jobs.get_job(claimed[0]) == {"status": "done", "chunks": 3}
    jobs.fail_job(claimed[1])
    assert jobs.get_job(claimed[1]) == {"status": "failed", "chunks": 0}

    # Other job kinds are kept apart
    jobs.add_job(Path("/tmp/p.pdf"), kind="paper")
    assert jobs.claim_job("audio") is None
    close_db()
print("ok")
