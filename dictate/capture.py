"""Audio capture: file chunking (16 kHz mono windows with overlap) and
microphone recording via sounddevice-if-present else ffmpeg platform input."""

from __future__ import annotations

import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

from .errors import DictateError

SR = 16000


def resample_int16(data: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    """Linear resample of mono int16 PCM.

    Used only when ffmpeg is not on PATH. The ffmpeg command path is unchanged
    when ffmpeg is available. Common ffmpeg builds are LGPL or GPL, so the
    downloadable app does not ship ffmpeg.
    """
    if src_sr <= 0 or dst_sr <= 0:
        raise DictateError(f"invalid sample rate {src_sr} -> {dst_sr}")
    samples = np.asarray(data, dtype=np.float64).reshape(-1)
    if src_sr == dst_sr:
        return samples.astype(np.int16)
    if samples.size == 0:
        return np.zeros(0, dtype=np.int16)
    n_out = int(round(samples.size * dst_sr / src_sr))
    if n_out <= 0:
        return np.zeros(0, dtype=np.int16)
    if samples.size == 1:
        value = int(np.clip(round(float(samples[0])), -32768, 32767))
        return np.full(n_out, value, dtype=np.int16)
    src_x = np.linspace(0.0, 1.0, num=int(samples.size), endpoint=False)
    dst_x = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    out = np.interp(dst_x, src_x, samples)
    return np.clip(np.rint(out), -32768, 32767).astype(np.int16)


def read_wav_mono(path: Path, sr: int = SR) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        ch, sw, fs = w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(w.getnframes())
    if sw != 2:
        raise DictateError(f"expected 16-bit wav: {path}")
    data = np.frombuffer(raw, dtype=np.int16)
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1).astype(np.int16)
    if fs != sr:
        if shutil.which("ffmpeg"):
            tmp = path.parent / f".{path.stem}.{sr}.wav"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(path), "-ac", "1",
                 "-ar", str(sr), "-acodec", "pcm_s16le", str(tmp)],
                check=True, capture_output=True,
            )
            data = read_wav_mono(tmp, sr)
            tmp.unlink(missing_ok=True)
        else:
            data = resample_int16(data, fs, sr)
    return data


def load_wav_float32(path: str | Path, sr: int = SR) -> np.ndarray:
    """16 kHz mono float32 in [-1, 1].

    This is the scale faster-whisper uses after decoding. Passing samples
    avoids PyAV, whose wheels bundle FFmpeg under the LGPL or the GPL.
    """
    data = read_wav_mono(Path(path), sr)
    return data.astype(np.float32) / np.float32(32768.0)


def write_wav(path: Path, samples: np.ndarray, sr: int = SR) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(np.asarray(samples, dtype=np.int16).tobytes())
    return path


def file_chunks(path: str | Path, seconds: float, overlap: float, workdir: Path) -> list[tuple[float, Path]]:
    """Slice a file into overlapping windows; returns [(start_sec, wav)]."""
    if seconds <= 0 or not (0 <= overlap < seconds):
        raise DictateError(f"need seconds>0 and 0<=overlap<seconds, got {seconds}/{overlap}")
    path = Path(path)
    if not path.exists():
        raise DictateError(f"input not found: {path}")
    data = read_wav_mono(path)
    total = len(data) / SR
    step = seconds - overlap
    workdir.mkdir(parents=True, exist_ok=True)
    chunks = []
    start = 0.0
    while start < total - 1e-9:
        if total - start <= overlap and chunks:
            break  # trailing sliver fully inside the previous overlap: skip
        a = int(round(start * SR))
        b = min(int(round((start + seconds) * SR)), len(data))
        chunk = write_wav(workdir / f"chunk_{start:.3f}.wav", data[a:b])
        chunks.append((start, chunk))
        start += step
    if not chunks:
        raise DictateError(f"input too short ({total:.2f}s) for seconds={seconds}")
    return chunks


def _ffmpeg_mic_input(device: str | None) -> list[str]:
    if sys.platform == "win32":
        return ["-f", "wasapi", "-i", device or "default"]
    if sys.platform == "darwin":
        return ["-f", "avfoundation", "-i", device or ":0"]
    return ["-f", "pulse", "-i", device or "default"]


def mic_record(seconds: float, out: Path, device: str | None = None) -> Path:
    """Record `seconds` from the default mic to a 16 kHz mono wav."""
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        import sounddevice as sd  # type: ignore

        data = sd.rec(int(seconds * SR), samplerate=SR, channels=1, dtype="int16")
        sd.wait()
        return write_wav(out, data[:, 0])
    except ImportError:
        pass
    if shutil.which("ffmpeg") is None:
        raise DictateError("no microphone backend: install sounddevice or ffmpeg")
    proc = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", *_ffmpeg_mic_input(device),
         "-t", str(seconds), "-ac", "1", "-ar", str(SR),
         "-acodec", "pcm_s16le", str(out)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0 or not out.exists():
        raise DictateError(f"microphone capture failed (device={device or 'default'}): {proc.stderr.strip()[-500:]}")
    return out
