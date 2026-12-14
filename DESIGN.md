---
name: Rin for Android
description: A lecture library built around course folders and readable pages.
colors:
  light-surface: "#FBFAF8"
  light-folder-front: "#F1EFEC"
  light-folder-back: "#E7E5E1"
  light-text: "#212529"
  light-primary: "#344C65"
  light-action-surface: "#E2EBF4"
  light-action-ink: "#23384E"
  dark-surface: "#181A1C"
  dark-folder-front: "#232629"
  dark-folder-back: "#313439"
  dark-text: "#F2F0EE"
  dark-primary: "#AFCBE6"
  dark-action-surface: "#324A61"
  dark-action-ink: "#E2EBF4"
  recording-light: "#FFFCF5"
  recording-atmosphere: "#999792"
---

# Rin for Android

## Overview

Rin uses an Android document library for lecture capture and exam revision. Quiet.md is the visual reference for course folders and readable lecture pages. For the planned past-paper workflow, keep the question and the related lecture material within the same unit. [Product scope](PRODUCT.md)

## Colors

Use warm neutrals for the library and distinct light and dark Material 3 schemes. Muted blue marks library actions and selection. Recording uses only neutral light: warm white on dark screens and a pale warm amber on light screens so it stays visible. No blue, no dark orb. The same button stays in place for start and stop. [RinScreen.kt](android-client/app/src/main/kotlin/com/rin/notetaker/RinScreen.kt) defines the Compose roles.

## Typography

Use Material 3 type roles and Android font scaling. `headlineLarge` is the Home, Notes and Papers heading; `headlineMedium` names the open lecture; `bodyLarge` is for reading notes and transcripts. Section titles and paper-preview titles are semibold. Save the display scale for the recording timer.

## Layout

Use 20 dp library gutters and two phone columns with a 12 dp gap in Grid view. List view shows the same folders and lectures as full-width rows with their counts or state and date. A course opens a screen rather than revealing a sidebar. Leave room past the last document for the bottom-centered mic control. The reader and account form are single columns.

## Elevation & Depth

A darker folder back, a slightly rotated sheet, the paper preview, and a lighter front create depth through overlap. Use a thin outline on paper rather than drop shadows.

While recording, the mic becomes a shaded sphere: a bright upper-left, a deeper rim, a small specular highlight and warm bounce light from below, inside a separate soft halo. It has no border, ring or hard outline. The sphere grows out of the button with a critically damped spring; all its motion (breathing, flowing edge, ripples) is gated on detected audio: in silence its slightly irregular outline is still; speech wakes a stronger edge distortion with a fast attack, and it settles about 0.7 s after speech stops. In dark mode it is pearl rather than amber. The halo stays within the bottom third of the screen.

## Shapes

Paper and search use 12 dp corners. Give the folder back a tab silhouette and the front rounded top corners. Empty folders contain no sample papers.

## Components

- **Folder:** course name and lecture count on the front; the latest local lecture can supply the inset preview. The artwork is decorative for screen readers.
- **Lecture preview:** title, real notes excerpt if available, state, and date. The open lecture keeps upload or processing controls visible until there is finished text to read.
- **Recorder:** tap or hold the centered mic to start; tap the same mic again to stop and save. The mic glyph keeps the same shape, size and weight in both states. In dark mode it stays white over a dark badge for contrast. The orb stays anchored in the bottom bar and its outline deforms with voice level. Once capture starts, the Lecture layout shows a muted **New note** title, date, folder and recording state. Stop or Back saves in place. When a completed transcript arrives from the server after capture and upload, its blocks fade in from the bottom up, each rising slightly with a short stagger. Reduced motion presents it immediately. There is no live transcription. Another Back returns to the originating screen.

