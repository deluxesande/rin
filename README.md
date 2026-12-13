# Rin

**BSc Computer Science final-year project proposal**

Rin is a study companion for university students. This project uses its audio pipeline to investigate noise-robust, CPU-only transcription for study recordings.

Background noise and long pauses can make a speech recognizer insert or repeat words, while aggressive speech detection can drop quiet speech. The project will compare Rin’s WebRTC voice activity detector with a lightweight alternative such as Silero VAD. Both variants will use the same local Whisper model and CPU budget.

The [transcription pilot](docs/transcription-accuracy.md) found 46.8% word error rate on a quiet AMI meeting excerpt and 238.7% on a noisy version of the same excerpt. The noisy run inserted 93 words against a 62-word reference. The proposed benchmark will test whether changing the detector reduces insertions across held-out recordings while preserving quiet speech and keeping processing time practical.

## Project documentation

- [Final-year project proposal](docs/final-year-project.md) covers the research question, datasets, evaluation method, and deliverables.
- [Transcription accuracy pilot](docs/transcription-accuracy.md) records the initial Vosk and Whisper comparison.
- [Backend API](python-backend/API.md) and [glossary](GLOSSARY.md) document the existing Rin application.

The [audio chunker](python-backend/services/audio/chunking.py) in the FastAPI backend handles noise reduction and speech segmentation. The current application uses local Vosk transcription. The Whisper-based detector comparison is planned.

## Rights

All rights reserved for Rin’s code. Third-party datasets and dependencies retain their own licenses.
