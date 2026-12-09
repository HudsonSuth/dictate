Dictate turns speech into text on your computer. Your audio stays on your
computer. You do not need to install Python.

The first time you start dictation, Dictate downloads a small speech model
(the "tiny" Whisper model) and saves it in a `models` folder next to the
program. That download needs an internet connection once. Later runs work
offline. Dictation from the microphone uses that model. You can also
transcribe a recording.

Stop dictation with Ctrl+C.

## Which file to download

Check the name of the file against `SHA256SUMS.txt` if you want to be sure
the download arrived intact.

- **Windows (64-bit):** `Dictate-<version>-windows-x86_64.zip`
- **Mac (Apple silicon):** `Dictate-<version>-macos-arm64.tar.gz`
- **Mac (Intel):** not built by the hosted release. GitHub's macOS runners
  are Apple silicon. The same build script produces an Intel download when
  it is run on an Intel Mac.
- **Linux (64-bit):** `Dictate-<version>-linux-x86_64.tar.gz`

## Windows

1. Unzip the download.
2. Open the `Dictate` folder.
3. Double-click **Dictate.bat**. Speak into your microphone. Press Ctrl+C
   to stop.
4. The first run downloads the speech model. Wait for that to finish.
5. Optional: double-click **Install.bat** to copy Dictate into your user
   folder and put a shortcut on the desktop.

To transcribe a file, open Command Prompt in the `Dictate` folder and run:

```
dictate.bat your-file.wav --engine faster-whisper
```

Windows may warn you about a file it has not seen before. Dictate is not
code-signed.

Try the included sample without a microphone and without downloading a model:

```
dictate.bat demo.wav --script demo\script.json
```

## Mac

1. Open the `.tar.gz` (double-click it). Open the `Dictate` folder.
2. Double-click **Dictate.command**.
3. If macOS says it cannot be opened, right-click **Dictate.command**,
   choose **Open**, and confirm. You only need to do that once.
4. Speak into your microphone. Press Ctrl+C to stop.
5. Optional: double-click **Install.command** to copy Dictate to
   `~/Applications/Dictate`.

To transcribe a file, open Terminal in the `Dictate` folder and run:

```
./dictate your-file.wav --engine faster-whisper
```

Sample, with no microphone and no model download:

```
./dictate demo.wav --script demo/script.json
```

## Linux

1. Extract the `.tar.gz` and open a terminal in the `Dictate` folder.
2. Run `./Dictate.sh` and speak into your microphone. Press Ctrl+C to stop.
3. Optional: `./install.sh` copies Dictate to `~/.local/opt/dictate` and
   adds an application-menu entry.

Linux does not include three system libraries, because their licenses are
GPL or LGPL: the GCC OpenMP runtime, the GCC Fortran runtime, and ALSA.
Most desktops already have them. If they are missing, the launcher prints
the install command, which is:

```
sudo apt install libgomp1 libgfortran5 libquadmath0 libasound2
```

On Fedora:

```
sudo dnf install libgomp libgfortran libquadmath alsa-lib
```

To transcribe a file:

```
./dictate your-file.wav --engine faster-whisper
```

Sample, with no microphone and no model download:

```
./dictate demo.wav --script demo/script.json
```

## What this is not

ffmpeg is not included. A normal ffmpeg build is LGPL or GPL. Dictate reads
WAV files itself. If you already installed ffmpeg, Dictate will use it when
a WAV needs resampling.

Nothing in this download sends your audio to a server. Do not point
`--asr-cmd` at a networked program if the audio is private; the program
prints a notice when you use that option.

License details for every bundled component, and the list of things that
were left out, are in `LICENSES.txt` inside the download.
