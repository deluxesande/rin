"""Preserve completed strategy screening measurements and comparisons without transcript text."""

import json
from pathlib import Path

SOURCE = Path(".benchmark-data/strategy")
DESTINATION = Path("tests/audio/results/strategy")


def main():
    DESTINATION.mkdir(parents=True, exist_ok=True)
    reports = {}
    for source in sorted(SOURCE.glob("*.json")):
        report = json.loads(source.read_text())
        if "cases" in report and not report.get("complete"):
            continue
        (DESTINATION / source.name).write_text(json.dumps(report, indent=2) + "\n")
        reports[source.stem] = report
    if "vosk-whole30" not in reports:
        raise ValueError("A completed Vosk control is required")
    baseline = {case["audio"]: case for case in reports["vosk-whole30"]["cases"]}
    comparisons = {}
    for name, report in reports.items():
        if "cases" not in report or name == "vosk-whole30":
            continue
        rows = []
        for case in report["cases"]:
            control = baseline[case["audio"]]
            run, original = case["runs"][0], control["runs"][0]
            rows.append({"audio": case["audio"],
                "speedup": round(control["median_seconds"] / case["median_seconds"], 3),
                "wer_delta_percentage_points": round(100 * (run["word_error_rate"] - original["word_error_rate"]), 3),
                "post_recording_wait_seconds_one_worker": run["queue_replays"][0]["post_recording_wait_seconds"],
                "failed_transcripts": run["failed_transcripts"]})
        comparisons[name] = rows
    summary = {"acceptance_claimed": False, "production_backend": "vosk",
        "limitations": ["Single-run screening on a shared host, not a controlled repeated acceptance test",
            "Queue arrival times are simulated; network/database/actual client behavior is excluded",
            "Multi-worker replay assumes no CPU contention; it is not measured two-worker throughput",
            "Vosk is preloaded; Whisper CLI startup and temporary WAV export are included",
            "Recognition-window experiments compare aggregate text only, not per-chunk timestamp alignment"],
        "comparisons": comparisons}
    (DESTINATION / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
