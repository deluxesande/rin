# Transcription accuracy pilot

**Goal:** Get more words right on new lecture recordings. A [lecture transcript](../GLOSSARY.md) records what was said; it doesn't infer missing speech or rewrite meaning.

1. Reproduce the suspected loss of completed Vosk results with speech on both sides of a pause. Fix only a confirmed loss and keep a regression check.
2. Compare the original Vosk path, the corrected path if applicable, and local Whisper. Feed each the same audio and score against reference transcripts. Include clear and difficult speech; use real lecture clips to validate any result from general speech fixtures.
3. Measure word error rate and break it into substitutions, deletions, and insertions. Report elapsed time and peak memory under the same two-core, 4 GiB CPU-only limit. Don't select a production model from the pilot alone.

No external transcription API, transcript cache, or text-only predictor in this pass. Revisit course vocabulary only if course terms remain a recurring error after the baseline comparison; that work is planned in [transcript term fixes](transcript-term-fixes.md).

## First run

**Confirmed:** Rin ignored Vosk’s completed results and kept only the result returned at the end of the chunk. On a 30-second quiet fixture, completed results contained 23 words and the final result contained two. The regression check in `python-backend/tests/ai/check_transcription.py` fails before the fix and passes afterward.

**Method:** Use the first 60 seconds of the local `quiet-10m.m4a` and `noisy-10m.m4a` benchmark fixtures. These are two versions of the same AMI meeting excerpt, not two lectures. The reference is the 62 words from AMI’s manual ES2004a annotations (v1.6.2), ordered by start time, retaining words ending by 60 seconds. Lowercase all text and ignore punctuation except in-word apostrophes. Use Rin’s speech chunker once per fixture and give each decoder the same two WAV chunks per fixture. Vosk uses `vosk-model-small-en-us-0.15`; Whisper uses whisper.cpp 1.9.6 with `ggml-base.en-q5_1.bin`, English, two threads, and GPU disabled. Pin execution to two distinct physical cores and enforce a 4 GiB cgroup cap with swap disabled. Each result is one decode run, with elapsed time including model load but excluding shared preprocessing. Memory is peak RSS of the largest observed process, not total worker memory.

| Fixture | Decoder | WER | Substitutions / deletions / insertions | Decode | Peak RSS |
| --- | --- | ---: | ---: | ---: | ---: |
| Quiet | Original Vosk | 82.3% | 23 / 26 / 2 | 14.94 s | 251 MiB |
| Quiet | Fixed Vosk | 80.6% | 27 / 23 / 0 | 12.41 s | 238 MiB |
| Quiet | Whisper base.en | 46.8% | 23 / 5 / 1 | 25.24 s | 207 MiB |
| Noisy | Original Vosk | 98.4% | 1 / 60 / 0 | 11.00 s | 238 MiB |
| Noisy | Fixed Vosk | 96.8% | 3 / 57 / 0 | 9.51 s | 227 MiB |
| Noisy | Whisper base.en | 238.7% | 55 / 0 / 93 | 18.38 s | 203 MiB |

Whisper improved the quiet result but repeated a phrase in the noisy run. Insertions can push WER above 100%. Keep the result-collection fix; don't use this single excerpt to pick a production model or infer a speed improvement. Next, compare on several human-verified lecture clips with pauses, background noise, and course terms.
