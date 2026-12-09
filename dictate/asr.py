"""Pluggable local ASR engines. All run on-device unless the user points
--asr-cmd at a networked tool (the CLI prints a notice in that case)."""

from __future__ import annotations

import importlib.util
import json
import shlex
import subprocess
import sys
import types
from pathlib import Path
from typing import Protocol

from .capture import load_wav_float32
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


def _allow_faster_whisper_without_pyav() -> None:
    """Let faster-whisper import when PyAV is not installed.

    faster-whisper imports PyAV at import time. PyAV wheels bundle FFmpeg
    libraries under the LGPL or the GPL, so the downloadable app does not
    ship PyAV. An empty ``av`` module satisfies that import. Transcription
    is given PCM samples and does not decode with PyAV.

    The faster-whisper import stays inside the engine constructor: the
    package is optional, and the stub has to be installed first.
    """
    if importlib.util.find_spec("av") is not None or "av" in sys.modules:
        return
    sys.modules["av"] = types.ModuleType("av")


class FasterWhisperASR:
    """Local faster-whisper, only if the package is installed."""

    name = "faster-whisper"

    def __init__(self, model: str = "tiny"):
        _allow_faster_whisper_without_pyav()
        try:
            from faster_whisper import WhisperModel  # type: ignore
        except ImportError as exc:
            raise DictateError(
                "faster-whisper is not installed; use --asr-cmd or --script instead"
            ) from exc
        self.model = WhisperModel(model, device="auto", compute_type="auto")

    def transcribe(self, wav_path: str) -> str:
        audio = load_wav_float32(wav_path)
        segments, _info = self.model.transcribe(audio)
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
