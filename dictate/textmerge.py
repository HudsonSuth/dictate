"""Word-level overlap dedupe between committed transcript and a new window."""

from __future__ import annotations


def merge(committed: str, raw: str) -> str:
    """Return the part of `raw` that is new relative to `committed`.

    Finds the longest k (in words) such that the last k words of `committed`
    equal the first k words of `raw`; appends raw[k:]. Empty/contained raw
    appends nothing.
    """
    raw = raw.strip()
    if not raw:
        return ""
    c_words = committed.split()
    r_words = raw.split()
    max_k = min(len(c_words), len(r_words))
    for k in range(max_k, -1, -1):
        if c_words[len(c_words) - k:] == r_words[:k]:
            return " ".join(r_words[k:])
    return raw
