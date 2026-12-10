# Rin

> Internal code name: Bright Star

Rin is an Android study app for university exam preparation. Its goal is to help students find the lecture explanation behind a past exam question by bringing past papers, recurring topics, and the lecturer's worked examples together within the same unit.

## Project scope

- Analyse approved past papers by unit and show which topics appeared across the uploaded papers.
- Turn permitted lecture recordings into study notes that preserve explanations and worked examples.
- Let students open a past-paper question and find a relevant lecture note from the same unit.
- Prototype local audio sharing so a student near the lecturer can send a clearer recording directly to another Android phone.

The product document covers what is implemented, what still needs integration, and the Phase 1 presentation. [Full project scope](PRODUCT.md)

## Tech stack

| Layer | Technology |
| --- | --- |
| Android app | Kotlin and Jetpack Compose |
| Backend | Python and FastAPI, with workers for papers, transcription, and notes |
| Database | PostgreSQL with pgvector |

The Android recorder saves audio locally first. Rin's hosted workers use Vosk to transcribe uploaded segments.

## Documentation

- Android setup and recording workflow. [Android README](android-client/README.md)
- Android interface design. [Design guide](DESIGN.md)
- Backend endpoints and processing behaviour. [API reference](python-backend/API.md)
- Terms used in the project. [Glossary](GLOSSARY.md)

## License

The code is proprietary. All rights reserved.
