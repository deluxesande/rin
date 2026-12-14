import logging
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from typing import BinaryIO

import settings
from minio.error import S3Error
from sqlalchemy import select
from urllib3.exceptions import HTTPError

from services.db.engine import connection
from services.db.ids import valid_uuid
from services.db.models import CourseUnit, Job, Paper, Question
from services.storage.s3 import download_preview_source

MAX_SOURCE_PAGES = 100
MAX_PREVIEW_BYTES = 8 * 1024 * 1024
_render_slots = BoundedSemaphore(2)


class SourceUnavailable(Exception):
    pass


class PreviewBusy(Exception):
    pass


def ready_source_key(paper_id: str, student_id: str) -> str | None:
    if not valid_uuid(paper_id):
        return None
    with connection() as db:
        return db.execute(select(Job.object_key)
                          .join(Paper, Paper.id == Job.paper_id)
                          .join(CourseUnit, CourseUnit.id == Paper.unit_id)
                          .where(Paper.id == paper_id, CourseUnit.owner_id == student_id,
                                 Job.status == "done")).scalar_one_or_none()


def ready_question_source(paper_id: str, question_id: str, student_id: str) -> tuple[str, str] | None:
    if not valid_uuid(paper_id) or not valid_uuid(question_id):
        return None
    with connection() as db:
        row = db.execute(select(Job.object_key, Question.content).select_from(Job)
                         .join(Paper, Paper.id == Job.paper_id)
                         .join(CourseUnit, CourseUnit.id == Paper.unit_id)
                         .join(Question, Question.paper_id == Paper.id)
                         .where(Paper.id == paper_id, Question.id == question_id, CourseUnit.owner_id == student_id,
                                Job.status == "done")).one_or_none()
    return (row.object_key, row.content) if row is not None else None


def exact_question_page(text: str, quote: str) -> int | None:
    # Require a substantial verbatim quote on exactly one page. Never link by number or visual proximity.
    quote = " ".join(quote.casefold().split())
    if not 40 <= len(quote) <= 4000 or len(quote.split()) < 8:
        return None
    pattern = re.compile(r"(?<!\w)" + re.escape(quote) + r"(?!\w)")
    matches = [number for number, page in enumerate(text.split("\f"), start=1)
               if pattern.search(" ".join(page.casefold().split()))]
    return matches[0] if len(matches) == 1 else None


def render_source_page(key: str, page: int | None, *, quote: str | None = None) -> tuple[bytes, int, int] | None:
    """Render one page selected by the caller or by unique verbatim evidence in this same PDF."""
    if page is not None and not 1 <= page <= MAX_SOURCE_PAGES:
        return None
    if not _render_slots.acquire(blocking=False):
        raise PreviewBusy
    try:
        with TemporaryDirectory(prefix="rin-source-") as folder:
            source = Path(folder) / "source.pdf"
            if not download_preview_source(key, source, settings.MAX_PAPER_BYTES):
                raise SourceUnavailable
            metadata = Path(folder) / "info"
            with metadata.open("wb") as output:
                _run_pdf_tool("pdfinfo", str(source), stdout=output)
            with metadata.open("rb") as output:
                match = re.search(rb"^Pages:\s+([0-9]{1,9})$", output.read(64 * 1024), re.MULTILINE)
            if match is None:
                raise SourceUnavailable
            total = int(match[1])
            count = min(total, MAX_SOURCE_PAGES)
            if page is None and quote is not None and total <= MAX_SOURCE_PAGES:
                text_file = Path(folder) / "text"
                _run_pdf_tool("pdftotext", str(source), str(text_file))
                if text_file.stat().st_size <= 1024 * 1024:
                    page = exact_question_page(text_file.read_text(encoding="utf-8", errors="replace"), quote)
            if page is None or page > count:
                return None
            prefix = Path(folder) / "page"
            _run_pdf_tool("pdftoppm", "-f", str(page), "-l", str(page), "-singlefile", "-scale-to", "1600",
                         "-png", str(source), str(prefix))
            with prefix.with_suffix(".png").open("rb") as image:
                png = image.read(MAX_PREVIEW_BYTES + 1)
            if len(png) > MAX_PREVIEW_BYTES or not png.startswith(b"\x89PNG\r\n\x1a\n"):
                raise SourceUnavailable
            return png, count, page
    except (S3Error, HTTPError) as error:
        logging.getLogger(__name__).warning("Source preview storage unavailable: %s", type(error).__name__)
        raise PreviewBusy from error
    except (OSError, subprocess.SubprocessError) as error:
        logging.getLogger(__name__).warning("Source page rendering failed: %s", type(error).__name__)
        raise SourceUnavailable from error
    finally:
        _render_slots.release()


def _run_pdf_tool(*command: str, stdout: int | BinaryIO = subprocess.DEVNULL) -> None:
    # Keep document parsing out of the API process and bound it before opening untrusted input.
    subprocess.run(["prlimit", "--as=536870912", "--cpu=6", f"--fsize={MAX_PREVIEW_BYTES}", "--", *command],
                   stdin=subprocess.DEVNULL, stdout=stdout, stderr=subprocess.DEVNULL, timeout=8, check=True,
                   env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
