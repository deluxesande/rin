# Paper OCR pilot

**Goal:** decide whether a local OCR step belongs in front of the paper pipeline. Today `workers/paper.py` sends the PDF bytes to Gemini inline (`gemini.generate(..., pdf=pdf)`) and asks for `PaperExtraction`. The candidate is LiteParse with `ocria-nano@1.5.0` (32M parameters, CPU only, 89.6 MB installed), parsing the PDF to text and sending text-only extraction to the same model and schema.

Nothing in this pilot changed the repository. Scratch outputs and the comparison script lived in `/tmp`.

## Method

1. Collect real course PDFs. `~/Downloads` had no past exam papers, so the sample is the COSC 331 practical CAT and worked reference (42 pages, `REPORT.pdf`) and the ACSC 483 / COSC 482 project documentation (5 pages).
2. Measure OCR fidelity against ground truth. Each PDF has a text layer, so `pdftotext` is the reference. Render pages to 300 DPI PNG, parse each with `lit parse --format text`, and compare normalized word sequences (substitutions, deletions, insertions). One page was also rendered at 120 DPI as JPEG quality 45 to stand in for a scan.
3. Measure extraction, not just OCR. Send the same prompt, system instruction, schema (`PaperQuestion` / `PaperExtraction`) and existing topic names twice from `gemini-2.5-flash`: once as the PDF bytes (today's path) and once as the LiteParse text. Compare question numbers, marks, topics and per-question content.

Hardware: 8-core CPU, no GPU.

## First run

**OCR fidelity**

| Input | Pages | WER | Detail |
| --- | --- | --- | --- |
| COSC 331 pages 1–3 at 300 DPI | 3 | 0.00% | 1455 of 1455 words exact |
| ACSC 483 / COSC 482 at 300 DPI | 5 | 0.00% | 669 of 669 words exact, indentation kept |
| COSC 331 page 2 at 120 DPI JPEG q45 | 1 | 1.03% | 2 substitutions, 2 deletions, 3 insertions of 681 words |
| COSC 331, whole document | 42 | 1.34% | includes figure captions and code listings |

The table of contents on page 1 came out as a clean line-per-row sequence, so column order survived.

**Extraction, same prompt and schema**

| | Gemini inline PDF | LiteParse text → Gemini |
| --- | --- | --- |
| Questions | 12 | 13 |
| Total marks | 28 | 30 |
| Tokens | 23,546 | 25,347 |
| Latency | 6.5 s | 4.1 s |
| Topics | 3 | same 3 |

All 12 shared questions had identical content (word-sequence similarity 1.000). The text path found Task 6 (2 marks) that the PDF path dropped, and 30 is the total the paper states. On the 6-page subset both paths returned the same 2 questions with the same marks.

**Cost and latency of the OCR step itself**

- 42 pages in 127.1 s, 3.0 s per page, about 0.33 pages per second on 8 cores. The published 26 pages per second is a 16-core figure.
- Model load is roughly 20 s and happens once per process: 5 pages took 42.9 s as a single invocation, 3 pages took about 20 s each when invoked per page. The paper worker must cache the parser the way `services/ai/transcription.py` caches its Vosk model, or every paper pays the load.
- The install is `pip install -U liteparse`, then `lit models pull ocria-nano` (1 m 42 s here).

**Failure observed:** `gemini-2.5-flash` returned `503 UNAVAILABLE` twice during the run and succeeded on retry, the same transient class that left a lecture on "Processing failed" before the retry work.

## What this does not show

- Every input here is a clean digital render, and one deliberately degraded page. A photographed paper under poor light, skew or shadow is the case that decides the question, and there was no such sample on disk. The published benchmark also reports 0.0 on scanned mathematics, which matters for formula-heavy papers.
- One document family, one model, one run. Marks and question numbers agreed, but the sample is too small to claim extraction parity in general.
- The text layer is a strong reference for OCR fidelity, but it is also the reason the PDF path has little to lose: these documents were never a challenge for Gemini's inline PDF reading. A scan-only PDF is where inline extraction is weakest and OCR has the most headroom.

## Recommendation

Adopt the OCR step, behind the existing job, only after one photographed paper is measured the same way:

1. **Parse before extracting.** In `workers/paper.py`, replace `pdf=pdf` with the parsed text on the prompt. Keep the current inline-PDF call as the fallback when parsing raises, returns nothing, or returns text under a few hundred characters. That keeps the pipeline working if the model is missing at deploy time.
2. **Cache the parser per process** and, if needed, batch pages with `lit parse` rather than one process per page.
3. **Keep the size and signature checks as they are.** They run before parsing either way.
4. **Check the licence against the deployment before shipping.** ocria-nano is OpenRAIL with a revenue threshold; a student project is inside it, a commercial fork may not be.
5. **Measure on a scan**, then decide whether the fallback stays inline PDF or becomes "extraction failed, let the student retry".

## Reproduction

```sh
uv venv .venv && uv pip install --python .venv/bin/python liteparse
.venv/bin/lit models pull ocria-nano
.venv/bin/lit parse paper.pdf --format text -o paper.txt
```

Compare against `pdftotext -layout paper.pdf` with a word-sequence diff; the A/B script used the production prompt and schema copied from `python-backend/workers/paper.py`.
