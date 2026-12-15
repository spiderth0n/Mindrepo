"""The repo-backed store.

Markdown files are the source of truth; SQLite FTS5 is a rebuildable index in .mindrepo/.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from . import dedupe, frontmatter
from .embeddings import Embedder, cosine, get_embedder

KINDS = ("memory", "skill", "prompt")
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,119}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_FILE_BYTES = 200_000
MARK_OPEN, MARK_CLOSE = "\x01", "\x02"

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, key TEXT NOT NULL, path TEXT NOT NULL,
  title TEXT, tags TEXT, date TEXT, source TEXT, description TEXT, body TEXT,
  mtime INTEGER, size INTEGER, hash TEXT, UNIQUE(kind, key));
CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
  title, tags, description, body, tokenize='porter unicode61');
CREATE TABLE IF NOT EXISTS embeddings(
  doc_id INTEGER PRIMARY KEY, model TEXT, hash TEXT, vec TEXT);
"""

SELECT_COLS = (
    "d.id, d.kind, d.key, d.path, d.title, d.tags, d.date, d.source, d.description, d.body"
)


class MindrepoError(Exception):
    """A user-facing error (bad id, duplicate, missing item, ...)."""


def plain(text: str) -> str:
    return text.replace(MARK_OPEN, "").replace(MARK_CLOSE, "")


def check_key(key: str, what: str = "id") -> str:
    if not isinstance(key, str) or not KEY_RE.match(key):
        raise MindrepoError("invalid %s %r (use lowercase letters, digits, - and _)" % (what, key))
    return key


def find_root(start: str | os.PathLike | None = None) -> Path:
    """MINDREPO_ROOT, else the nearest parent holding memories/ or .mindrepo/, else cwd."""
    env = os.environ.get("MINDREPO_ROOT")
    if env and start is None:
        return Path(env).expanduser().resolve()
    cur = Path(start or Path.cwd()).resolve()
    for cand in [cur, *cur.parents]:
        if (cand / "memories").is_dir() or (cand / ".mindrepo").is_dir():
            return cand
    return cur


def slugify(text: str, max_words: int = 6) -> str:
    ws = re.findall(r"[a-z0-9]+", text.lower())[:max_words]
    return "-".join(ws)[:60] or "note"


@dataclass
class Entry:
    kind: str
    key: str
    path: Path
    rel: str
    mtime: int
    size: int


def fts_query(query: str) -> str:
    terms = re.findall(r"\w+", query.lower(), re.UNICODE)
    return " OR ".join('"%s"*' % t.replace('"', "") for t in terms[:24])


def _snippet(row: sqlite3.Row) -> str:
    snip = row["snip"] or ""
    return snip if snip else (row["body"] or "")[:160].replace("\n", " ")


