#!/bin/sh
# Local experiment tooling only; does not change backend dependencies or installed models.
set -eu
mkdir -p .benchmark-data/whisper
cd .benchmark-data/whisper
uv venv tools
uv pip install --python tools/bin/python cmake==4.4.5
curl -sSL --fail --retry 2 --max-time 600 \
    https://codeload.github.com/ggml-org/whisper.cpp/tar.gz/refs/tags/v1.9.6 -o v1.9.6.tar.gz
printf '%s\n' '7ab15dc88022d2425ad94dcffd8abbf1b6d7018089b4e48d6b40780738e0b445  v1.9.6.tar.gz' | sha256sum -c -
tar -xzf v1.9.6.tar.gz
tools/bin/cmake -S whisper.cpp-1.9.6 -B build -DCMAKE_BUILD_TYPE=Release \
    -DGGML_NATIVE=OFF -DGGML_OPENMP=OFF -DWHISPER_BUILD_TESTS=OFF -DWHISPER_CURL=OFF
tools/bin/cmake --build build -j2 --target whisper-cli
for model in tiny.en base.en; do
    curl -sSL --fail --retry 2 --max-time 1800 \
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-${model}-q5_1.bin" \
        -o "ggml-${model}-q5_1.bin"
done
# Hashes verified against LFS object IDs at the pinned Hugging Face revision.
printf '%s\n' \
    'c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b  ggml-tiny.en-q5_1.bin' \
    '4baf70dd0d7c4247ba2b81fafd9c01005ac77c2f9ef064e00dcf195d0e2fdd2f  ggml-base.en-q5_1.bin' | sha256sum -c -
