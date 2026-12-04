import tempfile
import unittest
from pathlib import Path

from dictate import capture
from dictate.errors import DictateError
from helpers import make_wav


class TestFileChunks(unittest.TestCase):
    def test_window_starts_and_count(self):
        with tempfile.TemporaryDirectory() as d:
            src = make_wav(Path(d) / "in.wav", dur=10.0)
            chunks = capture.file_chunks(src, seconds=4.0, overlap=1.0, workdir=Path(d) / "w")
            starts = [round(s, 3) for s, _ in chunks]
            self.assertEqual(starts, [0.0, 3.0, 6.0])  # step = 3s; last window 6-10s

    def test_last_partial_window_kept_if_not_sliver(self):
        with tempfile.TemporaryDirectory() as d:
            src = make_wav(Path(d) / "in.wav", dur=10.5)
            chunks = capture.file_chunks(src, seconds=4.0, overlap=1.0, workdir=Path(d) / "w")
            self.assertEqual([round(s, 3) for s, _ in chunks], [0.0, 3.0, 6.0, 9.0])

    def test_trailing_sliver_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            src = make_wav(Path(d) / "in.wav", dur=9.5)  # windows 0-4,3-7,6-9.5? 9.5-6=3.5>1 kept
            chunks = capture.file_chunks(src, seconds=4.0, overlap=1.0, workdir=Path(d) / "w")
            self.assertEqual([round(s, 3) for s, _ in chunks], [0.0, 3.0, 6.0])
        with tempfile.TemporaryDirectory() as d:
            src = make_wav(Path(d) / "in.wav", dur=6.5)  # 6.5-3=3.5 kept, next start 6.0 -> 0.5s sliver skipped
            chunks = capture.file_chunks(src, seconds=4.0, overlap=1.0, workdir=Path(d) / "w")
            self.assertEqual([round(s, 3) for s, _ in chunks], [0.0, 3.0])

    def test_resamples_to_16k(self):
        with tempfile.TemporaryDirectory() as d:
            src = make_wav(Path(d) / "in.wav", sr=44100, dur=5.0)
            chunks = capture.file_chunks(src, seconds=4.0, overlap=1.0, workdir=Path(d) / "w")
            data = capture.read_wav_mono(chunks[0][1])
            self.assertEqual(len(data), 4 * 16000)

    def test_bad_params(self):
        with tempfile.TemporaryDirectory() as d:
            src = make_wav(Path(d) / "in.wav", dur=5.0)
            with self.assertRaises(DictateError):
                capture.file_chunks(src, seconds=0, overlap=0, workdir=Path(d) / "w")
            with self.assertRaises(DictateError):
                capture.file_chunks(src, seconds=2.0, overlap=2.0, workdir=Path(d) / "w")

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(DictateError):
                capture.file_chunks(Path(d) / "nope.wav", 4.0, 1.0, Path(d) / "w")


if __name__ == "__main__":
    unittest.main()
