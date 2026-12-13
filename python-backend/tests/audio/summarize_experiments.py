"""Preserve benchmark measurements without local paths or transcript text."""

import json
from pathlib import Path

DATA = Path(".benchmark-data")
OUTPUT = Path("tests/audio/results")


def compare(control: dict, candidate: dict) -> list[dict]:
    baseline = {Path(case["audio"]).name: case for case in control["cases"]}
    if set(baseline) != {Path(case["audio"]).name for case in candidate["cases"]}:
        raise ValueError("Decoder comparison needs identical audio cases")
    results = []
    for case in candidate["cases"]:
        name = Path(case["audio"]).name
        original = baseline[name]
        worst_wer = max(run["word_error_rate"] for run in original["runs"])
        quality = all(run["failed_transcripts"] == 0 and run["word_error_rate"] <= worst_wer
            for run in case["runs"])
        speedup = original["median_seconds"] / case["median_seconds"]
        results.append({"audio": name, "speedup": round(speedup, 3),
            "control_wer_range": [min(run["word_error_rate"] for run in original["runs"]), worst_wer],
            "candidate_wer_range": [min(run["word_error_rate"] for run in case["runs"]),
                max(run["word_error_rate"] for run in case["runs"])],
            "passes_screening": quality and speedup >= 2})
    return results


def main():
    OUTPUT.mkdir(exist_ok=True)
    reports = {}
    names = ["baseline-2physical-4g", "mixed-queue", "split-queue", "decoder-control",
        "decoder-beam8", "decoder-beam6", "experiment-environment"]
    for name in names:
        source = DATA / f"{name}.json"
        if not source.is_file():
            continue
        report = json.loads(source.read_text())
        for case in report.get("cases", []):
            case["audio"] = Path(case["audio"]).name
        (OUTPUT / source.name).write_text(json.dumps(report, indent=2) + "\n")
        reports[name] = report
    peak = DATA / "baseline-2physical-4g.peak-bytes"
    events = DATA / "baseline-2physical-4g.memory-events"
    if peak.is_file() and events.is_file():
        resources = {"cpu_affinity": [0, 2], "memory_max_bytes": 4 * 1024 ** 3,
            "swap_max_bytes": 0, "peak_bytes": int(peak.read_text()),
            "memory_events": dict(line.split() for line in events.read_text().splitlines())}
        (OUTPUT / "baseline-resources.json").write_text(json.dumps(resources, indent=2) + "\n")
    summary = {"production_changed": False, "screening_only": True,
        "limitations": ["Shared host; CPU affinity and memory caps do not isolate other host load",
            "Paper/notes Gemini calls are stubbed; timings do not measure real cloud latency",
            "Decoder screening covers 10-minute fixtures; listening and long-case validation still required"],
        "decoder_comparisons": {}}
    if "decoder-control" in reports:
        for name in ["decoder-beam8", "decoder-beam6"]:
            if name in reports:
                summary["decoder_comparisons"][name] = compare(reports["decoder-control"], reports[name])
    (OUTPUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
