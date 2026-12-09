"""Pure helpers for the Dictate download.

The build script in ``build_bundle.py`` performs downloads and compiles.
Everything that can be checked without a microphone or a network call lives
here.
"""

from __future__ import annotations

import hashlib
import re
from enum import Enum
from pathlib import Path
from typing import Iterable, Never

# python-build-standalone (Astral). CPython itself is PSF; this release's
# build does not vendor GNU readline. Pinned so a release is reproducible.
PYTHON_BUILD_TAG = "20261208"
PYTHON_BUILD_VERSION = "3.11.18"
PYTHON_BUILD_REPO = "astral-sh/python-build-standalone"

# PortAudio is MIT. The Linux download compiles this tag. ASIO is not enabled.
PORTAUDIO_TAG = "v19.7.0"

# The Windows CTranslate2 wheel links Intel's proprietary OpenMP runtime and
# ships a cuDNN loader. The Windows download builds CTranslate2 from the pinned
# tag with Ruy and with OpenMP disabled, then deletes that wheel.

# Direct runtime pins. Transitive packages are recorded at build time.
BUNDLE_REQUIREMENTS = """\
faster-whisper==1.2.1
ctranslate2==4.9.2
numpy==2.4.6
onnxruntime==1.32.0
sounddevice==0.5.6
"""

# Filename fragments that must not appear in a shipped download.
# libiomp5md.dll is allowed only when it is NOT Intel's build; see
# intel_openmp_marker.
FORBIDDEN_NAME_PARTS = (
    "libgomp",
    "libgfortran",
    "libquadmath",
    "libavcodec",
    "libavformat",
    "libavutil",
    "libavdevice",
    "libavfilter",
    "libswscale",
    "libswresample",
    "libpostproc",
    "libasound",
    "libjack",
    "libpulse",
    "libreadline.so",
    "ffmpeg",
    "ffprobe",
    "cudnn",
    "cublas",
    "libcudart",
    "asio.dll",
)

# Printed inside Intel's proprietary OpenMP DLL. A rebuilt CTranslate2 does
# not include this file; the scanner still rejects the original DLL.
INTEL_OPENMP_MARKER = b"Intel(R) OMP"

_FORBIDDEN_LICENSE = re.compile(
    r"\b(?:AGPL|LGPL|GPL|SSPL)(?:-\d+(?:\.\d+)?)?(?:-(?:only|or-later))?\b",
    re.IGNORECASE,
)


class Platform(Enum):
    LINUX = "linux"
    MACOS = "macos"
    WINDOWS = "windows"


def _never(value: Never) -> Never:
    raise RuntimeError(f"unhandled platform: {value}")


def normalize_machine(machine: str) -> str:
    name = machine.lower()
    if name in ("x86_64", "amd64", "x64"):
        return "x86_64"
    if name in ("arm64", "aarch64"):
        return "arm64"
    raise RuntimeError(f"unsupported CPU architecture: {machine}")


def python_asset_name(platform: Platform, machine: str) -> str:
    """Filename of the install_only_stripped CPython archive for this host."""
    arch = normalize_machine(machine)
    if platform is Platform.LINUX and arch == "x86_64":
        triple = "x86_64-unknown-linux-gnu"
    elif platform is Platform.LINUX and arch == "arm64":
        triple = "aarch64-unknown-linux-gnu"
    elif platform is Platform.MACOS and arch == "arm64":
        triple = "aarch64-apple-darwin"
    elif platform is Platform.MACOS and arch == "x86_64":
        triple = "x86_64-apple-darwin"
    elif platform is Platform.WINDOWS and arch == "x86_64":
        triple = "x86_64-pc-windows-msvc"
    elif platform is Platform.WINDOWS:
        raise RuntimeError(f"no CPython build for {platform.value} {arch}")
    else:
        _never(platform)
    return (
        f"cpython-{PYTHON_BUILD_VERSION}+{PYTHON_BUILD_TAG}-"
        f"{triple}-install_only_stripped.tar.gz"
    )


