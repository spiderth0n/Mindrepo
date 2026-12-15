# Mindrepo

**An AI agent's memory, skills and prompt library that lives in a Git repo.**

Facts are Markdown files with front matter. Skills are `SKILL.md` folders. Prompts are plain files. Everything is versioned by Git, searchable offline with SQLite FTS5, reachable from the command line, from a responsive installable web app (desktop and phone), and from any AI client through MCP tools.

```
memories/   2026-12-04-project-atlas-deploys-on-tag-push.md   <- one fact per file
skills/     code-review/SKILL.md (+ checklist.md)             <- instructions an agent can load
prompts/    commit-message.md                                 <- reusable prompts
```

A memory file:

```markdown
---
date: 2026-12-07
tags: [project-atlas, database]
source: runbook
---

The Atlas staging Postgres database listens on port 5433, not the default 5432.
```

## Quick start

Needs Python 3.11+ and nothing else (no runtime dependencies).

```bash
git clone https://github.com/spiderth0n/Mindrepo && cd Mindrepo
make install                  # venv + editable install + pytest and ruff
.venv/bin/mindrepo recall "staging database"
.venv/bin/mindrepo remember -t preferences "I like standups at 10 am"
.venv/bin/mindrepo skill list
.venv/bin/mindrepo serve      # PWA at http://127.0.0.1:8780
make test && make demo
```

To use it as your own memory store, run `mindrepo init` in an empty Git repo (or point `--root` / `MINDREPO_ROOT` at one) and commit what the agent learns.

## CLI

| Command | What it does |
| --- | --- |
| `mindrepo remember "text" -t tag` | Save a memory. Near-duplicates are refused (exit code 3) unless `--force`. Use `-` to read stdin. |
| `mindrepo recall query -n 5 -t tag -k all` | Ranked full-text search (bm25, stemming, prefix match). `--full` prints bodies, `--json` for scripts. |
| `mindrepo forget ID` | Delete a memory (Git history keeps it). |
| `mindrepo skill list / show NAME / new NAME` | Work with skills; `show --file x.md` prints a bundled file. |
| `mindrepo prompt search / list / show` | Prompt library. |
| `mindrepo dedupe [--apply]` | Find (and remove) near-duplicate memories. |
| `mindrepo export -o bundle.json` / `import bundle.json` | Portable bundle of memories, skills and prompts. |
| `mindrepo embed` | Compute embeddings with your configured hook. |
| `mindrepo serve` / `mcp` | Web app and API, or the MCP server on stdio. |
| `mindrepo reindex` / `stats` / `init` | Maintenance. |

## Search, embeddings and dedupe

* **Full-text:** a SQLite FTS5 index (`.mindrepo/index.db`, git-ignored) is rebuilt automatically from the files whenever they change. Files are always the source of truth, so `git pull` just works.
* **Embeddings (optional):** off by default. Set `MINDREPO_EMBEDDER` (or pass `--embedder`) to one of `hash` (built-in offline feature hashing), `cmd:<command>` (text on stdin, JSON float list on stdout) or `py:module:function`. Results are then fused with vector similarity by reciprocal rank. `--semantic` makes it mandatory.
* **Dedupe:** `remember` compares word 3-gram shingles (Jaccard, default threshold 0.85) against existing memories. `mindrepo dedupe` finds existing near-duplicates and keeps the oldest.
* **Import / export:** one JSON file with format `mindrepo.bundle` version 1. Import merges: existing ids and near-duplicates are skipped, unsafe paths are rejected.

## MCP tools

`mindrepo-mcp --root /path/to/repo` speaks newline-delimited JSON-RPC over stdio (`initialize`, `tools/list`, `tools/call`).

| Tool | Arguments | Purpose |
| --- | --- | --- |
| `remember` | text, tags?, source?, force? | Save a fact (dedupe aware) |
| `recall` | query, limit?, tags?, kind? | Search memories (or skills/prompts) |
| `forget` | id | Delete a memory |
| `list_skills` | none | Names, descriptions and files of all skills |
| `load_skill` | name, file? | Load SKILL.md instructions or a bundled file |
| `search_prompts` | query, limit? | Find prompt text |

