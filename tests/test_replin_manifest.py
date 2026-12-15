import json
from pathlib import Path

from mindrepo.mcp_server import TOOLS

SAMPLE = Path(__file__).resolve().parent.parent / "replin" / "sample-manifest.json"


def test_sample_manifest_matches_live_tools():
    m = json.loads(SAMPLE.read_text())
    assert m["name"] == "mindrepo" and m["transport"] == "stdio"
    assert m["command"] == "mindrepo-mcp"
    assert [t["name"] for t in m["tools"]] == [t["name"] for t in TOOLS]
    for tool, live in zip(m["tools"], TOOLS, strict=True):
        required = {p["name"] for p in tool["parameters"] if p["required"]}
        assert required == set(live["inputSchema"]["required"])
