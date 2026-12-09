"""Build a self-contained Dictate download for the machine running this script.

The download includes CPython, faster-whisper, and PortAudio. It does not
include ffmpeg, PyAV, Intel OpenMP, NVIDIA cuDNN, or ASIO. See LICENSES.md.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

from bundlelib import (
    BUNDLE_REQUIREMENTS,
    PORTAUDIO_TAG,
    Platform,
    archive_basename,
    find_forbidden_files,
    format_inventory,
    launchers_for,
    metadata_license_problems,
    patch_faster_whisper_audio,
    patch_sounddevice_linux,
    python_download_url,
    read_project_version,
    sha256_line,
    sitecustomize_source,
    start_here,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def host_platform() -> Platform:
    if sys.platform.startswith("linux"):
        return Platform.LINUX
    if sys.platform == "darwin":
        return Platform.MACOS
    if sys.platform == "win32":
        return Platform.WINDOWS
    raise RuntimeError(f"unsupported operating system: {sys.platform}")


def log(message: str) -> None:
    print(message, flush=True)


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    log("+ " + " ".join(cmd))
    return subprocess.run(cmd, check=True, text=True, **kwargs)


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        log(f"cached {dest.name}")
        return
    log(f"download {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "dictate-release-build"})
    partial = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as handle:
        shutil.copyfileobj(response, handle)
    partial.replace(dest)


def extract_tar(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(dest, filter="data")
        else:
            tar.extractall(dest)


def python_executable(python_root: Path) -> Path:
    for relative in ("python.exe", "bin/python3", "bin/python"):
        candidate = python_root / relative
        if candidate.exists():
            return candidate
    raise RuntimeError(f"no Python executable under {python_root}")


def find_site_packages(python_root: Path) -> Path:
    matches = [path for path in python_root.rglob("site-packages") if path.is_dir()]
    if len(matches) != 1:
        raise RuntimeError(f"expected one site-packages, found {matches}")
    return matches[0]


def prune_unused_runtime(python_root: Path) -> None:
    """Drop Tk, curses, and crypt extensions this program does not use."""
    dir_names = {"tk9.0", "tcl9", "tcl9.0", "itcl4.3.9", "thread3.0.7"}
    directories = [path for path in python_root.rglob("*") if path.is_dir() and path.name in dir_names]
    for path in sorted(directories, key=lambda item: len(item.parts), reverse=True):
        shutil.rmtree(path, ignore_errors=True)
    for path in list(python_root.rglob("*")):
        if not path.is_file():
            continue
        if path.name in {"libtcl9.0.so", "libtcl9tk9.0.so", "libncursesw.so.6"}:
            path.unlink()
        elif path.name.startswith(("libtcl", "libtk")) and path.suffix in {".so", ".dylib", ".dll"}:
            path.unlink()
        elif path.name.startswith(("readline.", "_curses", "_tkinter.", "_crypt.")):
            path.unlink()


def relink_gpl_runtimes(python_root: Path) -> None:
    """Point OpenBLAS and CTranslate2 at the system GCC runtimes, then delete the copies.

    libgomp, libgfortran, and libquadmath are GPL-3.0 with the GCC Runtime
    Library Exception. They stay on the operating system and are not shipped.
    """
    if shutil.which("patchelf") is None:
        raise RuntimeError("patchelf is required on Linux to drop bundled GPL runtimes")
    replacements = {
        "libgomp": "libgomp.so.1",
        "libgfortran": "libgfortran.so.5",
        "libquadmath": "libquadmath.so.0",
    }
    libraries = [
        path
        for path in python_root.rglob("*")
        if path.is_file() and (".so" in path.name)
    ]
    for library in libraries:
        try:
            output = subprocess.check_output(["readelf", "-d", str(library)], text=True, stderr=subprocess.DEVNULL)
        except (subprocess.CalledProcessError, OSError):
            continue
        for line in output.splitlines():
            if "NEEDED" not in line or "[" not in line:
                continue
            needed = line.split("[", 1)[1].split("]", 1)[0]
            for prefix, system_name in replacements.items():
                if needed.startswith(prefix) and needed != system_name:
                    run(["patchelf", "--replace-needed", needed, system_name, str(library)])
    for path in list(python_root.rglob("*")):
        if not path.is_file():
            continue
        if path.name.startswith(("libgomp", "libgfortran", "libquadmath")):
            path.unlink()


def build_portaudio(cache: Path, app: Path, site_packages: Path) -> None:
    if shutil.which("cmake") is None:
        raise RuntimeError("cmake is required to build PortAudio")
    tarball = cache / f"portaudio-{PORTAUDIO_TAG}.tar.gz"
    download(
        f"https://github.com/PortAudio/portaudio/archive/refs/tags/{PORTAUDIO_TAG}.tar.gz",
        tarball,
    )
    source = cache / f"portaudio-{PORTAUDIO_TAG}"
    if not source.exists():
        extract_tar(tarball, cache)
    unpacked = cache / f"portaudio-{PORTAUDIO_TAG.lstrip('v')}"
    # The GitHub tarball unpacks to portaudio-<version>/ without the leading v.
    if not source.exists() and unpacked.exists():
        source = unpacked
    if not (source / "CMakeLists.txt").exists():
        found = list(cache.glob("portaudio-*"))
        source_dirs = [path for path in found if (path / "CMakeLists.txt").exists()]
        if not source_dirs:
            raise RuntimeError("PortAudio source did not unpack")
        source = source_dirs[0]
    build = cache / "portaudio-build"
    prefix = cache / "portaudio-prefix"
    if not (prefix / "lib").exists():
        run(
            [
                "cmake",
                "-S",
                str(source),
                "-B",
                str(build),
                "-DCMAKE_C_COMPILER=gcc",
                "-DCMAKE_CXX_COMPILER=g++",
                "-DCMAKE_BUILD_TYPE=Release",
                f"-DCMAKE_INSTALL_PREFIX={prefix}",
                "-DPA_BUILD_SHARED=ON",
                "-DPA_BUILD_TESTS=OFF",
                "-DPA_BUILD_EXAMPLES=OFF",
                "-DPA_USE_JACK=OFF",
                "-DPA_USE_ALSA=ON",
                "-DPA_USE_ASIO=OFF",
                "-DCMAKE_POLICY_VERSION_MINIMUM=3.5",
            ]
        )
        run(["cmake", "--build", str(build), "--parallel", str(os.cpu_count() or 2)])
        run(["cmake", "--install", str(build)])
    binaries = [path for path in prefix.rglob("libportaudio.so*") if path.is_file() and not path.is_symlink()]
    if not binaries:
        binaries = [path for path in (prefix / "lib").glob("libportaudio.so*") if path.is_file()]
    if not binaries:
        raise RuntimeError("PortAudio build did not produce libportaudio.so")
    library = max(binaries, key=lambda path: path.stat().st_size)
    needed = subprocess.check_output(["readelf", "-d", str(library)], text=True)
    for banned in ("libjack", "libpulse", "libav"):
        if banned in needed:
            raise RuntimeError(f"PortAudio was linked against {banned}; refusing to ship it")
    if "libasound" not in needed:
        raise RuntimeError("PortAudio was not linked against the system ALSA library")
    destination = app / "portaudio"
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copy2(library, destination / "libportaudio.so.2")
    bundled = site_packages / "_sounddevice_data" / "portaudio-binaries"
    bundled.mkdir(parents=True, exist_ok=True)
    init_py = site_packages / "_sounddevice_data" / "__init__.py"
    if not init_py.exists():
        init_py.write_text("", encoding="utf-8")
    shutil.copy2(library, bundled / "libportaudio.so.2")
    sounddevice_py = site_packages / "sounddevice.py"
    sounddevice_py.write_text(
        patch_sounddevice_linux(sounddevice_py.read_text(encoding="utf-8")),
        encoding="utf-8",
        newline="\n",
    )
    license_file = next(source.glob("LICENSE*"), None)
    if license_file is not None:
        shutil.copy2(license_file, app / "LICENSES-portaudio.txt")


def _requirement_version(name: str) -> str:
    prefix = f"{name}=="
    for line in BUNDLE_REQUIREMENTS.splitlines():
        if line.startswith(prefix):
            return line[len(prefix):].strip()
    raise RuntimeError(f"{name} is not pinned in BUNDLE_REQUIREMENTS")


def install_windows_ctranslate2(python: Path, site_packages: Path, cache: Path) -> None:
    """Replace the Windows CTranslate2 wheel.

    That wheel links Intel's proprietary OpenMP runtime and ships a cuDNN
    loader. A renamed LLVM OpenMP DLL does not export the procedures the
    wheel imports. This builds CTranslate2 with Ruy and with OpenMP off.
    """
    if shutil.which("cmake") is None or shutil.which("git") is None:
        raise RuntimeError("git and cmake are required to build CTranslate2 on Windows")
    version = _requirement_version("ctranslate2")
    source = cache / f"CTranslate2-{version}"
    if not (source / "CMakeLists.txt").exists():
        run(
            [
                "git",
                "clone",
                "--depth",
                "1",
                "--branch",
                f"v{version}",
                "https://github.com/OpenNMT/CTranslate2.git",
                str(source),
            ]
        )
        run(
            [
                "git",
                "submodule",
                "update",
                "--init",
                "--depth",
                "1",
                "--recursive",
                "third_party/spdlog",
                "third_party/cpu_features",
                "third_party/ruy",
            ],
            cwd=source,
        )
    build = cache / "ctranslate2-build"
    prefix = cache / "ctranslate2-prefix"
    if not any(prefix.rglob("ctranslate2.dll")):
        if build.exists():
            shutil.rmtree(build)
        run(
            [
                "cmake",
                "-S",
                str(source),
                "-B",
                str(build),
                "-DWITH_MKL=OFF",
                "-DWITH_DNNL=OFF",
                "-DWITH_CUDA=OFF",
                "-DWITH_CUDNN=OFF",
                "-DWITH_OPENBLAS=OFF",
                "-DWITH_RUY=ON",
                "-DOPENMP_RUNTIME=NONE",
                "-DBUILD_CLI=OFF",
                "-DBUILD_TESTS=OFF",
                "-DBUILD_SHARED_LIBS=ON",
                "-DCMAKE_POLICY_VERSION_MINIMUM=3.5",
                f"-DCMAKE_INSTALL_PREFIX={prefix}",
            ]
        )
        run(
            [
                "cmake",
                "--build",
                str(build),
                "--config",
                "Release",
                "--parallel",
                str(os.cpu_count() or 2),
            ]
        )
        run(["cmake", "--install", str(build), "--config", "Release"])
    dlls = [path for path in prefix.rglob("ctranslate2.dll") if path.is_file()]
    if not dlls:
        dlls = [path for path in build.rglob("ctranslate2.dll") if path.is_file()]
    if not dlls:
        raise RuntimeError("CTranslate2 build did not produce ctranslate2.dll")
    for path in list(site_packages.glob("ctranslate2*")):
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    env = os.environ.copy()
    env["CTRANSLATE2_ROOT"] = str(prefix)
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    run([str(python), "-m", "pip", "install", "pybind11==2.13.6"], env=env)
    run(
        [str(python), "-m", "pip", "install", "--no-deps", "--force-reinstall", str(source / "python")],
        env=env,
    )
    destination = site_packages / "ctranslate2"
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copy2(dlls[0], destination / "ctranslate2.dll")


def remove_pyav(site_packages: Path) -> None:
    for path in list(site_packages.iterdir()):
        lowered = path.name.lower()
        if lowered == "av" or lowered.startswith("av-") or lowered.startswith("av.libs"):
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
    audio = site_packages / "faster_whisper" / "audio.py"
    if audio.exists():
        audio.write_text(
            patch_faster_whisper_audio(audio.read_text(encoding="utf-8")),
            encoding="utf-8",
            newline="\n",
        )


def remove_asio(root: Path) -> None:
    for path in list(root.rglob("*")):
        if path.is_file() and "asio.dll" in path.name.lower():
            path.unlink()


def collect_inventory(site_packages: Path) -> str:
    rows: list[tuple[str, str, str]] = []
    for metadata in sorted(site_packages.glob("*.dist-info/METADATA")):
        header: list[str] = []
        for line in metadata.read_text(encoding="utf-8", errors="replace").splitlines():
            if line == "":
                break
            header.append(line)
        text = "\n".join(header)
        problems = metadata_license_problems(text)
        if problems:
            raise RuntimeError(f"{metadata} has a forbidden license:\n" + "\n".join(problems))
        fields = {}
        for line in header:
            if ": " in line and not line.startswith(" "):
                key, value = line.split(": ", 1)
                fields.setdefault(key, value)
        name = fields.get("Name", metadata.parent.name)
        if name.lower() == "av":
            raise RuntimeError("PyAV is still installed")
        license_name = fields.get("License-Expression") or fields.get("License") or ""
        if not license_name:
            classifiers = [
                line.split(": ", 1)[1]
                for line in header
                if line.startswith("Classifier: License ::")
            ]
            license_name = "; ".join(classifiers) if classifiers else "unknown"
        rows.append((name, fields.get("Version", ""), license_name))
    return format_inventory(rows)


def write_launchers(app: Path, system: Platform, version: str) -> None:
    for name, content in launchers_for(system).items():
        path = app / name
        path.write_text(content, encoding="utf-8", newline="\n")
        if system is not Platform.WINDOWS and not name.endswith(".desktop"):
            path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    (app / "START-HERE.txt").write_text(start_here(system, version), encoding="utf-8", newline="\n")
    licenses = (REPO_ROOT / "release" / "LICENSES.md").read_text(encoding="utf-8")
    (app / "LICENSES.txt").write_text(licenses, encoding="utf-8", newline="\n")


def install_project(python: Path, site_packages: Path) -> None:
    requirements = site_packages.parent / "dictate-bundle-requirements.txt"
    requirements.write_text(BUNDLE_REQUIREMENTS, encoding="utf-8", newline="\n")
    env = os.environ.copy()
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["HF_HUB_DISABLE_TELEMETRY"] = "1"
    run([str(python), "-m", "pip", "install", "--upgrade", "-r", str(requirements)], env=env)
    run([str(python), "-m", "pip", "install", "--upgrade", str(REPO_ROOT)], env=env)
    subprocess.run([str(python), "-m", "pip", "uninstall", "-y", "av"], check=False, env=env)
    requirements.unlink(missing_ok=True)


def remove_bytecode(root: Path) -> None:
    for path in list(root.rglob("__pycache__")):
        if path.is_dir():
            shutil.rmtree(path)
    for path in list(root.rglob("*.pyc")):
        path.unlink()


def self_check(python: Path, app: Path) -> None:
    env = os.environ.copy()
    env["HF_HUB_DISABLE_TELEMETRY"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    if (app / "portaudio").is_dir():
        env["LD_LIBRARY_PATH"] = str(app / "portaudio") + (
            os.pathsep + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else ""
        )
    help_run = run([str(python), "-m", "dictate", "--help"], cwd=app, env=env, capture_output=True)
    if "usage" not in help_run.stdout.lower() and "dictate" not in help_run.stdout.lower():
        raise RuntimeError(f"--help did not look like the dictate CLI:\n{help_run.stdout}")
    demo = run(
        [str(python), "-m", "dictate", "demo.wav", "--script", str(Path("demo") / "script.json")],
        cwd=app,
        env=env,
        capture_output=True,
    )
    if "hello world this is a test of merging" not in demo.stdout:
        raise RuntimeError(f"offline demo transcript was unexpected:\n{demo.stdout}")
    run(
        [
            str(python),
            "-c",
            "import numpy, ctranslate2, faster_whisper, sounddevice; print('imports-ok')",
        ],
        cwd=app,
        env=env,
    )
    av_check = subprocess.run(
        [
            str(python),
            "-c",
            "import glob, os, sys\n"
            "for entry in sys.path:\n"
            "    if not entry:\n"
            "        continue\n"
            "    if os.path.isdir(os.path.join(entry, 'av')) or glob.glob(os.path.join(entry, 'av-*.dist-info')):\n"
            "        raise SystemExit('PyAV is installed in ' + entry)\n"
            "print('pyav-absent')\n",
        ],
        cwd=app,
        env=env,
        text=True,
    )
    if av_check.returncode != 0:
        raise RuntimeError(av_check.stdout + av_check.stderr)
    log("verified: --help, offline demo, imports, and PyAV is absent")


def make_archive(app: Path, destination: Path) -> None:
    if destination.exists():
        destination.unlink()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.suffix == ".zip":
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(app.rglob("*")):
                if path.is_file():
                    archive.write(path, Path(app.name) / path.relative_to(app))
        return
    with tarfile.open(destination, "w:gz") as archive:
        archive.add(app, arcname=app.name)


def build(output: Path, cache: Path) -> Path:
    output = output.resolve()
    cache = cache.resolve()
    system = host_platform()
    machine = platform.machine()
    version = read_project_version((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    cache.mkdir(parents=True, exist_ok=True)
    stage = output / "_stage"
    if stage.exists():
        shutil.rmtree(stage)
    app = stage / "Dictate"
    app.mkdir(parents=True)
    asset_url = python_download_url(system, machine)
    tarball = cache / Path(asset_url).name
    download(asset_url, tarball)
    extract_tar(tarball, app)
    python_root = app / "python"
    if not python_root.exists():
        raise RuntimeError("standalone Python archive did not contain a python/ directory")
    prune_unused_runtime(python_root)
    python = python_executable(python_root)
    install_project(python, find_site_packages(python_root))
    site_packages = find_site_packages(python_root)
    remove_pyav(site_packages)
    (site_packages / "sitecustomize.py").write_text(sitecustomize_source(), encoding="utf-8", newline="\n")
    if system is Platform.LINUX:
        relink_gpl_runtimes(python_root)
        build_portaudio(cache, app, site_packages)
    elif system is Platform.WINDOWS:
        install_windows_ctranslate2(python, site_packages, cache)
    remove_asio(app)
    shutil.copy2(REPO_ROOT / "demo.wav", app / "demo.wav")
    demo_script = app / "demo"
    demo_script.mkdir()
    shutil.copy2(REPO_ROOT / "demo" / "script.json", demo_script / "script.json")
    write_launchers(app, system, version)
    (app / "THIRD_PARTY_INVENTORY.txt").write_text(collect_inventory(site_packages), encoding="utf-8", newline="\n")
    remove_bytecode(app)
    forbidden = find_forbidden_files(app)
    if forbidden:
        details = "\n".join(f"{path}: {reason}" for path, reason in forbidden)
        raise RuntimeError("refusing to ship forbidden files:\n" + details)
    self_check(python, app)
    archive_path = output / archive_basename(version, system, machine)
    make_archive(app, archive_path)
    checksum = output / "SHA256SUMS.txt"
    line = sha256_line(archive_path)
    existing = checksum.read_text(encoding="utf-8") if checksum.exists() else ""
    kept = [row for row in existing.splitlines() if row and not row.endswith(f"  {archive_path.name}")]
    checksum.write_text("\n".join([*kept, line.strip()]) + "\n", encoding="utf-8", newline="\n")
    log(f"archive {archive_path}")
    log(line.strip())
    return archive_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a Dictate download for this computer.")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "dist")
    parser.add_argument("--cache", type=Path, default=REPO_ROOT / "release" / ".cache")
    args = parser.parse_args(argv)
    build(args.output, args.cache)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
