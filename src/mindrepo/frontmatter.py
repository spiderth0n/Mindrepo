"""A tiny, dependency-free front matter reader/writer (a safe YAML subset)."""

from __future__ import annotations

import json
import re

_KEY = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.*)$")
_PLAIN = re.compile(r"^[A-Za-z0-9_./][A-Za-z0-9_ ./@+-]*$")
_RESERVED = {"true", "false", "null", "yes", "no", "~"}


def _unquote(value: str) -> str:
    v = value.strip()
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        try:
            return str(json.loads(v))
        except ValueError:
            return v[1:-1]
    if len(v) >= 2 and v[0] == "'" and v[-1] == "'":
        return v[1:-1].replace("''", "'")
    return v


def _split_list(value: str) -> list[str]:
    inner = value.strip()[1:-1]
    items: list[str] = []
    cur = ""
    quote = ""
    for ch in inner:
        if quote:
            cur += ch
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
            cur += ch
        elif ch == ",":
            items.append(cur)
            cur = ""
        else:
            cur += ch
    items.append(cur)
    return [_unquote(i) for i in items if i.strip()]


def parse(text: str) -> tuple[dict, str]:
    """Split a document into (metadata, body). No front matter gives ({}, text)."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    after = text[end + 4 :]
    if after and not after.startswith("\n"):
        return {}, text
    header = text[4:end] if end > 4 else ""
    body = after.lstrip("\n")
    meta: dict = {}
    last: str | None = None
    for line in header.split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and last is not None:
            cur = meta.get(last)
            if not isinstance(cur, list):
                cur = [] if cur in ("", None) else [cur]
                meta[last] = cur
            cur.append(_unquote(stripped[2:]))
            continue
        m = _KEY.match(line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            last = key
            if val.startswith("[") and val.endswith("]"):
                meta[key] = _split_list(val)
            else:
                meta[key] = _unquote(val)
    return meta, body


def _scalar(value: object) -> str:
    s = str(value)
    if s and _PLAIN.match(s) and not s.endswith(" ") and s.lower() not in _RESERVED:
        return s
    return json.dumps(s, ensure_ascii=False)


def dump(meta: dict, body: str) -> str:
    """Render metadata + body back to a Markdown document with front matter."""
    lines = ["---"]
    for key, val in meta.items():
        if val is None or val == "" or val == []:
            continue
        if isinstance(val, (list, tuple)):
            lines.append("%s: [%s]" % (key, ", ".join(_scalar(v) for v in val)))
        else:
            lines.append("%s: %s" % (key, _scalar(val)))
    lines.append("---")
    return "\n".join(lines) + "\n\n" + body.strip("\n") + "\n"


def norm_tags(value: object) -> list[str]:
    """Normalise tags: lowercase, no '#', whitespace to '-', de-duplicated, order kept."""
    if value is None:
        return []
    items = value.split(",") if isinstance(value, str) else list(value)  # type: ignore[arg-type]
    out: list[str] = []
    for item in items:
        t = re.sub(r"\s+", "-", str(item).strip().lstrip("#").lower())
        if t and t not in out:
            out.append(t)
    return out
