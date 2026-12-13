# Rin

Rin is an Android study app for university exam preparation. It helps a student move from a past-paper question to the lecturer's explanation of how to answer it, using only material from the same unit.

## The problem

Students revise from past papers, but the explanation behind a question sits somewhere else: in lecture recordings, handwritten notes, or a classmate's files. Finding the one worked example that explains a binary search question can mean replaying hours of audio. Recordings made from the back of a hall are often too quiet or noisy to follow, so the explanation may not be usable even once found.

Rin brings these pieces together. It reads past papers, records and transcribes lectures, and links the two through shared topics.

## What Rin does

**Past-paper analysis.** Approved past-paper PDFs are uploaded per unit. Rin extracts the questions, groups them by topic, and shows how many distinct papers contain each topic, so students can see what recurs.

**Lecture recording and notes.** The Android app records lectures as mono AAC audio and stores them on the phone first, so recording works offline. Recordings are then uploaded for transcription. Rin produces a plain transcript and a structured study note that keeps the lecturer's explanations and worked examples. Very short recordings return the spoken words as the note instead of generated text.

**Question-to-lecture search.** From a recurring topic, a student opens a real past-paper question and finds a relevant passage from their own lectures in the same unit, with the source lecture identified so the original explanation can be checked. If no lecture matches, the app says so.

**Classroom audio sharing (prototype).** A student near the lecturer can offer a clear recording to a nearby student over a direct phone-to-phone link, without internet access. The receiver can save it and choose to upload it for transcription.

**Noise-robust, CPU-only transcription.** Audio is cleaned before transcription (high-pass filtering, steady-noise reduction, speech detection, level normalisation) and transcribed offline with Vosk on CPU. No GPU or paid speech API is needed, so the hosted workers stay cheap to run.

## How it works

```
Android app ──► FastAPI ──► PostgreSQL + pgvector
    │              │
    │              └──► job queue ──► workers: clean ► chunk ► transcribe ► notes / topics
    │
    └──► S3-compatible object storage (MinIO), direct presigned upload
```

1. The app records audio and keeps a local copy.
2. It asks the API to register a transcript segment, then uploads the file straight to object storage with a presigned form. Audio never passes through the API.
3. The API queues the segment. A worker downloads it, cleans it, cuts it into speech chunks, transcribes each chunk with Vosk, and stores the text and Opus-encoded chunks.
4. Past-paper and lecture workers extract questions, tag topics, and create embeddings for retrieval.
5. The app shows processing state (saved on device, uploading, processing, ready) and renders the finished notes and transcript.

Past papers and topic statistics are shared within a unit. Lecture recordings, transcripts, and notes are private to the account that uploaded them.

## Tech stack

| Layer | Technology |
| --- | --- |
| Android app | Kotlin and Jetpack Compose |
| Backend API | Python and FastAPI |
| Workers | Python workers for audio, text, and paper jobs |
| Transcription | Vosk, offline, CPU only |
| Database | PostgreSQL with pgvector, managed with Alembic migrations |
| File storage | MinIO (S3-compatible) with presigned uploads and downloads |
| Authentication | Better Auth service (Bun/TypeScript), JWT verified by the API |
| Local audio transfer | Android Nearby Connections (prototype) |
| Delivery | Docker Compose for local and hosted stacks, GitHub Actions for CI and image publishing |

## Repository layout

| Path | Contents |
| --- | --- |
| `android-client/` | The Android app. |
| `python-backend/` | FastAPI service, workers, database models and migrations, and the Compose stack. |
| `python-backend/auth-service/` | Better Auth service that issues the tokens the API verifies. |
| `PRODUCT.md` | Users, purpose, capabilities, and evaluation plan. |
| `DESIGN.md` | Android interface design rules. |
| `GLOSSARY.md` | Terms used across the project. |

## Getting started

Run the backend (Postgres, MinIO, API, workers):

```sh
cd python-backend
docker compose --env-file .env up -d --build
```

The API listens on port 8000 and interactive docs are at `/docs`. The Vosk model must be downloaded into `python-backend/models/`.

Build the Android app (JDK 17+, Android SDK platform 37):

```sh
cd android-client
./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

Backend checks run with `sh tests/run_all.sh` from `python-backend/`. Android emulator and physical-phone setup are covered in the Android README.

## Documentation

- Android setup, recording workflow, and limits. [Android README](android-client/README.md)
- Android interface design. [Design guide](DESIGN.md)
- Backend endpoints and processing behaviour. [API reference](python-backend/API.md)
- Product purpose, users, and evaluation. [Product](PRODUCT.md)
- Terms used in the project. [Glossary](GLOSSARY.md)
- Final-year project proposal. [Proposal](docs/final-year-project.md)
- Initial transcription results. [Accuracy pilot](docs/transcription-accuracy.md)

## Final-year project

Rin is a BSc Computer Science final-year project at Chuka University. The project uses Rin's audio pipeline to investigate noise-robust, CPU-only transcription for study recordings.

Background noise and long pauses can make a speech recognizer insert or repeat words, while aggressive speech detection can drop quiet speech. The project will compare Rin's WebRTC voice activity detector with a lightweight alternative such as Silero VAD. Both variants will use the same local Whisper model and CPU budget.

The [transcription pilot](docs/transcription-accuracy.md) found 46.8% word error rate on a quiet AMI meeting excerpt and 238.7% on a noisy version of the same excerpt. The noisy run inserted 93 words against a 62-word reference. The proposed benchmark will test whether changing the detector reduces insertions across held-out recordings while preserving quiet speech and keeping processing time practical.

The [audio chunker](python-backend/services/audio/chunking.py) handles noise reduction and speech segmentation. The current application uses local Vosk transcription; the Whisper-based detector comparison is planned. The research question, datasets, evaluation method, and deliverables are in the [project proposal](docs/final-year-project.md).

## License

The source is visible for evaluation only. Use, copying, modification, and distribution require written permission. See [LICENSE](LICENSE). Third-party datasets and dependencies retain their own licenses.
