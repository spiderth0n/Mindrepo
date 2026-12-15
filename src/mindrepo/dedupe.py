"""Duplicate detection: exact (normalised hash) and near-duplicate (shingle Jaccard)."""

from __future__ import annotations

import hashlib
import re

DEFAULT_THRESHOLD = 0.85
_WORD = re.compile(r"\w+", re.UNICODE)


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def normalize(text: str) -> str:
    return " ".join(words(text))


def fingerprint(text: str) -> str:
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def shingles(text: str, size: int = 3) -> set[tuple[str, ...]]:
    w = words(text)
    if not w:
        return set()
    n = min(size, len(w))
    return {tuple(w[i : i + n]) for i in range(len(w) - n + 1)}


def similarity(a: str, b: str) -> float:
    """Jaccard similarity of word 3-gram shingles, 1.0 for identical normalised text."""
    if normalize(a) == normalize(b):
        return 1.0
    sa, sb = shingles(a), shingles(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def find_duplicate(
    text: str, existing: list[tuple[str, str]], threshold: float = DEFAULT_THRESHOLD
) -> tuple[str, float] | None:
    """Return (key, similarity) of the closest existing item at or above threshold."""
    best: tuple[str, float] | None = None
    for key, other in existing:
        sim = similarity(text, other)
        if sim >= threshold and (best is None or sim > best[1]):
            best = (key, sim)
    return best


def find_groups(items: list[tuple[str, str]], threshold: float = DEFAULT_THRESHOLD) -> list[dict]:
    """Group near-duplicates. Items must be ordered oldest first; the oldest is kept."""
    groups: list[dict] = []
    claimed: set[str] = set()
    for i, (key, text) in enumerate(items):
        if key in claimed:
            continue
        dups = []
        for other_key, other_text in items[i + 1 :]:
            if other_key in claimed:
                continue
            sim = similarity(text, other_text)
            if sim >= threshold:
                dups.append({"key": other_key, "similarity": round(sim, 3)})
                claimed.add(other_key)
        if dups:
            groups.append({"keep": key, "duplicates": dups})
    return groups
