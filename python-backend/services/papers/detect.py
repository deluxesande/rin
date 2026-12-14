"""Decides whether a paper goes to Gemini as its text layer or as the PDF itself.

A digital paper's text layer is exact, so it is sent as text. A scan has no reliable text, so its pages stay images.
"""

import io
from dataclasses import dataclass
from enum import StrEnum

from pypdf import PdfReader

import settings


class Route(StrEnum):
    TEXT = "text"
    PDF = "pdf"


@dataclass(frozen=True)
class Detection:
    route: Route
    pages: int
    text_pages: int
    text: str  # the extracted text, only when the route is TEXT


def has_images(pdf: bytes) -> bool:
    # An image XObject on any page; enough to tell a scan from a blank page without decoding pixels.
    try:
        for page in PdfReader(io.BytesIO(pdf)).pages:
            resources = page.get("/Resources")
            xobjects = resources.get_object().get("/XObject") if resources else None
            if xobjects and any(x.get_object().get("/Subtype") == "/Image" for x in xobjects.get_object().values()):
                return True
    except Exception:
        pass
    return False


def page_texts(pdf: bytes) -> list[str]:
    # Malformed or encrypted input becomes one ValueError, so the worker fails the job cleanly.
    try:
        reader = PdfReader(io.BytesIO(pdf))
        if reader.is_encrypted:
            raise ValueError("Encrypted PDF")
        return [page.extract_text() or "" for page in reader.pages]
    except ValueError:
        raise
    except Exception as error:  # pypdf raises several error types for damaged files
        raise ValueError("Unreadable PDF") from error


def detect(pdf: bytes) -> Detection:
    pages = page_texts(pdf)
    if not pages:
        raise ValueError("Paper has no pages")
    texts = [page.strip() for page in pages]
    text_pages = sum(1 for text in texts if text)
    chars_per_page = sum(len(text) for text in texts) / len(texts)
    digital = (
        text_pages / len(texts) >= settings.TEXT_PAGE_SHARE
        and chars_per_page >= settings.TEXT_MIN_CHARS
        and len(texts) <= settings.TEXT_MAX_PAGES
    )
    if not digital:
        if text_pages == 0 and not has_images(pdf):
            raise ValueError("Paper has no content")  # blank pages: nothing for any model to read
        return Detection(Route.PDF, len(texts), text_pages, "")
    text = "\n\n".join(f"[Page {number}]\n{page}" for number, page in enumerate(texts, start=1) if page)
    return Detection(Route.TEXT, len(texts), text_pages, text)
