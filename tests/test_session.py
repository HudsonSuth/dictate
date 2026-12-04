import json
import tempfile
import unittest
from pathlib import Path

from dictate.asr import ScriptedASR
from dictate.errors import DictateError
from dictate.session import Dictation
from helpers import make_wav


class TestSession(unittest.TestCase):
    def test_end_to_end_dedupe(self):
        with tempfile.TemporaryDirectory() as d:
            src = make_wav(Path(d) / "in.wav", dur=10.0)  # windows at 0,3,6
            script = {"texts": [
                "hello world this is",
                "this is a test",
                "a test of merging",
            ]}
            session = Dictation(ScriptedASR(script), seconds=4.0, overlap=1.0)
            events = session.run_file(src)
            partials = [e.text for e in events if e.kind == "partial"]
            finals = [e.text for e in events if e.kind == "final"]
            self.assertEqual(partials, script["texts"])
            self.assertEqual(finals, [
                "hello world this is",
                "hello world this is a test",
                "hello world this is a test of merging",
            ])

    def test_empty_window_commits_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            src = make_wav(Path(d) / "in.wav", dur=7.0)  # windows 0,3
            session = Dictation(ScriptedASR({"texts": ["hello there", ""]}), seconds=4.0, overlap=1.0)
            events = session.run_file(src)
            finals = [e.text for e in events if e.kind == "final"]
            self.assertEqual(finals, ["hello there"])

    def test_engine_failure_names_window_and_preserves_committed(self):
        with tempfile.TemporaryDirectory() as d:
            src = make_wav(Path(d) / "in.wav", dur=7.0)
            session = Dictation(ScriptedASR({"texts": ["hello there", None]}), seconds=4.0, overlap=1.0)
            with self.assertRaises(DictateError) as ctx:
                session.run_file(src)
            self.assertIn("3.0", str(ctx.exception))

    def test_bad_window_params(self):
        with self.assertRaises(DictateError):
            Dictation(ScriptedASR({}), seconds=1.0, overlap=1.0)


class TestCli(unittest.TestCase):
    def test_cli_file_mode(self):
        import contextlib
        import io
        from dictate.cli import main

        with tempfile.TemporaryDirectory() as d:
            src = make_wav(Path(d) / "in.wav", dur=7.0)
            script = Path(d) / "s.json"
            script.write_text(json.dumps({"texts": ["hello world", "world again"]}))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main([str(src), "--seconds", "4", "--overlap", "1", "--script", str(script)])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("... hello world", out)
            self.assertIn("hello world again", out)  # final, deduped

    def test_cli_no_engine(self):
        import contextlib
        import io
        from dictate.cli import main

        with tempfile.TemporaryDirectory() as d:
            src = make_wav(Path(d) / "in.wav", dur=5.0)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = main([str(src)])
            self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
