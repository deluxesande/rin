import base64
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select, update

import main
import settings
from services.db.engine import connection
from services.db.models import Job, LecturerHint, Question, Topic, Transcript
from services.jobs.delete import delete_expired_jobs
from services.papers.get import get_papers
from services.storage import s3
from services.topics.get import get_topics
from services.topics.update import recompute_stats
from services.units.add import add_unit
from tests.testdb import test_db
from workers import paper

YEAR = datetime.now(timezone.utc).year


def generate(prompt, schema, **kwargs):
    assert schema is paper.PaperExtraction and kwargs["pdf"].startswith(b"%PDF-")
    assert "Trees" in prompt
    return schema(questions=[
        paper.PaperQuestion(number="1a", marks=6, question_type="short answer", content="Define a tree", topic="trees"),
        paper.PaperQuestion(number="1b", marks=4, question_type="essay", content="Explain a tree", topic="Trees"),
        paper.PaperQuestion(number="2", marks=10, question_type="essay", content="Sort the list", topic="Sorting"),
    ])


def embed(texts, task):
    assert task == "RETRIEVAL_DOCUMENT"
    return [[1.0] + [0.0] * (settings.EMBED_DIM - 1) for _ in texts]


def download(key: str, dest: Path):
    dest.write_bytes(b"%PDF-1.7\nfake paper")