def python_download_url(platform: Platform, machine: str) -> str:
    asset = python_asset_name(platform, machine)
    return (
        "https://github.com/"
        f"{PYTHON_BUILD_REPO}/releases/download/{PYTHON_BUILD_TAG}/{asset}"
    )


def read_project_version(pyproject: str) -> str:
    match = re.search(r'(?m)^version\s*=\s*"([^"]+)"\s*$', pyproject)
    if match is None:
        raise RuntimeError("pyproject.toml is missing a version")
    return match.group(1)


def archive_basename(version: str, platform: Platform, machine: str) -> str:
    arch = normalize_machine(machine)
    suffix = ".zip" if platform is Platform.WINDOWS else ".tar.gz"
    return f"Dictate-{version}-{platform.value}-{arch}{suffix}"


def forbidden_license(expression: str) -> bool:
    """True when a license expression is GPL, AGPL, LGPL, or SSPL."""
    return _FORBIDDEN_LICENSE.search(expression) is not None


def metadata_license_problems(metadata_text: str) -> list[str]:
    """License headers and license classifiers that the download must not ship."""
    problems: list[str] = []
    for line in metadata_text.splitlines():
        if line.startswith("License:") or line.startswith("License-Expression:"):
            value = line.split(":", 1)[1]
            if forbidden_license(value):
                problems.append(line.strip())
        elif line.startswith("Classifier:") and "License ::" in line and forbidden_license(line):
            problems.append(line.strip())
    return problems


def forbidden_path(path: Path) -> str | None:
    """Return why ``path`` must not ship, or None when it may."""
    name = path.name.lower()
    for part in FORBIDDEN_NAME_PARTS:
        if part in name:
            return part
    if name == "libiomp5md.dll" and path.is_file():
        data = path.read_bytes()
        if INTEL_OPENMP_MARKER in data:
            return "Intel OpenMP runtime"
    return None


def find_forbidden_files(root: Path) -> list[tuple[Path, str]]:
    found: list[tuple[Path, str]] = []
    if not root.exists():
        return found
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        reason = forbidden_path(path)
        if reason is not None:
            found.append((path, reason))
    return found


def patch_faster_whisper_audio(source: str) -> str:
    """Drop PyAV from faster-whisper's audio module.

    Dictate feeds the model PCM samples, so this module is not called to
    decode files. Removing the import lets the package load without PyAV.
    """
    lines: list[str] = []
    replaced = False
    for line in source.splitlines(keepends=True):
        if line.strip() == "import av":
            lines.append(
                "# Dictate download: PyAV is not included. Its wheels bundle\n"
                "# FFmpeg libraries under the LGPL or the GPL.\n"
            )
            replaced = True
            continue
        lines.append(line)
    if not replaced and "import av" in source:
        raise RuntimeError("faster-whisper audio.py imports PyAV in an unexpected form")
    return "".join(lines)


_SOUNDDEVICE_NEEDLE = "    else:\n        raise\n    import _sounddevice_data\n"
_SOUNDDEVICE_REPLACEMENT = (
    "    else:\n        _libname = 'libportaudio.so.2'\n    import _sounddevice_data\n"
)


def patch_sounddevice_linux(source: str) -> str:
    """Point sounddevice at the bundled PortAudio library on Linux.

    The Linux wheel does not include a library, and ctypes only searches the
    system cache. The Windows and macOS wheels already include PortAudio.
    """
    if _SOUNDDEVICE_NEEDLE not in source:
        raise RuntimeError(
            "sounddevice's library loader changed; cannot point it at bundled PortAudio"
        )
    return source.replace(_SOUNDDEVICE_NEEDLE, _SOUNDDEVICE_REPLACEMENT, 1)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_line(path: Path) -> str:
    """GNU sha256sum line: digest, two spaces, filename."""
    return f"{sha256_file(path)}  {path.name}\n"


def format_inventory(rows: Iterable[tuple[str, str, str]]) -> str:
    """Package inventory: name, version, license field."""
    lines = ["name\tversion\tlicense"]
    for name, version, license_name in rows:
        lines.append(f"{name}\t{version}\t{license_name}")
    return "\n".join(lines) + "\n"


