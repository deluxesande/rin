# Transcript term fixes

**Status:** proposal. No code yet. Extends the [transcription accuracy pilot](transcription-accuracy.md), whose last paragraph defers course vocabulary until course terms prove to be a recurring error.

## Problem

The decoder is `vosk-model-small-en-us-0.15`, a fixed HCLG graph: its vocabulary cannot be extended at runtime. Vosk's grammar mode (`KaldiRecognizer(model, rate, phrases)`) works only on lookahead models and restricts recognition to the list, returning `[unk]` for anything else, so it cannot be used for lectures. Jargon is therefore misheard, and the transcript tab shows it verbatim:

> "company car forethought" — a company called Forethought

Notes already receive a "correct misheard jargon, prefer these spellings" instruction; the transcript does not. Corrections are the only read-time rewriting today, and they are per student and hand-entered.

## Gate

Do not build until the pilot's evidence step shows course terms are the recurring error:

1. Three or more real lecture clips with human-checked reference transcripts, including pauses, noise and course terms.
2. WER split by substitution, deletion and insertion, and by general words vs course terms.
3. Proceed when course terms are at least 30% of substitutions on the clip set. Below that, a bigger model or better audio removes more errors than any vocabulary fix.

The 30% is a starting threshold, recorded here so a later run can argue against a number instead of against an impression.

## Design

A term-fix list is produced once per lecture by the notes job and applied at read time. The stored transcript stays exactly what the decoder heard.

**Generation.** `LectureNotes` gains `term_fixes: list[TermFix]`, each `{wrong, right}`. The notes system prompt asks only for terms the model actually normalised while writing notes, from the supplied source text, never general "helpful" corrections. Caps: 40 per lecture, `wrong` and `right` non-empty and different after casefold, `wrong` at most four words.

**Validation (deterministic, before storage).** A fix is kept only when `squash(wrong)` occurs in the lecture's full text, where `squash` is the existing spacing/punctuation-insensitive form in `services/corrections/match.py`. Pairs for text the decoder never produced are dropped, which removes most hallucinated fixes. Duplicates by normalised `wrong` collapse to one row.

**Storage.** New table `term_fixes`:

| column | notes |
| --- | --- |
| `id` | uuid |
| `transcript_id` | FK `transcripts.id`, `on delete cascade` |
| `wrong`, `right` | as validated |
| `wrong_normalized` | unique with `transcript_id` |
| `created_at` | |

Written and replaced inside the same transaction as the notes in `services/notes/update.py`, so notes and their fixes never disagree. A new Alembic revision.

**Application.** `get_transcript` and `get_note_chunks` already apply a per-student `Matcher`; the matcher is built from the student's corrections plus this lecture's term fixes, in that order, so an explicit personal correction wins over a generated one. Term fixes use a strict mode of the same matcher: exact, plural and squash matches only, no one-edit fuzzy match, so a generated pair cannot rewrite a merely similar word. Results are cached per request as they are today. Raw `full_text` and `NoteChunk.content` are never modified.

**Interfaces.** No API response shape change and no Android change in v1. Notes already carry the corrected wording; the transcript tab simply reads better.

**Failure behaviour.** `term_fixes` defaults to empty on schema misses, and the transcript fallback path (Gemini down) produces none. A lecture is never delayed or failed by this feature, and a bad batch cannot leave half-applied fixes because storage is transactional.

**Cost.** No extra model call: the pairs ride the existing notes request. Output grows by roughly 1–2 KB per lecture.

## Rollout

1. **Store only.** Ship generation, validation and storage behind `TERM_FIX_APPLY=0`. Inspect the pairs for 20 real lectures and hand-score precision.
2. **Apply** once sampled precision is 90% or better. If it is lower, tighten the prompt or drop the feature; the stored pairs are still useful as evidence for a shared glossary.
3. **Follow-ups, not v1:** a "add to my dictionary" action that copies a fix into `corrections`; backfill of existing lectures on re-finish; promoting recurring pairs into a shared, unit-scoped glossary seeded from real data rather than guesses.

## Files expected to change

- `services/ai/notes.py` — schema field, prompt, merge across batches.
- `services/notes/update.py` — validate and store fixes with the notes.
- `services/db/models.py`, one `alembic/versions/` revision — the table.
- `services/corrections/match.py` — a strict flag on `Matcher`.
- `services/transcripts/get.py` — load fixes into the matcher.
- `tests/notes/check_notes.py`, `tests/api/check_corrections.py` — pairs applied, raw text unchanged, fuzzy disabled.

## Testing

- Unit: `squash` validation drops invented pairs; strict mode ignores one-edit matches; deduplication.
- Integration in `tests/notes/check_notes.py`: a stubbed model returns fixes; served transcript shows the right form; `transcripts.full_text` and `NoteChunk.content` in the database still hold the decoder's words; deleting the transcript removes the rows.
- Migration upgrade on an empty database, then pyright.

## Risks

- **Invented pairs rewrite honest text.** Mitigated by the source-substring check, strict matching and the sampled Precision gate. The failure mode is a wrong word in the transcript tab, not lost audio or notes.
- **Common-word collisions** (`data` → `Data`). `wrong` must be at least four characters and occur in the supplied source, and strict matching excludes near-misses.
- **Schema drift in Gemini output.** `term_fixes` has a default, so a missing field costs corrections, not the notes job.

## Alternatives

- **Bigger model or Whisper.** The pilot measured Whisper better on quiet audio and worse on noisy; selecting a production decoder needs the multi-clip comparison the pilot already plans. Term fixes are additive and survive any decoder change.
- **Seeded shared glossary.** Requires the wrong spellings, not the right ones; guessed pairs collide with real words. Generate from evidence instead, then promote.
- **Rebuilding the Kaldi language model with course text.** Weeks of work, a large model download and per-domain corpora, for a fixed vocabulary that still cannot follow a lecturer.

## Open questions

1. Is 30% of substitutions a fair gate, or should the pilot set it after its first multi-clip run?
2. Apply fixes to lecture transcripts only, or also to the text a student can copy out for revision? (v1: everything the transcript endpoint serves.)
3. Show a "corrected" marker in the app, or let corrected words pass silently? (v1: silently.)
