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

Use Material 3 type roles and Android font scaling. `headlineLarge` is the Library heading; `headlineMedium` names the open lecture; `bodyLarge` is for reading notes and transcripts. Section titles and paper-preview titles are semibold. Save the display scale for the recording timer.

## Layout

Use 20 dp library gutters and two phone columns with a 12 dp gap in Grid view. List view shows the same folders and lectures as full-width rows with their counts or state and date. A course opens a screen rather than revealing a sidebar. Leave room past the last document for the bottom-centered mic control. The reader and account form are single columns.

## Elevation & Depth

A darker folder back, a slightly rotated sheet, the paper preview, and a lighter front create depth through overlap. Use a thin outline on paper rather than drop shadows.

While recording, the mic becomes a shaded sphere: a bright upper-left, a deeper rim, a small specular highlight and warm bounce light from below, inside a separate soft halo. It has no border, ring or hard outline. The sphere grows out of the button with a critically damped spring; all its motion (breathing, flowing edge, ripples) is gated on detected audio: in silence it is a still sphere, speech wakes it with a fast attack, and it settles about 0.7 s after speech stops. In dark mode it is pearl rather than amber. The halo stays within the bottom third of the screen.

## Shapes

Paper and search use 12 dp corners. Give the folder back a tab silhouette and the front rounded top corners. Empty folders contain no sample papers.

## Components

- **Folder:** course name and lecture count on the front; the latest local lecture can supply the inset preview. The artwork is decorative for screen readers.
- **Lecture preview:** title, real notes excerpt if available, state, and date. The open lecture keeps upload or processing controls visible until there is finished text to read.
- **Recorder:** tap or hold the centered mic to start; tap the same mic again to stop and save. The icon keeps the same shape, size and weight in both states; only the disc behind it becomes the orb. The library remains undimmed behind the localized bottom light. No visible recording text, timer, or extra buttons. Screen readers announce recording state and the stop/save action; Android Back also stops and saves. Reduced motion keeps the light static.

- **Actions:** every note and folder has a "…" button and responds to long-press with an action sheet that rises on a critically damped spring: Move to folder, Rename, Share, Delete (notes); Rename, New folder, Share, Delete folder (folders). A sheet hands over to the next after its exit, never overlapping. Deleting is recoverable: the local copy is held aside with an Undo toast. The backend has no delete or move yet, so only local folders and local delete are real; the rest are interface only.
- **Feedback without words:** success is a check that pops in and fades, with no text. Words appear only for errors and for Undo. Toasts sit at the top, clear of the nav bar and orb. Starting and stopping a recording, and opening a sheet, give a light haptic tick.
- **Status:** a lecture's progress is a line that fills (Saved, Sent, Processing, Ready), with the current step pulsing while work is in flight, instead of explanatory paragraphs.

- **Empty states:** a centred icon tile that floats gently, a title, at most one short line, and one action. Search with no results uses the search icon; an empty library uses the mic; no folders uses the folder.
- **Recording pipeline:** stopping a recording never asks a question. A recording made inside a folder is filed there; otherwise it goes to an automatic Inbox. Either way it uploads and starts processing immediately, and finished notes appear on their own with a wordless check. Sorting into a folder is optional and can happen later.

- **Profile and settings:** the profile button (the student's initial, or a person icon when signed out) sits at the top right of Library, Notes, Courses and Settings, and opens Account (sign-in and server). The fourth nav slot is Settings: microphone, automatic processing, theme (Auto, Light, Dark), haptics, and a developer section in debug builds. Preferences apply immediately and are remembered.

## Do's and Don'ts

- Distinguish **Saved on device**, **Uploading**, **Processing**, and **Notes ready**. Do not style a transfer acknowledgment as a finished document.
- Keep the notes and transcript at reading size, not at preview size. Use the native Back behavior and keep tap targets at least 48 dp.
