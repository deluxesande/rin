# Noise-Robust, CPU-Only Transcription for Study Recordings

**BSc Computer Science final-year project proposal**

**Project base** Rin · **Status** Proposed

## Problem and research question

Students use transcripts to find explanations and review material from recordings. Background noise and long pauses can cause a speech recognizer to add words, repeat phrases, or miss quiet speech. This project investigates whether processing the audio before transcription can reduce those errors on a CPU.

**Can a different speech detector reduce extra and repeated words in noisy recordings while preserving quiet speech and keeping processing time practical?**

## Existing work

The project can reuse Rin’s [WebRTC audio pipeline](../python-backend/API.md#what-the-worker-does-to-a-segment) and [benchmark monitor](../python-backend/tests/BENCHMARK_MONITOR.md). The [pilot](transcription-accuracy.md#first-run) found that Whisper repeated a phrase on one noisy AMI meeting excerpt. That single recording motivates a broader comparison; it does not establish lecture transcription accuracy.

## Objectives

1. Establish a reproducible baseline using Rin’s WebRTC-based chunker and a local Whisper model.
2. Implement a second chunking variant with a lightweight CPU speech detector such as Silero VAD. Reuse Rin’s padding and chunking rules where possible.
3. Compare both variants on public recordings and build a demo showing detected speech segments and the resulting transcripts.

## Public datasets

- [AfriSpeech-Dialog](https://huggingface.co/datasets/intronhealth/afrispeech-dialog) provides conversational audio with reference transcripts, including recordings from Kenya.
- [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/download/) provides meeting audio and manual annotations for testing across additional speakers and recording conditions.

The datasets support conclusions about conversational and meeting audio. Rin is the study-recording application for the demo. Evaluating lecture transcription accuracy would require a public lecture dataset with suitable reference transcripts.

## Evaluation method

1. Select recordings from both datasets. Split by original recording before tuning so excerpts from the same conversation stay together.
2. Run both variants on the same audio with the same Whisper model, decoding settings, CPU budget, and transcript normalization. Record the dataset split and settings so the runs can be repeated.
3. Report word error rate, insertions, deletions, substitutions, and processing time per minute of audio. Inspect the worst cases of repetition and errors on quiet speech.
4. Compare the variants on held-out recordings. Report whether any reduction in insertions comes with more deletions or longer processing times.

## Planned deliverables

- A CPU-only prototype that can switch between the two speech detectors.
- A reproducible benchmark, a public-data manifest, and a results table.
- A short demo, written report, and presentation explaining the measured trade-offs.
