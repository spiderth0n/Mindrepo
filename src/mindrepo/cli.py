"""The mindrepo command line: remember / recall / skill and friends."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .embeddings import EmbedderError, get_embedder
from .porting import export_bundle, import_bundle
from .store import KINDS, MindrepoError, Repo, find_root, plain


def _print_json(obj: object) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def _show_results(results: list[dict]) -> None:
    if not results:
        print("No matches.")
        return
    for i, r in enumerate(results, 1):
        print("%d. [%s] %s  (score %s)" % (i, r["kind"], r["key"], r["score"]))
        snippet = plain(r["snippet"]).strip()
        if r["title"] and r["title"] != r["key"] and not snippet.startswith(r["title"][:40]):
            print("   " + r["title"])
        if snippet:
            print("   " + snippet)
        meta = [x for x in (", ".join(r["tags"]), r["date"]) if x]
        if meta:
            print("   " + " | ".join(meta))


def cmd_remember(repo: Repo, a: argparse.Namespace) -> int:
    text = sys.stdin.read() if a.text == ["-"] else " ".join(a.text)
    res = repo.remember(text, tags=a.tag, source=a.source, force=a.force)
    if a.json:
        _print_json(res)
    elif res["created"]:
        print("Remembered %s" % res["id"])
    else:
        print("Not saved: looks like a duplicate of %s (similarity %s). Use --force to save anyway."
              % (res["duplicate_of"], res["similarity"]))
    return 0 if res["created"] else 3


def cmd_recall(repo: Repo, a: argparse.Namespace) -> int:
    kinds = None if a.kind == "all" else [a.kind]
    embedder = get_embedder(a.embedder)
    semantic = True if a.semantic else None
    res = repo.search(" ".join(a.query), kinds=kinds, tags=a.tag, limit=a.limit,
                      semantic=semantic, embedder=embedder, include_body=a.full)
    if a.json:
        for r in res:
            r["snippet"] = plain(r["snippet"])
        _print_json(res)
    else:
        _show_results(res)
        if a.full:
            for r in res:
                print("\n--- %s ---\n%s" % (r["key"], r.get("body", "")))
    return 0


def cmd_forget(repo: Repo, a: argparse.Namespace) -> int:
    print("Forgot %s" % repo.forget(a.id)["forgotten"])
    return 0


def cmd_skill(repo: Repo, a: argparse.Namespace) -> int:
    if a.action == "list":
        skills = repo.list_skills()
        if a.json:
            _print_json(skills)
        for s in skills if not a.json else []:
            print("%-24s %s" % (s["name"], s["description"]))
        if not skills and not a.json:
            print("No skills yet. Create one with: mindrepo skill new my-skill")
    elif a.action == "show":
        if not a.name:
            raise MindrepoError("skill show needs a NAME")
        res = repo.load_skill(a.name, a.file)
        if a.json:
            _print_json(res)
        elif a.file:
            print(res["content"])
        else:
            print("# %s\n%s\n\nFiles: %s\n\n%s" % (res["name"], res["description"],
                  ", ".join(res["files"]), res["instructions"]))
    elif a.action == "new":
        if not a.name:
            raise MindrepoError("skill new needs a NAME")
        print("Created %s" % repo.new_skill(a.name, a.description).relative_to(repo.root))
    return 0


def cmd_prompt(repo: Repo, a: argparse.Namespace) -> int:
    if a.action == "show":
        if not a.query:
            raise MindrepoError("prompt show needs a NAME")
        print(repo.get("prompt", a.query[0])["body"])
        return 0
    res = repo.search_prompts(" ".join(a.query), limit=a.limit)
    if a.action == "list" or not a.query:
        res = repo.search("", kinds=["prompt"], limit=100, semantic=False)
    if a.json:
        _print_json(res)
    else:
        _show_results(res)
    return 0


def cmd_reindex(repo: Repo, a: argparse.Namespace) -> int:
    _print_json(repo.reindex())
    return 0


def cmd_stats(repo: Repo, a: argparse.Namespace) -> int:
    _print_json(repo.stats())
    return 0


def cmd_init(repo: Repo, a: argparse.Namespace) -> int:
    repo.init()
    print("Initialised memories/, skills/ and prompts/ in %s" % repo.root)
    return 0


def cmd_embed(repo: Repo, a: argparse.Namespace) -> int:
    embedder = get_embedder(a.embedder)
    print("Embedded %d item(s)" % repo.embed(embedder))
    return 0


def cmd_dedupe(repo: Repo, a: argparse.Namespace) -> int:
    groups = repo.find_duplicates(a.threshold, apply=a.apply)
    if a.json:
        _print_json(groups)
    elif not groups:
        print("No duplicates found.")
    for g in groups if not a.json else []:
        print("keep %s" % g["keep"])
        for d in g["duplicates"]:
            print("  %s %s (similarity %s)" % ("removed" if a.apply else "duplicate", d["key"],
                                              d["similarity"]))
    return 0


def cmd_export(repo: Repo, a: argparse.Namespace) -> int:
    bundle = export_bundle(repo)
    text = json.dumps(bundle, indent=2, ensure_ascii=False)
    if a.output == "-":
        print(text)
    else:
        Path(a.output).write_text(text + "\n", encoding="utf-8")
        print("Exported %d memories, %d skills, %d prompts to %s" % (
            len(bundle["memories"]), len(bundle["skills"]), len(bundle["prompts"]), a.output))
    return 0


def cmd_import(repo: Repo, a: argparse.Namespace) -> int:
    try:
        bundle = json.loads(Path(a.file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MindrepoError("cannot read bundle: %s" % exc) from exc
    _print_json(import_bundle(repo, bundle, overwrite=a.overwrite))
    return 0


def cmd_serve(repo: Repo, a: argparse.Namespace) -> int:
    from .server import run

    run(repo, a.host, a.port, token=a.token, read_only=a.read_only)
    return 0


def cmd_mcp(repo: Repo, a: argparse.Namespace) -> int:
    from .mcp_server import serve

    serve(repo, sys.stdin, sys.stdout)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mindrepo", description="Agent memory and skills in a repo.")
    p.add_argument("--version", action="version", version="mindrepo " + __version__)
    p.add_argument("--root", help="repo root (default: MINDREPO_ROOT or nearest memories/ dir)")
    sub = p.add_subparsers(dest="command", required=True)

    def add(name: str, fn, help_: str) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help_)
        sp.set_defaults(fn=fn)
        return sp

    s = add("remember", cmd_remember, "save a memory (text, or - for stdin)")
    s.add_argument("text", nargs="+")
    s.add_argument("-t", "--tag", action="append", default=[])
    s.add_argument("--source", default="cli")
    s.add_argument("--force", action="store_true", help="save even if a near-duplicate exists")
    s.add_argument("--json", action="store_true")

    s = add("recall", cmd_recall, "search memories (and skills/prompts with --kind all)")
    s.add_argument("query", nargs="*")
    s.add_argument("-n", "--limit", type=int, default=5)
    s.add_argument("-t", "--tag", action="append", default=[])
    s.add_argument("-k", "--kind", choices=[*KINDS, "all"], default="memory")
    s.add_argument("--semantic", action="store_true", help="require embeddings (see --embedder)")
    s.add_argument("--embedder", help="hash | cmd:<command> | py:module:func")
    s.add_argument("--full", action="store_true", help="print full text")
    s.add_argument("--json", action="store_true")

    s = add("forget", cmd_forget, "delete a memory by id")
    s.add_argument("id")

    s = add("skill", cmd_skill, "list, show or create skills")
    s.add_argument("action", choices=["list", "show", "new"])
    s.add_argument("name", nargs="?")
    s.add_argument("--file", help="with show: print a bundled file instead of SKILL.md")
    s.add_argument("-d", "--description", default="")
    s.add_argument("--json", action="store_true")

    s = add("prompt", cmd_prompt, "search, list or show prompts")
    s.add_argument("action", choices=["search", "list", "show"])
    s.add_argument("query", nargs="*")
    s.add_argument("-n", "--limit", type=int, default=5)
    s.add_argument("--json", action="store_true")

    add("init", cmd_init, "create memories/, skills/ and prompts/")
    add("reindex", cmd_reindex, "rebuild the SQLite FTS5 index from files")
    add("stats", cmd_stats, "show counts")

    s = add("embed", cmd_embed, "compute embeddings with the configured embedder")
    s.add_argument("--embedder")

    s = add("dedupe", cmd_dedupe, "find (and with --apply remove) near-duplicate memories")
    s.add_argument("--threshold", type=float, default=0.85)
    s.add_argument("--apply", action="store_true")
    s.add_argument("--json", action="store_true")

    s = add("export", cmd_export, "write everything to one JSON bundle")
    s.add_argument("-o", "--output", default="mindrepo-export.json")

    s = add("import", cmd_import, "merge a JSON bundle into this repo")
    s.add_argument("file")
    s.add_argument("--overwrite", action="store_true")

    s = add("serve", cmd_serve, "run the PWA browser and JSON API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8780)
    s.add_argument("--token", help="require this token (X-Mindrepo-Token) for /api")
    s.add_argument("--read-only", action="store_true")

    add("mcp", cmd_mcp, "run the MCP server on stdio")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo = Repo(args.root or find_root())
    try:
        return args.fn(repo, args)
    except (MindrepoError, EmbedderError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
