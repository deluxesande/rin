from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from google.genai import errors
from sqlalchemy import insert, select, update

import settings
from api.ask.add import router as ask_router
from api.transcripts.notes import router as notes_router
from services.ai.notes import ChunkTopic, Hint, LectureNotes, generate_notes
from services.auth.student import CurrentStudent, current_student
from services.db.engine import close_db, connection, open_db
from services.db.models import Job, NoteChunk, Question, Student, Topic, TopicStats, Transcript
from services.jobs.add import add_segment
from services.jobs.update import MAX_ATTEMPTS, finish_audio_job
from services.notes.ask import Answer
from services.units.add import add_unit
from services.units.get import get_unit
from tests.testdb import test_db
from workers.text import process_next

VECTOR = [1.0] + [0.0] * (settings.EMBED_DIM - 1)
owner, other = str(uuid4()), str(uuid4())
app = FastAPI()
app.include_router(notes_router, prefix="/transcripts")
app.include_router(ask_router, prefix="/ask")
app.dependency_overrides[current_student] = lambda: CurrentStudent(owner, "Owner")
calls = []


def generate(prompt, schema, **kwargs):
    calls.append((prompt, kwargs))
    if schema is Answer:
        assert "PRIVATE OTHER" not in prompt
        return Answer(answer="Trees are covered.", citations=[0, 999])
    return LectureNotes(title="Trees", summary="Tree lecture", notes_markdown="# Trees",
        hints=[Hint(quote="this will come in the exam", topic="TREES", chunk_idx=0),
               Hint(quote="invented quote", topic="Trees", chunk_idx=0)],
        chunk_topics=[ChunkTopic(seq=0, idx=0, topic="trees")])


