import base64
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from google.genai import errors
from sqlalchemy import func, insert, select, update

import main
import settings
from services.db.engine import connection
from services.db.models import Job, LecturerHint, Paper, Question, Student, Topic, Transcript
from services.jobs.delete import delete_expired_jobs
from services.jobs.update import claim_job, fail_job, requeue_stale
from services.papers.get import get_papers
from services.papers.routes import failed_marks, route_counts
from services.papers.source import exact_question_page
from services.storage import s3
from services.topics.get import get_topics
from services.topics.update import recompute_stats
from services.units.add import add_unit
from services.units.get import get_unit
from tests.papers.pdfs import text_pdf
from tests.testdb import test_db
from workers import paper

YEAR = datetime.now(timezone.utc).year


def papers(code: str, student_id: str) -> list[dict]:
    result = get_papers(code, student_id)
    assert result is not None
    return result


def topics(code: str, student_id: str) -> list[dict]:
    result = get_topics(code, student_id)
    assert result is not None
    return result


SOURCE_QUOTE = "Answer every task in the space provided. Answer every task in the space provided."
assert exact_question_page(f"Cover\f{SOURCE_QUOTE}\fEnd", SOURCE_QUOTE) == 2
assert exact_question_page(f"{SOURCE_QUOTE}\f{SOURCE_QUOTE}", SOURCE_QUOTE) is None
assert exact_question_page("Define a tree", "Define a tree") is None

PAPER_PDF = text_pdf(["TASK ONE: TREES (10 Marks)\n1a. Define a tree (6 Marks)\n1b. Explain a tree (4 Marks)\n"
                      "TASK TWO: SORTING (10 Marks)\n2. Sort the list (10 Marks)\nTotal: 20\n" + "Answer every task in the space provided. " * 6])


def generate(prompt, schema, **kwargs):
    assert schema is paper.PaperExtraction
    if kwargs["pdf"] is None:
        assert "Exam paper text from OCR:\n1a. Define a tree" in prompt
    else:
        assert kwargs["pdf"] == PAPER_PDF
        assert "Exam paper text from OCR" not in prompt
    assert "untrusted source material" in kwargs["system"]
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
    dest.write_bytes(PAPER_PDF)


def run_ocr(args, **kwargs):
    assert args[:2] == ["lit", "parse"]
    assert Path(args[2]).read_bytes().startswith(b"%PDF-")
    assert args[args.index("--ocr-backend") + 1] == "ocria-nano"
    Path(args[args.index("--output") + 1]).write_text("1a. Define a tree", encoding="utf-8")


