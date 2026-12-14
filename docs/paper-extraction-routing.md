# Paper extraction routing

**Status:** [PR #21](https://github.com/deluxesande/rin/pull/21) merged the rollout step 1 code, with both text and OCR off by default. The merge does not establish deployment or real-upload monitoring. [Findings from the first implementation](#findings-from-the-first-implementation) below changed the plan in several places, marked **Updated**. Builds on [paper-ocr-pilot.md](paper-ocr-pilot.md).

## Problem

The default `workers/paper.py` input is a single inline PDF. The pilot observed two results:

- On one photo pair, OCR text yielded `5 + 5` instead of `2 + 3` (35 instead of 30 overall). Separate JPEG parts got all 13 marks right; the photos were not tested as one inline PDF.
- On one digital PDF, the LiteParse-text output contained 13 questions and the inline-PDF output contained 12. With one call per condition, the cause is unknown.

PR #21 originally proposed OCR first. The merged implementation chooses the input per upload and reserves OCR for upstream errors when explicitly enabled.

## Design

Route by what the PDF actually contains, verify the result against the paper's own totals, and keep OCR as the last resort.

| Detector result | Input to Gemini |
| --- | --- |
| Real text layer on most pages | Text extracted from the layer, not OCR |
| Little or no text (scan, photo) | The PDF inline, as today |
| Marks check fails on the chosen path | Retry at temperature 0; if still mismatched on text, re-run once on the PDF inline |
| Initial Gemini upstream error | Try local OCR text once if enabled; otherwise use the job retry from PR #25 |

For digital papers "native" means the PDF text layer. OCRia adds nothing there and costs about 20 s of model load plus 3 s per page, so OCR is not a first-choice input for either route.

### 1. Detector

Runs on the downloaded bytes, before any model call.

- Extract text per page. A page counts as text only above `TEXT_PAGE_MIN_CHARS` (50). `text_pages / total_pages >= TEXT_PAGE_SHARE` (0.8) and `chars_per_page >= TEXT_MIN_CHARS` (200) means digital. **Updated:** the per-page minimum is new. A 95-page scan had a footer on every page (median 24 characters), so "has any text" gave a text share of 1.00; only 1 of its 95 pages reaches 50 characters.
- Empty text, or a short blank layer under a full-page image, means scan.
- Reuse the `%PDF-` and size checks already in the worker. Cap pages for the text path to bound the prompt.

### 2. Marks check

The model that misreads the marks must not also report the check, so the totals come from the text, not the model.

- Parse printed totals with a regex over the extracted text. **Updated:** layouts seen on real papers are `TASK TWO: ANALYSIS (5 Marks)`, `QUESTION ONE [30 MARKS]` and `QUESTION ONE (30MARKS)`, so headings accept `( )` and `[ ]` with or without a space; a `Total` followed by a table figure (`Total 1,050`) is not a stated total. Treat the check as unavailable when nothing parses, not as a pass. Scans always record `unavailable`: they have no text layer to read totals from.
- Group extracted questions by task from their number or label: `2b` and `QUESTION ONE a` both resolve (the model sometimes echoes the printed label). A label that names no task cannot pass the per-task check.
- Compare the sum of extracted marks to the stated paper total, and per task where a task total parses.
- Fire on any mismatch, higher or lower. The scan failure returned more (35 > 30), so a "fewer than" guard would have missed it.
- Prefer a schema field over regex later (a per-task `stated_total`) if regex proves brittle; it still has to be cross-checked against the text.

### 3. Fallback ladder

1. Use text only for a digital paper with `PAPER_TEXT_ENABLED`; otherwise send the PDF inline.
2. On a marks mismatch, retry the same input once at temperature 0. If text still mismatches, try the PDF once at temperature 0. Keep the last result flagged if it still mismatches.
3. ~~Gemini `APIError` on that call: try `gemini-2.5-flash`.~~ **Updated:** a no-op for papers. `GEMINI_MODEL` is already `gemini-2.5-flash`; only the notes path falls back (from flash-lite) and `gemini.generate` has no fallback of its own. Skipped.
4. If the initial Gemini call fails and OCR is enabled, parse locally with LiteParse and send the text once. Record marks as `unavailable`; OCR text is not a reliable source for the printed totals.
5. Still failing: `retry_job` requeues until `MAX_ATTEMPTS` (PR #25, merged). Blank or invalid uploads fail at once instead, since a retry cannot help. An upstream error during a marks retry keeps the first, flagged result rather than discarding it.

### 4. Store

- Record the route taken per paper (`text`, `pdf`, `ocr`) and whether the marks check passed, failed, or was unavailable. A paper whose marks never reconciled should be visible, since wrong marks are worse than a missing question.
- Keep the original PDF in storage as the record, as now.

### 5. OCR tier

- Reuse #21's model cache, timeout and size guards; the parser must load once per process, like `vosk.model()`.
- Stays behind `PAPER_OCR_ENABLED`, default false. With it off, step 4 is skipped and the ladder ends at step 5.
- Licence: ocria-nano is OpenRAIL with a revenue threshold, so the tier stays opt-in until that is checked against the deployment.

## What changes

| File | Change |
| --- | --- |
| `python-backend/workers/paper.py` | Detector, route selection, marks check, ladder |
| `python-backend/services/papers/` | New text extraction and detector module |
| `python-backend/pyproject.toml`, worker image | PDF text extractor (`pypdf`, or poppler); `liteparse` only with the OCR flag |
| `python-backend/settings.py` | `TEXT_PAGE_SHARE`, `TEXT_MIN_CHARS`, `PAPER_OCR_ENABLED` (exists on #21) |
| Papers table | Route and marks-check columns, one migration |
| `python-backend/tests/papers/` | Fixtures below |
| PR #21 | Replaces the OCR-first order; includes #25 retries and #30 schema fix |

## Tests

- Digital PDF with a text layer routes to text; image-only PDF routes to PDF inline; blank PDF fails cleanly.
- Marks check passes on matching totals, fires on both 35 > 30 and 28 < 30, and reports unavailable when no totals parse.
- Gemini error on step 1 reaches OCR only when the flag is on; a second failure ends in `retry_job`, not a hang.
- Marks mismatch on text input re-runs on the PDF once and never loops.

## Rollout

1. **Implemented (PR #21).** Detector, marks check and the route columns with the text path off (`PAPER_TEXT_ENABLED=false`): route recorded, input unchanged. `python -m services.papers.routes` lists `detected | taken | marks` counts and failed-marks papers for comparison against real uploads.
2. Enable the text path. Watch marks-check failure rate; above a few percent means the regex or two-column reading order is the problem. **Updated:** keep the code default off until step 1 has recorded real uploads. The separate three-paper A/B below supports trying text on staging first, not changing the default.
3. Keep the implemented OCR tier off until it has been evaluated on the scan set below and the licence has been checked.

## Findings from the first implementation

Local survey of 17 PDFs (text layer only, no Gemini calls; personal documents excluded, nothing committed), plus one PDF-vs-text A/B on 3 exam papers (`gemini-2.5-flash`, one call per cell, temperature 0.2).

| Sample | Pages | Chars/page | Page text share | Route | Printed marks found |
| --- | --- | --- | --- | --- | --- |
| 3 exam-style papers | 2-4 | 1169-1759 | 1.00 | text | headings in 2 of 3; the 3rd states only a rule ("Q1 carries 30, others 20") |
| 1 scanned notes PDF | 95 | median 24 | 1.00 (footer on every page) | pdf | none |
| 2 long reports | 42, 59 | 2237, 1622 | 1.00 | pdf (over the 30-page cap) | none |
| 10 other digital docs | 2-26 | 564-4299 | 0.92-1.00 | text | none |
| blank PDF | 1 | 0 | 0 | rejected | none |

- **Thresholds.** `0.8` and `200` stay: the lowest digital sample is 564 and the highest scan 24. `TEXT_PAGE_MIN_CHARS=50` is new (see Detector). No partly scanned sample exists, so `0.8` is unproven on mixed papers.
- **Marks check is feasible.** On the 2 papers with headings, printed sub-marks sum exactly to each heading total (30/20/20 and 30/20/20/20/20). None prints a paper total, and 1 of 3 prints only a rule and records `unavailable`; this small sample does not establish a general rate. **Recommendation:** add a per-task `stated_total` schema field (still cross-checked against the text), rather than more regex.
- **Marks-tag detachment.** The text layer detaches the marks tag from its question text on 10-30% of tag lines (right-aligned marks column), the same failure OCR showed on photos. Per-task and paper sums cannot catch marks swapped within one task. No two-column PDF existed to test reading order.
- **A/B.** Paper A: PDF and text both passed. Paper B: the PDF input gave task 5 a total of 36 against the printed 20 and the marks check caught it; the text input matched all five task totals. Paper C: no headings, both unavailable, marks identical. n = 3 with one run per cell, so non-determinism is not excluded. The text route also exposed the label bug above (`QUESTION ONE a`), fixed in the check.
- **Recommendation.** Default `PAPER_TEXT_ENABLED` stays off; enable on staging first and keep it only while the recorded failed rate stays a few percent or less over 20+ real uploads. Add the `stated_total` field before relying on the check for rule-only papers.
- **Schema 400 (PR #30, merged).** `gemini-2.5-flash` rejected the production `PaperExtraction` schema with `400 INVALID_ARGUMENT: too many states for serving`. Bisected against the API: the array `max_items=500` on `questions` is the sole trigger (dropping only it is accepted, with every string and marks bound kept). The 1-500 cap now runs as a pydantic validator after parsing.

## Verification

PR #21 reports passing detector, marks, routing and schema checks plus papers, edge workers, corrections, notes and reliability checks against disposable Postgres/MinIO with scripted Gemini, and zero Pyright errors. These checks were rerun on the branch after confirming it already contained `origin/main` with #25 and #30. No deployment or new Gemini calls were made during this verification.

## Open questions

- Regex versus a stated-total schema field for the marks check. Answered in part: the regex needed layout fixes, and the check was unavailable on one of the three A/B papers, so the schema field is recommended.
- Born-digital papers with two columns or tables can scramble reading order in text extraction too; the pilot only tested a single-column report and phone photos. The marks check is the only guard until a column-heavy sample is measured.
- Are `0.8` and `200` the right thresholds? Supported by the 17-PDF survey (a wide gap between digital and scan) but still unproven on mixed papers and on real uploads.
- Collect 10+ papers before judging OCR: varied phones and lighting, skew, creases, low contrast, handwritten marks, a scan with an OCR layer, two-column layouts, tables, formulas and multi-page photo sets. Record the true question count, per-question marks and printed totals as ground truth.
