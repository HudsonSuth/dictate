"""Tests for the download builder that do not need a microphone or a network."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

from dictate.asr import FasterWhisperASR, _allow_faster_whisper_without_pyav
from dictate.capture import load_wav_float32, read_wav_mono, resample_int16
from helpers import make_wav

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "release"))
import bundlelib  # noqa: E402


def _load_build_module():
    spec = importlib.util.spec_from_file_location(
        "dictate_build_bundle", REPO / "release" / "build_bundle.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load build_bundle.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestResampleFallback(unittest.TestCase):
    def test_linear_resample_length(self):
        samples = np.arange(8000, dtype=np.int16)
        out = resample_int16(samples, 8000, 16000)
        self.assertEqual(out.dtype, np.int16)
        self.assertEqual(len(out), 16000)

    def test_read_wav_without_ffmpeg_does_not_call_ffmpeg(self):
        with tempfile.TemporaryDirectory() as directory:
            source = make_wav(Path(directory) / "in.wav", sr=8000, dur=1.0)
            with patch("dictate.capture.shutil.which", return_value=None), patch(
                "dictate.capture.subprocess.run",
                side_effect=AssertionError("ffmpeg was invoked"),
            ):
                data = read_wav_mono(source, 16000)
            self.assertEqual(len(data), 16000)
            self.assertGreater(int(np.max(np.abs(data))), 1000)

    def test_float32_scale(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tone.wav"
            with wave.open(str(path), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(16000)
                handle.writeframes((16384).to_bytes(2, "little", signed=True) * 16)
            audio = load_wav_float32(path)
            self.assertEqual(audio.dtype, np.float32)
            self.assertAlmostEqual(float(audio[0]), 16384 / 32768.0, places=5)


class TestFasterWhisperSamples(unittest.TestCase):
    def test_transcribe_passes_samples(self):
        class FakeSegment:
            def __init__(self, text: str):
                self.text = text

        class FakeModel:
            def __init__(self):
                self.audio = None

            def transcribe(self, audio):
                self.audio = audio
                return [FakeSegment(" hello "), FakeSegment("there")], None

        with tempfile.TemporaryDirectory() as directory:
            source = make_wav(Path(directory) / "in.wav", sr=16000, dur=0.1)
            engine = FasterWhisperASR.__new__(FasterWhisperASR)
            engine.model = FakeModel()
            text = engine.transcribe(str(source))
            self.assertEqual(text, "hello there")
            self.assertIsInstance(engine.model.audio, np.ndarray)
            self.assertEqual(engine.model.audio.dtype, np.float32)
            self.assertEqual(len(engine.model.audio), 1600)

    def test_pyav_stub_when_import_would_fail(self):
        saved = sys.modules.pop("av", None)
        try:
            with patch("dictate.asr.importlib.util.find_spec", return_value=None):
                _allow_faster_whisper_without_pyav()
                self.assertIn("av", sys.modules)
                self.assertIsNone(getattr(sys.modules["av"], "__file__", None))
        finally:
            if saved is None:
                sys.modules.pop("av", None)
            else:
                sys.modules["av"] = saved

    def test_pyav_stub_does_not_replace_a_real_module(self):
        with patch("dictate.asr.importlib.util.find_spec", return_value=object()):
            before = sys.modules.get("av")
            _allow_faster_whisper_without_pyav()
            self.assertIs(sys.modules.get("av"), before)


class TestBundlePolicy(unittest.TestCase):
    def test_requirements_are_pinned_and_exclude_pyav(self):
        lines = [line.strip() for line in bundlelib.BUNDLE_REQUIREMENTS.splitlines() if line.strip()]
        self.assertTrue(lines)
        for line in lines:
            self.assertIn("==", line)
            self.assertNotIn("av==", line)
            self.assertNotIn("ffmpeg", line)

    def test_forbidden_licenses(self):
        self.assertTrue(bundlelib.forbidden_license("GPL-3.0-only"))
        self.assertTrue(bundlelib.forbidden_license("LGPL-2.1"))
        self.assertTrue(bundlelib.forbidden_license("AGPL-3.0"))
        self.assertTrue(bundlelib.forbidden_license("SSPL-1.0"))
        self.assertFalse(bundlelib.forbidden_license("MIT"))
        self.assertFalse(bundlelib.forbidden_license("Apache-2.0"))
        self.assertFalse(bundlelib.forbidden_license("BSD-3-Clause"))
        self.assertFalse(bundlelib.forbidden_license("MPL-2.0 AND MIT"))

    def test_metadata_scanner(self):
        bad = "Name: example\nLicense: LGPL-2.1\n"
        self.assertEqual(bundlelib.metadata_license_problems(bad), ["License: LGPL-2.1"])
        good = "Name: example\nLicense: MIT\n"
        self.assertEqual(bundlelib.metadata_license_problems(good), [])

    def test_forbidden_filenames_and_intel_openmp(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "libgomp-abc.so").write_bytes(b"gpl")
            (root / "libportaudio64bit-asio.dll").write_bytes(b"steinberg")
            (root / "libportaudio.so.2").write_bytes(b"mit")
            intel = root / "libiomp5md.dll"
            intel.write_bytes(b"prefix " + bundlelib.INTEL_OPENMP_MARKER + b" suffix")
            llvm = root / "nested"
            llvm.mkdir()
            (llvm / "libiomp5md.dll").write_bytes(b"LLVM OpenMP Apache-2.0")
            found = {path.name: reason for path, reason in bundlelib.find_forbidden_files(root)}
            self.assertIn("libgomp-abc.so", found)
            self.assertIn("libportaudio64bit-asio.dll", found)
            self.assertIn("libiomp5md.dll", found)
            self.assertNotIn("libportaudio.so.2", found)
            self.assertEqual(found["libiomp5md.dll"], "Intel OpenMP runtime")
            self.assertEqual(len([name for name in found if name == "libiomp5md.dll"]), 1)

    def test_audio_and_sounddevice_patches(self):
        patched = bundlelib.patch_faster_whisper_audio("import numpy as np\nimport av\n\ndef decode():\n    return av.open\n")
        self.assertNotIn("import av\n", patched)
        original = "    else:\n        raise\n    import _sounddevice_data\n"
        updated = bundlelib.patch_sounddevice_linux("header\n" + original + "footer\n")
        self.assertIn("_libname = 'libportaudio.so.2'", updated)
        self.assertNotIn("raise\n    import _sounddevice_data", updated)

    def test_python_asset_names(self):
        linux = bundlelib.python_asset_name(bundlelib.Platform.LINUX, "x86_64")
        self.assertIn("x86_64-unknown-linux-gnu-install_only_stripped", linux)
        self.assertIn(bundlelib.PYTHON_BUILD_VERSION, linux)
        mac = bundlelib.python_asset_name(bundlelib.Platform.MACOS, "arm64")
        self.assertIn("aarch64-apple-darwin", mac)
        windows = bundlelib.python_asset_name(bundlelib.Platform.WINDOWS, "AMD64")
        self.assertIn("x86_64-pc-windows-msvc", windows)
        with self.assertRaises(RuntimeError):
            bundlelib.python_asset_name(bundlelib.Platform.WINDOWS, "arm64")

    def test_archive_name_and_checksum_line(self):
        name = bundlelib.archive_basename("0.1.0", bundlelib.Platform.LINUX, "x86_64")
        self.assertEqual(name, "Dictate-0.1.0-linux-x86_64.tar.gz")
        windows = bundlelib.archive_basename("0.1.0", bundlelib.Platform.WINDOWS, "amd64")
        self.assertTrue(windows.endswith(".zip"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "example.txt"
            path.write_text("abc", encoding="utf-8")
            line = bundlelib.sha256_line(path)
            self.assertTrue(line.endswith("  example.txt\n"))
            self.assertEqual(len(line.split("  ", 1)[0]), 64)

    def test_launchers_keep_cli_and_disable_telemetry(self):
        for system in bundlelib.Platform:
            files = bundlelib.launchers_for(system)
            combined = "\n".join(files.values())
            self.assertIn("HF_HUB_DISABLE_TELEMETRY=1", combined)
            self.assertNotIn("analytics", combined.lower())
            self.assertIn("-m dictate", combined)
        windows = bundlelib.launchers_for(bundlelib.Platform.WINDOWS)
        self.assertIn("\r\n", windows["Dictate.bat"])
        self.assertIn("--engine faster-whisper", windows["Dictate.bat"])
        self.assertNotIn("--engine", windows["dictate.bat"])
        linux = bundlelib.launchers_for(bundlelib.Platform.LINUX)
        self.assertIn("libasound.so.2", linux["Dictate.sh"])
        self.assertNotIn("libasound.so.2", linux["dictate"])
        self.assertIn("--engine faster-whisper", linux["Dictate.sh"])
        self.assertNotIn("--engine", linux["dictate"])
        note = bundlelib.start_here(bundlelib.Platform.WINDOWS, "0.1.0")
        self.assertNotIn("install Python", note)
        self.assertIn("demo.wav", note)

    def test_linux_preflight_snippet_is_valid_python(self):
        script = bundlelib.launchers_for(bundlelib.Platform.LINUX)["dictate"]
        start = script.index("<< 'PY'\n") + len("<< 'PY'\n")
        end = script.index("\nPY\n")
        compile(script[start:end], "linux-preflight.py", "exec")

    def test_version_and_inventory(self):
        text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
        self.assertEqual(bundlelib.read_project_version(text), "0.1.0")
        inventory = bundlelib.format_inventory([("numpy", "2.4.6", "BSD")])
        self.assertIn("numpy\t2.4.6\tBSD", inventory)

    def test_release_workflow_publishes_only_on_tags(self):
        workflow = (REPO / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn('tags:', workflow)
        self.assertIn("refs/tags/v", workflow)
        self.assertIn("gh release create", workflow)
        release_at = workflow.index("gh release create")
        condition_at = workflow.rindex("refs/tags/v", 0, release_at)
        self.assertLess(condition_at, release_at)
        self.assertIn("sha256sum", workflow)
        self.assertNotIn("git tag", workflow)
        self.assertNotIn("git push", workflow)

    def test_license_notes_cover_what_is_not_shipped(self):
        notes = (REPO / "release" / "LICENSES.md").read_text(encoding="utf-8")
        for phrase in ("ffmpeg", "PyAV", "LGPL", "GPL", "ASIO", "PortAudio", "PSF", "faster-whisper"):
            self.assertIn(phrase, notes)
        release_notes = (REPO / "release" / "RELEASE_NOTES.md").read_text(encoding="utf-8")
        self.assertIn("Windows", release_notes)
        self.assertIn("Mac", release_notes)
        self.assertIn("Linux", release_notes)
        self.assertIn("SHA256SUMS", release_notes)


class TestBuildModuleImports(unittest.TestCase):
    def test_build_script_imports(self):
        module = _load_build_module()
        self.assertTrue(callable(module.main))


if __name__ == "__main__":
    unittest.main()
