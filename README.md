# dictate

Clean-room rebuild of **one feature**: local transcription/dictation —
audio file or microphone in, live transcript out, on-device. Written from
a behavior-only spec (`SPEC.md`) derived from observed behavior of a
third-party app's docs; no code copied.

How it works: audio is sliced into overlapping windows (default 4 s window,
1 s overlap), each window goes to a pluggable local ASR engine, and a
word-level overlap dedupe builds the committed transcript. You see `...`
partial lines (raw window text) and plain final lines (committed text).

## Requirements

- Python ≥ 3.11, `numpy`, `ffmpeg` on PATH (for resampling and mic capture).
- An ASR engine: `--asr-cmd` (external local CLI, e.g. whisper-cli),
  `--engine faster-whisper` (needs `pip install "faster-whisper" "av==15.1.0"`;
  faster-whisper 1.2.1 crashes on PyAV >= 16, verified on av 19), or
  `--script` JSON for offline tests. Mic capture prefers `sounddevice`.

## Usage

```sh
pip install -e .
# file mode (offline demo, no models):
python -m dictate demo.wav --script demo/script.json
# real local transcription:
python -m dictate demo.wav --asr-cmd "whisper-cli -f"
python -m dictate demo.wav --engine faster-whisper --model tiny
# microphone dictation (Ctrl+C to stop):
python -m dictate --engine faster-whisper
```

## Tests

```sh
python -m unittest discover -s tests -v
```

## Responsible use

On-device by default. `--asr-cmd` runs an external command — the CLI warns
when you use it; keep it local if the audio is private.

## License

MIT (this repository's own code only).
