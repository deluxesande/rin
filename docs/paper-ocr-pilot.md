# Paper OCR pilot

**Goal:** decide whether a local OCR step belongs in front of the paper pipeline. At the time of the pilot, `workers/paper.py` sent the PDF bytes to Gemini inline (`gemini.generate(..., pdf=pdf)`) and asked for `PaperExtraction`. The candidate is LiteParse with `ocria-nano@1.5.0` (32M parameters, CPU only, 89.6 MB installed), parsing the PDF to text and sending text-only extraction to the same model and schema.

Nothing in this pilot changed the repository. Scratch outputs and the comparison script lived in `/tmp`.

## Method

1. Collect real course PDFs. `~/Downloads` had no past exam papers, so the sample is the COSC 331 practical CAT and worked reference (42 pages, `REPORT.pdf`) and the ACSC 483 / COSC 482 project documentation (5 pages).
2. Measure OCR fidelity against ground truth. Each PDF has a text layer, so `pdftotext -layout` is the reference. Both documents are born-digital (the COSC 331 file is a Chrome-printed report), the easiest possible input class, not a past paper. Render pages to 300 DPI PNG, parse each with `lit parse --format text`, and compare normalized word sequences (`[a-z0-9]` tokens, `difflib` opcodes, so case, punctuation and layout-only damage are invisible). One page was also rendered at 120 DPI as JPEG quality 45 to stand in for a scan.
3. Measure extraction, not just OCR. Send the same prompt, system instruction, schema (`PaperQuestion` / `PaperExtraction`) and existing topic names twice from `gemini-2.5-flash`: once as the PDF bytes (today's path) and once as the LiteParse text. Compare question numbers, marks, topics and per-question content.
4. Repeat the extraction A/B on a scanned paper. Two phone photos of the printed COSC 331 CAT are sent as separate images, not wrapped in a PDF; the paper's printed task totals are the ground truth (13 sub-questions, 30 marks). This run also measures OCR text plus images together.

Hardware: 8-core CPU, no GPU.

## First run

**OCR fidelity**

| Input | Pages | WER | Detail |
| --- | --- | --- | --- |
| COSC 331 pages 1–3 at 300 DPI | 3 | 0.00% | 1455 of 1455 words exact |
| ACSC 483 / COSC 482 at 300 DPI | 5 | 0.00% | 669 of 669 words exact, indentation kept |
| COSC 331 page 2 at 120 DPI JPEG q45 | 1 | 1.03% originally; 0.00% on re-run | the 1.03% output was not saved and does not reproduce; see Validation |
| COSC 331, whole document | 42 | 1.34% | parsed from the PDF directly, not from renders, so the engine may have used the text layer on some pages |

The table of contents on page 1 came out as a clean line-per-row sequence, so column order survived.

**Extraction, same prompt and schema**

| | Gemini inline PDF | LiteParse text → Gemini |
| --- | --- | --- |
| Questions | 12 | 13 |
| Total marks | 28 | 30 |
| Tokens | 23,546 | 25,347 |
| Latency | 6.5 s | 4.1 s |
| Topics | 3 | same 3 |

All 12 shared questions had identical content (word-sequence similarity 1.000). Task 6 (2 marks) appeared in the text-input output and not in the PDF-input output; 30 is the printed total. With one call per condition at temperature 0.2, neither input format nor OCR can be credited for the difference; model variation was not controlled.

**Cost and latency of the OCR step itself**

- 42 pages in 127.1 s, 3.0 s per page, about 0.33 pages per second on 8 cores. The published 26 pages per second is a 16-core figure.
- Model load is roughly 20 s and happens once per process: 5 pages took 42.9 s as a single invocation, 3 pages took about 20 s each when invoked per page. The paper worker must cache the parser the way `services/ai/transcription.py` caches its Vosk model, or every paper pays the load.
- The install is `pip install -U liteparse`, then `lit models pull ocria-nano` (1 m 42 s here).

**Failure observed:** `gemini-2.5-flash` returned `503 UNAVAILABLE` three times during the runs and succeeded on retry, the same transient class that left a lecture on "Processing failed" before the retry work.

## Second run: a photographed paper

Two handheld phone photos of the printed COSC 331 CAT (900×1600 JPEG, slight skew, shadow on the lower half) replaced the digital PDF. Ground truth is the paper itself: 13 sub-questions across six tasks, 30 marks.

**Fidelity vs the report's verbatim text layer.** On the first case-study paragraph, 10 word substitutions in 188 words, **5.32% WER**, all letter-level: `computerised`→`compterised`, `finance system`→`fisance systegt`, `student`→`swdent`, `each`→`eacli`. Nothing semantically lost.

**Reading order is what breaks.** The paper right-aligns each `(n Marks)` against its own line. The OCR reads that column as its own stream and shifts it by one line:

Illustrative layout (the literal OCR also has `(2 Mirks)` and `(3 Maiks)` on the `(b)` lines):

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
| Separate JPEG image parts | 13 | 30 | 13 of 13 | 3,499 | 4.9 s |
| OCR text only | 13 | 35 | 11 of 13 | 2,974 | 3.0 s |
| Images + OCR text | 13 | 30 | 13 of 13 | 5,148 | 4.2 s |

Images plus text scored the same as images alone in this run. Neither condition tested the default worker path, which passes one `application/pdf` part. The two photos were not tested as a single PDF.

OCR of the two photos took 7.7 s and 5.4 s. Question wording and topics were otherwise identical; the only content drift was a paraphrase in Task 4(b).

## Validation

A second model (DeepSeek V4.1 Flash) reviewed this doc against the artifacts, and the contested figures were re-run.

- **Re-run, clean page 2 (300 DPI PNG):** 0.00% vs `pdftotext -layout`. Pages 1–3 and the ACSC document also match `pdftotext -layout` exactly, so the 0.00% rows hold against the stated reference. The reviewer measured 0.76% and 1.20% with a different `pdftotext` mode, so these rows depend on that choice, and the saved `t01–t03` files were byte-identical copies of the OCR output, which made them useless as an independent reference.
- **Re-run, degraded page 2 (120 DPI JPEG q45):** 0.00%. The originally reported 1.03% came from a saved file that was the clean page plus a blank line, so it measured nothing about degradation. The degraded page is simply easy for this OCR; it is not a stress test.
- **42 pages: 1.34%** reproduces against `pdftotext -layout`. It is the one row that was parsed from the PDF directly.
- **Digital extraction A/B:** the saved outputs support the reported counts and marks. The model calls were not repeated.
- **Scan run:** the mechanism, the 5 + 5 result and the 5.32% WER (against a transcribed paragraph) all reproduce. This is the strongest evidence here, still n = 1 photo pair.
- **Not verifiable from artifacts:** token counts, latencies, and the "26 pages per second on 16 cores" figure.

The photo run shows a possible OCR failure mode, not a comparison against inline PDF on scans. The WER table is not a stress test.

## What this does not show

- One photographed document, one phone, one lighting condition. No rotated, creased, low-contrast or handwritten samples, and the published benchmark still reports 0.0 on scanned mathematics, which matters for formula-heavy papers.
- The digital extraction A/B covered one 42-page file. The 13-vs-12 difference is observational.
- The text layer is a strong reference for OCR fidelity, but it is also why the PDF path has little to lose on these documents: neither was ever hard for inline reading.

## Recommendation

Keep inline PDF as the default pending a larger, matched comparison. The photo run is a reason not to switch to OCR-first, not evidence of inline-PDF accuracy on scans:

- On a scan, the failure mode is layout, not letters, and it corrupts marks silently. `2 + 3` came back as `5 + 5`: plausible, wrong, and invisible without the paper in front of you. A missing question is at least detectable.
- The single digital comparison returned 13 questions with LiteParse text and 12 with inline PDF. Native text is a separate candidate to test, not an explanation for that difference.

What to do instead, cheapest first:

1. **Keep inline PDF as the default input.** It does not require an OCR model. Before comparing scan accuracy, wrap the same photos in one PDF and test it as one `application/pdf` part.
2. **Retry the same call once at temperature 0** when extraction is doubtful, before adding anything. The one digital miss is indistinguishable from non-determinism, and a retry needs no parser.
3. **Then add a totals guard.** Flag marks above or below printed totals; the scan failure returned more (35 > 30). The follow-up [routing implementation (#21)](https://github.com/deluxesande/rin/pull/21) reads totals from the PDF text layer when available; scans without usable totals remain unchecked.
4. **Revisit only with a scan set** (10+ real papers, varied phones and lighting) if paper volume ever justifies it. Then also measure `--ocr-backend ocria-nano` against tesseract on the same pages.
5. **Check the licence before shipping any of it.** ocria-nano is OpenRAIL with a revenue threshold; a student project is inside it, a commercial fork may not be. This recommendation keeps the question moot.

## Reproduction

Work outside the repo with a local PDF you can use. The original inputs, reference files, responses and A/B script are not part of this PR. These commands reproduce the method, not the historical numbers. Set `last=5` for the five-page render case; the degraded-page case and direct-PDF case are separate runs.

```sh
# In a scratch directory with your local input named paper.pdf; requires Poppler and uv.
uv venv .venv
uv pip install --python .venv/bin/python 'liteparse==2.23.4'
lit=.venv/bin/lit
"$lit" models pull ocria-nano@1.5.0
last=3
pdftoppm -f 1 -l "$last" -r 300 -png paper.pdf clean
pdftotext -f 1 -l "$last" -layout paper.pdf clean.ref.txt
for page in clean-*.png; do
  "$lit" parse "$page" --ocr-backend ocria-nano --format text -o "${page%.png}.txt"
done
cat clean-[0-9]*.txt > clean.ocr.txt

pdftoppm -f 2 -l 2 -singlefile -r 120 -jpeg -jpegopt quality=45 paper.pdf degraded
pdftotext -f 2 -l 2 -layout paper.pdf degraded.ref.txt
"$lit" parse degraded.jpg --ocr-backend ocria-nano --format text -o degraded.ocr.txt

pdftotext -layout paper.pdf full.ref.txt
"$lit" parse paper.pdf --ocr-backend ocria-nano --format text -o full.ocr.txt
```

Use the matching reference/output pair (`clean`, `degraded` or `full`). For photos use a manual transcription and OCR of the same passage, not a reference copied from OCR. The pilot metric is an opcode-based word error rate, not minimum-edit-distance WER:

```sh
python3 - clean.ref.txt clean.ocr.txt <<'PY'
import difflib
import re
import sys
from pathlib import Path

ref, got = (re.findall(r'[a-z0-9]+', Path(p).read_text().lower()) for p in sys.argv[1:])
if not ref:
    raise SystemExit('Reference has no words')
errors = sum(max(j - i, n - m) for tag, i, j, m, n in
             difflib.SequenceMatcher(None, ref, got, autojunk=False).get_opcodes() if tag != 'equal')
print(f'{errors}/{len(ref)} word errors ({100 * errors / len(ref):.2f}%)')
PY
```

**Extraction comparison protocol:** use saved responses, if available, to compare without calling Gemini. Tabulate `len(questions)`, `sum(q.marks)`, topic labels, and `number → (marks, content)` for each `PaperExtraction` response; compare matching numbers and normalized content, then check each number and mark against the printed paper. For a new benchmark, hold the prompt, system instruction, topic list, schema, model and temperature fixed; vary only the input (one PDF part vs LiteParse text for digital; JPEG parts vs OCR text vs both for the historical photo protocol). For a production-style scan control, use the same photos wrapped as one PDF. Repeat each condition before drawing conclusions. A fresh benchmark requires Gemini calls and may incur charges; none are needed for the local commands above. The current schema includes the #30 fix, so it should not be assumed to replay the historical request byte-for-byte.
