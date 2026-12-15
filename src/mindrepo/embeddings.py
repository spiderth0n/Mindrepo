"""Optional embedding hooks. Nothing here runs unless you configure an embedder.

Set MINDREPO_EMBEDDER (or pass --embedder) to one of:

* hash                 built-in offline feature-hashing embedder (no model, deterministic)
* cmd:<command>        run <command>; text on stdin, JSON list of floats
                       (or {"embedding": [...]}) on stdout
* py:<module>:<func>   import module and call func(text) -> list[float]
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import os
import shlex
import subprocess
from collections.abc import Callable

from .dedupe import words


class EmbedderError(RuntimeError):
    pass


class Embedder:
    def __init__(self, name: str, fn: Callable[[str], list[float]]):
        self.name = name
        self._fn = fn

    def embed(self, text: str) -> list[float]:
        vec = [float(x) for x in self._fn(text)]
        if not vec:
            raise EmbedderError("embedder returned an empty vector")
        return vec


def hash_embed(text: str, dim: int = 256) -> list[float]:
    """Signed feature hashing of unigrams and bigrams, L2 normalised."""
    vec = [0.0] * dim
    toks = words(text)
    grams = toks + [a + " " + b for a, b in zip(toks, toks[1:], strict=False)]
    for g in grams:
        h = hashlib.md5(g.encode("utf-8"), usedforsecurity=False).digest()
        idx = int.from_bytes(h[:4], "little") % dim
        vec[idx] += 1.0 if h[4] & 1 else -1.0
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec] if norm else vec


def _cmd_embedder(command: str) -> Callable[[str], list[float]]:
    argv = shlex.split(command)
    if not argv:
        raise EmbedderError("empty embed command")

    def run(text: str) -> list[float]:
        try:
            proc = subprocess.run(
                argv, input=text, capture_output=True, text=True, timeout=120, check=True
            )
            data = json.loads(proc.stdout)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            raise EmbedderError("embed command failed: %s" % exc) from exc
        if isinstance(data, dict):
            data = data.get("embedding", [])
        return list(data)

    return run


def _py_embedder(spec: str) -> Callable[[str], list[float]]:
    module, _, func = spec.partition(":")
    if not module or not func:
        raise EmbedderError("py embedder must look like py:module:function")
    fn = getattr(importlib.import_module(module), func, None)
    if not callable(fn):
        raise EmbedderError("%s:%s is not callable" % (module, func))
    return fn


def get_embedder(spec: str | None = None) -> Embedder | None:
    spec = (spec if spec is not None else os.environ.get("MINDREPO_EMBEDDER", "")).strip()
    if not spec or spec.lower() == "none":
        return None
    if spec == "hash":
        return Embedder("hash-256", hash_embed)
    if spec.startswith("cmd:"):
        return Embedder(spec, _cmd_embedder(spec[4:]))
    if spec.startswith("py:"):
        return Embedder(spec, _py_embedder(spec[3:]))
    raise EmbedderError("unknown embedder %r (use hash, cmd:..., or py:module:func)" % spec)


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0
