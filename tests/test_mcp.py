import json
import subprocess
import sys

from mindrepo import mcp_server

EXPECTED = {"remember", "recall", "forget", "list_skills", "load_skill", "search_prompts"}


def rpc(repo, method, params=None, mid=1):
    return mcp_server.handle(repo, {"jsonrpc": "2.0", "id": mid, "method": method,
                                    "params": params or {}})


def call(repo, name, args):
    res = rpc(repo, "tools/call", {"name": name, "arguments": args})["result"]
    return res["isError"], res["content"][0]["text"]


def test_initialize_and_list(repo):
    init = rpc(repo, "initialize", {})["result"]
    assert init["serverInfo"]["name"] == "mindrepo" and "tools" in init["capabilities"]
    tools = rpc(repo, "tools/list")["result"]["tools"]
    assert {t["name"] for t in tools} == EXPECTED
    assert all(t["inputSchema"]["type"] == "object" for t in tools)
    note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    assert mcp_server.handle(repo, note) is None
    assert rpc(repo, "nope")["error"]["code"] == -32601


def test_tools_end_to_end(repo):
    err, text = call(repo, "remember", {"text": "The office wifi password rotates monthly",
                                        "tags": ["office"]})
    assert not err
    mid = json.loads(text)["id"]
    err, text = call(repo, "recall", {"query": "wifi"})
    hits = json.loads(text)["results"]
    assert hits[0]["key"] == mid and "rotates" in hits[0]["body"]
    assert "\x01" not in text
    err, text = call(repo, "remember", {"text": "The office wifi password rotates monthly"})
    assert json.loads(text)["created"] is False
    err, text = call(repo, "list_skills", {})
    assert [s["name"] for s in json.loads(text)["skills"]] == ["code-review", "meeting-notes"]
    err, text = call(repo, "load_skill", {"name": "meeting-notes"})
    assert "Action items" in json.loads(text)["instructions"]
    err, text = call(repo, "search_prompts", {"query": "commit"})
    assert json.loads(text)["results"][0]["key"] == "commit-message"
    err, text = call(repo, "forget", {"id": mid})
    assert not err
    err, text = call(repo, "forget", {"id": mid})
    assert err and "not found" in text


def test_tool_errors(repo):
    err, text = call(repo, "load_skill", {"name": "code-review", "file": "../../x"})
    assert err
    assert rpc(repo, "tools/call", {"name": "bogus"})["error"]["code"] == -32602


def test_stdio_subprocess(repo):
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "recall", "arguments": {"query": "timezone"}}},
    ]
    stdin = "\n".join(json.dumps(m) for m in msgs) + "\nnot json\n"
    proc = subprocess.run([sys.executable, "-m", "mindrepo.mcp_server", "--root", str(repo.root)],
                          input=stdin, capture_output=True, text=True, timeout=60, check=True)
    lines = [json.loads(x) for x in proc.stdout.splitlines()]
    assert [x.get("id") for x in lines] == [1, 2, 3, None]
    assert lines[3]["error"]["code"] == -32700
    assert "Calcutta" in lines[2]["result"]["content"][0]["text"]
