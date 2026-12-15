"""Stdlib HTTP server: the PWA (static files) plus a small JSON API."""

from __future__ import annotations

import hmac
import json
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__
from .embeddings import EmbedderError
from .store import KINDS, MindrepoError, Repo

WEB_DIR = Path(__file__).parent / "web"
PLURAL = {"memories": "memory", "skills": "skill", "prompts": "prompt"}
MAX_BODY = 1_000_000
CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; manifest-src 'self'; worker-src 'self'; base-uri 'none'; "
    "frame-ancestors 'none'"
)
TYPES = {
    ".webmanifest": "application/manifest+json",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}


class MindrepoServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr: tuple[str, int], repo: Repo, token: str | None = None,
                 read_only: bool = False, verbose: bool = False):
        super().__init__(addr, Handler)
        self.repo = repo
        self.token = token or None
        self.read_only = read_only
        self.verbose = verbose


class Handler(BaseHTTPRequestHandler):
    server: MindrepoServer
    server_version = "Mindrepo/" + __version__

    def log_message(self, fmt: str, *args: object) -> None:
        if self.server.verbose:
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # ---- helpers ------------------------------------------------------------------------
    def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, obj: object) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(status, data, "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def _error(self, status: int, message: str, **extra: object) -> None:
        self._json(status, {"error": message, **extra})

    def _authorized(self) -> bool:
        tok = self.server.token
        if not tok:
            return True
        given = self.headers.get("X-Mindrepo-Token", "")
        return hmac.compare_digest(given.encode(), tok.encode())

    # ---- verbs --------------------------------------------------------------------------
    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path.startswith("/api/"):
            self._api("GET", url)
        else:
            self._static(url.path)

    def do_POST(self) -> None:
        self._api("POST", urlparse(self.path))

    def do_DELETE(self) -> None:
        self._api("DELETE", urlparse(self.path))

    # ---- static -------------------------------------------------------------------------
    def _static(self, path: str) -> None:
        rel = unquote(path).lstrip("/") or "index.html"
        base = WEB_DIR.resolve()
        target = (base / rel).resolve()
        if not target.is_relative_to(base) or not target.is_file():
            if "." not in Path(rel).name:  # client-side routes fall back to the app shell
                target = base / "index.html"
            else:
                self._error(404, "not found")
                return
        ctype = TYPES.get(target.suffix) or mimetypes.guess_type(target.name)[0] or "text/plain"
        cache = "no-cache" if target.name in ("sw.js", "index.html") else "public, max-age=300"
        self._send(200, target.read_bytes(), ctype, {"Cache-Control": cache})

    # ---- api ----------------------------------------------------------------------------
    def _api(self, method: str, url) -> None:
        parts = [unquote(p) for p in url.path.split("/") if p][1:]
        qs = parse_qs(url.query)
        repo = self.server.repo
        try:
            if parts == ["config"] and method == "GET":
                self._json(200, {"version": __version__, "readOnly": self.server.read_only,
                                 "needsToken": bool(self.server.token)})
                return
            if not self._authorized():
                self._error(401, "token required")
                return
            if parts == ["stats"] and method == "GET":
                self._json(200, repo.stats())
            elif parts == ["search"] and method == "GET":
                kind = (qs.get("kind") or ["all"])[0]
                res = repo.search(
                    (qs.get("q") or [""])[0],
                    kinds=None if kind == "all" else [kind],
                    tags=qs.get("tag"),
                    limit=min(int((qs.get("limit") or ["30"])[0]), 100),
                )
                self._json(200, {"results": res})
            elif len(parts) == 1 and parts[0] in PLURAL and method == "GET":
                kind = PLURAL[parts[0]]
                items = repo.list_items(kind)
                for it in items:
                    it.pop("body", None)
                self._json(200, {"items": items})
            elif len(parts) == 2 and parts[0] in PLURAL and method == "GET":
                kind = PLURAL[parts[0]]
                if kind == "skill" and qs.get("file"):
                    self._json(200, repo.load_skill(parts[1], qs["file"][0]))
                else:
                    self._json(200, repo.get(kind, parts[1]))
            elif parts == ["memories"] and method == "POST":
                self._guard_write()
                data = self._read_json()
                res = repo.remember(str(data.get("text", "")), tags=data.get("tags"),
                                    source=str(data.get("source") or "web"),
                                    force=bool(data.get("force")))
                self._json(201 if res["created"] else 409, res)
            elif len(parts) == 2 and parts[0] == "memories" and method == "DELETE":
                self._guard_write()
                self._json(200, repo.forget(parts[1]))
            else:
                self._error(404, "unknown endpoint")
        except PermissionError as exc:
            self._error(403, str(exc))
        except (MindrepoError, EmbedderError, ValueError) as exc:
            status = 404 if "not found" in str(exc) else 400
            self._error(status, str(exc))

    def _guard_write(self) -> None:
        if self.server.read_only:
            raise PermissionError("server is read-only")

    def _read_json(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("request body too large")
        data = json.loads(self.rfile.read(n) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data


def run(repo: Repo, host: str = "127.0.0.1", port: int = 8780, token: str | None = None,
        read_only: bool = False) -> None:
    if host not in ("127.0.0.1", "localhost", "::1") and not token and not read_only:
        print("warning: serving writable on %s without --token; anyone on the network can edit "
              "your memories. Use --token or --read-only." % host, file=sys.stderr)
    srv = MindrepoServer((host, port), repo, token=token, read_only=read_only, verbose=True)
    print("Mindrepo on http://%s:%d  (root: %s%s)" % (host, srv.server_port, repo.root,
          ", read-only" if read_only else ""))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


__all__ = ["KINDS", "MindrepoServer", "run"]