Claude Desktop (`claude_desktop_config.json`):

```json
{ "mcpServers": { "mindrepo": { "command": "/path/to/Mindrepo/.venv/bin/mindrepo-mcp",
                                "args": ["--root", "/path/to/your/memory-repo"] } } }
```

## Desktop and mobile

`mindrepo serve` hosts a mobile-first **PWA** (works from 360 px phones to wide desktops, dark mode, 44 px tap targets, offline shell and cached results via a service worker). Open it in Chrome, Edge or Safari and choose *Install app* / *Add to Home Screen*.

* **Desktop:** `mindrepo serve` then open http://127.0.0.1:8780.
* **Phone on the same network:** `mindrepo serve --host 0.0.0.0 --token SECRET` (or `--read-only`) and open `http://<computer-ip>:8780`. The browser asks for the token once and remembers it.
* **Installable on phones needs HTTPS.** Browsers only register service workers on `localhost` or HTTPS. Put it behind a tunnel or reverse proxy that gives you HTTPS (for example `tailscale serve` or Caddy). Plain `http://192.168...` still works as a normal web page, just not installable or offline.
* **Android and iOS plugin:** see the Replin section below.

## Architecture

```
 memories/*.md  skills/*/SKILL.md  prompts/*.md      <- source of truth (Git)
            |            |            |
            v            v            v
        store.py: scan -> parse front matter -> SQLite FTS5 (+ optional embeddings)
            |
   +--------+-----------+-----------------+
   v                    v                 v
 cli.py            mcp_server.py       server.py  --> web/ (PWA: index.html, app.js, sw.js)
 remember/recall   stdio JSON-RPC      JSON API + static files
 skill/prompt      6 tools             /api/search /api/memories ...
```

| Module | Role |
| --- | --- |
| `frontmatter.py` | Dependency-free front matter reader/writer |
| `store.py` | Repo layout, FTS5 index sync, search, remember/forget, skills, prompts |
| `dedupe.py` | Exact and near-duplicate detection |
| `embeddings.py` | Optional embedder hooks (hash, command, Python function) |
| `porting.py` | Import/export bundles |
| `mcp_server.py` | MCP server |
| `server.py` | HTTP API and PWA hosting (read-only mode, token auth, CSP headers) |

Security notes: ids and skill file paths are validated (no traversal), the web UI renders with `textContent` only, the server binds to 127.0.0.1 by default and warns when exposed without a token.

## Replin: package it for Claude Desktop, MCP clients, Android and iOS

[Replin](https://github.com/spiderth0n/Replin) turns an MCP server into an installable plugin. A ready manifest is in `replin/sample-manifest.json`.

```bash
pip install git+https://github.com/spiderth0n/Replin
replin convert replin/sample-manifest.json claude_desktop --out dist
replin convert replin/sample-manifest.json generic_mcp    --out dist
replin convert replin/sample-manifest.json android_shell  --out dist
replin convert replin/sample-manifest.json ios_shell      --out dist
# or let Replin detect the device and clone the repo itself:
replin convert spiderth0n/Mindrepo auto --out dist
# bundle the Python project into the Android payload:
replin convert replin/sample-manifest.json android_shell --bundle python --project . --out dist
```

The Android and iOS outputs are host-app starter code (service/extension stubs plus a manifest); a host app has to include them before a phone AI client can use the plugin.

## License and EULA

* [LICENSE](LICENSE): MIT, covers the **source code**.
* [EULA.md](EULA.md): terms for **end users of packaged or hosted builds** (for example plugins produced with Replin). The EULA is a template, not legal advice.

## Development

```bash
make install && make test && .venv/bin/ruff check .
```

CI runs ruff and pytest on Python 3.11 to 3.13 (`.github/workflows/ci.yml`).
