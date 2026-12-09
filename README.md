# Dictate

Dictate turns speech into text on your computer. Audio stays on the machine.
You can use it without installing Python: download the build for your system
from a GitHub Release, unzip it, and double-click the launcher.

This is a clean-room rebuild of one feature, local transcription. The behavior
spec is `SPEC.md`. No upstream code was copied.

## Download

A version tag such as `v0.1.0` makes GitHub Actions build the downloads and
attach them to a GitHub Release. The release workflow does not run until that
tag is pushed. Open the Releases page for this repository and download the
file that matches your computer:

| Computer | File |
| --- | --- |
| Windows 64-bit | `Dictate-<version>-windows-x86_64.zip` |
| Mac, Apple silicon | `Dictate-<version>-macos-arm64.tar.gz` |
| Linux 64-bit | `Dictate-<version>-linux-x86_64.tar.gz` |

`SHA256SUMS.txt` on the release lists the checksum of each file. Intel Macs
are not built by the hosted runners (those runners are Apple silicon). Running
`python release/build_bundle.py` on an Intel Mac produces that download.

Install notes for someone who does not write code are in
[`release/RELEASE_NOTES.md`](release/RELEASE_NOTES.md). Short version:

- **Windows:** unzip, open the `Dictate` folder, double-click `Dictate.bat`.
- **Mac:** open the archive, double-click `Dictate.command`. If macOS blocks
  it, right-click the file and choose Open.
- **Linux:** extract, then run `./Dictate.sh` in the `Dictate` folder. The
  launcher tells you if a system library is missing. Those libraries are not
  in the download because their licenses are GPL or LGPL.

The first dictation downloads a small speech model into a `models` folder
next to the program. That is the same one-time download faster-whisper
already does. After that, dictation works offline. Stop with Ctrl+C.

The folder also has a command-line `dictate` (or `dictate.bat`) with the same
options as `python -m dictate`. A sample that does not need a microphone or a
model:

```sh
./dictate demo.wav --script demo/script.json
```

What is bundled, and what was left out, is in
[`release/LICENSES.md`](release/LICENSES.md). ffmpeg is not included. Common
ffmpeg builds are LGPL or GPL. The download reads WAV files itself and uses
PortAudio (MIT) for the microphone. If ffmpeg is already on your PATH, Dictate
still uses it to resample WAV files.

## For developers

Requirements: Python ≥ 3.11 and `numpy`. ffmpeg on PATH is used to resample
WAV files that are not 16 kHz; without it, Dictate resamples 16-bit WAV
in-process. An ASR engine is `--asr-cmd` (an external local command),
`--engine faster-whisper`, or `--script` JSON for offline tests.

`--engine faster-whisper` needs `faster-whisper`. Its wheels depend on PyAV.
PyAV wheels bundle FFmpeg libraries under the LGPL or the GPL, so the
downloadable app does not ship PyAV and passes PCM samples into the model
instead. Microphone capture uses `sounddevice` when it is installed, and
otherwise ffmpeg.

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

Build a download for the computer you are on (Linux needs `patchelf`, `cmake`,
a C and C++ compiler, and ALSA headers):

```sh
python release/build_bundle.py
```

The archive is written to `dist/`.

## Tests

```sh
python -m unittest discover -s tests -v
```

## Responsible use

On-device by default. `--asr-cmd` runs an external command. The CLI warns
when you use it. Keep that command local if the audio is private. The
download does not add telemetry. Launchers set `HF_HUB_DISABLE_TELEMETRY=1`
so the speech-model download does not send Hugging Face telemetry.

## License

MIT for this repository's own code. The download's other components are
listed in [`release/LICENSES.md`](release/LICENSES.md).