def _unix_env(root: str, python_rel: str) -> str:
    return f"""ROOT={root}
export HF_HUB_DISABLE_TELEMETRY=1
if [ -z "${{HF_HOME:-}}" ]; then
  export HF_HOME="$ROOT/models"
fi
export PATH="$ROOT/{python_rel}:$PATH"
case ":${{LD_LIBRARY_PATH:-}}:" in
  *":$ROOT/portaudio:"*) ;;
  *) export LD_LIBRARY_PATH="$ROOT/portaudio${{LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}}" ;;
esac
"""


def _linux_library_check(microphone: bool) -> str:
    libs = [
        ("libgomp.so.1", "OpenMP (GPL-3.0 with the GCC Runtime Library Exception)"),
        ("libgfortran.so.5", "Fortran runtime (GPL-3.0 with the GCC Runtime Library Exception)"),
    ]
    apt = "libgomp1 libgfortran5 libquadmath0"
    dnf = "libgomp libgfortran libquadmath"
    if microphone:
        libs.append(("libasound.so.2", "ALSA (LGPL)"))
        apt += " libasound2"
        dnf += " alsa-lib"
    entries = ",\n".join(f'    "{name}": "{why}"' for name, why in libs)
    return f"""\"$ROOT/python/bin/python3\" - << 'PY'
import ctypes
import sys

needed = {{
{entries}
}}
missing = []
for name, why in needed.items():
    try:
        ctypes.CDLL(name)
    except OSError:
        missing.append(f"  {{name}}  — {{why}}")
if missing:
    print("Dictate is missing system libraries that are not in the download:", file=sys.stderr)
    print("\\n".join(missing), file=sys.stderr)
    print("", file=sys.stderr)
    print("Debian/Ubuntu:", file=sys.stderr)
    print("  sudo apt install {apt}", file=sys.stderr)
    print("Fedora:", file=sys.stderr)
    print("  sudo dnf install {dnf}", file=sys.stderr)
    sys.exit(1)
PY
"""


def launchers_for(platform: Platform) -> dict[str, str]:
    """Double-click launcher, CLI wrapper, and optional installer. Keys are filenames."""
    if platform is Platform.WINDOWS:
        return _windows_launchers()
    if platform is Platform.MACOS:
        return _mac_launchers()
    if platform is Platform.LINUX:
        return _linux_launchers()
    _never(platform)


