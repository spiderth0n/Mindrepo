"""Mindrepo MCP server: newline-delimited JSON-RPC over stdio.

Tools: remember, recall, forget, list_skills, load_skill, search_prompts.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import IO, Any

from . import __version__
from .embeddings import EmbedderError
from .store import MindrepoError, Repo, find_root, plain

PROTOCOL_VERSION = "2024-11-05"


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


TOOLS: list[dict] = [
    {
        "name": "remember",
        "description": "Save a fact as a Markdown memory in the repo. Near-duplicates are "
        "rejected unless force is true.",
        "inputSchema": _obj(
            {
                "text": {"type": "string", "description": "The fact to remember."},
                "tags": {"type": "array", "items": {"type": "string"}, "description": "Tags."},
                "source": {"type": "string", "description": "Where the fact came from."},
                "force": {"type": "boolean", "description": "Save even if a duplicate exists."},
            },
            ["text"],
        ),
    },
    {
        "name": "recall",
        "description": "Full-text search over memories (bm25; fused with embeddings when an "
        "embedder is configured). Returns matching facts with their ids.",
        "inputSchema": _obj(
            {
                "query": {"type": "string", "description": "Search words."},
                "limit": {"type": "integer", "description": "Max results (default 5)."},
                "tags": {"type": "array", "items": {"type": "string"}, "description": "Filter."},
                "kind": {
                    "type": "string",
                    "enum": ["memory", "skill", "prompt", "all"],
                    "description": "What to search (default memory).",
                },
            },
            ["query"],
        ),
    },
    {
        "name": "forget",
        "description": "Delete a memory by id (the file is removed; git history keeps it).",
        "inputSchema": _obj({"id": {"type": "string", "description": "Memory id."}}, ["id"]),
    },
    {
        "name": "list_skills",
        "description": "List the available skills (name, description, bundled files).",
        "inputSchema": _obj({}),
    },
    {
        "name": "load_skill",
        "description": "Load a skill's SKILL.md instructions, or one of its bundled files.",
        "inputSchema": _obj(
            {
                "name": {"type": "string", "description": "Skill name."},
                "file": {"type": "string", "description": "Optional bundled file to load."},
            },
            ["name"],
        ),
    },
    {
        "name": "search_prompts",
        "description": "Search the prompt library and return matching prompt text.",
        "inputSchema": _obj(
            {
                "query": {"type": "string", "description": "Search words."},
                "limit": {"type": "integer", "description": "Max results (default 5)."},
            },
            ["query"],
        ),
    },
]


def _clean(results: list[dict]) -> list[dict]:
    for r in results:
        r["snippet"] = plain(r.get("snippet", ""))
    return results


def call_tool(repo: Repo, name: str, args: dict) -> Any:
    if name == "remember":
        return repo.remember(
            args.get("text", ""),
            tags=args.get("tags"),
            source=args.get("source") or "mcp",
            force=bool(args.get("force")),
        )
    if name == "recall":
        kind = args.get("kind") or "memory"
        kinds = None if kind == "all" else [kind]
        res = repo.search(
            str(args.get("query", "")),
            kinds=kinds,
            tags=args.get("tags"),
            limit=int(args.get("limit") or 5),
            include_body=kind in ("memory", "all"),
        )
        for r in res:
            if r["kind"] != "memory":
                r.pop("body", None)
        return {"results": _clean(res)}
    if name == "forget":
        return repo.forget(str(args.get("id", "")))
    if name == "list_skills":
        return {"skills": repo.list_skills()}
    if name == "load_skill":
        return repo.load_skill(str(args.get("name", "")), args.get("file"))
    if name == "search_prompts":
        return {
            "results": _clean(
                repo.search_prompts(str(args.get("query", "")), int(args.get("limit") or 5))
            )
        }
    raise MindrepoError("unknown tool %r" % name)


def handle(repo: Repo, msg: dict) -> dict | None:
    """Handle one JSON-RPC message; returns the response, or None for notifications."""
    mid = msg.get("id")
    method = msg.get("method")
    if method is None:
        return None
    if mid is None:
        return None  # notification (e.g. notifications/initialized)

    def ok(result: Any) -> dict:
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def err(code: int, message: str) -> dict:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}

    if method == "initialize":
        return ok({
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "mindrepo", "version": __version__},
        })
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name")
        if name not in {t["name"] for t in TOOLS}:
            return err(-32602, "unknown tool: %s" % name)
        try:
            result = call_tool(repo, name, params.get("arguments") or {})
            text, is_error = json.dumps(result, indent=2, ensure_ascii=False), False
        except (MindrepoError, EmbedderError, ValueError, TypeError) as exc:
            text, is_error = str(exc), True
        return ok({"content": [{"type": "text", "text": text}], "isError": is_error})
    return err(-32601, "method not found: %s" % method)


def serve(repo: Repo, stdin: IO[str], stdout: IO[str]) -> None:
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            if not isinstance(msg, dict):
                raise ValueError("request must be an object")
        except ValueError:
            resp: dict | None = {
                "jsonrpc": "2.0", "id": None,
                "error": {"code": -32700, "message": "parse error"},
            }
        else:
            resp = handle(repo, msg)
        if resp is not None:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="mindrepo-mcp", description="Mindrepo MCP server (stdio)")
    p.add_argument("--root", help="repo root (default: MINDREPO_ROOT or nearest memories/ dir)")
    a = p.parse_args(argv)
    repo = Repo(a.root or find_root())
    serve(repo, sys.stdin, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
