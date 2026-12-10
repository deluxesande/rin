# Product

<!-- impeccable:product-schema 1 -->

## Platform

android

## Stack

Kotlin and Jetpack Compose for the Android client, with a FastAPI backend and PostgreSQL with pgvector. Hosted workers process uploaded papers and lecture audio. [Backend API](python-backend/API.md)

## Users

University students revising from past exam papers and lecture material. The first demonstration and evaluation use one sample university unit with approved materials from different exam years and a permitted lecture recording.

## Product Purpose

Help a student move from a past-paper question to the lecturer's explanation of how to answer it. For example, a student can identify a binary search question in a past paper but still need to search several sets of notes or replay lectures to find the worked example that explains which half to discard. A recording made at the back of the room may also make that explanation hard to hear.

A survey of 50 Chuka University computer science students found that exam and assignment preparation were their main reasons for seeking information. The project will investigate how students find the lecture explanations they need during revision. [Tuei and Kiruki, 2017](https://repository.chuka.ac.ke/items/c2cace62-0c7a-4789-8b24-13406665d0df)

## Capabilities and Constraints

### Revision workflow

1. Upload approved past-paper PDFs for a selected unit. Extract the questions, group them by topic, and show how many distinct uploaded papers contain each topic.
2. Record or provide a permitted lecture clip for the same unit. Keep the audio accessible on the phone. After upload, generate a transcript and organise the lecturer's explanations and worked examples into study notes.
3. Open a recurring topic, choose an actual past-paper question, and open a relevant study note from the same unit. Identify the source lecture so the student can check the original explanation. If there is no matching lecture material, show that state.

Topic frequency describes the papers Rin has processed. When there is enough material, the workflow should help students locate a specific explanation with fewer searches across separate notes and recordings.

### Classroom audio sharing

A student near the lecturer can offer a clear, permitted recording to a nearby student whose own recording is harder to hear. The receiving student selects the offered clip, accepts it, and saves it on their phone even when the room has no internet access. The receiving student can then choose to upload the clip for hosted transcription and notes.

The first prototype tests direct transfer of a saved clip between two Android phones. Nearby Connections is a candidate for discovery and file transfer using Bluetooth and Wi-Fi. If the two-phone test works, the broader classroom direction is to let more students request an available recording. Multi-hop relaying and automatic audio quality selection are future design options. [Nearby Connections](https://developers.google.com/nearby/connections/overview)

### Implementation status

| Available today | Work for this scope |
| --- | --- |
| Android records audio, keeps a local copy, submits it for hosted processing, and displays returned notes and transcripts. | Accept a clip received from another phone and let the recipient choose when to send it for processing. |
| The backend accepts papers, extracts and groups questions, and exposes topic frequency and past-paper questions by unit. | Connect paper upload, topic browsing, and past-paper questions to the Android workflow. |
| The backend tags lecture material with topics and can retrieve passages from the student's own lectures. | Connect a past-paper question to a relevant passage in the Android reader. |

Keep the states for saved on device, uploading, processing, and ready visible in the app. Past papers and topic statistics are shared within a unit. Hosted lecture material is private to the account that uploaded it. The prototype adds an explicit local audio transfer between two students. [Android client](android-client/README.md) · [Backend API](python-backend/API.md)

## Phase 1 Presentation

For ACSC 483 / COSC 482, demonstrate one live path from upload to revision. Upload approved past papers from different years and a short permitted lecture recording for the same unit. Show a recurring topic, open one of its past-paper questions, and use Rin to find the lecture passage or worked example that explains it. Show the two-phone transfer if the prototype is ready.

Use the demonstration alongside the proposal, the investigation of the current revision workflow, the functional and non-functional requirements, and the system design. Cover the process flow, interface, and database relationships between units, papers, questions, topics, and lecture material.

## Evaluation

- Interview students if available to learn how they revise with past papers, where they look for explanations, and what happens when a recording is unclear.
- Compare the time and accuracy of finding relevant lecture explanations with students' usual materials and with Rin. Check the retrieved explanations against the source lecture.
- Test whether a saved audio clip transfers between two Android phones with internet access disabled. Compare transcripts from front- and back-of-room recordings of the same passage using the same transcription setup.

## Brand Commitments

The user’s Quiet.md clip is the visual reference: a document library with layered folder previews, adapted to phone navigation.
