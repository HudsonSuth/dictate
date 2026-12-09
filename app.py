"""Vercel entrypoint for the two linked projects.

Dictate itself is a local command-line program. This page does not receive
audio and does not transcribe speech.
"""

from __future__ import annotations

_BODY = (
    "Dictate runs on your computer. This site does not receive audio "
    "and does not transcribe speech.\n"
).encode("utf-8")


async def app(scope, receive, send):
    """ASGI application. Vercel loads the name ``app`` from this module."""
    del receive
    if scope.get("type") != "http":
        return
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [
                [b"content-type", b"text/plain; charset=utf-8"],
                [b"content-length", str(len(_BODY)).encode("ascii")],
            ],
        }
    )
    await send({"type": "http.response.body", "body": _BODY})