with test_db(), patch("services.ai.gemini.generate", side_effect=generate), patch(
    "services.ai.gemini.embed", side_effect=lambda texts, **kwargs: [VECTOR for _ in texts],
):
    open_db()
    try:
        with connection() as db:
            db.execute(insert(Student), [{"id": owner, "name": "Owner"}, {"id": other, "name": "Other"}])
        add_unit(owner, "NOTES 1", "Notes")
        unit = get_unit("NOTES 1", owner)
        assert unit is not None
        unit_id = unit["id"]
        with connection() as db:
            lecture = db.execute(insert(Transcript).values(student_id=owner, unit_id=unit_id).returning(Transcript.id)).scalar_one()
            private = db.execute(insert(Transcript).values(student_id=other, unit_id=unit_id).returning(Transcript.id)).scalar_one()
            topic = db.execute(insert(Topic).values(unit_id=unit_id, name="Trees").returning(Topic.id)).scalar_one()
            db.execute(insert(NoteChunk).values(student_id=other, transcript_id=private, seq=0, idx=0,
                source_type="transcript", content="PRIVATE OTHER", content_hash="other", embedding=VECTOR))
            db.execute(insert(Question).values(unit_id=unit_id, content="Describe trees", past_paper_year=2025,
                marks=5, question_type="essay", embedding=VECTOR))
        job = add_segment(lecture, 0, ".m4a")
        with TestClient(app) as client:
            # 1. Owner checks and unfinished audio gate notes generation.
            assert client.get(f"/transcripts/{private}/notes").status_code == 404
            assert client.post(f"/transcripts/{private}/finish").status_code == 404
            assert client.get(f"/transcripts/{lecture}/notes").json()["status"] == "none"
            assert client.post(f"/transcripts/{lecture}/finish").json()["status"] == "none"
            assert not process_next()
            finish_audio_job(job["id"], lecture, 0, 1000, [{"idx": 0, "duration_ms": 900, "size_bytes": 10,
                "start_ms": 100, "transcript": "trees are a data structure with a root and leaves and this will come in the exam "
                "so learn the traversal orders and the height of a balanced tree"}])
            assert client.post(f"/transcripts/{lecture}/finish").json()["status"] == "queued"
            assert process_next()
            notes = client.get(f"/transcripts/{lecture}/notes").json()
            assert notes["status"] == "done" and notes["title"] == "Trees"
            assert len(notes["hints"]) == 1 and notes["hints"][0]["start_time"] == 100
            assert client.post(f"/transcripts/{lecture}/finish").json()["status"] == "done"
            assert not process_next()
            with connection() as db:
                chunk = db.execute(select(NoteChunk.topic_id, NoteChunk.embedding).where(NoteChunk.transcript_id == lecture)).one()
                assert chunk.topic_id == topic and chunk.embedding is not None
                assert db.execute(select(TopicStats.lecturer_hint_count).where(TopicStats.topic_id == topic)).scalar_one() == 1
                assert len(db.execute(select(Job.id).where(Job.kind == "text", Job.transcript_id == lecture)).all()) == 1
            # 2. Retrieval never includes another student's chunks and rejects invalid input.
            for body in [{"question": "trees"}, {"question": "trees", "unit_id": "NOTES 1"}]:
                answer = client.post("/ask", json=body)
                assert answer.status_code == 200, answer.text
                assert answer.json()["citations"] == [0]
                assert all(source["transcript_id"] in (lecture, None) for source in answer.json()["sources"])
            assert client.post("/ask", json={"question": "trees", "unit_id": "missing"}).status_code == 404
            for body in [{"question": " "}, {"question": "x" * 2001}, {"question": "x", "limit": 9}]:
                assert client.post("/ask", json=body).status_code == 422
            with patch("services.ai.gemini.generate", side_effect=RuntimeError("secret")):
                response = client.post("/ask", json={"question": "trees"})
                assert response.status_code == 502 and "secret" not in response.text
            # 3. Worker failure is visible and a repeated finish can retry it.
            with connection() as db:
                db.execute(update(Job).where(Job.kind == "text", Job.transcript_id == lecture).values(status="failed"))
            assert client.post(f"/transcripts/{lecture}/finish").json()["status"] == "queued"
            with patch("services.ai.gemini.generate", side_effect=RuntimeError("simulated worker failure")):
                for _ in range(MAX_ATTEMPTS):
                    assert process_next()
            assert client.get(f"/transcripts/{lecture}/notes").json()["status"] == "failed"
            assert client.post(f"/transcripts/{lecture}/finish").json()["status"] == "queued"
            assert process_next()
        # 4. Long lectures split on segments and merge without another model call.
        calls.clear()
        chunks = [{"id": str(i), "seq": i, "idx": 0, "content": "word " * 16_000} for i in range(2)]
        result = generate_notes("", chunks, ["Trees"])
        assert len(calls) == 2 and result.notes_markdown == "# Trees\n\n# Trees"
        assert '"chunk_idx": 1' in calls[1][0]
        # 5. Upstream outages degrade instead of failing: the fast model falls back to the stronger one,
        #    and notes fall back to the transcript when the provider is down for both.
        calls.clear()
        long_chunks = [{"id": "1", "seq": 0, "idx": 0, "content": "trees " * 30}]

        def fast_down(prompt, schema, **kwargs):
            if kwargs.get("model") == settings.GEMINI_FAST_MODEL:
                raise errors.APIError(504, {"error": {"code": 504}})
            calls.append(kwargs)
            return LectureNotes(title="Trees", summary="", notes_markdown="# Trees", hints=[], chunk_topics=[])

        with patch("services.ai.gemini.generate", side_effect=fast_down):
            result = generate_notes("", long_chunks, ["Trees"])
            assert result.title == "Trees" and calls[0]["model"] == settings.GEMINI_MODEL
        with patch("services.ai.gemini.generate", side_effect=errors.APIError(504, {"error": {"code": 504}})):
            result = generate_notes("", long_chunks, ["Trees"])
            assert result.notes_markdown.startswith("trees trees") and result.hints == []
    finally:
        close_db()
print("notes ok")
