"""Offline guard for the Gemini-facing paper schema (no API call).

gemini-2.5-flash rejected the schema with 400 "too many states for serving" while it carried a maximum on the questions
array; dropping only that bound made it accepted (bisected against the API, every string and marks bound unchanged).
"""

from google import genai
from google.genai import _transformers
from pydantic import ValidationError

import settings
from workers.paper import PaperExtraction, PaperQuestion


def keys(node, found: set[str]) -> set[str]:
    # Every key used anywhere in the schema the SDK sends to Gemini.
    if isinstance(node, dict):
        for key, value in node.items():
            found.add(key)
            keys(value, found)
    elif isinstance(node, list):
        for value in node:
            keys(value, found)
    return found


sent = _transformers.t_schema(genai.Client(api_key="offline")._api_client, PaperExtraction)
assert sent is not None
used = keys(sent.model_dump(exclude_none=True, mode="json"), set())
assert "max_items" not in used, "an array maximum in the schema makes Gemini answer 400 too many states"
assert "min_items" in used  # a lower bound is fine and keeps empty answers out

# The 1-500 contract still holds after parsing.
question = PaperQuestion(number="1", marks=1, question_type="essay", content="Define a tree", topic="Trees")
full = PaperExtraction(questions=[question] * settings.MAX_PAPER_QUESTIONS)
assert len(full.questions) == settings.MAX_PAPER_QUESTIONS
for count in (0, settings.MAX_PAPER_QUESTIONS + 1):
    try:
        PaperExtraction(questions=[question] * count)
    except ValidationError:
        pass
    else:
        raise AssertionError(f"{count} questions must be rejected after parsing")
print("ok: paper schema has no array maximum; 1-500 questions still enforced")
