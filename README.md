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

This repository is the central hub for:

- Architectural decisions and the reasoning behind them
- Progress logs
- Public roadmaps
- Community discussions

There is no source code in this repository, and none will be published here.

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

_Coming soon._ Progress notes will live in [`devlog/`](devlog/), newest first.

## Roadmap

_Coming soon._ The public roadmap will live in [`ROADMAP.md`](ROADMAP.md).

## Community

Questions, ideas, and feedback are welcome in this repository's Discussions and Issues.

## Repository layout

```
.
├── README.md
├── ROADMAP.md              Public roadmap
├── devlog/                 Progress logs
└── docs/
    ├── architecture/       High-level architecture notes
    └── decisions/          Architecture decision records
```

## License

The code is proprietary. All rights reserved. This repository contains documentation only.
