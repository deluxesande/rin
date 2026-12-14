from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


import settings


class Base(DeclarativeBase):
    pass


def uuid_pk() -> Mapped[str]:
    return mapped_column(UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))


def created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


# --- PEOPLE AND COURSES (ER diagram) ---


class Student(Base):
    __tablename__ = "students"

    id: Mapped[str] = uuid_pk()
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class CourseUnit(Base):
    # Personal to one student: two students can each have their own "INBOX" or "Youtube" unit.
    # code is the student-chosen label (e.g. "CSC 2101"); id is a surrogate key so every FK stays a plain scalar column.
    __tablename__ = "course_units"

    id: Mapped[str] = uuid_pk()
    owner_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("students.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(Text)
    code_normalized: Mapped[str] = mapped_column(Text)  # upper-cased, whitespace-collapsed; the per-owner uniqueness key
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        Index("course_units_owner_code", "owner_id", "code_normalized", unique=True),
    )


class Topic(Base):
    __tablename__ = "topics"

    id: Mapped[str] = uuid_pk()
    unit_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("course_units.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)

    # One topic per name in a unit, whatever the casing: the paper job upserts on it
    __table_args__ = (Index("topics_unit_name", "unit_id", text("lower(name)"), unique=True),)


class Paper(Base):
    # One past exam paper of a unit. Shared by every student of the unit; student_id is who uploaded it.
    __tablename__ = "papers"

    id: Mapped[str] = uuid_pk()
    unit_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("course_units.id", ondelete="CASCADE"))
    student_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("students.id", ondelete="CASCADE"))
    year: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text, server_default="")
    # How the last extraction ran. Null until a job finishes (and for papers extracted before routing existed).
    detected_route: Mapped[str | None] = mapped_column(Text)  # what the PDF contains: text layer or scan
    extraction_route: Mapped[str | None] = mapped_column(Text)  # what Gemini was sent: text, pdf or ocr
    marks_check: Mapped[str | None] = mapped_column(Text)  # passed, failed or unavailable
    created_at: Mapped[datetime] = created_at()


class Question(Base):
    # One past-paper question; the paper job fills these and links a topic once it has one
    __tablename__ = "questions"

    id: Mapped[str] = uuid_pk()
    unit_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("course_units.id", ondelete="CASCADE"))
    topic_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), ForeignKey("topics.id", ondelete="SET NULL"))
    paper_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), ForeignKey("papers.id", ondelete="CASCADE"))
    number: Mapped[str | None] = mapped_column(Text)  # as printed on the paper, e.g. "2b"
    past_paper_year: Mapped[int] = mapped_column(Integer)
    marks: Mapped[int] = mapped_column(Integer)
    question_type: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.EMBED_DIM))


class TopicStats(Base):
    __tablename__ = "topic_stats"

    id: Mapped[str] = uuid_pk()
    topic_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("topics.id", ondelete="CASCADE"))
    frequency: Mapped[int] = mapped_column(Integer, server_default="0")
    likely_score: Mapped[float] = mapped_column(Float, server_default="0")
    lecturer_hint_count: Mapped[int] = mapped_column(Integer, server_default="0")

    # One stats row per topic: recomputed with an upsert
    __table_args__ = (Index("topic_stats_topic", "topic_id", unique=True),)


# --- LECTURES (a transcript is one recorded lecture, uploaded as segments) ---


class Transcript(Base):
    __tablename__ = "transcripts"

    id: Mapped[str] = uuid_pk()
    student_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("students.id", ondelete="CASCADE"))
    # No ondelete: deleting a unit must go through the explicit bulk-delete path (DELETE /units/{id}),
    # which removes transcripts safely (storage cleanup) before the unit row itself is deleted.
    unit_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("course_units.id"))
    audio_file_url: Mapped[str | None] = mapped_column(Text)  # the transcript's folder in the bucket (s3://rin/transcripts/<id>/)
    full_text: Mapped[str] = mapped_column(Text, server_default="")  # rebuilt from note_chunks each time a segment finishes
    created_at: Mapped[datetime] = created_at()
    # Final segment count is fixed on finish; declared segments may still arrive afterward.
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expected_segments: Mapped[int | None] = mapped_column(Integer)
    # Written by the notes (text) job
    title: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)  # cleaned, structured markdown notes


class Correction(Base):
    # A student's personal spelling fix, applied to their own transcripts and notes at read time (never rewrites stored text)
    __tablename__ = "corrections"

    id: Mapped[str] = uuid_pk()
    student_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("students.id", ondelete="CASCADE"))
    wrong: Mapped[str] = mapped_column(Text)
    wrong_normalized: Mapped[str] = mapped_column(Text)  # casefolded, whitespace-collapsed; the upsert and lookup key
    right: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        # One entry per spelling per student; resubmitting the same wrong text updates it instead of duplicating
        Index("corrections_student_wrong", "student_id", "wrong_normalized", unique=True),
    )


