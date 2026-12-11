import json
import random
import tempfile
from pathlib import Path
from zipfile import ZipFile

from pydub.generators import WhiteNoise

from tests.audio import benchmark, prepare_ami
from tests.audio.benchmark_decoder import decoder_config
from tests.audio.summarize_experiments import compare

assert benchmark.word_error_rate("Hello, WORLD!", "hello world") == 0
assert benchmark.word_error_rate("hello world", "hello") == 0.5
assert benchmark.word_error_rate("one two three", "one four three") == 1 / 3
try:
    benchmark.word_error_rate("", "anything")
    raise AssertionError("empty reference accepted")
except ValueError:
    pass

# Check the fast exact scorer against the ordinary dynamic-programming recurrence.
rng = random.Random(42)
for _ in range(300):
    expected = rng.choices(["one", "two", "three", "four"], k=rng.randint(1, 35))
    actual = rng.choices(["one", "two", "three", "four"], k=rng.randint(0, 35))
    previous = list(range(len(actual) + 1))
    for i, word in enumerate(expected, 1):
        current = [i]
        for j, candidate in enumerate(actual, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (word != candidate)))
        previous = current
    assert benchmark.word_error_rate(" ".join(expected), " ".join(actual)) == previous[-1] / len(expected)

control = {"cases": [{"audio": "fixture.m4a", "median_seconds": 100,
    "runs": [{"word_error_rate": 0.4, "failed_transcripts": 0}]}]}
candidate = {"cases": [{"audio": "fixture.m4a", "median_seconds": 45,
    "runs": [{"word_error_rate": 0.4, "failed_transcripts": 0}]}]}
assert compare(control, candidate)[0]["passes_screening"]
candidate["cases"][0]["runs"][0]["word_error_rate"] = 0.41
assert not compare(control, candidate)[0]["passes_screening"]
candidate["cases"][0]["runs"][0]["word_error_rate"] = 0.4
candidate["cases"][0]["runs"][0]["failed_transcripts"] = 1
assert not compare(control, candidate)[0]["passes_screening"]

config = decoder_config("--beam=10.0\n--max-active=3000\n--min-active=200\n", 8.0, 2000)
assert config.count("--beam=") == config.count("--max-active=") == 1
assert "--beam=8.0" in config and "--max-active=2000" in config and "--min-active=200" in config

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    audio = folder / "sample.wav"
    WhiteNoise(16_000).to_audio_segment(duration=1100, volume=-10).export(audio, format="wav")
    (folder / "reference.txt").write_text("test words\n")
    manifest = folder / "cases.json"
    manifest.write_text(json.dumps([{"audio": "sample.wav", "reference": "reference.txt"}]))
    assert benchmark.load_cases(manifest) == [(audio, "test words")]

    annotations = folder / "words.zip"
    with ZipFile(annotations, "w") as archive:
        for speaker in "ABCD":
            words = '<w starttime="1" endtime="1.2">hello</w>' if speaker == "A" else ''
            words += '<w starttime="2" endtime="2.1" punc="true">.</w>'
            archive.writestr(f"words/TEST.{speaker}.words.xml", f"<root>{words}</root>")
    with ZipFile(annotations) as archive:
        assert prepare_ami.words_for_meeting(archive, "TEST", 2) == "hello\n"
        assert prepare_ami.words_for_meeting(archive, "TEST", 1) == "\n"

    original = benchmark.transcribe_all
    benchmark.transcribe_all = lambda chunks: ["test words"] * len(chunks)
    try:
        result = benchmark.measure(audio, "test words")
    finally:
        benchmark.transcribe_all = original
    assert result["duration_ms"] >= 1000
    assert result["chunks"] > 0
    assert result["failed_transcripts"] == 0
    assert result["word_error_rate"] == 0
    assert len(result["ffmpeg_pass_seconds"]) == 2
    assert result["total_seconds"] >= result["chunk_seconds"]
    assert result["cpu_cores_used"] >= 0
print("ok")
