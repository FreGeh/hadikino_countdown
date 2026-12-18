"""Generate an MP4 from the command line."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from configuration import settings
from rendering import render
from sources import download


def main():
    parser = argparse.ArgumentParser(description="HaDiKino Countdown Generator")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="Local video or image")
    source.add_argument("--youtube", help="YouTube video URL")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--config", type=Path, help="JSON settings overriding defaults.json")
    parser.add_argument("--duration", type=float, help="Countdown duration in seconds")
    args = parser.parse_args()
    try:
        overrides = json.loads(args.config.read_text(encoding="utf-8")) if args.config else {}
        if args.duration is not None and isinstance(overrides, dict):
            overrides["duration"] = args.duration
        cfg = settings(overrides)
        with TemporaryDirectory(prefix="hadikino-source-") as directory:
            path = download(args.youtube, Path(directory)) if args.youtube else args.input
            render(path, args.output, cfg, lambda value: print(f"\rRendering {value:3.0f}%", end="", flush=True))
        print(f"\nSaved {args.output}")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"\nError: {exc}\n")


if __name__ == "__main__":
    main()
