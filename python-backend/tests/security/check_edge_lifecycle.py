import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier
from unittest.mock import patch

from sqlalchemy import select, update

import settings
from services.db.engine import connection
from services.db.models import Job, Transcript
from services.storage.s3 import client as storage
from tests.security.edge_support import EdgeCase, VECTOR


class Lifecycle(EdgeCase):
    def race(self, call):
        barrier = Barrier(8)
        def request(_):
            barrier.wait(timeout=15)
            return call()
        with ThreadPoolExecutor(max_workers=8) as pool:
            return list(pool.map(request, range(8)))

    def test_duplicate_and_racing_segments(self):
        transcript = self.transcript()
        first = self.segment(transcript)
        self.assertEqual(first["job_id"], self.segment(transcript)["job_id"])
        responses = self.race(lambda: self.client.post(f"/transcripts/{transcript}/segments", json={"seq": 1, "filename": "x.wav"}))
        self.assertEqual([r.status_code for r in responses], [200] * 8)
        self.assertEqual(len({r.json()["job_id"] for r in responses}), 1)
        with connection() as db:
            self.assertEqual(len(db.execute(select(Job.id).where(Job.transcript_id == transcript)).all()), 2)

    def test_racing_duplicate_units(self):
        responses = self.race(lambda: self.client.post("/units", json={"id": self.unit + "R", "name": "Race"}))
        self.assertEqual(sorted(r.status_code for r in responses), [201] + [409] * 7)

    def test_confirm_before_upload(self):
        job = self.segment(self.transcript())
        response = self.client.post(f"/jobs/{job['job_id']}/uploaded")
        self.assertEqual(response.status_code, 400)
        with connection() as db:
            self.assertEqual(db.execute(select(Job.status).where(Job.id == job["job_id"])).scalar_one(), "uploading")

    def test_racing_and_duplicate_confirm(self):
        job = self.segment(self.transcript())
        storage().put_object(settings.S3_BUCKET, job["upload"]["fields"]["key"], BytesIO(b"test"), 4)
        responses = self.race(lambda: self.client.post(f"/jobs/{job['job_id']}/uploaded"))
        self.assertEqual([r.status_code for r in responses], [200] * 8)
        with connection() as db:
            db.execute(update(Job).where(Job.id == job["job_id"]).values(status="processing", attempts=1))
        self.assertEqual(self.client.post(f"/jobs/{job['job_id']}/uploaded").json()["status"], "processing")

    def test_finish_twice_and_racing(self):
        transcript = self.transcript()
        path = f"/transcripts/{transcript}/finish"
        self.assertEqual(self.client.post(path).status_code, 200)
        with connection() as db:
            finished = db.execute(select(Transcript.finished_at).where(Transcript.id == transcript)).scalar_one()
            db.execute(update(Job).where(Job.transcript_id == transcript).values(status="done"))
        responses = self.race(lambda: self.client.post(path))
        self.assertEqual([r.status_code for r in responses], [200] * 8)
        self.assertTrue(all(r.json()["status"] == "done" for r in responses))
        with connection() as db:
            self.assertEqual(len(db.execute(select(Job.id).where(Job.transcript_id == transcript)).all()), 1)
            self.assertEqual(db.execute(select(Transcript.finished_at).where(Transcript.id == transcript)).scalar_one(), finished)

    def test_ask_without_embeddings(self):
        with patch("services.ai.gemini.embed", return_value=[VECTOR]), patch("services.ai.gemini.generate") as generate:
            response = self.client.post("/ask", json={"question": "Explain trees", "unit_id": self.unit})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sources"], [])
        self.assertEqual(response.json()["citations"], [])
        generate.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
