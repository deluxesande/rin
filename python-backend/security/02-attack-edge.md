# Stage 2, part 1 — independent edge checks

Date: 2026-11-12. Product code unchanged. Stage 1 findings were not used to design these checks.

Run each with `uv run --env-file .env python -m tests.security.<module>`.

| Module | Result |
| --- | --- |
| `check_edge_inputs` | Exit 1: 9 methods, 7 passed, 2 failed (3 failing cases) |
| `check_edge_lifecycle` | Exit 0: 6 methods passed |
| `check_edge_workers` | Exit 0: 5 methods passed |

All checks assert safe behavior. Real migrations, throwaway databases and MinIO buckets use `tests/testdb.py` and `tests/teststorage.py`; successful cleanup completed. Gemini generate/embed are patched, and the SDK client is blocked except for an in-memory fake. Authentication is overridden to a synthetic student to isolate edge behavior. No production data, secrets, commits, or product changes. `uvx pyright --pythonpath .venv/bin/python tests/security`: 0 errors.

## Results

| Edge case | Check method | Result / assertion |
| --- | --- | --- |
| Malformed, 10,000-character, Unicode and NUL path IDs across job/transcript/topic/notes reads | `Inputs.test_malformed_and_huge_ids` | PASS: controlled 400/404/422 |
| Invalid JSON, array, null and missing required fields on four create/ask routes | `Inputs.test_malformed_bodies` | PASS: 422 |
| One-million-character fields on units, transcripts, papers and ask | `Inputs.test_huge_bodies` | PASS: controlled rejection; this does **not** prove rejection before buffering/parsing |
| Unicode unit code/name round-trip | `Inputs.test_unicode` | PASS: 201, exact name retained |
| NUL in unit code | `Inputs.test_nul_in_unit (field=id)` | **FAIL (bug confirmed):** `500 not found in (400, 422) : NUL unit input must be rejected, got 500` |
| NUL in unit name | `Inputs.test_nul_in_unit (field=name)` | **FAIL (bug confirmed):** `500 not found in (400, 422) : NUL unit input must be rejected, got 500` |
| NUL in transcript unit lookup | `Inputs.test_nul_in_transcript_unit` | **FAIL (bug confirmed):** `500 not found in (400, 404, 422) : NUL unit lookup must not produce 500` |
| NUL PDF filename | `Inputs.test_nul_pdf_filename` | PASS: 400 |
| Negative and ±10^100 segment sequence | `Inputs.test_seq_bounds` | PASS: 400/422 |
| Negative and ±10^100 paper year | `Inputs.test_year_bounds` | PASS: 400/422 |
| Repeated segment and eight racing admissions for another sequence | `Lifecycle.test_duplicate_and_racing_segments` | PASS: same job for each sequence, exactly two rows |
| Eight racing duplicate unit creates | `Lifecycle.test_racing_duplicate_units` | PASS: one 201, seven 409 |
| Confirm before upload | `Lifecycle.test_confirm_before_upload` | PASS: 400 and uploading status preserved |
| Eight racing confirms and confirmation after processing begins | `Lifecycle.test_racing_and_duplicate_confirm` | PASS: all 200; processing status preserved |
| Repeated/racing finish after notes marked done | `Lifecycle.test_finish_twice_and_racing` | PASS: one text job, done status and finish timestamp preserved |
| Ask with no stored embeddings/sources | `Lifecycle.test_ask_without_embeddings` | PASS: empty citations/sources, no generation; query embedding mocked |
| Empty/garbage SDK parsed output | `Workers.test_empty_and_garbage_gemini_output` | PASS: real generate wrapper rejects None, empty string, text and malformed dict; failed job, no questions, retained PDF |
| Zero extracted questions | `Workers.test_zero_questions` | PASS: real Pydantic schema rejects empty list; worker records failed and retains PDF |
| 500 extracted questions | `Workers.test_500_questions` | PASS: done, exactly 500 unique numbered questions with embeddings |
| Unit deleted during paper generation | `Workers.test_deleted_unit_mid_job` | PASS: cascaded job removed, no orphan questions/topics or poison queued job |
| Topic deleted during paper generation | `Workers.test_deleted_topic_mid_job` | PASS: topic recreated, question references surviving topic, job done |

Limits: finite eight-thread races do not prove every interleaving safe. Deletion checks target paper processing; synthetic PDF content and model outputs do not test model semantics. No real exhaustion attempts or live Gemini calls. Full regression suite not run; these intentionally failing checks were not added to `tests/run_all.sh`. Stage 1-specific validation belongs to part 2 and `02-attack.md`.