def _windows_launchers() -> dict[str, str]:
    shared = (
        "@echo off\r\n"
        "setlocal\r\n"
        'set "ROOT=%~dp0"\r\n'
        "set \"HF_HUB_DISABLE_TELEMETRY=1\"\r\n"
        'if not defined HF_HOME set "HF_HOME=%ROOT%models"\r\n'
        'set "PATH=%ROOT%python;%ROOT%python\\Scripts;%PATH%"\r\n'
    )
    dictate = (
        shared
        + '"%ROOT%python\\python.exe" -m dictate %*\r\n'
        + "exit /b %ERRORLEVEL%\r\n"
    )
    start = (
        shared
        + "echo Dictate\r\n"
        + "echo Speak into your microphone. Press Ctrl+C to stop.\r\n"
        + "echo The first run downloads a small speech model onto this computer.\r\n"
        + "echo Your audio stays on this computer.\r\n"
        + 'echo.\r\n'
        + '"%ROOT%python\\python.exe" -m dictate --engine faster-whisper --model tiny\r\n'
        + "echo.\r\n"
        + "pause\r\n"
    )
    install = (
        "@echo off\r\n"
        "setlocal\r\n"
        'set "ROOT=%~dp0"\r\n'
        'set "DEST=%LOCALAPPDATA%\\Dictate"\r\n'
        'echo Installing Dictate to %DEST%\r\n'
        'if not exist "%DEST%" mkdir "%DEST%"\r\n'
        'robocopy "%ROOT%" "%DEST%" /E /NFL /NDL /NJH /NJS /nc /ns /np >nul\r\n'
        'powershell -NoProfile -Command "'
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut("
        "([Environment]::GetFolderPath('Desktop') + '\\\\Dictate.lnk')); "
        "$s.TargetPath = $env:LOCALAPPDATA + '\\\\Dictate\\\\Dictate.bat'; "
        "$s.WorkingDirectory = $env:LOCALAPPDATA + '\\\\Dictate'; "
        '$s.Description = \'Dictate\'; $s.Save()"\r\n'
        "echo A Dictate shortcut is on your desktop.\r\n"
        "pause\r\n"
    )
    return {
        "dictate.bat": dictate,
        "Dictate.bat": start,
        "Install.bat": install,
    }


def _mac_launchers() -> dict[str, str]:
    cli = (
        "#!/bin/sh\n"
        'cd "$(dirname "$0")" || exit 1\n'
        'ROOT=$(pwd)\n'
        + _unix_env("$ROOT", "python/bin")
        + 'exec "$ROOT/python/bin/python3" -m dictate "$@"\n'
    )
    start = (
        "#!/bin/sh\n"
        'cd "$(dirname "$0")" || exit 1\n'
        'ROOT=$(pwd)\n'
        + _unix_env("$ROOT", "python/bin")
        + 'printf "%s\\n" "Dictate" \\\n'
        '  "Speak into your microphone. Press Ctrl+C to stop." \\\n'
        '  "The first run downloads a small speech model onto this computer." \\\n'
        '  "Your audio stays on this computer."\n'
        'exec "$ROOT/python/bin/python3" -m dictate --engine faster-whisper --model tiny\n'
    )
    install = (
        "#!/bin/sh\n"
        'cd "$(dirname "$0")" || exit 1\n'
        'ROOT=$(pwd)\n'
        'DEST="$HOME/Applications/Dictate"\n'
        'mkdir -p "$HOME/Applications" "$HOME/.local/bin"\n'
        'rm -rf "$DEST"\n'
        'cp -R "$ROOT" "$DEST"\n'
        'chmod +x "$DEST/Dictate.command" "$DEST/dictate" "$DEST/Install.command"\n'
        'ln -sfn "$DEST/dictate" "$HOME/.local/bin/dictate"\n'
        'printf "%s\\n" "Installed to $DEST" \\\n'
        '  "Double-click Dictate.command in that folder to start dictation." \\\n'
        '  "Or open Terminal and run: $HOME/.local/bin/dictate --help" \\\n'
        '  "If macOS says the app cannot be opened, right-click Dictate.command and choose Open."\n'
    )
    return {
        "dictate": cli,
        "Dictate.command": start,
        "Install.command": install,
    }


def _linux_launchers() -> dict[str, str]:
    cli = (
        "#!/bin/sh\n"
        'cd "$(dirname "$0")" || exit 1\n'
        'ROOT=$(pwd)\n'
        + _unix_env("$ROOT", "python/bin")
        + _linux_library_check(microphone=False)
        + 'exec "$ROOT/python/bin/python3" -m dictate "$@"\n'
    )
    start = (
        "#!/bin/sh\n"
        'cd "$(dirname "$0")" || exit 1\n'
        'ROOT=$(pwd)\n'
        + _unix_env("$ROOT", "python/bin")
        + _linux_library_check(microphone=True)
        + 'printf "%s\\n" "Dictate" \\\n'
        '  "Speak into your microphone. Press Ctrl+C to stop." \\\n'
        '  "The first run downloads a small speech model onto this computer." \\\n'
        '  "Your audio stays on this computer."\n'
        'exec "$ROOT/python/bin/python3" -m dictate --engine faster-whisper --model tiny\n'
    )
    install = (
        "#!/bin/sh\n"
        'cd "$(dirname "$0")" || exit 1\n'
        'ROOT=$(pwd)\n'
        'DEST="$HOME/.local/opt/dictate"\n'
        'mkdir -p "$HOME/.local/opt" "$HOME/.local/bin" "$HOME/.local/share/applications"\n'
        'rm -rf "$DEST"\n'
        'cp -R "$ROOT" "$DEST"\n'
        'chmod +x "$DEST/Dictate.sh" "$DEST/dictate" "$DEST/install.sh"\n'
        'ln -sfn "$DEST/dictate" "$HOME/.local/bin/dictate"\n'
        'sed "s#__DEST__#$DEST#g" "$DEST/dictate.desktop" > "$HOME/.local/share/applications/dictate.desktop"\n'
        'printf "%s\\n" "Installed to $DEST" \\\n'
        '  "Start it from your application menu, or run: dictate" \\\n'
        '  "If dictate is not found, add $HOME/.local/bin to PATH."\n'
    )
    desktop = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Dictate\n"
        "Comment=Local dictation. Audio stays on this computer.\n"
        "Exec=__DEST__/Dictate.sh\n"
        "Terminal=true\n"
        "Categories=Audio;Utility;\n"
    )
    return {
        "dictate": cli,
        "Dictate.sh": start,
        "install.sh": install,
        "dictate.desktop": desktop,
    }


