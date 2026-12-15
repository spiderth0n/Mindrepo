"""Import / export: a single JSON bundle holding memories, skills and prompts."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from . import dedupe
from .frontmatter import norm_tags
from .store import DATE_RE, KEY_RE, MAX_FILE_BYTES, MindrepoError, Repo

FORMAT = "mindrepo.bundle"
VERSION = 1


def export_bundle(repo: Repo, kinds: list[str] | None = None) -> dict:
    kinds = kinds or ["memory", "skill", "prompt"]
    now = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    bundle: dict = {"format": FORMAT, "version": VERSION, "exported_at": now,
                    "memories": [], "skills": [], "prompts": []}
    if "memory" in kinds:
        for m in repo.list_items("memory"):
            bundle["memories"].append({"id": m["key"], "date": m["date"], "tags": m["tags"],
                                       "source": m["source"], "text": m["body"]})
    if "skill" in kinds:
        for s in repo.list_skills():
            files = {}
            for rel in s["files"]:
                p = repo.skills_dir / s["name"] / rel
                if p.stat().st_size <= MAX_FILE_BYTES:
                    try:
                        files[rel] = p.read_text(encoding="utf-8")
                    except UnicodeDecodeError:
                        continue
            bundle["skills"].append({"name": s["name"], "files": files})
    if "prompt" in kinds:
        for e in repo.scan():
            if e.kind == "prompt":
                bundle["prompts"].append({"name": e.key, "filename": e.path.name,
                                          "content": e.path.read_text(encoding="utf-8")})
    return bundle


def _safe_rel(rel: str) -> str:
    p = Path(rel)
    if not rel or p.is_absolute() or ".." in p.parts or "\\" in rel:
        raise MindrepoError("unsafe path in bundle: %r" % rel)
    return p.as_posix()


def import_bundle(repo: Repo, bundle: dict, overwrite: bool = False) -> dict:
    """Merge a bundle into the repo. Existing ids are kept and near-duplicates are skipped."""
    if not isinstance(bundle, dict) or bundle.get("format") != FORMAT:
        raise MindrepoError("not a mindrepo bundle (format must be %r)" % FORMAT)
    if bundle.get("version") != VERSION:
        raise MindrepoError("unsupported bundle version %r" % bundle.get("version"))
    stats = {"memories": 0, "skills": 0, "prompts": 0, "skipped_existing": 0,
             "skipped_duplicates": 0}
    with repo.db() as con:
        existing = [(r["key"], r["body"]) for r in
                    con.execute("SELECT key, body FROM docs WHERE kind='memory'")]
    for m in bundle.get("memories", []):
        key = str(m.get("id", ""))
        if not KEY_RE.match(key):
            raise MindrepoError("invalid memory id in bundle: %r" % key)
        text = str(m.get("text", "")).strip()
        date = str(m.get("date") or dt.date.today().isoformat())
        if not text or not DATE_RE.match(date):
            raise MindrepoError("invalid memory %r in bundle" % key)
        path = repo.memories_dir / (key + ".md")
        if path.exists() and not overwrite:
            stats["skipped_existing"] += 1
            continue
        if not path.exists() and dedupe.find_duplicate(text, existing):
            stats["skipped_duplicates"] += 1
            continue
        repo._write_memory(key, text, norm_tags(m.get("tags")), date,
                           str(m.get("source") or "import"))
        existing.append((key, text))
        stats["memories"] += 1
    for s in bundle.get("skills", []):
        name = str(s.get("name", ""))
        if not KEY_RE.match(name):
            raise MindrepoError("invalid skill name in bundle: %r" % name)
        files = s.get("files", {})
        if "SKILL.md" not in files:
            raise MindrepoError("skill %r has no SKILL.md" % name)
        d = repo.skills_dir / name
        if d.exists() and not overwrite:
            stats["skipped_existing"] += 1
            continue
        for rel, content in files.items():
            target = d / _safe_rel(rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(content), encoding="utf-8")
        stats["skills"] += 1
    for p in bundle.get("prompts", []):
        name = str(p.get("name", ""))
        fname = str(p.get("filename") or (name + ".md"))
        if not KEY_RE.match(name) or fname not in (name + ".md", name + ".txt"):
            raise MindrepoError("invalid prompt in bundle: %r" % name)
        repo.prompts_dir.mkdir(parents=True, exist_ok=True)
        target = repo.prompts_dir / fname
        if target.exists() and not overwrite:
            stats["skipped_existing"] += 1
            continue
        target.write_text(str(p.get("content", "")), encoding="utf-8")
        stats["prompts"] += 1
    return stats
