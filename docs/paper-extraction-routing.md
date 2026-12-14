# Paper extraction routing

**Status:** detector, marks check, route columns and the ladder are implemented in PR #21 (`feat/paper-ocr`) with the text path off by default; rollout step 1 is in place. [Findings from the first implementation](#findings-from-the-first-implementation) below changed the plan in several places, marked **Updated**. Builds on [paper-ocr-pilot.md](paper-ocr-pilot.md).

## Problem

`workers/paper.py` sends every PDF to Gemini inline. The pilot found two things:

- On a scan, feeding Gemini OCR text corrupted marks silently (`2 + 3` became `5 + 5`, total 35 for a 30-mark paper); page images got all 13 right.
- On a long digital PDF, text input found a question the inline path dropped. One run, so not yet a trend.

PR #21 puts OCR first and falls back to the PDF on OCR failure. That is the wrong order: it exposes scans to the failure above and nothing detects it. This plan chooses the input per upload instead.

## Design

Route by what the PDF actually contains, verify the result against the paper's own totals, and keep OCR as the last resort.

| Detector result | Input to Gemini |
| --- | --- |
| Real text layer on most pages | Text extracted from the layer, not OCR |
| Little or no text (scan, photo) | The PDF inline, as today |
| Marks check fails on the chosen path | Re-run once on the PDF inline |
| Gemini API error on the chosen path | Local OCR text, one attempt, then the job retry from PR #25 |

For digital papers "native" means the PDF text layer. OCRia adds nothing there and costs about 20 s of model load plus 3 s per page, so OCR only runs as the last tier for a scan whose inline call errored.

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
- Prefer a schema field over regex later (`PaperExtraction.stated_total`) if regex proves brittle; it still has to be cross-checked against the text.

### 3. Fallback ladder

1. Detector picks text or PDF input.
2. Marks check mismatch: one re-run on the PDF inline. If that also mismatches, keep the result and flag it (see Store).
3. ~~Gemini `APIError` on that call: try `gemini-2.5-flash`.~~ **Updated:** a no-op for papers. `GEMINI_MODEL` is already `gemini-2.5-flash`; only the notes path falls back (from flash-lite) and `gemini.generate` has no fallback of its own. Skipped.
4. Still failing and OCR is enabled: parse locally with LiteParse, send the text once.
5. Still failing: `retry_job` requeues until `MAX_ATTEMPTS` (PR #25, merged). Blank or invalid uploads fail at once instead, since a retry cannot help. An upstream error during a marks retry keeps the first, flagged result rather than discarding it.

Retry the same call once at temperature 0 before step 2; the pilot's digital miss is indistinguishable from non-determinism.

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
| PR #21 | Rebase onto the ladder; drop its OCR-first order |

## Tests

- Digital PDF with a text layer routes to text; image-only PDF routes to PDF inline; blank PDF fails cleanly.
- Marks check passes on matching totals, fires on both 35 > 30 and 28 < 30, and reports unavailable when no totals parse.
- Gemini error on step 1 reaches OCR only when the flag is on; a second failure ends in `retry_job`, not a hang.
- Marks mismatch on text input re-runs on the PDF once and never loops.

## Rollout

1. **Implemented (PR #21).** Detector, marks check and the route columns with the text path off (`PAPER_TEXT_ENABLED=false`): route recorded, input unchanged. `python -m services.papers.routes` lists `detected | taken | marks` counts and failed-marks papers for comparison against real uploads.
2. Enable the text path. Watch marks-check failure rate; above a few percent means the regex or two-column reading order is the problem. **Updated:** keep the code default off until step 1 has recorded real uploads. The first A/B (below) favours text, so enable it on staging first.
3. Land the OCR tier behind its flag, after the scan set below exists.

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
- **Marks check is feasible.** On the 2 papers with headings, printed sub-marks sum exactly to each heading total (30/20/20 and 30/20/20/20/20). None prints a paper total, and 1 of 3 prints only a rule, so about a third of papers are `unavailable`. **Recommendation:** add a per-task `stated_total` schema field (still cross-checked against the text), rather than more regex.
- **Marks-tag detachment.** The text layer detaches the marks tag from its question text on 10-30% of tag lines (right-aligned marks column), the same failure OCR showed on photos. Per-task and paper sums cannot catch marks swapped within one task. No two-column PDF existed to test reading order.
- **A/B.** Paper A: PDF and text both passed. Paper B: the PDF input gave task 5 a total of 36 against the printed 20 and the marks check caught it; the text input matched all five task totals. Paper C: no headings, both unavailable, marks identical. n = 3 with one run per cell, so non-determinism is not excluded. The text route also exposed the label bug above (`QUESTION ONE a`), fixed in the check.
- **Recommendation.** Default `PAPER_TEXT_ENABLED` stays off; enable on staging first and keep it only while the recorded failed rate stays a few percent or less over 20+ real uploads. Add the `stated_total` field before relying on the check for rule-only papers.
- **Schema 400 (PR #30, merged).** `gemini-2.5-flash` rejected the production `PaperExtraction` schema with `400 INVALID_ARGUMENT: too many states for serving`. Bisected against the API: the array `max_items=500` on `questions` is the sole trigger (dropping only it is accepted, with every string and marks bound kept). The 1-500 cap now runs as a pydantic validator after parsing. It affected `main` as well; no paper had ever been extracted in the local deployment, so nothing surfaced it.

## Open questions

- Regex versus a stated-total schema field for the marks check. Answered in part: the regex needed three layout fixes on 3 real papers and a third are unavailable, so the schema field is recommended.
- Born-digital papers with two columns or tables can scramble reading order in text extraction too; the pilot only tested a single-column report and phone photos. The marks check is the only guard until a column-heavy sample is measured.
- Are `0.8` and `200` the right thresholds? Supported by the 17-PDF survey (a wide gap between digital and scan) but still unproven on mixed papers and on real uploads.
- A scan set (10+ papers, varied phones and lighting) is still needed before the OCR tier is judged on anything but one photo pair.
