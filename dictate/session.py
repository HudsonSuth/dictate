"""Dictation session: chunked capture -> per-window ASR -> streaming events."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import capture
from .errors import DictateError
from .textmerge import merge


@dataclass
class Event:
    kind: str  # "partial" | "final"
    text: str


class Dictation:
    def __init__(self, asr, seconds: float = 4.0, overlap: float = 1.0):
        if seconds <= 0 or not (0 <= overlap < seconds):
            raise DictateError(f"need seconds>0 and 0<=overlap<seconds, got {seconds}/{overlap}")
        self.asr = asr
        self.seconds = seconds
        self.overlap = overlap

    def run_file(self, path: str | Path, workdir: Path | None = None) -> list[Event]:
        events: list[Event] = []
        committed = ""
        with tempfile.TemporaryDirectory(prefix="dictate-") as td:
            work = Path(workdir) if workdir else Path(td)
            for start, chunk in capture.file_chunks(path, self.seconds, self.overlap, work):
                try:
                    raw = self.asr.transcribe(str(chunk))
                except DictateError as exc:
                    raise DictateError(f"ASR failed at window {start:.1f}s: {exc}") from exc
                events.append(Event("partial", raw))
                appended = merge(committed, raw)
                if appended:
                    committed = (committed + " " + appended).strip()
                    events.append(Event("final", committed))
        return events

    def run_mic(self, workdir: Path | None = None, max_windows: int | None = None):
        """Generator: record windows from the mic until Ctrl+C / max_windows."""
        committed = ""
        n = 0
        with tempfile.TemporaryDirectory(prefix="dictate-mic-") as td:
            work = Path(workdir) if workdir else Path(td)
            while max_windows is None or n < max_windows:
                chunk = capture.mic_record(self.seconds, work / f"mic_{n}.wav")
                raw = self.asr.transcribe(str(chunk))
                yield Event("partial", raw)
                appended = merge(committed, raw)
                if appended:
                    committed = (committed + " " + appended).strip()
                    yield Event("final", committed)
                n += 1
