import unittest
from contextlib import ExitStack
from uuid import uuid4
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import insert

import main
import settings
from services.db.engine import connection
from services.db.models import Student
from services.auth.student import CurrentStudent, current_student
from tests.testdb import test_db
from tests.teststorage import test_bucket

VECTOR = [1.0] + [0.0] * (settings.EMBED_DIM - 1)


class EdgeCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = ExitStack()
        cls.addClassCleanup(cls.stack.close)
        cls.stack.enter_context(test_db())
        cls.stack.enter_context(test_bucket())
        cls.stack.enter_context(patch.object(settings, "AUTH_ALLOW_INSECURE_DEV", True))
        cls.stack.enter_context(patch("services.ai.gemini.client", side_effect=AssertionError("Live Gemini forbidden")))
        cls.stack.enter_context(patch("services.ai.gemini.generate", side_effect=AssertionError("Unexpected generate")))
        cls.stack.enter_context(patch("services.ai.gemini.embed", side_effect=AssertionError("Unexpected embed")))
        cls.client = cls.stack.enter_context(TestClient(main.app, raise_server_exceptions=False))

    def setUp(self):
        self.owner = str(uuid4())
        with connection() as db:
            db.execute(insert(Student).values(id=self.owner, name="Edge test"))
        main.app.dependency_overrides[current_student] = lambda: CurrentStudent(self.owner, "Edge test")
        self.addCleanup(main.app.dependency_overrides.clear)
        self.unit = uuid4().hex[:16].upper()
        response = self.client.post("/units", json={"id": self.unit, "name": "Edge cases"})
        self.assertEqual(response.status_code, 201)

    def transcript(self):
        response = self.client.post("/transcripts", json={"unit_id": self.unit})
        self.assertEqual(response.status_code, 201)
        return response.json()["id"]

    def segment(self, transcript):
        response = self.client.post(f"/transcripts/{transcript}/segments", json={"seq": 0, "filename": "lecture.wav"})
        self.assertEqual(response.status_code, 200)
        return response.json()
