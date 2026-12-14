from functools import cache

from google import genai
from google.genai import types
from pydantic import BaseModel

import settings

EMBED_BATCH = 100  # Gemini takes at most 100 texts per embed call


def check_config() -> None:
    # Fail at startup, not on the first paper
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("Set GEMINI_API_KEY in .env")


@cache
def client() -> genai.Client:
    # One client per process; every call has a timeout (milliseconds here)
    return genai.Client(
        api_key=settings.GEMINI_API_KEY,
        http_options=types.HttpOptions(
            api_version="v1beta",
            timeout=settings.GEMINI_TIMEOUT_SECONDS * 1000,
            retry_options=types.HttpRetryOptions(attempts=3, initial_delay=1, max_delay=8,
                                               http_status_codes=[429, 500, 502, 503, 504]),
        ),
    )


def generate[T: BaseModel](
    prompt: str, schema: type[T], *, system: str = "", model: str | None = None, pdf: bytes | None = None,
    temperature: float = 0.2,
) -> T:
    # Structured output: Gemini fills the Pydantic schema, so callers never parse free text
    # Gemini can read scanned pages when the caller attaches a PDF.
    contents: list = [types.Part.from_bytes(data=pdf, mime_type="application/pdf")] if pdf else []
    contents.append(prompt)
    response = client().models.generate_content(
        model=model or settings.GEMINI_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=system or None,
            response_mime_type="application/json",
            response_schema=schema,
            temperature=temperature,  # extraction and grounded answers, not creativity
        ),
    )
    if not isinstance(response.parsed, schema):
        raise RuntimeError(f"Gemini returned no {schema.__name__}")
    return response.parsed


def embed(texts: list[str], task: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
    # task: RETRIEVAL_DOCUMENT for stored text, RETRIEVAL_QUERY for a student's question
    vectors: list[list[float]] = []
    for start in range(0, len(texts), EMBED_BATCH):
        result = client().models.embed_content(
            model=settings.EMBED_MODEL,
            contents=texts[start : start + EMBED_BATCH],
            config=types.EmbedContentConfig(task_type=task, output_dimensionality=settings.EMBED_DIM),
        )
        vectors.extend(list(e.values or []) for e in result.embeddings or [])
    if len(vectors) != len(texts):
        raise RuntimeError("Gemini returned the wrong number of embeddings")
    return vectors
