# Paper OCR pilot

**Goal:** decide whether a local OCR step belongs in front of the paper pipeline. Today `workers/paper.py` sends the PDF bytes to Gemini inline (`gemini.generate(..., pdf=pdf)`) and asks for `PaperExtraction`. The candidate is LiteParse with `ocria-nano@1.5.0` (32M parameters, CPU only, 89.6 MB installed), parsing the PDF to text and sending text-only extraction to the same model and schema.

Nothing in this pilot changed the repository. Scratch outputs and the comparison script lived in `/tmp`.

## Method

1. Collect real course PDFs. `~/Downloads` had no past exam papers, so the sample is the COSC 331 practical CAT and worked reference (42 pages, `REPORT.pdf`) and the ACSC 483 / COSC 482 project documentation (5 pages).
2. Measure OCR fidelity against ground truth. Each PDF has a text layer, so `pdftotext` is the reference. Render pages to 300 DPI PNG, parse each with `lit parse --format text`, and compare normalized word sequences (substitutions, deletions, insertions). One page was also rendered at 120 DPI as JPEG quality 45 to stand in for a scan.
3. Measure extraction, not just OCR. Send the same prompt, system instruction, schema (`PaperQuestion` / `PaperExtraction`) and existing topic names twice from `gemini-2.5-flash`: once as the PDF bytes (today's path) and once as the LiteParse text. Compare question numbers, marks, topics and per-question content.
4. Repeat the extraction A/B on a scanned paper. Two phone photos of the printed COSC 331 CAT stand in for a scan-only upload; the paper's printed task totals are the ground truth (13 sub-questions, 30 marks). This run also measures OCR text plus images together.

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

**Failure observed:** `gemini-2.5-flash` returned `503 UNAVAILABLE` three times during the runs and succeeded on retry, the same transient class that left a lecture on "Processing failed" before the retry work.

## Second run: a photographed paper

Two handheld phone photos of the printed COSC 331 CAT (900×1600 JPEG, slight skew, shadow on the lower half) replaced the digital PDF. Ground truth is the paper itself: 13 sub-questions across six tasks, 30 marks.

**Fidelity vs the report's verbatim text layer.** On the first case-study paragraph, 10 word substitutions in 188 words, **5.32% WER**, all letter-level: `computerised`→`compterised`, `finance system`→`fisance systegt`, `student`→`swdent`, `each`→`eacli`. Nothing semantically lost.

**Reading order is what breaks.** The paper right-aligns each `(n Marks)` against its own line. The OCR reads that column as its own stream and shifts it by one line:

```
TASK TWO: ANALYSIS                          (5 Marks)
(a) Carry out noun-phrase analysis ... at least four
    nouns you reject ...                            (5 Marks)   <- header total, not the sub-question's
(b) Draw an analysis class diagram ...             (2 Marks)    <- belongs to (a)
    associations and multiplicities ...            (3 Marks)    <- belongs to (b)
```

The numbered instructions block on page 1 scrambled the same way. `--format markdown` does not fix it; the shift is in the detection stage.

**Extraction, same prompt and schema, 13 questions / 30 marks expected**

| Input | Questions | Marks total | Marks correct | Tokens | Latency |
| --- | --- | --- | --- | --- | --- |
| Page images (today's path) | 13 | 30 | 13 of 13 | 3,499 | 4.9 s |
| OCR text only | 13 | 35 | 11 of 13 | 2,974 | 3.0 s |
| Images + OCR text | 13 | 30 | 13 of 13 | 5,148 | 4.2 s |

OCR of the two photos took 7.7 s and 5.4 s. Question wording and topics were otherwise identical; the only content drift was a paraphrase in Task 4(b).

## What this does not show

- One photographed document, one phone, one lighting condition. No rotated, creased, low-contrast or handwritten samples, and the published benchmark still reports 0.0 on scanned mathematics, which matters for formula-heavy papers.
- Two documents total. The digital win was one question on one 42-page file; it is not a trend yet.
- The text layer is a strong reference for OCR fidelity, but it is also why the PDF path has little to lose on these documents: neither was ever hard for inline reading.

## Recommendation

Do not replace the inline-PDF extraction with OCR. The evidence points the other way from the first run:

- On a scan, the failure mode is layout, not letters, and it corrupts marks silently. `2 + 3` came back as `5 + 5`: plausible, wrong, and invisible without the paper in front of you. A missing question is at least detectable.
- The only measured gain was on a long digital PDF (13 questions vs 12). That gain comes from *text* input rather than from OCR: `pdftotext` is exact there and needs no model.

What to do instead, cheapest first:

1. **Keep images as the extraction input.** No new dependency, no 89 MB model, no licence question, and correct marks on scans.
2. **Add a length guard, not a parser.** When a paper's own task totals are visible but the extraction returns fewer questions or fewer marks than the paper states, retry once with extracted text. That covers the one observed miss without paying for OCR on every upload.
3. **Revisit only with a scan set** (10+ real papers, varied phones and lighting) if paper volume ever justifies it. Then also measure `--ocr-backend ocria-nano` against tesseract on the same pages.
4. **Check the licence before shipping any of it.** ocria-nano is OpenRAIL with a revenue threshold; a student project is inside it, a commercial fork may not be. This recommendation keeps the question moot.

## Reproduction

```sh
uv venv .venv && uv pip install --python .venv/bin/python liteparse
.venv/bin/lit models pull ocria-nano
.venv/bin/lit parse paper.pdf --format text -o paper.txt
```

Compare against `pdftotext -layout paper.pdf` with a word-sequence diff; the A/B script used the production prompt and schema copied from `python-backend/workers/paper.py`.
