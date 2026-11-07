from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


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
    # The id is the unit code students know (e.g. "CSC 2101")
    __tablename__ = "course_units"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class Topic(Base):
    __tablename__ = "topics"

    id: Mapped[str] = uuid_pk()
    unit_id: Mapped[str] = mapped_column(Text, ForeignKey("course_units.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)


class Question(Base):
    # One past-paper question; the paper job fills these and links a topic once it has one
    __tablename__ = "questions"

    id: Mapped[str] = uuid_pk()
    unit_id: Mapped[str] = mapped_column(Text, ForeignKey("course_units.id", ondelete="CASCADE"))
    topic_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), ForeignKey("topics.id", ondelete="SET NULL"))
    past_paper_year: Mapped[int] = mapped_column(Integer)
    marks: Mapped[int] = mapped_column(Integer)
    question_type: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)


class TopicStats(Base):
    __tablename__ = "topic_stats"

    id: Mapped[str] = uuid_pk()
    topic_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("topics.id", ondelete="CASCADE"))
    frequency: Mapped[int] = mapped_column(Integer, server_default="0")
    likely_score: Mapped[float] = mapped_column(Float, server_default="0")
    lecturer_hint_count: Mapped[int] = mapped_column(Integer, server_default="0")


# --- LECTURES (a transcript is one recorded lecture, uploaded as segments) ---


class Transcript(Base):
    __tablename__ = "transcripts"

    id: Mapped[str] = uuid_pk()
    student_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("students.id", ondelete="CASCADE"))
    unit_id: Mapped[str] = mapped_column(Text, ForeignKey("course_units.id"))
    audio_file_url: Mapped[str | None] = mapped_column(Text)  # the transcript's folder in the bucket (s3://rin/transcripts/<id>/)
    full_text: Mapped[str] = mapped_column(Text, server_default="")  # rebuilt from note_chunks each time a segment finishes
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

    # Unique, so a re-run segment updates its chunks instead of adding copies
    __table_args__ = (Index("note_chunks_transcript_position", "transcript_id", "seq", "idx", unique=True),)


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

    # Partial index: claiming stays fast however many finished jobs pile up
    # Unique, so a retried segment can never create a second job
    __table_args__ = (
        Index("jobs_queued", "kind", "created_at", postgresql_where=text("status = 'queued'")),
        Index("jobs_transcript_seq", "transcript_id", "seq", unique=True),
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
