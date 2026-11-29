"""Prepare reproducible AMI/MUSAN fixtures from locally downloaded source files.

Run from python-backend: uv run python -m tests.audio.prepare_ami
"""

import hashlib
import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile


DATA = Path(".benchmark-data")
SOURCES = {
    "ES2004a": DATA / "ami/ES2004a.Mix-Headset.wav",
    "ES2004b": DATA / "ami/ES2004b.Mix-Headset.wav",
}
ANNOTATIONS = DATA / "ami/ami_public_manual_1.6.2.zip"
NOISE = DATA / "musan/noise-free-sound-0842.wav"
# The near-limit case stays below 1800 s even after AAC encoder padding.
CASES = [("quiet-10m", "ES2004a", 600, False),
         ("noisy-10m", "ES2004a", 600, True),
         ("noisy-30m", "ES2004b", 1790, True)]


def words_for_meeting(archive: ZipFile, meeting: str, end_seconds: int) -> str:
    words: list[tuple[float, str]] = []
    for speaker in "ABCD":
        name = f"words/{meeting}.{speaker}.words.xml"
        root = ET.fromstring(archive.read(name))
        for element in root:
            if element.tag != "w" or element.get("punc") == "true" or not element.text:
                continue
            start = float(element.attrib["starttime"])
            if 0 <= start < end_seconds:
                words.append((start, element.text.strip()))
    words.sort(key=lambda item: item[0])  # stable order for overlapping speakers
    return " ".join(text for _, text in words) + "\n"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    for path in [*SOURCES.values(), ANNOTATIONS, NOISE]:
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Missing source: {path} (see tests/audio/BENCHMARK.md)")
    DATA.mkdir(exist_ok=True)
    manifest = []
    with ZipFile(ANNOTATIONS) as archive:
        for name, meeting, seconds, noisy in CASES:
            dest = DATA / f"{name}.m4a"
            source = SOURCES[meeting]
            command = ["ffmpeg", "-v", "error", "-y", "-i", str(source)]
            if noisy:
                command += ["-stream_loop", "-1", "-i", str(NOISE),
                            "-filter_complex", "[0:a][1:a]amix=inputs=2:duration=first:weights=1 0.01"]
            command += ["-t", str(seconds), "-ac", "1", "-ar", "16000", "-c:a", "aac", "-b:a", "64k", str(dest)]
            subprocess.run(command, check=True, timeout=600)
            reference = DATA / f"{meeting}-{seconds}s.txt"
            reference.write_text(words_for_meeting(archive, meeting, seconds), encoding="utf-8")
            manifest.append({"audio": dest.name, "reference": reference.name})
            print(f"Prepared {dest} ({seconds} s)")

    (DATA / "cases.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    provenance = {"ami_license": "CC BY 4.0", "musan_license": "CC BY 4.0; selected FreeSound recording: public domain",
                  "noise_mix": "amix weights=1 0.01, noise looped", "source_sha256": {
                      str(path.relative_to(DATA)): sha256(path) for path in [*SOURCES.values(), ANNOTATIONS, NOISE]}}
    (DATA / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    print(f"Manifest: {DATA / 'cases.json'}")


if __name__ == "__main__":
    main()