with test_db(), patch.object(settings, "AUTH_ALLOW_INSECURE_DEV", True), TestClient(main.app) as client:
    headers = {"Authorization": f"Dev {uuid4()}"}
    other = {"Authorization": f"Dev {uuid4()}"}
    owner = headers["Authorization"].split()[1]
    with connection() as db:
        db.execute(insert(Student).values(id=owner, name="Owner"))
    add_unit(owner, "CSC 2101", "Data Structures")
    add_unit(owner, "CSC 2102", "Unrelated")
    unit = get_unit("CSC 2101", owner)
    assert unit is not None
    unit_id = unit["id"]
    with connection() as db:
        db.execute(insert(Topic).values(unit_id=unit_id, name="Trees"))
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
    question_path = f"/papers/{created['paper_id']}/questions"
    assert client.get(question_path).status_code == 401
    assert client.get(question_path, headers=other).status_code == 404
    assert client.get(question_path, headers=headers).status_code == 409
    assert papers("CSC 2101", owner)[0]["preview"] is None
    key = created["upload"]["fields"]["key"]
    assert key == f"papers/{created['job_id']}.pdf"
    policy = json.loads(base64.b64decode(created["upload"]["fields"]["policy"]))
    assert ["content-length-range", 1, settings.MAX_PAPER_BYTES] in policy["conditions"]
    audio_policy = s3.presign_upload("uploads/test.wav")["fields"]["policy"]
    assert ["content-length-range", 1, settings.MAX_UPLOAD_BYTES] in json.loads(base64.b64decode(audio_policy))["conditions"]

    retry_path = f"/papers/{created['paper_id']}/retry"
    with patch.object(s3, "get_size", return_value=None) as stat:
        assert client.post(retry_path, headers=other).status_code == 404
        stat.assert_not_called()
        recovered = client.post(retry_path, headers=headers).json()
        assert recovered["status"] == "reselect"
        assert recovered["paper_id"] == created["paper_id"] and recovered["job_id"] == created["job_id"]
        assert recovered["upload"]["fields"]["key"] == key
        assert len(papers("CSC 2101", owner)) == 1 and papers("CSC 2101", owner)[0]["can_retry"]

    with patch("api.jobs.update.get_size", return_value=20), patch.object(s3, "get_size", return_value=20), \
            patch.object(s3, "download", side_effect=download), \
            patch.object(s3, "delete") as remove, patch.object(paper.gemini, "generate", side_effect=generate) as generated, \
            patch.object(paper.gemini, "embed", side_effect=embed), patch.object(settings, "PAPER_OCR_ENABLED", False):
        assert not paper.process_next()  # Uploads are never claimed before confirmation.
        assert client.post(f"/jobs/{created['job_id']}/uploaded", headers=other).status_code == 404
        assert client.post(f"/jobs/{created['job_id']}/uploaded", headers=headers).status_code == 200
        # Gemini errors on the PDF, so the last-resort OCR text is tried once (and only because OCR is enabled).
        results = [RuntimeError("503 UNAVAILABLE")]
        with patch.object(settings, "PAPER_OCR_ENABLED", True), patch.object(paper, "run", side_effect=run_ocr) as ocr, \
                patch.object(paper.gemini, "generate", side_effect=lambda *a, **k: (_ for _ in ()).throw(results.pop()) if results else generate(*a, **k)) as retried:
            assert paper.process_next()
            ocr.assert_called_once()
            assert retried.call_count == 2 and retried.call_args.kwargs["pdf"] is None
        assert not paper.process_next()
        completed = papers("CSC 2101", owner)[0]
        assert completed["status"] == "done"
        assert completed["preview"] == "Define a tree"
        with connection() as db:
            row = db.execute(select(Paper.detected_route, Paper.extraction_route, Paper.marks_check).where(Paper.id == created["paper_id"])).one()
            assert tuple(row) == ("text", "ocr", "unavailable"), row  # the layer is digital, the route taken was the OCR fallback
        assert {(r["detected"], r["taken"], r["marks"]) for r in route_counts()} == {("text", "ocr", "unavailable")}
        assert failed_marks() == []
        found_topics = topics("CSC 2101", owner)
        trees = next(t for t in found_topics if t["name"] == "Trees")
        assert len(found_topics) == 2 and trees["frequency"] == 1 and trees["question_count"] == 2
        assert abs(trees["likely_score"] - 0.85) < 1e-9
        with connection() as db:
            assert db.execute(select(func.count()).select_from(Question).where(Question.embedding.is_not(None))).scalar_one() == 3
            db.execute(update(Job).where(Job.id == created["job_id"]).values(status="queued"))
        # Retrying with the text path off sends the PDF, keeps the detected route, and replaces the existing questions.
        assert paper.process_next()
        assert generated.call_count == 1  # the OCR run above used its own patch
        assert generated.call_args.kwargs["pdf"] == PAPER_PDF
        with connection() as db:
            row = db.execute(select(Paper.detected_route, Paper.extraction_route, Paper.marks_check).where(Paper.id == created["paper_id"])).one()
            assert tuple(row) == ("text", "pdf", "passed"), row
        assert len(client.get(f"/topics/{trees['id']}", headers=headers).json()["questions"]) == 2
        assert client.get("/topics/not-a-uuid", headers=headers).status_code == 404
        assert client.get("/topics?unit_id=CSC%202102", headers=headers).json() == []
        assert client.get("/papers?unit_id=CSC%202101&limit=1", headers=headers).json()[0]["id"] == created["paper_id"]
        assert client.get("/topics?unit_id=CSC%202101&limit=101", headers=headers).status_code == 422
        assert client.get(f"/topics/{trees['id']}?limit=1&offset=1", headers=headers).json()["questions"][0]["number"] == "1b"
        # Another student owns no unit with this code at all: never 200, never leaks whether it exists.
        assert client.get(f"/topics/{trees['id']}", headers=other).status_code == 404
        assert client.get("/topics?unit_id=CSC%202101", headers=other).status_code == 404
        assert client.get("/papers?unit_id=CSC%202101", headers=other).status_code == 404

        # 2. An older paper increases frequency once and recency uses distinct paper appearances.
        older = client.post("/papers", json={**body, "year": YEAR - 9}, headers=headers).json()
        client.post(f"/jobs/{older['job_id']}/uploaded", headers=headers)
        with patch.object(paper.gemini, "generate", return_value=paper.PaperExtraction(questions=[
            paper.PaperQuestion(number="1", marks=20, question_type="essay", content="Old tree question", topic="Trees"),
        ])):
            assert paper.process_next()
        found_topics = topics("CSC 2101", owner)
        trees = next(t for t in found_topics if t["name"] == "Trees")
        sorting = next(t for t in found_topics if t["name"] == "Sorting")
        assert trees["frequency"] == 2 and abs(trees["likely_score"] - 0.875) < 1e-9
        assert abs(sorting["likely_score"] - (0.25 + 0.3 / 1.1 + 0.025)) < 1e-9
        with connection() as db:
            transcript_id = db.execute(insert(Transcript).values(
                student_id=owner, unit_id=unit_id,
            ).returning(Transcript.id)).scalar_one()
            db.execute(insert(LecturerHint), [{"transcript_id": transcript_id, "topic_id": trees["id"], "quote": "Revise trees"} for _ in range(10)])
        recompute_stats(unit_id)
        trees = topics("CSC 2101", owner)[0]
        assert trees["lecturer_hint_count"] == 10 and abs(trees["likely_score"] - 0.975) < 1e-9
        detail = client.get(f"/topics/{trees['id']}", headers=headers).json()
        assert [q["year"] for q in detail["questions"]] == [YEAR, YEAR, YEAR - 9]
        source_page = f"/papers/{created['paper_id']}/source-pages"
        with patch("services.papers.source.download_preview_source", side_effect=lambda _, path, limit: path.write_bytes(PAPER_PDF)) as fetch:
            assert client.get(f"{source_page}/1", headers=other).status_code == 404
            assert client.get(f"{source_page}/101", headers=headers).status_code == 422
            fetch.assert_not_called()
            preview = client.get(f"{source_page}/1", headers=headers)
            assert preview.status_code == 200, preview.text
            assert preview.headers["content-type"] == "image/png" and preview.headers["x-source-page-count"] == "1"
            assert preview.headers["cache-control"] == "private, no-store"
            assert preview.content.startswith(b"\x89PNG\r\n\x1a\n")
            assert client.get(f"{source_page}/2", headers=headers).status_code == 404
        questions = client.get(question_path, headers=headers).json()["questions"]
        assert [q["number"] for q in questions] == ["1a", "1b", "2"]
        assert {q["paper_id"] for q in questions} == {created["paper_id"]}
        linked_source = f"/papers/{created['paper_id']}/questions/{questions[0]['id']}/source-page"
        with patch("services.papers.source.download_preview_source", side_effect=lambda _, path, limit: path.write_bytes(PAPER_PDF)):
            assert client.get(linked_source, headers=other).status_code == 404
            assert client.get(linked_source, headers=headers).status_code == 204
            with connection() as db:
                db.execute(update(Question).where(Question.id == questions[0]["id"]).values(content=SOURCE_QUOTE))
            linked = client.get(linked_source, headers=headers)
            assert linked.status_code == 200 and linked.headers["x-source-page"] == "1"
        assert client.get(f"{question_path}?limit=1&offset=1", headers=headers).json()["questions"] == questions[1:2]
        assert client.get(question_path, headers=other).status_code == 404

        # 3. Retrying one failed job reuses its identity and fences stale workers.
        with connection() as db:
            db.execute(update(Job).where(Job.id == created["job_id"]).values(status="queued"))
        stale = claim_job("paper")
        assert stale is not None and stale["id"] == created["job_id"]
        with connection() as db:
            db.execute(update(Job).where(Job.id == stale["id"]).values(attempts=3))
        assert requeue_stale(-1) == 1
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: client.post(retry_path, headers=headers).json(), range(4)))
        assert all(result == {"paper_id": created["paper_id"], "job_id": stale["id"], "status": "queued"} for result in results)
        fail_job(stale["id"], claim=stale)
        with connection() as db:
            assert tuple(db.execute(select(Job.status, Job.attempts).where(Job.id == stale["id"])).one()) == ("queued", 0)

        # Bad PDFs and failed embedding calls fail the job and retain its PDF.
        with patch.object(s3, "download", side_effect=lambda key, dest: dest.write_bytes(b"not pdf")):
            assert paper.process_next()
        assert next(p for p in papers("CSC 2101", owner) if p["id"] == created["paper_id"])["status"] == "failed"
        with connection() as db:
            db.execute(update(Job).where(Job.id == created["job_id"]).values(status="queued", attempts=2))
        with patch.object(paper.gemini, "embed", return_value=[]):
            assert paper.process_next()
        with connection() as db:
            assert db.execute(select(Job.status).where(Job.id == created["job_id"])).scalar_one() == "failed"
            db.execute(update(Job).where(Job.id == created["job_id"]).values(created_at=datetime.now(timezone.utc) - timedelta(days=60)))
        assert key not in delete_expired_jobs(7, 24)
        remove.assert_not_called()
        # A transient Gemini error requeues a fresh job (retry_job); an unusable upload fails it at once.
        def job_status() -> str:
            with connection() as db:
                return db.execute(select(Job.status).where(Job.id == created["job_id"])).scalar_one()

        def reset_job() -> None:
            with connection() as db:
                db.execute(update(Job).where(Job.id == created["job_id"]).values(status="queued", attempts=0))

        reset_job()
        outage = errors.ServerError(503, {"error": {"message": "UNAVAILABLE"}})
        with patch.object(paper.gemini, "generate", side_effect=outage):
            assert paper.process_next()
        assert job_status() == "queued"
        reset_job()
        with patch.object(s3, "download", side_effect=lambda key, dest: dest.write_bytes(b"not pdf")):
            assert paper.process_next()
        assert job_status() == "failed"
        # A retry after an embedding failure restores the complete result.
        with connection() as db:
            db.execute(update(Job).where(Job.id == created["job_id"]).values(status="queued"))
        assert paper.process_next()
        assert all(0 <= t["likely_score"] <= 1 for t in topics("CSC 2101", owner))
print("ok: papers, retries, auth, embeddings, rankings and PDF retention")
