import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from mindrepo.server import WEB_DIR, MindrepoServer


@pytest.fixture
def make_server(repo):
    servers = []

    def make(**kw):
        srv = MindrepoServer(("127.0.0.1", 0), repo, **kw)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return "http://127.0.0.1:%d" % srv.server_port

    yield make
    for s in servers:
        s.shutdown()
        s.server_close()


def http(url, method="GET", data=None, headers=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def test_pwa_assets_present_and_valid():
    manifest = json.loads((WEB_DIR / "manifest.webmanifest").read_text())
    assert manifest["display"] == "standalone" and manifest["start_url"] == "/"
    sizes = {i["sizes"] for i in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes
    for icon in manifest["icons"]:
        assert (WEB_DIR / icon["src"].lstrip("/")).is_file()
    html = (WEB_DIR / "index.html").read_text()
    assert 'name="viewport"' in html and "manifest.webmanifest" in html
    assert "caches" in (WEB_DIR / "sw.js").read_text()
    assert "@media (min-width: 900px)" in (WEB_DIR / "style.css").read_text()
    assert (WEB_DIR / "icons" / "icon-192.png").read_bytes()[:4] == b"\x89PNG"


def test_static_and_headers(make_server):
    base = make_server()
    status, body, h = http(base + "/")
    assert status == 200 and b"Mindrepo" in body and "text/html" in h["Content-Type"]
    assert "default-src 'self'" in h["Content-Security-Policy"]
    status, _, h = http(base + "/manifest.webmanifest")
    assert status == 200 and h["Content-Type"].startswith("application/manifest+json")
    assert http(base + "/sw.js")[0] == 200
    assert http(base + "/missing.png")[0] == 404
    assert http(base + "/../../etc/passwd")[0] in (200, 404)  # normalised; never the real file
    assert b"root:" not in http(base + "/..%2f..%2f..%2fetc/passwd")[1]


def test_api_search_and_detail(make_server):
    base = make_server()
    status, body, _ = http(base + "/api/search?q=deploy&kind=memory")
    assert status == 200 and json.loads(body)["results"][0]["key"].endswith("deploys-on-tag-push")
    status, body, _ = http(base + "/api/skills")
    assert [s["key"] for s in json.loads(body)["items"]] == ["code-review", "meeting-notes"]
    status, body, _ = http(base + "/api/skills/code-review?file=checklist.md")
    assert status == 200 and "Review checklist" in json.loads(body)["content"]
    assert http(base + "/api/skills/code-review?file=../../x")[0] == 404
    assert http(base + "/api/memories/nope")[0] == 404
    assert http(base + "/api/prompts/commit-message")[0] == 200
    assert http(base + "/api/unknown")[0] == 404


def test_api_write_flow(make_server):
    base = make_server()
    j = {"Content-Type": "application/json"}
    first = {"text": "Gate code is 4711", "tags": ["home"]}
    status, body, _ = http(base + "/api/memories", "POST", first, j)
    assert status == 201
    mid = json.loads(body)["id"]
    status, body, _ = http(base + "/api/memories", "POST", {"text": "Gate code is 4711"}, j)
    assert status == 409 and json.loads(body)["duplicate_of"] == mid
    assert http(base + "/api/memories/" + mid, "DELETE")[0] == 200
    assert http(base + "/api/memories/" + mid)[0] == 404


def test_read_only_and_token(make_server):
    base = make_server(read_only=True)
    assert json.loads(http(base + "/api/config")[1])["readOnly"] is True
    hdr = {"Content-Type": "application/json"}
    status, _, _ = http(base + "/api/memories", "POST", {"text": "x"}, hdr)
    assert status == 403
    secured = make_server(token="s3cret")
    assert json.loads(http(secured + "/api/config")[1])["needsToken"] is True
    assert http(secured + "/api/stats")[0] == 401
    assert http(secured + "/api/stats", headers={"X-Mindrepo-Token": "wrong"})[0] == 401
    assert http(secured + "/api/stats", headers={"X-Mindrepo-Token": "s3cret"})[0] == 200
    assert Path(WEB_DIR / "index.html").exists()
