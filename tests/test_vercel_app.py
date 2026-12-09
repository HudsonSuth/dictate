"""The Vercel page must stay a local-only notice, with no speech path."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("dictate_vercel_app", Path(__file__).resolve().parents[1] / "app.py")
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError("could not load app.py")
_APP = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_APP)


class TestVercelApp(unittest.IsolatedAsyncioTestCase):
    async def test_http_notice_does_not_mention_upload(self):
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)

        await _APP.app({"type": "http", "method": "POST", "path": "/"}, receive, send)
        self.assertEqual(sent[0]["status"], 200)
        body = sent[1]["body"].decode("utf-8")
        self.assertIn("does not receive audio", body)
        self.assertNotIn("upload", body.lower())

    async def test_non_http_scope_sends_nothing(self):
        sent = []

        async def receive():
            return {"type": "lifespan.startup"}

        async def send(message):
            sent.append(message)

        await _APP.app({"type": "lifespan"}, receive, send)
        self.assertEqual(sent, [])


if __name__ == "__main__":
    unittest.main()