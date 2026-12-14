"""Checks extracted marks against the totals printed on the paper itself.

The totals come from the PDF text, never from the model whose marks are being checked. A scan's OCR once turned
2 + 3 into 5 + 5, so any mismatch counts, higher or lower.
When no total can be read the result is UNAVAILABLE, not a pass (a scan has no text layer, so it always is).
"""

import re
from enum import StrEnum

WORDS = {w: str(n) for n, w in enumerate("zero one two three four five six seven eight nine ten".split())}
TASK = re.compile(r"^\s*(?:task|question|section)\s+(\d+|[a-z]+)\b[^\n]*?\((\d+)\s*marks?\)\s*$", re.I | re.M)
TOTAL = re.compile(r"\btotal(?:\s+marks?)?\s*[:=(]?\s*(\d+)\b", re.I)
LEADING = re.compile(r"\d+")


class Marks(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"


def stated_totals(text: str) -> tuple[int | None, dict[str, int]]:
    tasks = {WORDS.get(m.group(1).lower(), m.group(1).lower()): int(m.group(2)) for m in TASK.finditer(text)}
    totals = {int(m.group(1)) for m in TOTAL.finditer(text)}
    return (max(totals) if totals else None), tasks


def check_marks(text: str, questions: list[tuple[str, int]]) -> Marks:
    # questions: (printed number such as "2b", marks). Tasks group by the leading digits of the number.
    total, tasks = stated_totals(text)
    if total is None and not tasks:
        return Marks.UNAVAILABLE
    if total is not None and sum(marks for _, marks in questions) != total:
        return Marks.FAILED
    sums: dict[str, int] = {}
    for number, marks in questions:
        lead = LEADING.match(number.strip())
        if lead:
            sums[lead.group()] = sums.get(lead.group(), 0) + marks
    if any(sums.get(task, 0) != stated for task, stated in tasks.items()):
        return Marks.FAILED
    return Marks.PASSED
