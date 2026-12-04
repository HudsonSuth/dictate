"""CLI: python -m dictate [file] [--seconds 4] [--overlap 1] [engine opts]"""

from __future__ import annotations

import argparse
import sys

from .asr import build_engine
from .errors import DictateError
from .session import Dictation


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dictate",
        description="Local transcription/dictation: audio file or mic -> live transcript on stdout.",
    )
    p.add_argument("input", nargs="?", help="audio file; omit for microphone mode")
    p.add_argument("--seconds", type=float, default=4.0, help="window length (default 4)")
    p.add_argument("--overlap", type=float, default=1.0, help="window overlap (default 1)")
    p.add_argument("--device", help="mic device override")
    p.add_argument("--script", help="JSON scripted ASR (offline/tests)")
    p.add_argument("--asr-cmd", help="external local ASR CLI, appended with <wav>; prints transcript on stdout")
    p.add_argument("--engine", choices=["faster-whisper"], help="built-in engine (needs the package)")
    p.add_argument("--model", default="tiny", help="model name for --engine faster-whisper")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        engine = build_engine(args)
    except DictateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.asr_cmd:
        print("notice: --asr-cmd runs an external command; keep it local if audio is private", file=sys.stderr)
    session = Dictation(engine, seconds=args.seconds, overlap=args.overlap)
    try:
        if args.input:
            events = session.run_file(args.input)
            for ev in events:
                prefix = "... " if ev.kind == "partial" else ""
                print(prefix + ev.text)
        else:
            for ev in session.run_mic():
                prefix = "... " if ev.kind == "partial" else ""
                print(prefix + ev.text, flush=True)
    except KeyboardInterrupt:
        return 0
    except DictateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
