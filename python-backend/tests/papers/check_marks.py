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
# 7. Square-bracket and unspaced forms printed on real papers, and sub-marks in the same style.
BRACKETS = "QUESTION ONE [30 MARKS]\n(a) Define a tree [10marks]\n(b) Prove it [20 marks]\nQUESTION TWO (20MARKS)\n(a) Sort [20 marks]\n"
assert stated_totals(BRACKETS) == (None, {"1": 30, "2": 20})
assert check_marks(BRACKETS, [("1a", 10), ("1b", 20), ("2a", 20)]) == Marks.PASSED
assert check_marks(BRACKETS, [("1a", 10), ("1b", 10), ("2a", 20)]) == Marks.FAILED

# 8. A table row is not a stated paper total, and a "carries" rule alone is unavailable (use a schema field later).
assert stated_totals("Net pay\nTotal 1,050 2,713 1,650 8,925\nTotal, 8.5")[0] is None
assert (
    check_marks("Question ONE carries 30 marks, all other questions carry 20 marks", [("1", 30)]) == Marks.UNAVAILABLE
)
# 9. The model may echo the printed label as the number; "QUESTION ONE a" still belongs to task 1.
assert check_marks(BRACKETS, [("QUESTION ONE a", 10), ("QUESTION ONE b", 20), ("Question TWO a", 20)]) == Marks.PASSED
assert check_marks(BRACKETS, [("QUESTION ONE a", 10), ("QUESTION ONE b", 10), ("Question TWO a", 20)]) == Marks.FAILED
assert check_marks(BRACKETS, [("1(i)", 10), ("1(ii)", 20), ("Task 2(a)", 20)]) == Marks.PASSED
# 10. A label naming no task cannot pass the per-task check, but is harmless when only a paper total is stated.
assert check_marks(BRACKETS, [("1a", 10), ("1b", 20), ("2a", 10), ("???", 10)]) == Marks.FAILED
assert check_marks("Total marks: 30", [("1", 10), ("???", 20)]) == Marks.PASSED
print("ok: marks check passes, fires on both directions, reports unavailable")