with test_db(), patch.object(settings, "AUTH_ALLOW_INSECURE_DEV", True), TestClient(main.app) as client:
    headers = {"Authorization": f"Dev {uuid4()}"}
    other = {"Authorization": f"Dev {uuid4()}"}
    add_unit("CSC 2101", "Data Structures")
    add_unit("CSC 2102", "Unrelated")
    with connection() as db:
        db.execute(insert(Topic).values(unit_id="CSC 2101", name="Trees"))
    body = {"unit_id": "csc 2101", "year": YEAR, "filename": "exam.PDF"}

    # 1. Auth, metadata and signed size policy.
    assert client.post("/papers", json=body).status_code == 401
    for path in ("/papers?unit_id=CSC%202101", "/topics?unit_id=CSC%202101", "/topics/invalid"):
        assert client.get(path).status_code == 401
    for invalid in ({"filename": "exam.exe"}, {"year": 1989}, {"year": YEAR + 2}):
        assert client.post("/papers", json={**body, **invalid}, headers=headers).status_code == 400
    assert client.post("/papers", json={**body, "unit_id": "missing"}, headers=headers).status_code == 404
    response = client.post("/papers", json=body, headers=headers)
    assert response.status_code == 201, response.text
    created = response.json()
    key = created["upload"]["fields"]["key"]
    assert key == f"papers/{created['job_id']}.pdf"
    policy = json.loads(base64.b64decode(created["upload"]["fields"]["policy"]))
    assert ["content-length-range", 1, settings.MAX_PAPER_BYTES] in policy["conditions"]
    audio_policy = s3.presign_upload("uploads/test.wav")["fields"]["policy"]
    assert ["content-length-range", 1, settings.MAX_UPLOAD_BYTES] in json.loads(base64.b64decode(audio_policy))["conditions"]

    with patch("api.jobs.update.get_size", return_value=20), patch.object(s3, "get_size", return_value=20), \
            patch.object(s3, "download", side_effect=download), \
            patch.object(s3, "delete") as remove, patch.object(paper.gemini, "generate", side_effect=generate) as generated, \
            patch.object(paper.gemini, "embed", side_effect=embed):
        assert not paper.process_next()  # Uploads are never claimed before confirmation.
        assert client.post(f"/jobs/{created['job_id']}/uploaded", headers=other).status_code == 200
        assert paper.process_next()
        assert generated.call_count == 1
        assert not paper.process_next()
        assert get_papers("CSC 2101")[0]["status"] == "done"
        topics = get_topics("CSC 2101")
        trees = next(t for t in topics if t["name"] == "Trees")
        assert len(topics) == 2 and trees["frequency"] == 1 and trees["question_count"] == 2
        assert abs(trees["likely_score"] - 0.85) < 1e-9
        with connection() as db:
            assert db.execute(select(func.count()).select_from(Question).where(Question.embedding.is_not(None))).scalar_one() == 3
            db.execute(update(Job).where(Job.id == created["job_id"]).values(status="queued"))
        assert paper.process_next()  # Retrying replaces questions, not topics or paper frequency.
        assert generated.call_count == 2
        assert len(client.get(f"/topics/{trees['id']}", headers=other).json()["questions"]) == 2
        assert client.get("/topics/not-a-uuid", headers=other).status_code == 404
        assert client.get("/topics?unit_id=CSC%202102", headers=other).json() == []
        assert client.get("/papers?unit_id=CSC%202101&limit=1", headers=other).json()[0]["id"] == created["paper_id"]
        assert client.get("/topics?unit_id=CSC%202101&limit=101", headers=other).status_code == 422
        assert client.get(f"/topics/{trees['id']}?limit=1&offset=1", headers=other).json()["questions"][0]["number"] == "1b"

        # 2. An older paper increases frequency once and recency uses distinct paper appearances.
        older = client.post("/papers", json={**body, "year": YEAR - 9}, headers=headers).json()
        client.post(f"/jobs/{older['job_id']}/uploaded", headers=headers)
        with patch.object(paper.gemini, "generate", return_value=paper.PaperExtraction(questions=[
            paper.PaperQuestion(number="1", marks=20, question_type="essay", content="Old tree question", topic="Trees"),
        ])):
            assert paper.process_next()
        topics = get_topics("CSC 2101")
        trees = next(t for t in topics if t["name"] == "Trees")
        sorting = next(t for t in topics if t["name"] == "Sorting")
        assert trees["frequency"] == 2 and abs(trees["likely_score"] - 0.875) < 1e-9
        assert abs(sorting["likely_score"] - (0.25 + 0.3 / 1.1 + 0.025)) < 1e-9
        with connection() as db:
            transcript_id = db.execute(insert(Transcript).values(
                student_id=headers["Authorization"].split()[1], unit_id="CSC 2101",
            ).returning(Transcript.id)).scalar_one()
            db.execute(insert(LecturerHint), [{"transcript_id": transcript_id, "topic_id": trees["id"], "quote": "Revise trees"} for _ in range(10)])
        recompute_stats("CSC 2101")
        trees = get_topics("CSC 2101")[0]
        assert trees["lecturer_hint_count"] == 10 and abs(trees["likely_score"] - 0.975) < 1e-9
        detail = client.get(f"/topics/{trees['id']}", headers=other).json()
        assert [q["year"] for q in detail["questions"]] == [YEAR, YEAR, YEAR - 9]

        # 3. Bad PDFs and failed embedding calls fail the job and retain its PDF.
        with connection() as db:
            db.execute(update(Job).where(Job.id == created["job_id"]).values(status="queued"))
        with patch.object(s3, "download", side_effect=lambda key, dest: dest.write_bytes(b"not pdf")):
            assert paper.process_next()
        assert next(p for p in get_papers("CSC 2101") if p["id"] == created["paper_id"])["status"] == "failed"
        with connection() as db:
            db.execute(update(Job).where(Job.id == created["job_id"]).values(status="queued"))
        with patch.object(paper.gemini, "embed", return_value=[]):
            assert paper.process_next()
        with connection() as db:
            assert db.execute(select(Job.status).where(Job.id == created["job_id"])).scalar_one() == "failed"
            db.execute(update(Job).where(Job.id == created["job_id"]).values(created_at=datetime.now(timezone.utc) - timedelta(days=60)))
        assert key not in delete_expired_jobs(7, 24)
        remove.assert_not_called()
        # A retry after an embedding failure restores the complete result.
        with connection() as db:
            db.execute(update(Job).where(Job.id == created["job_id"]).values(status="queued"))
        assert paper.process_next()
        assert all(0 <= t["likely_score"] <= 1 for t in get_topics("CSC 2101"))
print("ok: papers, retries, auth, embeddings, rankings and PDF retention")
