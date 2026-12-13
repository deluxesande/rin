# Product

<!-- impeccable:product-schema 1 -->

## Platform

android

## Stack

Kotlin and Jetpack Compose for the Android client, with a FastAPI backend and PostgreSQL with pgvector. Hosted workers process uploaded papers and lecture audio. [Backend API](python-backend/API.md)

## Users

University students revising from past exam papers and lecture material. The first demonstration and evaluation use one sample university unit with approved materials from different exam years and a permitted lecture recording.

## Product Purpose

For a binary search question, a student may need to search several sets of notes or replay lectures to find the worked example that explains which half to discard. A recording made at the back of the room may also make that explanation hard to hear.

A survey of 50 Chuka University computer science students found that exam and assignment preparation were their main reasons for seeking information. The project will investigate how students find the lecture explanations they need during revision. [Tuei and Kiruki, 2017](https://repository.chuka.ac.ke/items/c2cace62-0c7a-4789-8b24-13406665d0df)

## Capabilities and Constraints

### Revision workflow

| Available today | Planned Android work |
| --- | --- |
| [Android](android-client/README.md) records lectures, keeps local audio, and displays processed notes and transcripts. | — |
| The [backend](python-backend/API.md#past-papers-and-topics) extracts questions from uploaded PDFs, groups them by topic, and counts the distinct papers containing each topic. | Add paper upload, topic browsing, and past-paper questions to the app. |
| The [backend](python-backend/API.md#post-ask) can retrieve passages from the student's lecture material for a question. | From a selected past-paper question, find a passage from that unit. Name the source lecture and show when nothing matches. |

### Classroom audio sharing

In the proposed prototype, a student near the lecturer offers a clear, permitted recording to a nearby student whose own recording is harder to hear. The receiving student selects the offered clip, accepts it, and saves it on their phone even when the room has no internet access. The receiving student can then choose to upload the clip for hosted transcription and notes.

The first prototype tests direct transfer of a saved clip between two Android phones. Nearby Connections is a candidate for discovery and file transfer using Bluetooth and Wi-Fi. If the two-phone test works, the broader classroom direction is to let more students request an available recording. Multi-hop relaying and automatic audio quality selection are future design options. [Nearby Connections](https://developers.google.com/nearby/connections/overview)

## Phase 1 Presentation

For ACSC 483 / COSC 482, demonstrate the revision workflow above end to end. Include the two-phone transfer if the prototype is ready.

Use the demonstration alongside the proposal, the investigation of the current revision workflow, the functional and non-functional requirements, and the system design. Cover the process flow, interface, and database relationships between units, papers, questions, topics, and lecture material.

## Evaluation

- Interview students if available to learn how they revise with past papers, where they look for explanations, and what happens when a recording is unclear.
- Compare the time and accuracy of finding relevant lecture explanations with students' usual materials and with Rin. Check the retrieved explanations against the source lecture.
- Test whether a saved audio clip transfers between two Android phones with internet access disabled. Compare transcripts from front- and back-of-room recordings of the same passage using the same transcription setup.

## Brand Commitments

The user’s Quiet.md clip is the visual reference: a document library with layered folder previews, adapted to phone navigation.