def start_here(platform: Platform, version: str) -> str:
    """Short instructions packed next to the launchers."""
    if platform is Platform.WINDOWS:
        how = (
            "1. Double-click Dictate.bat to dictate from your microphone.\n"
            "2. To transcribe a recording instead, drag is not required.\n"
            "   Open Command Prompt in this folder and run:\n"
            "   dictate.bat your-file.wav --engine faster-whisper\n"
            "3. Optional: double-click Install.bat to copy Dictate into your\n"
            "   user folder and add a desktop shortcut.\n"
        )
        extra = (
            "Windows may ask you to keep a file that it has not seen before.\n"
            "Dictate is not code-signed.\n"
        )
    elif platform is Platform.MACOS:
        how = (
            "1. Double-click Dictate.command to dictate from your microphone.\n"
            "   If macOS blocks it, right-click Dictate.command and choose Open.\n"
            "2. To transcribe a recording, open Terminal in this folder and run:\n"
            "   ./dictate your-file.wav --engine faster-whisper\n"
            "3. Optional: double-click Install.command to copy Dictate to\n"
            "   ~/Applications/Dictate.\n"
        )
        extra = (
            "You do not need to install Python, ffmpeg, or a speech model by hand.\n"
        )
    elif platform is Platform.LINUX:
        how = (
            "1. Open a terminal in this folder and run: ./Dictate.sh\n"
            "   That dictates from your microphone.\n"
            "2. To transcribe a recording: ./dictate your-file.wav --engine faster-whisper\n"
            "3. Optional: ./install.sh copies Dictate to ~/.local/opt/dictate\n"
            "   and adds an application-menu entry.\n"
            "Linux uses a few libraries from your system (OpenMP, Fortran, ALSA).\n"
            "The launcher tells you the install command if they are missing.\n"
            "They are not in this download because their licenses are GPL or LGPL.\n"
        )
        extra = ""
    else:
        _never(platform)
    return (
        f"Dictate {version}\n"
        "\n"
        "Speech to text on your computer. Audio is not uploaded.\n"
        "The first time you dictate, a small speech model is downloaded once\n"
        "and saved in the models folder next to this file. After that, dictation\n"
        "works without a network connection.\n"
        "\n"
        f"{how}"
        "\n"
        "Stop dictation with Ctrl+C.\n"
        "\n"
        "Try it without a microphone or a model (the sample is silent audio;\n"
        "the transcript comes from the bundled script):\n"
        "\n"
        f"{_offline_example(platform)}"
        "\n"
        f"{extra}"
        "Licenses for what is included, and what was left out, are in LICENSES.txt.\n"
    )


def _offline_example(platform: Platform) -> str:
    if platform is Platform.WINDOWS:
        return "dictate.bat demo.wav --script demo\\script.json\n"
    if platform is Platform.MACOS or platform is Platform.LINUX:
        return "./dictate demo.wav --script demo/script.json\n"
    _never(platform)


def sitecustomize_source() -> str:
    """Imported automatically by the bundled interpreter.

    Disables Hugging Face telemetry. Does not add network calls. The speech
    model download that faster-whisper already performs is unchanged.
    """
    return (
        "import os\n"
        "import sys\n"
        "import types\n"
        "\n"
        'os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")\n'
        'if "av" not in sys.modules:\n'
        "    try:\n"
        "        import av  # noqa: F401\n"
        "    except ImportError:\n"
        '        sys.modules["av"] = types.ModuleType("av")\n'
    )
