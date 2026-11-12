import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest.mock import patch

from sqlalchemy import delete, insert, select, update

from services.ai.notes import LectureNotes
from services.db.engine import connection
from services.db.models import CourseUnit, Job, NoteChunk, Transcript
from services.jobs.update import claim_job, fail_job, finish_audio_job, mark_uploaded, requeue_stale
from tests.security.edge_support import EdgeCase, VECTOR
from workers import text


class RuntimeFindings(EdgeCase):
    def setUp(self):
        super().setUp()
        with connection() as db:
            db.execute(delete(Job))  # Only this suite's throwaway database.

    def test_s03_paid_work_admission(self):
        with patch("services.ai.gemini.embed", return_value=[VECTOR]) as embed:
            responses = [self.client.post("/ask", json={"question": "Trees?", "unit_id": self.unit}) for _ in range(101)]
        self.assertTrue(all(r.status_code in (200, 429) for r in responses), "Requests must either succeed or throttle")
        self.assertTrue(any(r.status_code == 429 for r in responses),
                        f"S-03: 101 requests admitted without throttle; embedding calls={embed.call_count}")

    def test_s03_paper_admission(self):
        responses = [self.client.post("/papers", json={"unit_id": self.unit, "year": 2025, "filename": "exam.pdf"}) for _ in range(101)]
        self.assertTrue(all(r.status_code in (201, 409, 429) for r in responses), "Registrations must succeed or hit admission control")
        self.assertTrue(any(r.status_code in (409, 429) for r in responses),
                        "S-03: 101 paper registrations admitted without aggregate quota")

    def test_s04_late_segment(self):
        transcript = self.transcript()
        job = self.segment(transcript)
        finish_audio_job(job["job_id"], transcript, 0, 1000, [{"idx": 0, "duration_ms": 1000, "size_bytes": 4, "transcript": "Original content"}])
        self.client.post(f"/transcripts/{transcript}/finish")
        result = LectureNotes(title="Original", summary="Original", notes_markdown="Original content", hints=[], chunk_topics=[])
        with patch("services.ai.gemini.generate", return_value=result), patch("services.ai.gemini.embed", side_effect=lambda texts, **kwargs: [VECTOR for _ in texts]):
            self.assertTrue(text.process_next())
        late = self.client.post(f"/transcripts/{transcript}/segments", json={"seq": 1, "filename": "late.wav"})
        if late.status_code in (400, 409, 422):
            return
        self.assertEqual(late.status_code, 200)
        finish_audio_job(late.json()["job_id"], transcript, 1, 1000, [{"idx": 0, "duration_ms": 1000, "size_bytes": 4, "transcript": "Late new content"}])
        with connection() as db:
            status = db.execute(select(Job.status).where(Job.transcript_id == transcript, Job.kind == "text")).scalar_one()
            full_text = db.execute(select(Transcript.full_text).where(Transcript.id == transcript)).scalar_one()
            missing = db.execute(select(NoteChunk.id).where(NoteChunk.transcript_id == transcript, NoteChunk.embedding.is_(None))).all()
        self.assertIn("Late new content", full_text)
        self.assertFalse(status == "done" and bool(missing), "S-04: late audio changed transcript while notes remain done with unembedded content")

    def test_s04_finish_admission_race(self):
        for _ in range(8):
            transcript = self.transcript()
            barrier = Barrier(2)
            def finish():
                barrier.wait(timeout=15)
                return self.client.post(f"/transcripts/{transcript}/finish")
            def admit():
                barrier.wait(timeout=15)
                return self.client.post(f"/transcripts/{transcript}/segments", json={"seq": 0, "filename": "race.wav"})
            with ThreadPoolExecutor(max_workers=2) as pool:
                a, b = pool.submit(finish), pool.submit(admit)
                finished, admitted = a.result(), b.result()
            self.assertEqual(finished.status_code, 200)
            self.assertIn(admitted.status_code, (200, 400, 409, 422))
            with connection() as db:
                queued = db.execute(select(Job.id).where(Job.transcript_id == transcript, Job.kind == "text", Job.status == "queued")).all()
            self.assertFalse(admitted.status_code == 200 and bool(queued), "S-04: finish/admission race queued notes while accepted audio is still uploading")

    def test_s05_stale_attempt_failure(self):
        transcript = self.transcript()
        job = self.segment(transcript)
        mark_uploaded(job["job_id"])
        first = claim_job()
        self.assertIsNotNone(first)
        with connection() as db:
            db.execute(update(Job).where(Job.id == job["job_id"]).values(claimed_at=datetime.now(timezone.utc) - timedelta(hours=1)))
        self.assertEqual(requeue_stale(900), 1)
        second = claim_job()
        self.assertIsNotNone(second)
        assert first is not None and second is not None
        self.assertEqual(first["id"], second["id"])
        finish_audio_job(job["job_id"], transcript, 0, 1000, [])
        fail_job(job["job_id"])
        with connection() as db:
            status = db.execute(select(Job.status).where(Job.id == job["job_id"])).scalar_one()
        self.assertEqual(status, "done", "S-05: stale attempt changed newer completed job to failed")

    def test_s07_oversized_unknown_field(self):
        response = self.client.post("/transcripts", json={"unit_id": self.unit, "ignored": "x" * 1000000})
        self.assertIn(response.status_code, (400, 413, 422), f"S-07: one-megabyte unknown field accepted with HTTP {response.status_code}")

    def test_s07_units_pagination(self):
        with connection() as db:
            db.execute(insert(CourseUnit), [{"id": f"{self.unit}-{i}", "name": "Pagination"} for i in range(150)])
        response = self.client.get("/units?limit=10&offset=0")
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(response.json()), 10, "S-07: units ignores requested page size and returns entire collection")


if __name__ == "__main__":
    unittest.main(verbosity=2)
