"""Checks extracted marks against the totals printed on the paper itself.

The totals come from the PDF text, never from the model whose marks are being checked. A scan's OCR once turned
2 + 3 into 5 + 5, so any mismatch counts, higher or lower.
When no total can be read the result is UNAVAILABLE, not a pass (a scan has no text layer, so it always is).
"""

import re
from enum import StrEnum

WORDS = {w: str(n) for n, w in enumerate("zero one two three four five six seven eight nine ten".split())}
# Printed forms seen on real papers: "TASK TWO: ANALYSIS (5 Marks)", "QUESTION ONE [30 MARKS]",
# "QUESTION ONE (30MARKS)".
TASK = re.compile(
    r"^\s*(?:task|question|section)\s+(\d+|[a-z]+)\b[^\n]*?[(\[]\s*(\d+)\s*marks?\s*[)\]]\s*$", re.I | re.M
)
# The number must not continue as a table figure ("Total 1,050").
TOTAL = re.compile(r"\btotal(?:\s+marks?)?\s*[:=(]?\s*(\d+)(?![\d,]|\.\d)", re.I)
# The model may echo the printed label ("QUESTION ONE a") instead of "1a", so words map to digits too.
LEADING = re.compile(r"(?:(?:task|question|section|q)\s*\.?\s*)?(\d+|[a-z]+\b)", re.I)


class Marks(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"


def stated_totals(text: str) -> tuple[int | None, dict[str, int]]:
    tasks = {WORDS.get(m.group(1).lower(), m.group(1).lower()): int(m.group(2)) for m in TASK.finditer(text)}
    totals = {int(m.group(1)) for m in TOTAL.finditer(text)}
    return (max(totals) if totals else None), tasks


def task_key(number: str) -> str | None:
    # "2b" -> "2", "QUESTION ONE a" -> "1", "Task 3(ii)" -> "3"; None when no task can be read.
    lead = LEADING.match(number.strip())
    if not lead:
        return None
    word = lead.group(1).lower()
    return word if word.isdigit() else WORDS.get(word)


def check_marks(text: str, questions: list[tuple[str, int]]) -> Marks:
    # questions: (printed number such as "2b", marks). Tasks group by their number or number word.
    total, tasks = stated_totals(text)
    if total is None and not tasks:
        return Marks.UNAVAILABLE
    if total is not None and sum(marks for _, marks in questions) != total:
        return Marks.FAILED
    sums: dict[str, int] = {}
    unmapped = 0  # marks on labels that name no task
    for number, marks in questions:
        task = task_key(number)
        if task is None:
            unmapped += marks
        else:
            sums[task] = sums.get(task, 0) + marks
    # A label that names no task could hide marks that belong to a stated task, so it cannot pass the per-task check.
    if unmapped and tasks:
        return Marks.FAILED
    if any(sums.get(task, 0) != stated for task, stated in tasks.items()):
        return Marks.FAILED
    return Marks.PASSED
