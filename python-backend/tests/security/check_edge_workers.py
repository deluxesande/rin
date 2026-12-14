import unittest
from contextlib import redirect_stderr
from io import BytesIO, StringIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

from sqlalchemy import delete, insert, select

import settings
from services.ai import gemini
from services.db.engine import connection
from services.db.models import CourseUnit, Job, Question, Topic
from services.jobs.update import MAX_ATTEMPTS
from services.storage.s3 import client as storage
from services.units.get import resolve_unit
from tests.security.edge_support import EdgeCase, VECTOR
from workers import paper

REAL_GENERATE = gemini.generate


def extraction(count):
    return paper.PaperExtraction(questions=[paper.PaperQuestion(
        number=str(i + 1), marks=1, question_type="short", content=f"Question {i + 1}", topic="Trees",
    ) for i in range(count)])


class Workers(EdgeCase):
    def queued_paper(self):
        response = self.client.post("/papers", json={"unit_id": self.unit, "year": 2025, "filename": "exam.pdf"})
        self.assertEqual(response.status_code, 201)
        job = response.json()
        pdf = b"%PDF-1.7\nedge fixture"
        storage().put_object(settings.S3_BUCKET, job["upload"]["fields"]["key"], BytesIO(pdf), len(pdf))
        self.assertEqual(self.client.post(f"/jobs/{job['job_id']}/uploaded").status_code, 200)
        return job

    def run_worker(self):
        # Expected failure tracebacks are kept out of reports and terminal output.
        with redirect_stderr(StringIO()):
            self.assertTrue(paper.process_next(), "Worker must claim and contain the test job")
            for _ in range(MAX_ATTEMPTS - 1):  # a retried job is claimed again until it fails for good
                if not paper.process_next():
                    break

    def assert_failed(self, job):
        with connection() as db:
            self.assertEqual(db.execute(select(Job.status).where(Job.id == job["job_id"])).scalar_one(), "failed")
            self.assertEqual(len(db.execute(select(Question.id).where(Question.paper_id == job["paper_id"])).all()), 0)
        self.assertIsNotNone(storage().stat_object(settings.S3_BUCKET, job["upload"]["fields"]["key"]))

    def test_empty_and_garbage_gemini_output(self):
        for parsed in (None, "", "not json", {"questions": "garbage"}):
            with self.subTest(parsed=parsed):
                job = self.queued_paper()
                fake = Mock()
                fake.models.generate_content.return_value = SimpleNamespace(parsed=parsed)
                with patch.object(gemini, "client", return_value=fake), patch.object(gemini, "generate", side_effect=REAL_GENERATE), patch.object(gemini, "embed") as embed:
                    self.run_worker()
                embed.assert_not_called()
                self.assert_failed(job)

    def test_zero_questions(self):
        job = self.queued_paper()
        with patch.object(gemini, "generate", side_effect=lambda *args, **kwargs: extraction(0)), patch.object(gemini, "embed") as embed:
            self.run_worker()
        embed.assert_not_called()
        self.assert_failed(job)

    def test_500_questions(self):
        job = self.queued_paper()
        with patch.object(gemini, "generate", return_value=extraction(500)), patch.object(gemini, "embed", side_effect=lambda texts, **kwargs: [VECTOR for _ in texts]):
            self.run_worker()
        with connection() as db:
            self.assertEqual(db.execute(select(Job.status).where(Job.id == job["job_id"])).scalar_one(), "done")
            questions = db.execute(select(Question.number, Question.embedding).where(Question.paper_id == job["paper_id"])).all()
            self.assertEqual(len(questions), 500)
            self.assertEqual(len({q.number for q in questions}), 500)
            self.assertTrue(all(q.embedding is not None for q in questions))

    def test_deleted_unit_mid_job(self):
        unit_id = resolve_unit(self.unit, self.owner)
        job = self.queued_paper()
        def generate(*args, **kwargs):
            with connection() as db:
                db.execute(delete(CourseUnit).where(CourseUnit.id == unit_id))
            return extraction(1)
        with patch.object(gemini, "generate", side_effect=generate):
            self.run_worker()
        with connection() as db:
            self.assertIsNone(db.execute(select(Job.id).where(Job.id == job["job_id"])).first())
            self.assertIsNone(db.execute(select(Question.id).where(Question.unit_id == unit_id)).first())
            self.assertIsNone(db.execute(select(Topic.id).where(Topic.unit_id == unit_id)).first())
        self.assertFalse(paper.process_next(), "Deleted parent must not leave a poison queued job")

    def test_deleted_topic_mid_job(self):
        unit_id = resolve_unit(self.unit, self.owner)
        with connection() as db:
            topic = db.execute(insert(Topic).values(unit_id=unit_id, name="Trees").returning(Topic.id)).scalar_one()
        job = self.queued_paper()
        def generate(*args, **kwargs):
            with connection() as db:
                db.execute(delete(Topic).where(Topic.id == topic))
            return extraction(1)
        with patch.object(gemini, "generate", side_effect=generate), patch.object(gemini, "embed", return_value=[VECTOR]):
            self.run_worker()
        with connection() as db:
            self.assertEqual(db.execute(select(Job.status).where(Job.id == job["job_id"])).scalar_one(), "done")
            current = db.execute(select(Question.topic_id).where(Question.paper_id == job["paper_id"])).scalar_one()
            self.assertNotEqual(current, topic)
            self.assertIsNotNone(db.execute(select(Topic.id).where(Topic.id == current)).first())


if __name__ == "__main__":
    unittest.main(verbosity=2)
