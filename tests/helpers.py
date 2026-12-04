from __future__ import annotations

import math
import wave
from pathlib import Path


def make_wav(path: str | Path, sr: int = 16000, dur: float = 1.0, freq: float = 220.0) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(round(dur * sr))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(
            b"".join(
                int(12000 * math.sin(2 * math.pi * freq * i / sr)).to_bytes(2, "little", signed=True)
                for i in range(n)
            )
        )
    return path
