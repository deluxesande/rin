from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Lecture(Base):
    # One lecture, uploaded as several 5-10 minute segments (see Job.seq)
    __tablename__ = "lectures"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    kind: Mapped[str] = mapped_column(Text, server_default="audio")  # audio | paper | text (see the architecture diagram)
    path: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="queued")  # queued | processing | done | failed
    chunks: Mapped[int] = mapped_column(Integer, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    # Which lecture this segment belongs to, and its position (0, 1, 2...). Both empty for a standalone recording.
    lecture_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), ForeignKey("lectures.id", ondelete="CASCADE"))
    seq: Mapped[int | None] = mapped_column(Integer)

    # Partial index: claiming stays fast however many finished jobs pile up
    # Unique, so a retried upload of the same segment can never create a second job
    __table_args__ = (
        Index("jobs_queued", "kind", "created_at", postgresql_where=text("status = 'queued'")),
        Index("jobs_lecture_seq", "lecture_id", "seq", unique=True),
    )


class Chunk(Base):
    __tablename__ = "chunks"

    job_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    idx: Mapped[int] = mapped_column(Integer, primary_key=True)
    duration_ms: Mapped[int] = mapped_column(Integer)
    size_bytes: Mapped[int] = mapped_column(Integer)
    start_ms: Mapped[int] = mapped_column(Integer, server_default="0")  # where it begins in the original recording
    pause_before_ms: Mapped[int] = mapped_column(Integer, server_default="0")  # silence cut out before it
    loudness_db: Mapped[float] = mapped_column(Float, server_default="0")  # average level (dBFS) before levelling
    transcript: Mapped[str | None] = mapped_column(Text)  # empty when no speech was heard, NULL when transcription failed
