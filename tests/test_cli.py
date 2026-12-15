import json

import pytest

from mindrepo.cli import main


def run(repo, capsys, *args):
    code = main(["--root", str(repo.root), *args])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_remember_then_recall(empty_repo, capsys):
    code, out, _ = run(empty_repo, capsys, "remember", "-t", "pets", "My cat is called Miso")
    assert code == 0 and "Remembered" in out
    code, out, _ = run(empty_repo, capsys, "recall", "cat")
    assert "Miso" in out or "cat" in out
    code, out, _ = run(empty_repo, capsys, "recall", "cat", "--json", "--full")
    data = json.loads(out)
    assert data[0]["body"] == "My cat is called Miso" and data[0]["tags"] == ["pets"]


def test_duplicate_exit_code(empty_repo, capsys):
    run(empty_repo, capsys, "remember", "Water the plants on Sunday")
    code, out, _ = run(empty_repo, capsys, "remember", "Water the plants on Sunday")
    assert code == 3 and "duplicate" in out
    code, _, _ = run(empty_repo, capsys, "remember", "--force", "Water the plants on Sunday")
    assert code == 0


def test_skill_and_prompt_commands(repo, capsys):
    _, out, _ = run(repo, capsys, "skill", "list")
    assert "code-review" in out and "meeting-notes" in out
    _, out, _ = run(repo, capsys, "skill", "show", "meeting-notes")
    assert "Meeting notes" in out
    _, out, _ = run(repo, capsys, "skill", "show", "meeting-notes", "--file", "template.md")
    assert "Action items" in out
    _, out, _ = run(repo, capsys, "prompt", "search", "summarize")
    assert "summarize-thread" in out
    code, out, _ = run(repo, capsys, "skill", "new", "fresh-skill", "-d", "A new one")
    assert code == 0 and (repo.skills_dir / "fresh-skill" / "SKILL.md").exists()


def test_forget_and_errors(repo, capsys):
    code, _, err = run(repo, capsys, "forget", "does-not-exist")
    assert code == 2 and "not found" in err
    code, out, _ = run(repo, capsys, "forget", "2026-12-07-staging-database-uses-port-5433")
    assert code == 0 and "Forgot" in out


def test_semantic_flag_needs_embedder(repo, capsys, monkeypatch):
    monkeypatch.delenv("MINDREPO_EMBEDDER", raising=False)
    code, _, err = run(repo, capsys, "recall", "x", "--semantic")
    assert code == 2 and "embedder" in err
    code, out, _ = run(repo, capsys, "recall", "tea or coffee", "--semantic", "--embedder", "hash")
    assert code == 0


def test_export_import_cli(repo, tmp_path, capsys):
    bundle = tmp_path / "b.json"
    run(repo, capsys, "export", "-o", str(bundle))
    assert json.loads(bundle.read_text())["format"] == "mindrepo.bundle"
    from mindrepo.store import Repo

    other = Repo(tmp_path / "other")
    other.init()
    code, out, _ = run(other, capsys, "import", str(bundle))
    assert code == 0 and json.loads(out)["memories"] == 8


def test_dedupe_and_stats_and_init(tmp_path, capsys):
    from mindrepo.store import Repo

    r = Repo(tmp_path)
    code, out, _ = run(r, capsys, "init")
    assert code == 0 and (tmp_path / "memories").is_dir()
    code, out, _ = run(r, capsys, "dedupe")
    assert "No duplicates" in out
    code, out, _ = run(r, capsys, "stats")
    assert json.loads(out)["counts"]["memory"] == 0


def test_bad_command_exits():
    with pytest.raises(SystemExit):
        main(["nonsense"])