- **Actions:** every note and folder has a "…" button and responds to long-press with an action sheet that rises on a critically damped spring: Move to folder, Rename, Share, Delete (notes); Rename, New folder, Share, Delete folder (folders). A sheet hands over to the next after its exit, never overlapping. Offer Undo for individual recordings only if no server transcript has been created. See the [Android guide](android-client/README.md#deleting-a-folder) for the folder deletion rules.
- **Feedback without words:** success is a check that pops in and fades, with no text. Words appear only for errors and for Undo. Toasts sit at the top, clear of the nav bar and orb. Starting and stopping a recording, and opening a sheet, give a light haptic tick.
- **Status:** New note and reopened Lecture use the same orb for upload and processing. While work continues the orb is the recording orb's own renderer in a muted grey state, and nothing else is drawn on or around it. Its motion carries the stage: Uploading is calm and slow, Transcribing is the most active and starts to warm, and Writing notes settles into Rin's warm colour. The motion shows which stage the app knows about, not a measured amount of work; within Uploading only the real share of bytes sent nudges it. Each new stage gets three slow breaths and a matching drift (approved), then the orb rests in its shape and warmth until the next stage. Until the server state is known it is plain grey and holds still. One quiet line sits under the orb, with no step names, pills or percentages: "Getting it safely over", "Listening back to every word", "Pulling it together", and "Checking in on it" while unknown. It changes only when the real stage changes; it cross-fades in under 300 ms with a 6 dp rise and under 2 px of blur, breathes with the orb, and is a plain fade with animations off. If a known stage shows no change for a while (no new upload bytes for 15 s, 2 minutes transcribing, 1 minute writing notes) it turns reassuring instead, for example "Still going, this one’s long". TalkBack announces each line politely. With animations off the orb holds still, though its shape and warmth still follow the stage. Each failure sits a standard Reicon glyph (cloud with X for upload, document with X for notes, warning for transcription) on a soft warm disc shaded like the orb, with a heading, what is saved, and what to do next. It settles once in under 300 ms; recoverable states show one text **Try again** button. A completed transcript stays readable, and tabs stay above the status. An unsupported failure explains the saved recording without a retry. Reduced motion shows the settled mark immediately. A completed transcript stays readable if generating notes fails or is retried. Manual send lives in the reopened Lecture’s More actions menu, not in the document body.

- **Empty states:** a centred icon tile that floats gently, a title, at most one short line, and one action. Search with no results uses the search icon; an empty library uses the mic; no folders uses the folder.
- **Recording pipeline:** follow the [Android guide](android-client/README.md#record-and-send) for filing and upload behavior. Recordings save locally first; very short recordings ask whether to keep or discard. A recording made inside a folder is filed there. If signed in with automatic processing enabled, Rin uploads after capture to the recording’s course or to Inbox, then displays real processed content when it arrives. Sorting into a folder is optional and can happen later.

- **Navigation:** four bottom tabs, Home, Notes, Papers and Activity, with the mic and its orb raised in the centre of the bar. The mic stays on Home, Notes and Activity and closes away on Papers, where the four tabs share the bar. There is no app-wide course switcher: folders manage courses, and a folder is a server course or a local-only folder, with Inbox for unfiled lectures.
- **Home:** a few calm cards, no chart spam. **What to revise next** ranks the top three likely exam topics across all course folders by the server's score; each row shows the topic, a small course label and a plain reason from real counts ("in 4 of 5 papers · 2 lecturer hints", where both numbers count processed papers only), and opens that topic's questions, newest year first, as plain text. **Continue** is the latest lecture, with a small processing orb only while it is processing. **Last 4 weeks** is the existing heatmap, Monday first, and opens Activity. One compact block shows four real numbers: recording time this week, lectures this month, papers processed and questions available; a dash means the server has not been read, or that some courses failed to load (the hero then says so and the totals stay dashes rather than undercount). System back from Notes, Papers or Activity returns to Home first. Empty states get one guiding card instead of the topics: record your first lecture, connect Rin, or add a past paper. The Ask field arrives with the Ask phase.
- **Notes and folders:** Notes is the lecture library organised by folders: search, the folders, then recent lectures. A folder opens its own page with three quiet text segments, Lectures, Topics and Papers, all scoped to that folder. Lectures is the folder's lecture list. Topics lists that course's likely topics (reason and question count; a row opens its questions). Papers lists its past papers by year with plain processing and recovery states. A ready row opens that paper’s questions. A folder that isn't a course, a local folder or the Inbox, says in one line that it has no past-paper topics or papers. Scrolling content ends with extra room so the raised mic and the bar never cover the last card.
- **Papers tab:** A compact overview shares one course filter across Topics and Past papers. Each section previews up to two rows and has a See all action; the dedicated screens retain the filter on Back. Topic rows open topic questions; ready paper rows open only that paper’s questions. Opening Past papers keeps the course folder cards with peeking pages, grid/list toggle (remembered across launches), and per-folder paper grids with real question previews or year-ordered rows. Ready papers open their extracted questions, and recoverable failed or unfinished papers offer Retry (reselecting the PDF when needed). Add paper is in the overview and Past papers headers. Questions render formulas, tables, and Mermaid diagrams natively, and questions with a linked paper can open an original source page in a native zoomable preview (exact match when the source text uniquely matches, otherwise explicitly labeled as a source page preview).
- **Add paper:** one page. Choose the course first (a server course only, never the Inbox or a local folder), or create a new course, which creates the folder and unit together; then the year; then the system PDF picker. Past papers are shared with other students of the course, and the page says so. Sending uses the upload orb and line; failures use the Reicon pattern with one action: a lost connection says the PDF is unchanged and offers Try again (a known paper ID is reused), while a non-PDF, a file over 20 MB or a rejected course/year say what happened and send you back. If the server no longer has a usable PDF, reselect it for the same paper. An upload opens its questions on success only while the user is still in the Add paper flow.
- **Working and failure marks:** one small size family. A status block on a page (lecture, sending a paper) uses a 56 dp mark; inside cards and rows (Home's Continue card, a paper being read) it is 40 dp. The same stage line and error copy are kept, and the page-level mark leaves generous space above and below.
- **Unsent recording:** a note that hasn't been sent says what it is ("28m recording, saved on this phone") and the one next step in a quiet line: open More actions to send it, or Sign in when signed out. Sending itself stays in More actions.
- **Folder on a note:** quiet muted text beside the date ("Dec 14, 2026 · Data Structures", "Inbox" when unfiled), with no container, icon or arrow. Where it can be changed the whole line is a 48 dp target that opens the move-to-folder sheet.
- **Profile and settings:** the profile button (the student's initial, or a person icon when signed out) sits at the top right of Home, Notes and Papers. It opens a small menu with Profile (account, sign-in and server) and Settings (microphone, automatic processing, theme, haptics, dictionary); Settings is a page with a back arrow, not a tab.

## Do's and Don'ts

- Keep the notes and transcript at reading size, not at preview size. Use the native Back behavior and keep tap targets at least 48 dp.
