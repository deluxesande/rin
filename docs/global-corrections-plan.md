# Global, course-scoped corrections — plan

Status: plan only, no code written, nothing committed or pushed. **Blocked on step 1.**

## Decisions already made (confirmed via questionnaire)

- **Scope:** course-scoped, not fully global. A correction only shares across students who
  own a unit with the same course code (e.g. everyone's own personal `"CSC 2101"`), never
  across unrelated courses.
- **Promotion:** threshold-based. A `(wrong, right)` pair becomes global for a course once
  **3** independent students have added the exact same pair.
- **Precedence:** a student's own personal correction always overrides a global one for the
  same word, including when the personal correction has no course tag at all.
- **Opt-out:** students can disable global corrections entirely (both contributing to the
  pool and receiving others' corrections).
- **Anonymity:** the contributing student is never exposed to other students, but stays
  queryable internally (via the existing personal `corrections` table, which already stores
  `student_id`) for abuse investigation. No separate flagging UI in this version.

## Steps

1. **Prerequisite — blocked.** This feature needs a shared, cross-student "course code"
   dimension to scope promotion by. That only exists on the not-yet-merged
   `feat/personal-units` branch (`CourseUnit.code_normalized`, scoped per `owner_id`).
   Branch this work off `feat/personal-units` once its migration-history conflict with
   `feat/segmented-upload-contract` is resolved and merged — not off `main`, which still has
   globally-unique unit codes, the opposite of the agreed personal-units direction.
2. **Course context on personal corrections** (`services/db/models.py::Correction`,
   `services/corrections/add.py`, `api/corrections/add.py`). Add a nullable
   `course_code_normalized` column. `POST /corrections` gains an optional `unit_id`; when
   provided and owned by the caller, resolve its `code_normalized` and store it. A correction
   added with no course context (today's existing behavior) never contributes to promotion
   and always applies course-agnostically as an override.
3. **New `global_corrections` table**: `course_code_normalized`, `wrong_normalized`, `wrong`
   (display form), `right`, `promoted_at`. Derived/recomputed, never hand-curated — consistent
   with corrections applying at read time and never rewriting storage.
4. **Student opt-out settings** (`services/db/models.py::Student`): `contribute_to_global` and
   `use_global_corrections`, both default `true`. Small settings endpoint (e.g. `PATCH /me`)
   to toggle them, since no generic settings resource exists yet.
5. **Promotion as a periodic maintenance step** (`workers/maintenance.py`, new
   `services/corrections/promote.py::promote_global_corrections()`). Group personal
   corrections by `(course_code_normalized, wrong_normalized, right_normalized)`, counting
   only distinct `student_id`s with `contribute_to_global = true`; upsert into
   `global_corrections` at count ≥ 3; remove a row that drops back below 3. Idempotent full
   recompute each run, matching the existing `requeue_stale`/`delete_expired_jobs` pattern.
6. **Merge global into the matcher at read time** (`services/corrections/get.py::get_matcher`).
   Accept the relevant `course_code_normalized`, resolved from the transcript's unit at each
   call site (`services/transcripts/get.py`, `services/notes/get.py`). Build the `Matcher`
   from personal corrections plus (if opted in) that course's global corrections, with
   personal entries registered first so they win on conflict.
7. **Extend the notes-generation prompt** (`services/ai/notes.py`, `services/notes/update.py`)
   to pass the same merged, opted-in correction list, not just personal ones.
8. **No flagging/reporting UI for v1.** Opt-out is the only safety valve. Log every
   promotion/demotion event in `promote_global_corrections()` for an audit trail.
9. **Tests**: course isolation; 3-student promotion, 2 does not promote; a disagreeing 4th
   contributor doesn't dilute an already-promoted pair; personal overrides global;
   `contribute_to_global = false` stays private past threshold; `use_global_corrections =
   false` hides global corrections while personal ones still apply; demotion when a
   contributor edits/deletes their correction.
10. **Migration**: one additive migration (new table, one nullable column, two booleans). No
    data risk; independent of personal-units' own A/B/C staging — this rides on top of it
    once merged.
11. **API.md**: document the optional `unit_id` on `POST /corrections`, the two settings
    fields, and a plain-language note for students that corrections agreed on by 3+ others in
    their course may silently apply to their own transcripts unless they opt out.
