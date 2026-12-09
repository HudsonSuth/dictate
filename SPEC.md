# SPEC — dictate: local transcription / dictation (clean-room rebuild)

One feature rebuilt from observed behavior of a third-party app (VoiceStudio
`debpalash/VoiceStudio`; docs only were read, no code copied):
**local dictation/transcription** — audio in, live transcript out, on-device.

Evidence: `docs/features/dictation.md`, `docs/engines/README.md` (fetched 2026-12-04).

## Scope

In scope (this pass):
- Chunked capture: from a file, or from the microphone via ffmpeg
  (wasapi default on Windows, avfoundation on macOS, pulse on Linux;
  `sounddevice` used if installed).
- Sliding windows: `--seconds` per window, `--overlap` seconds shared with
  the previous window.
- Pluggable local ASR engine per window: command adapter (e.g. whisper-cli),
  optional `faster-whisper` if installed, JSON scripted engine for tests.
- Streaming output: `partial` events (raw window text) and `final` events
  (committed transcript) with word-level overlap dedupe.
- CLI: `python -m dictate [file.wav] [--seconds 4] [--overlap 1] ...`;
  no file = microphone mode until Ctrl+C.

Out of scope (flagged): global hotkey, insertion/paste into other apps
(platform permission-sensitive), WebSocket API, diarization, streaming
sub-word ASR (sherpa-onnx style live text), language auto-detection claims,
clipboard snapshot/restore. This pass prints the transcript to stdout.

## Inputs / outputs

- Input: wav file path, or live mic. All processing at 16 kHz mono.
- Output events: {kind: partial|final, text}. Final transcript = committed
  text after the last window.

## Pinned behaviors

1. Windows: starts at 0, seconds, 2*(seconds-overlap), ...; last window is
   truncated at file end; a trailing window no longer than `overlap` is
   skipped (fully contained in the previous window's overlap).
2. `merge(committed, raw)`: appends only the part of `raw` beyond the
   longest word-level overlap with the end of `committed`
   (k = max words such that committed[-k:] == raw[:k]); empty raw or fully
   contained raw appends nothing.
3. Engine failure on a window → `DictateError` naming the window start;
   already-committed text is preserved.
4. Empty transcription of a window → partial event only, no commit change.
5. Mic capture failure (no device) → clear error, exit code 2.
6. File must be a readable 16-bit WAV. ffmpeg resamples it to 16 kHz mono when
   ffmpeg is on PATH. When ffmpeg is absent, the same WAV is resampled
   in-process. The downloadable app does not ship ffmpeg.

## Errors

`DictateError` for: unreadable/unsupported input, unknown engine, window
ASR failure, mic unavailable. CLI exit codes: 0 ok, 1 error, 2 no engine /
no mic.

## Ambiguities flagged (guesses)

- Upstream does true streaming sub-word latency; this rebuild is
  window-based (offline-accuracy style). Latency ≈ window seconds.
- Word-level overlap dedupe is a heuristic, not upstream's exact algorithm.
- Mic default device strings are platform guesses (wasapi/avfoundation/
  pulse defaults); override with `--device`.

## Responsible use

On-device only; no audio leaves the machine unless a user-supplied
`--asr-cmd` sends it elsewhere — the CLI prints a notice when a command
engine is used.
