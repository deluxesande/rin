from unittest.mock import patch

import settings
from services.papers.detect import detect
from services.papers.marks import Marks
from tests.papers.pdfs import image_pdf, text_pdf
from workers import paper

PAPER = (
    "TASK ONE: TREES (10 Marks)\n1a. Define a tree (6 Marks)\n1b. Explain a tree (4 Marks)\n"
    "TASK TWO: SORTING (10 Marks)\n2. Sort the list (10 Marks)\nTotal: 20\n"
) + "Answer every task in the space provided. " * 6
PDF = text_pdf([PAPER])
SCAN = image_pdf(1)
INFO = {"unit_id": "CSC 2101", "topics": ["Trees"]}


def result(*marks: int) -> paper.PaperExtraction:
    numbers = ["1a", "1b", "2"]
    return paper.PaperExtraction(
        questions=[
            paper.PaperQuestion(
                number=numbers[i], marks=m, question_type="essay", content=f"Question {i}", topic="Trees"
            )
            for i, m in enumerate(marks)
        ]
    )


GOOD, TOO_MANY, TOO_FEW = result(6, 4, 10), result(6, 4, 15), result(6, 4)


def run(answers, pdf=PDF, **flags):
    """Runs the ladder with scripted Gemini answers; returns (extraction, route, marks, calls)."""
    calls: list[dict] = []

    def generate(prompt, schema, **kwargs):
        calls.append(
            {
                "text": "PDF text layer" in prompt or "from OCR" in prompt,
                "pdf": kwargs["pdf"] is not None,
                "temperature": kwargs["temperature"],
            }
        )
        answer = answers[len(calls) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    detection = detect(pdf)
    with (
        patch.object(paper.gemini, "generate", side_effect=generate),
        patch.object(settings, "PAPER_TEXT_ENABLED", flags.get("text", True)),
        patch.object(settings, "PAPER_OCR_ENABLED", flags.get("ocr", False)),
        patch.object(paper, "read_paper_markdown", return_value=flags.get("markdown", "1a. Define a tree")),
    ):
        out = paper.extract(INFO, pdf, paper.Path("unused.pdf"), detection)
    return (*out, calls)


# 1. A digital paper goes in as text; matching marks pass with a single call.
extraction, route, marks, calls = run([GOOD])
assert (route, marks, len(calls)) == ("text", Marks.PASSED, 1) and calls[0]["text"] and not calls[0]["pdf"]

# 2. With the text path off (rollout step 1) the input stays the PDF, and the marks are still checked against the layer.
_, route, marks, calls = run([GOOD], text=False)
assert (route, marks, len(calls)) == ("pdf", Marks.PASSED, 1) and calls[0]["pdf"] and not calls[0]["text"]

# 3. Too many marks (the scan failure) retries at temperature 0, then re-runs once on the PDF, then stops.
_, route, marks, calls = run([TOO_MANY, TOO_MANY, GOOD])
assert (route, marks) == ("pdf", Marks.PASSED)
assert [(c["pdf"], c["temperature"]) for c in calls] == [(False, 0.2), (False, 0), (True, 0)]

# 4. A dropped question fires too, and a persistent mismatch is kept and flagged, never looped.
extraction, route, marks, calls = run([TOO_FEW, TOO_FEW, TOO_FEW])
assert (route, marks, len(calls)) == ("pdf", Marks.FAILED, 3) and len(extraction.questions) == 2
_, route, marks, calls = run([TOO_FEW, GOOD], text=False)  # the temperature-0 retry alone can fix it
assert (route, marks, len(calls)) == ("pdf", Marks.PASSED, 2)
_, _, marks, calls = run([TOO_FEW, TOO_FEW], text=False)
assert (marks, len(calls)) == (Marks.FAILED, 2)

# 5. A scan has no layer to read totals from: unavailable, not a pass, and no retry is triggered.
_, route, marks, calls = run([TOO_MANY], pdf=SCAN)
assert (route, marks, len(calls)) == ("pdf", Marks.UNAVAILABLE, 1)

# 6. OCR is the last resort: only after Gemini errors, only when enabled, one attempt.
boom = RuntimeError("503 UNAVAILABLE")
try:
    run([boom], ocr=False)
except RuntimeError as error:
    assert error is boom
else:
    raise AssertionError("an error with OCR off should propagate to the job retry")
_, route, marks, calls = run([boom, GOOD], pdf=SCAN, ocr=True)
assert (route, marks, len(calls)) == ("ocr", Marks.UNAVAILABLE, 2) and calls[1]["text"] and not calls[1]["pdf"]
for failing in (dict(markdown=""), dict()):  # OCR produced nothing / Gemini fails again on the text
    try:
        run([boom, boom], pdf=SCAN, ocr=True, **failing)
    except RuntimeError:
        pass
    else:
        raise AssertionError("an exhausted ladder must raise so the job fails or retries")
# 7. An upstream error on a retry keeps the earlier flagged result instead of discarding it or jumping to OCR.
kept, route, marks, calls = run([TOO_FEW, boom], text=False, ocr=True)
assert (route, marks, len(calls), len(kept.questions)) == ("pdf", Marks.FAILED, 2, 2)
kept, route, marks, calls = run([TOO_FEW, TOO_FEW, boom])  # the PDF re-run errors after the text retry
assert (route, marks, len(calls)) == ("text", Marks.FAILED, 3)

# 8. Only Gemini errors reach OCR; a bug elsewhere (here a ValueError) surfaces instead of being retried as OCR.
try:
    run([ValueError("bug")], pdf=SCAN, ocr=True)
except ValueError:
    pass
else:
    raise AssertionError("non-upstream errors must not trigger OCR")
print("ok: routing, marks retries, PDF re-run, OCR last resort, no loops")
