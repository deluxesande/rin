from services.papers.marks import Marks, check_marks, stated_totals

PAPER = """CSC 2101 CAT
TASK ONE: DESIGN (5 Marks)
(a) Draw a class diagram (5 Marks)
TASK TWO: ANALYSIS (5 Marks)
(a) Analyse the nouns (2 Marks)
(b) Draw associations (3 Marks)
Total: 10
"""
GOOD = [("1a", 5), ("2a", 2), ("2b", 3)]

assert stated_totals(PAPER) == (10, {"1": 5, "2": 5})

# 1. Matching totals pass.
assert check_marks(PAPER, GOOD) == Marks.PASSED

# 2. The scan failure (more than stated) and the digital miss (fewer) both fire.
assert check_marks(PAPER, [("1a", 5), ("2a", 5), ("2b", 5)]) == Marks.FAILED
assert check_marks(PAPER, [("1a", 5), ("2a", 2)]) == Marks.FAILED

# 3. Right paper total but marks moved between tasks still fires per task.
assert check_marks(PAPER, [("1a", 3), ("2a", 4), ("2b", 3)]) == Marks.FAILED

# 4. Per-task only, with no paper total, still checks.
tasks_only = PAPER.replace("Total: 10\n", "")
assert check_marks(tasks_only, GOOD) == Marks.PASSED
assert check_marks(tasks_only, [("1a", 5), ("2a", 2)]) == Marks.FAILED

# 5. Nothing printed to compare against is unavailable, never a pass.
assert check_marks("Define a tree. Explain a heap.", GOOD) == Marks.UNAVAILABLE
assert check_marks("", []) == Marks.UNAVAILABLE

# 6. A paper total alone checks the sum; a task missing from the extraction fires.
assert check_marks("Answer all.\nTotal marks: 30", [("1", 10), ("2", 20)]) == Marks.PASSED
assert check_marks(PAPER, [("2a", 2), ("2b", 3)]) == Marks.FAILED
print("ok: marks check passes, fires on both directions, reports unavailable")