class Repo:
    def __init__(self, root: str | os.PathLike):
        self.root = Path(root).expanduser().resolve()
        self.memories_dir = self.root / "memories"
        self.skills_dir = self.root / "skills"
        self.prompts_dir = self.root / "prompts"
        self.db_path = self.root / ".mindrepo" / "index.db"

    # ---- layout -------------------------------------------------------------------------
    def init(self) -> None:
        for d in (self.memories_dir, self.skills_dir, self.prompts_dir):
            d.mkdir(parents=True, exist_ok=True)
            if not any(d.iterdir()):
                (d / ".gitkeep").touch()

    def scan(self) -> list[Entry]:
        out: list[Entry] = []

        def add(kind: str, key: str, path: Path) -> None:
            st = path.stat()
            rel = path.relative_to(self.root).as_posix()
            out.append(Entry(kind, key, path, rel, st.st_mtime_ns, st.st_size))

        if self.memories_dir.is_dir():
            for p in sorted(self.memories_dir.glob("*.md")):
                if KEY_RE.match(p.stem):
                    add("memory", p.stem, p)
        if self.skills_dir.is_dir():
            for d in sorted(self.skills_dir.iterdir()):
                if d.is_dir() and KEY_RE.match(d.name) and (d / "SKILL.md").is_file():
                    add("skill", d.name, d / "SKILL.md")
        if self.prompts_dir.is_dir():
            prompts = [*self.prompts_dir.glob("*.md"), *self.prompts_dir.glob("*.txt")]
            for p in sorted(prompts):
                if KEY_RE.match(p.stem):
                    add("prompt", p.stem, p)
        return out

    def _load(self, e: Entry) -> dict:
        text = e.path.read_text(encoding="utf-8", errors="replace")
        meta, body = frontmatter.parse(text)
        first = next((ln.strip().lstrip("#").strip() for ln in body.splitlines() if ln.strip()), "")
        title = str(meta.get("title") or meta.get("name") or "") or first[:80] or e.key
        desc = str(meta.get("description") or "")
        if e.kind == "skill":
            title = str(meta.get("name") or e.key)
            desc = desc or first[:200]
        return {
            "kind": e.kind,
            "key": e.key,
            "path": e.rel,
            "title": title,
            "tags": frontmatter.norm_tags(meta.get("tags")),
            "date": str(meta.get("date") or ""),
            "source": str(meta.get("source") or ""),
            "description": desc,
            "body": body.strip("\n"),
            "hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "mtime": e.mtime,
            "size": e.size,
        }

    # ---- index --------------------------------------------------------------------------
    @contextlib.contextmanager
    def db(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.db_path, timeout=15)
        con.row_factory = sqlite3.Row
        try:
            try:
                con.executescript(SCHEMA)
            except sqlite3.OperationalError as exc:
                raise MindrepoError("SQLite FTS5 is unavailable: %s" % exc) from exc
            self._sync(con)
            yield con
        finally:
            con.close()

    def _sync(self, con: sqlite3.Connection) -> None:
        existing = {
            (r["kind"], r["key"]): r
            for r in con.execute("SELECT id, kind, key, mtime, size FROM docs")
        }
        seen: set[tuple[str, str]] = set()
        for e in self.scan():
            k = (e.kind, e.key)
            seen.add(k)
            row = existing.get(k)
            if row and row["mtime"] == e.mtime and row["size"] == e.size:
                continue
            d = self._load(e)
            tags = " ".join(d["tags"])
            cols = (d["path"], d["title"], tags, d["date"], d["source"], d["description"],
                    d["body"], d["mtime"], d["size"], d["hash"])
            if row:
                con.execute(
                    "UPDATE docs SET path=?, title=?, tags=?, date=?, source=?, description=?, "
                    "body=?, mtime=?, size=?, hash=? WHERE id=?", (*cols, row["id"]))
                con.execute("DELETE FROM docs_fts WHERE rowid=?", (row["id"],))
                doc_id = row["id"]
            else:
                cur = con.execute(
                    "INSERT INTO docs(path, title, tags, date, source, description, body, "
                    "mtime, size, hash, kind, key) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (*cols, d["kind"], d["key"]))
                doc_id = cur.lastrowid
            con.execute(
                "INSERT INTO docs_fts(rowid, title, tags, description, body) VALUES(?,?,?,?,?)",
                (doc_id, d["title"], tags, d["description"], d["body"]))
        for k, row in existing.items():
            if k not in seen:
                con.execute("DELETE FROM docs WHERE id=?", (row["id"],))
                con.execute("DELETE FROM docs_fts WHERE rowid=?", (row["id"],))
                con.execute("DELETE FROM embeddings WHERE doc_id=?", (row["id"],))
        con.commit()

    def reindex(self) -> dict:
        if self.db_path.exists():
            self.db_path.unlink()
        return self.stats()

    def stats(self) -> dict:
        with self.db() as con:
            counts = dict.fromkeys(KINDS, 0)
            for r in con.execute("SELECT kind, COUNT(*) AS n FROM docs GROUP BY kind"):
                counts[r["kind"]] = r["n"]
            emb = con.execute("SELECT COUNT(*) AS n FROM embeddings").fetchone()["n"]
        return {"root": str(self.root), "counts": counts, "embeddings": emb}

    # ---- embeddings ---------------------------------------------------------------------
    def embed(self, embedder: Embedder | None = None) -> int:
        embedder = embedder or get_embedder()
        if embedder is None:
            raise MindrepoError("no embedder configured (set MINDREPO_EMBEDDER or --embedder)")
        with self.db() as con:
            return self._embed_missing(con, embedder)

    def _embed_missing(self, con: sqlite3.Connection, embedder: Embedder) -> int:
        n = 0
        rows = con.execute(
            "SELECT d.id, d.title, d.description, d.body, d.hash, e.model AS m, e.hash AS h "
            "FROM docs d LEFT JOIN embeddings e ON e.doc_id = d.id").fetchall()
        for r in rows:
            if r["m"] == embedder.name and r["h"] == r["hash"]:
                continue
            text = "\n".join([r["title"] or "", r["description"] or "", r["body"] or ""])
            con.execute(
                "INSERT OR REPLACE INTO embeddings(doc_id, model, hash, vec) VALUES(?,?,?,?)",
                (r["id"], embedder.name, r["hash"], json.dumps(embedder.embed(text))))
            n += 1
        con.commit()
        return n

    # ---- search -------------------------------------------------------------------------
    def search(
        self,
        query: str = "",
        kinds: list[str] | None = None,
        tags: object = None,
        limit: int = 10,
        semantic: bool | None = None,
        embedder: Embedder | None = None,
        include_body: bool = False,
    ) -> list[dict]:
        """Full-text search (bm25). With an embedder, results are fused with vector similarity."""
        kind_list = [k for k in (kinds or []) if k in KINDS]
        want_tags = frontmatter.norm_tags(tags)
        if embedder is None:
            embedder = get_embedder()
        if semantic is True and embedder is None:
            raise MindrepoError("semantic search needs an embedder (MINDREPO_EMBEDDER/--embedder)")
        use_sem = bool(query.strip()) and embedder is not None and semantic is not False
        filt, params = "", []
        if kind_list:
            filt = " AND d.kind IN (%s)" % ",".join("?" * len(kind_list))
            params = list(kind_list)
        q = fts_query(query)
        with self.db() as con:
            if q:
                rows = con.execute(
                    "SELECT %s, snippet(docs_fts, -1, char(1), char(2), '…', 14) AS snip, "
                    "bm25(docs_fts, 5.0, 3.0, 2.0, 1.0) AS rank FROM docs_fts "
                    "JOIN docs d ON d.id = docs_fts.rowid WHERE docs_fts MATCH ?%s "
                    "ORDER BY rank LIMIT 500" % (SELECT_COLS, filt), [q, *params]).fetchall()
            else:
                rows = con.execute(
                    "SELECT %s, '' AS snip, 0.0 AS rank FROM docs d WHERE 1=1%s "
                    "ORDER BY d.date DESC, d.key LIMIT 500" % (SELECT_COLS, filt),
                    params).fetchall()
            scored: dict[int, dict] = {}
            for i, r in enumerate(rows):
                scored[r["id"]] = {"row": r, "score": -float(r["rank"]), "rrf": 1.0 / (60 + i)}
            if use_sem and embedder is not None:
                self._embed_missing(con, embedder)
                qv = embedder.embed(query)
                sims = []
                for r in con.execute(
                    "SELECT e.doc_id, e.vec FROM embeddings e JOIN docs d ON d.id = e.doc_id "
                    "WHERE e.model = ?%s" % filt, [embedder.name, *params]):
                    s = cosine(qv, json.loads(r["vec"]))
                    if s > 0.05:
                        sims.append((s, r["doc_id"]))
                sims.sort(reverse=True)
                for rank, (s, doc_id) in enumerate(sims[:50]):
                    if doc_id not in scored:
                        row = con.execute(
                            "SELECT %s, '' AS snip, 0.0 AS rank FROM docs d WHERE d.id=?"
                            % SELECT_COLS, (doc_id,)).fetchone()
                        scored[doc_id] = {"row": row, "score": 0.0, "rrf": 0.0}
                    scored[doc_id]["rrf"] += 1.0 / (60 + rank)
                    scored[doc_id]["sem"] = round(s, 4)
        items = list(scored.values())
        if use_sem:
            items.sort(key=lambda x: -x["rrf"])
        out: list[dict] = []
        for it in items:
            r = it["row"]
            tgs = r["tags"].split() if r["tags"] else []
            if want_tags and not all(t in tgs for t in want_tags):
                continue
            res = {
                "kind": r["kind"], "key": r["key"], "title": r["title"], "tags": tgs,
                "date": r["date"], "source": r["source"], "description": r["description"],
                "path": r["path"], "snippet": _snippet(r),
                "score": round(it["rrf"] * 1000 if use_sem else it["score"], 4),
            }
            if "sem" in it:
                res["semantic_similarity"] = it["sem"]
            if include_body:
                res["body"] = r["body"] or ""
            out.append(res)
            if len(out) >= max(1, limit):
                break
        return out

    # ---- read ---------------------------------------------------------------------------
    def _entry(self, kind: str, key: str) -> Entry:
        check_key(key, "id" if kind == "memory" else "name")
        for e in self.scan():
            if e.kind == kind and e.key == key:
                return e
        raise MindrepoError("%s %r not found" % (kind, key))

    def get(self, kind: str, key: str) -> dict:
        d = self._load(self._entry(kind, key))
        for k in ("hash", "mtime", "size"):
            d.pop(k)
        if kind == "skill":
            d["files"] = self.skill_files(key)
        return d

    def list_items(self, kind: str) -> list[dict]:
        return [self.get(kind, e.key) for e in self.scan() if e.kind == kind]

    # ---- memories -----------------------------------------------------------------------
    def _write_memory(self, key: str, text: str, tags: list[str], date: str, source: str) -> Path:
        self.memories_dir.mkdir(parents=True, exist_ok=True)
        path = self.memories_dir / (key + ".md")
        tmp = path.with_suffix(".md.tmp")
        tmp.write_text(
            frontmatter.dump({"date": date, "tags": tags, "source": source}, text),
            encoding="utf-8")
        tmp.replace(path)
        return path

    def _new_key(self, date: str, text: str) -> str:
        base = "%s-%s" % (date, slugify(text))
        key, n = base, 2
        while (self.memories_dir / (key + ".md")).exists():
            key = "%s-%d" % (base, n)
            n += 1
        return key

    def remember(
        self,
        text: str,
        tags: object = None,
        source: str = "",
        date: str | None = None,
        force: bool = False,
        threshold: float = dedupe.DEFAULT_THRESHOLD,
    ) -> dict:
        text = (text or "").strip()
        if not text:
            raise MindrepoError("nothing to remember: text is empty")
        if len(text.encode("utf-8")) > MAX_FILE_BYTES:
            raise MindrepoError("memory is too large")
        date = date or dt.date.today().isoformat()
        if not DATE_RE.match(date):
            raise MindrepoError("date must look like YYYY-MM-DD")
        if not force:
            with self.db() as con:
                existing = [(r["key"], r["body"]) for r in
                            con.execute("SELECT key, body FROM docs WHERE kind='memory'")]
            dup = dedupe.find_duplicate(text, existing, threshold)
            if dup:
                return {"created": False, "duplicate_of": dup[0], "similarity": round(dup[1], 3)}
        key = self._new_key(date, text)
        path = self._write_memory(key, text, frontmatter.norm_tags(tags), date, source or "cli")
        return {"created": True, "id": key, "path": path.relative_to(self.root).as_posix()}

    def forget(self, key: str) -> dict:
        self._entry("memory", key).path.unlink()
        return {"forgotten": key}

    def find_duplicates(
        self, threshold: float = dedupe.DEFAULT_THRESHOLD, apply: bool = False
    ) -> list[dict]:
        with self.db() as con:
            rows = con.execute(
                "SELECT key, body FROM docs WHERE kind='memory' ORDER BY date, key").fetchall()
        groups = dedupe.find_groups([(r["key"], r["body"]) for r in rows], threshold)
        if apply:
            for g in groups:
                for d in g["duplicates"]:
                    self.forget(d["key"])
        return groups

    # ---- skills -------------------------------------------------------------------------
    def skill_files(self, name: str) -> list[str]:
        d = self.skills_dir / check_key(name, "skill name")
        if not d.is_dir():
            raise MindrepoError("skill %r not found" % name)
        return sorted(
            p.relative_to(d).as_posix()
            for p in d.rglob("*")
            if p.is_file() and not p.name.startswith(".")
        )

    def list_skills(self) -> list[dict]:
        return [
            {"name": s["key"], "title": s["title"], "description": s["description"],
             "tags": s["tags"], "files": s["files"]}
            for s in self.list_items("skill")
        ]

    def load_skill(self, name: str, file: str | None = None) -> dict:
        self._entry("skill", name)
        base = (self.skills_dir / name).resolve()
        if file:
            target = (base / file).resolve()
            if not target.is_relative_to(base) or not target.is_file():
                raise MindrepoError("file %r not found in skill %r" % (file, name))
            if target.stat().st_size > MAX_FILE_BYTES:
                raise MindrepoError("file is too large to load")
            try:
                content = target.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                raise MindrepoError("file is not UTF-8 text") from None
            return {"name": name, "file": target.relative_to(base).as_posix(), "content": content}
        s = self.get("skill", name)
        return {"name": name, "description": s["description"], "instructions": s["body"],
                "files": s["files"]}

    def new_skill(self, name: str, description: str = "") -> Path:
        check_key(name, "skill name")
        d = self.skills_dir / name
        if d.exists():
            raise MindrepoError("skill %r already exists" % name)
        d.mkdir(parents=True)
        meta = {"name": name, "description": description or "Describe when to use this skill."}
        body = "# %s\n\n## When to use\n\n- \n\n## Steps\n\n1. \n" % name.replace("-", " ").title()
        (d / "SKILL.md").write_text(frontmatter.dump(meta, body), encoding="utf-8")
        return d / "SKILL.md"

    # ---- prompts ------------------------------------------------------------------------
    def search_prompts(self, query: str = "", limit: int = 5) -> list[dict]:
        res = self.search(query, kinds=["prompt"], limit=limit, include_body=True, semantic=False)
        for r in res:
            r["content"] = r.pop("body")[:4000]
        return res
