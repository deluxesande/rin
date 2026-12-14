# Paper extraction routing

**Status:** plan, no code yet. Builds on [paper-ocr-pilot.md](paper-ocr-pilot.md) and reworks PR #21 (`feat/paper-ocr`).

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

- Extract text per page. `text_pages / total_pages >= TEXT_PAGE_SHARE` (start 0.8) and `chars_per_page >= TEXT_MIN_CHARS` (start 200) means digital.
- Empty text, or a short blank layer under a full-page image, means scan.
- Reuse the `%PDF-` and size checks already in the worker. Cap pages for the text path to bound the prompt.

### 2. Marks check

The model that misreads the marks must not also report the check, so the totals come from the text, not the model.

- Parse printed totals with a regex over the extracted text (`TASK ... (N Marks)`, `Total ... N`). Treat the check as unavailable when nothing parses, not as a pass.
- Compare the sum of extracted marks to the stated paper total, and per task where a task total parses.
- Fire on any mismatch, higher or lower. The scan failure returned more (35 > 30), so a "fewer than" guard would have missed it.
- Prefer a schema field over regex later (`PaperExtraction.stated_total`) if regex proves brittle; it still has to be cross-checked against the text.

### 3. Fallback ladder

1. Detector picks text or PDF input.
2. Marks check mismatch: one re-run on the PDF inline. If that also mismatches, keep the result and flag it (see Store).
3. Gemini `APIError` on that call: try `gemini-2.5-flash`, which `services/ai/gemini.py` already does.
4. Still failing and OCR is enabled: parse locally with LiteParse, send the text once.
5. Still failing: `retry_job` requeues until `MAX_ATTEMPTS`, as in PR #25.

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

1. Land detector, marks check and the route columns with the text path off (route recorded, input unchanged). Compare recorded routes against real uploads.
2. Enable the text path. Watch marks-check failure rate; above a few percent means the regex or two-column reading order is the problem.
3. Land the OCR tier behind its flag, after the scan set below exists.

## Open questions

- Regex versus a stated-total schema field for the marks check. Regex is cheap but fails on layouts it has not seen.
- Born-digital papers with two columns or tables can scramble reading order in text extraction too; the pilot only tested a single-column report and phone photos. The marks check is the only guard until a column-heavy sample is measured.
- Are `0.8` and `200` the right thresholds? They are guesses until run over real uploads.
- A scan set (10+ papers, varied phones and lighting) is still needed before the OCR tier is judged on anything but one photo pair.
