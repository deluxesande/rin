# Rin

> Internal code name: Bright Star

Rin is an AI tool for university students that helps them study while they code. It looks at past exam papers and flags the topics and question patterns that tend to repeat or seem likely to be tested, so students know where to spend their time.

Rin is a study companion. It is not an exam-time tool, and it is meant to support preparation, not to be used during an exam.

## What Rin does

- Reads past exam papers.
- Flags topics that tend to repeat.
- Flags question patterns that repeat or seem likely to be tested.
- Fits into the way students already work: studying while they code.

## Closed source, built in public

The Rin codebase is proprietary and closed source. The journey is built in public.

This repository is private and holds the work in progress:

- `python-backend/`: the Python (FastAPI) backend service
- `android-client/`: the Kotlin mobile proof of concept (just started)

Architectural decisions, progress logs, and the roadmap will be shared publicly as they are ready.

## Tech stack

A high-level view of the documented stack:

| Layer | Technology |
| --- | --- |
| Web frontend | SvelteKit (TypeScript) |
| Backend | Python (FastAPI), a separate service for AI logic |
| Database | Postgres with pgvector, for past papers and student memory |

Still exploring (nothing is committed yet):

- A mobile proof of concept using Kotlin
- Offline audio processing using Vosk

## Development log

_Coming soon._

## Roadmap

_Coming soon._

## Community

_Coming soon._ Community discussions will open once there is a public place for them.

## Repository layout

```
.
├── README.md
├── python-backend/     FastAPI backend service
└── android-client/     Kotlin mobile proof of concept
```

## License

The code is proprietary. All rights reserved.