class TranscriptStorageCleanup(Base):
    __tablename__ = "transcript_storage_cleanup"

    # No foreign key: the storage record survives deletion of the transcript.
    transcript_id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True)
    upload_keys: Mapped[list[str]] = mapped_column(ARRAY(Text))
    ready_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class LecturerHint(Base):
    # A moment the lecturer flagged something as examinable ("this will come in the exam"), found by the notes job
    __tablename__ = "lecturer_hints"

    id: Mapped[str] = uuid_pk()
    transcript_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("transcripts.id", ondelete="CASCADE"))
    topic_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), ForeignKey("topics.id", ondelete="SET NULL"))
    quote: Mapped[str] = mapped_column(Text)
    start_time: Mapped[int | None] = mapped_column(Integer)  # ms into the lecture, when known
    created_at: Mapped[datetime] = created_at()


class NoteChunk(Base):
    # A piece of a student's notes: typed, or one transcribed audio chunk (source_type "transcript")
    __tablename__ = "note_chunks"

    id: Mapped[str] = uuid_pk()
    student_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("students.id", ondelete="CASCADE"))
    topic_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), ForeignKey("topics.id", ondelete="SET NULL"))
    # Beyond the ER diagram: which lecture a transcribed chunk came from, and its place in it (segment seq, chunk idx)
    transcript_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("transcripts.id", ondelete="CASCADE")
    )
    seq: Mapped[int | None] = mapped_column(Integer)
    idx: Mapped[int | None] = mapped_column(Integer)
    source_type: Mapped[str] = mapped_column(Text)  # transcript | typed
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(Text)  # sha256 of content
    start_time: Mapped[int | None] = mapped_column(Integer)  # ms into the whole lecture; empty until earlier segments are processed
    created_at: Mapped[datetime] = created_at()
    embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.EMBED_DIM))  # NULL until the notes job embeds it

    __table_args__ = (
        # Unique, so a re-run segment updates its chunks instead of adding copies
        Index("note_chunks_transcript_position", "transcript_id", "seq", "idx", unique=True),
        # Nearest-neighbour search for "ask my notes" (cosine distance)
        Index("note_chunks_embedding", "embedding", postgresql_using="hnsw",
              postgresql_ops={"embedding": "vector_cosine_ops"}),  # fmt: skip
    )


# --- PROCESSING ---


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = uuid_pk()
    kind: Mapped[str] = mapped_column(Text, server_default="audio")  # audio | paper | text (see the architecture diagram)
    object_key: Mapped[str] = mapped_column(Text)  # the uploaded file in the bucket
    status: Mapped[str] = mapped_column(Text, server_default="uploading")  # uploading | queued | processing | done | failed
    chunks: Mapped[int] = mapped_column(Integer, server_default="0")
    created_at: Mapped[datetime] = created_at()
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    # The segment this job is: its lecture, position (0, 1, 2...) and measured length
    transcript_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("transcripts.id", ondelete="CASCADE")
    )
    seq: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)  # length of the original recording, set by the worker
    # A paper job's paper (kind "paper")
    paper_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), ForeignKey("papers.id", ondelete="CASCADE"))

    __table_args__ = (
        # Partial index: claiming stays fast however many finished jobs pile up
        Index("jobs_queued", "kind", "created_at", postgresql_where=text("status = 'queued'")),
        # Unique, so a retried segment can never create a second job
        Index("jobs_transcript_seq", "transcript_id", "seq", unique=True),
        # One notes job per lecture (re-queued in place) and one job per paper
        Index("jobs_text_transcript", "transcript_id", unique=True, postgresql_where=text("kind = 'text'")),
        Index("jobs_paper", "paper_id", unique=True),
    )


class Chunk(Base):
    __tablename__ = "chunks"

    job_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    idx: Mapped[int] = mapped_column(Integer, primary_key=True)
    duration_ms: Mapped[int] = mapped_column(Integer)
    size_bytes: Mapped[int] = mapped_column(Integer)
    start_ms: Mapped[int] = mapped_column(Integer, server_default="0")  # where it begins in its segment's original recording
    pause_before_ms: Mapped[int] = mapped_column(Integer, server_default="0")  # silence cut out before it
    loudness_db: Mapped[float] = mapped_column(Float, server_default="0")  # average level (dBFS) before levelling
    transcript: Mapped[str | None] = mapped_column(Text)  # empty when no speech was heard, NULL when transcription failed
