"""Benchmark a narrower Vosk decoder using a temporary model config; never edits the real model."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

import settings
from services.ai import transcription
from tests.audio import benchmark


def decoder_config(config: str, beam: float, max_active: int) -> str:
    lines = [line for line in config.splitlines()
        if not line.startswith(("--beam=", "--max-active="))]
    return "\n".join(lines + [f"--beam={beam}", f"--max-active={max_active}"]) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--beam", type=float, required=True)
    parser.add_argument("--max-active", type=int, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 0 < args.beam <= 10 or not 200 <= args.max_active <= 3000:
        parser.error("beam must be in (0, 10] and max-active in [200, 3000]")
    source = (settings.MODEL_DIR / settings.VOSK_MODEL).resolve()
    original_dir, original_name = settings.MODEL_DIR, settings.VOSK_MODEL
    original_argv = sys.argv
    with tempfile.TemporaryDirectory() as tmp:
        model = Path(tmp) / "model"
        model.mkdir()
        for item in source.iterdir():
            if item.name != "conf":
                (model / item.name).symlink_to(item, target_is_directory=item.is_dir())
        (model / "conf").mkdir()
        for item in (source / "conf").iterdir():
            target = model / "conf" / item.name
            if item.name == "model.conf":
                target.write_text(decoder_config(item.read_text(), args.beam, args.max_active))
            else:
                target.symlink_to(item, target_is_directory=item.is_dir())
        try:
            settings.MODEL_DIR, settings.VOSK_MODEL = Path(tmp), "model"
            transcription.model.cache_clear()
            sys.argv = [__file__, "--manifest", str(args.manifest), "--runs", str(args.runs),
                "--output", str(args.output)]
            benchmark.main(label=f"Vosk decoder · beam {args.beam:g} · max active {args.max_active}")
            report = json.loads(args.output.read_text())
            report["decoder"] = {"beam": args.beam, "max_active": args.max_active,
                "source_model": source.name, "experimental": True}
            args.output.write_text(json.dumps(report, indent=2) + "\n")
        finally:
            transcription.model.cache_clear()
            settings.MODEL_DIR, settings.VOSK_MODEL = original_dir, original_name
            sys.argv = original_argv


if __name__ == "__main__":
    main()
