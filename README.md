# Rin

Rin is a BSc Computer Science final-year project at Chuka University. Its Android app records lectures and displays the resulting transcripts and study notes. The project’s goal is to help university students find the lecturer’s explanation behind a past-paper question without replaying hours of audio.

## Getting started

For local backend development, prepare `python-backend/.env` with PostgreSQL, MinIO, Better Auth, and Gemini settings. The [backend CI workflow](.github/workflows/backend.yml) shows the required variable names and local endpoints; its throwaway credentials and Gemini placeholder are for tests only. Extract the [Vosk model](https://alphacephei.com/vosk/models) `vosk-model-small-en-us-0.15` into `python-backend/models/`.

```sh
cd python-backend
docker compose --env-file .env up -d --build
```

The API listens on port 8000, with interactive documentation at `/docs`. To install the app or test without a live backend, follow the [Android guide](android-client/README.md).

## Documentation

- [Product scope](PRODUCT.md) — what works today, what is planned, and how to evaluate the revision workflow.
- [Android design](DESIGN.md) — interface design rules.
- [Backend API](python-backend/API.md) — endpoint contracts and the audio processing pipeline.
- [Transcription research proposal](docs/final-year-project.md) — the CPU-only speech detection study and its evaluation plan.
- [Glossary](GLOSSARY.md) — project terms.
- [Paper OCR pilot](docs/paper-ocr-pilot.md) — local OCR for digital PDFs and photographed papers.
- [Paper extraction routing](docs/paper-extraction-routing.md) — per-upload input routing for paper extraction.

## License

The source is visible for evaluation only. Use, copying, modification, and distribution require written permission. See [LICENSE](LICENSE). Third-party datasets and dependencies retain their own licenses.
