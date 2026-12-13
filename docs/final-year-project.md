# Noise-Robust, CPU-Only Transcription for Study Recordings

**BSc Computer Science final-year project proposal**

**Project base** Rin · **Status** Proposed

## Problem and research question

Students use transcripts to find explanations and review material from recordings. Background noise and long pauses can cause a speech recognizer to add words, repeat phrases, or miss quiet speech. This project investigates whether processing the audio before transcription can reduce those errors on a CPU.

**Can a different speech detector reduce extra and repeated words in noisy recordings while preserving quiet speech and keeping processing time practical?**

## Existing work

Rin’s [audio chunker](../python-backend/services/audio/chunking.py) resamples recordings, reduces steady noise, detects speech in 30 ms WebRTC frames, adds 150 ms of padding around retained regions, and packs them into chunks. The project can reuse this pipeline and the benchmark monitoring work.

In the [pilot](transcription-accuracy.md), Whisper base.en had a word error rate of 46.8% on a quiet AMI meeting excerpt and 238.7% on a noisy version of that excerpt. The noisy run repeated a phrase and produced 93 word insertions against a 62-word reference. This single recording motivates the proposed comparison.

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
