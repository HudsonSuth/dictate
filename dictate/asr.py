"""Pluggable local ASR engines. All run on-device unless the user points
--asr-cmd at a networked tool (the CLI prints a notice in that case)."""

from __future__ import annotations

import json
import shlex
import subprocess
from pathlib import Path
from typing import Protocol

from .errors import DictateError


class ASREngine(Protocol):
    name: str

    def transcribe(self, wav_path: str) -> str: ...


class CommandASR:
    """cmd + [wav_path]; stdout is the transcript (whisper-cli style)."""

    name = "cmd-asr"

    def __init__(self, cmd: list[str]):
        self.cmd = cmd

    def transcribe(self, wav_path: str) -> str:
        proc = subprocess.run(self.cmd + [wav_path], capture_output=True, text=True)
        if proc.returncode != 0:
            raise DictateError(f"ASR command failed: {' '.join(self.cmd)}\n{(proc.stderr or '')[-500:]}")
        return proc.stdout.strip()


class FasterWhisperASR:
    """Local faster-whisper, only if the package is installed."""

    name = "faster-whisper"

    def __init__(self, model: str = "tiny"):
        try:
            from faster_whisper import WhisperModel  # type: ignore
        except ImportError as exc:
            raise DictateError(
                "faster-whisper is not installed; use --asr-cmd or --script instead"
            ) from exc
        self.model = WhisperModel(model, device="auto", compute_type="auto")

    def transcribe(self, wav_path: str) -> str:
        segments, _ = self.model.transcribe(wav_path)
        return " ".join(s.text.strip() for s in segments).strip()


class ScriptedASR:
    """JSON {"texts": [...]} consumed in window order; exhausted -> ""."""

    name = "scripted-asr"

    def __init__(self, script: dict):
        self.texts = list(script.get("texts", []))
        self.calls = 0

    @classmethod
    def from_file(cls, path: str | Path) -> "ScriptedASR":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def transcribe(self, wav_path: str) -> str:
        if self.calls >= len(self.texts):
            return ""
        text = self.texts[self.calls]
        self.calls += 1
        if text is None:
            raise DictateError(f"scripted engine failure at call {self.calls}")
        return text


def build_engine(args) -> ASREngine:
    if args.script:
        return ScriptedASR.from_file(args.script)
    if args.asr_cmd:
        return CommandASR(shlex.split(args.asr_cmd))
    if getattr(args, "engine", None) == "faster-whisper":
        return FasterWhisperASR(getattr(args, "model", "tiny"))
    raise DictateError("no ASR engine: use --script, --asr-cmd, or --engine faster-whisper")
