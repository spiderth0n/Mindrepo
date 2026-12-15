import json

import pytest

from mindrepo import dedupe, frontmatter
from mindrepo.embeddings import EmbedderError, get_embedder, hash_embed
from mindrepo.porting import export_bundle, import_bundle
from mindrepo.store import MindrepoError, Repo, plain


def test_frontmatter_roundtrip():
    meta = {"date": "2026-12-01", "tags": ["a", "b c", "x,y"], "source": "note: with colon"}
    text = frontmatter.dump(meta, "Body line\n\nSecond")
    parsed, body = frontmatter.parse(text)
    assert parsed["date"] == "2026-12-01"
    assert parsed["tags"] == ["a", "b c", "x,y"]
    assert parsed["source"] == "note: with colon"
    assert body.strip() == "Body line\n\nSecond"


def test_frontmatter_yaml_list_and_missing():
    meta, body = frontmatter.parse("---\ntags:\n  - one\n  - two\n---\nhello")
    assert meta["tags"] == ["one", "two"] and body == "hello"
    assert frontmatter.parse("no front matter") == ({}, "no front matter")
    assert frontmatter.norm_tags("#Foo, bar baz,foo") == ["foo", "bar-baz"]


def test_sample_content_loads(repo):
    stats = repo.stats()
    assert stats["counts"]["memory"] >= 8
    assert stats["counts"]["skill"] == 2
    assert stats["counts"]["prompt"] >= 3


def test_recall_ranks_relevant_memory(repo):
    res = repo.search("deploy tag", kinds=["memory"])
    assert res[0]["key"] == "2026-12-04-project-atlas-deploys-on-tag-push"
    assert "\x01" in res[0]["snippet"]
    assert "\x01" not in plain(res[0]["snippet"])


def test_recall_tag_filter_and_stemming(repo):
    res = repo.search("", kinds=["memory"], tags=["preferences"], limit=20)
    assert len(res) == 3 and all("preferences" in r["tags"] for r in res)
    assert repo.search("deploys", kinds=["memory"])  # porter stemming: deploys ~ deploy


def test_prefix_and_punctuation_safe(repo):
    assert repo.search('postg"res* OR (NEAR', kinds=["memory"]) is not None
    assert repo.search("postg")[0]["key"].endswith("staging-database-uses-port-5433")


def test_remember_forget_roundtrip(empty_repo):
    r = empty_repo.remember("Alice's birthday is on 3 March", tags="people, dates", source="t")
    assert r["created"]
    got = empty_repo.search("birthday")
    assert got[0]["key"] == r["id"] and got[0]["tags"] == ["people", "dates"]
    assert (empty_repo.root / r["path"]).read_text().startswith("---\n")
    assert empty_repo.forget(r["id"]) == {"forgotten": r["id"]}
    assert empty_repo.search("birthday") == []


def test_unique_ids_for_same_day_same_slug(empty_repo):
    a = empty_repo.remember("Same start words here one", date="2026-12-01")
    b = empty_repo.remember("Same start words here two entirely different", date="2026-12-01")
    assert a["id"] != b["id"]


def test_dedupe_on_remember(repo):
    dup = repo.remember("The weekly status report is due every Friday at 5 pm IST and goes to "
                        "the team lead by email!")
    assert dup["created"] is False
    assert dup["duplicate_of"] == "2026-12-09-weekly-report-due-friday-5pm"
    forced = repo.remember("The weekly status report is due every Friday at 5 pm IST and goes to "
                           "the team lead by email!", force=True)
    assert forced["created"]


def test_find_and_apply_dedupe(repo):
    repo.remember("The weekly status report is due every Friday at 5 pm IST and goes to the "
                  "team lead by email.", force=True, date="2026-12-20")
    groups = repo.find_duplicates()
    assert len(groups) == 1
    assert groups[0]["keep"] == "2026-12-09-weekly-report-due-friday-5pm"
    repo.find_duplicates(apply=True)
    assert repo.find_duplicates() == []


def test_dedupe_similarity_math():
    assert dedupe.similarity("Hello, World!", "hello world") == 1.0
    assert dedupe.similarity("alpha beta gamma delta", "totally unrelated words appear") == 0.0
    assert dedupe.fingerprint("A  b") == dedupe.fingerprint("a B")


def test_invalid_ids_rejected(repo):
    for bad in ("../etc/passwd", "UPPER", "a/b", ""):
        with pytest.raises(MindrepoError):
            repo.forget(bad)
    with pytest.raises(MindrepoError):
        repo.remember("   ")
    with pytest.raises(MindrepoError):
        repo.remember("x", date="yesterday")


def test_skills(repo):
    names = [s["name"] for s in repo.list_skills()]
    assert names == ["code-review", "meeting-notes"]
    s = repo.load_skill("code-review")
    assert "Code review" in s["instructions"] and "checklist.md" in s["files"]
    assert "Does the code do what" in repo.load_skill("code-review", "checklist.md")["content"]
    for bad in ("../meeting-notes/SKILL.md", "/etc/passwd", "../../pyproject.toml"):
        with pytest.raises(MindrepoError):
            repo.load_skill("code-review", bad)
    with pytest.raises(MindrepoError):
        repo.load_skill("nope")


def test_new_skill_is_indexed(empty_repo):
    empty_repo.new_skill("my-skill", "Does a thing")
    assert empty_repo.search("thing", kinds=["skill"])[0]["key"] == "my-skill"
    with pytest.raises(MindrepoError):
        empty_repo.new_skill("my-skill")


def test_search_prompts(repo):
    res = repo.search_prompts("commit message")
    assert res[0]["key"] == "commit-message"
    assert "conventional commits" in res[0]["content"]


def test_index_follows_file_changes(repo):
    path = repo.memories_dir / "2026-12-07-staging-database-uses-port-5433.md"
    assert repo.search("5433")
    path.write_text(path.read_text().replace("5433", "6543"))
    assert not repo.search("5433") and repo.search("6543")
    path.unlink()
    assert not repo.search("6543")
    repo.reindex()
    assert repo.stats()["counts"]["memory"] == 7


def test_export_import_roundtrip(repo, tmp_path):
    bundle = json.loads(json.dumps(export_bundle(repo)))
    assert bundle["format"] == "mindrepo.bundle" and len(bundle["skills"]) == 2
    fresh = Repo(tmp_path / "fresh")
    fresh.init()
    stats = import_bundle(fresh, bundle)
    assert stats["memories"] == 8 and stats["skills"] == 2 and stats["prompts"] == 3
    assert fresh.stats()["counts"] == repo.stats()["counts"]
    again = import_bundle(fresh, bundle)
    assert again["memories"] == 0 and again["skipped_existing"] >= 13


def test_import_rejects_bad_bundles(empty_repo):
    with pytest.raises(MindrepoError):
        import_bundle(empty_repo, {"format": "other"})
    evil = {"format": "mindrepo.bundle", "version": 1, "skills": [
        {"name": "x", "files": {"SKILL.md": "---\nname: x\n---\nhi", "../../evil.txt": "no"}}]}
    with pytest.raises(MindrepoError):
        import_bundle(empty_repo, evil)
    assert not (empty_repo.root.parent / "evil.txt").exists()
    with pytest.raises(MindrepoError):
        import_bundle(empty_repo, {"format": "mindrepo.bundle", "version": 1,
                                   "memories": [{"id": "../x", "text": "t"}]})


def test_embedding_hooks(repo):
    assert get_embedder("") is None and get_embedder("none") is None
    with pytest.raises(EmbedderError):
        get_embedder("bogus")
    assert len(hash_embed("hello world")) == 256
    emb = get_embedder("hash")
    assert repo.embed(emb) == repo.stats()["counts"]["memory"] + 2 + 3
    assert repo.embed(emb) == 0  # cached
    res = repo.search("database postgres", kinds=["memory"], semantic=True, embedder=emb)
    assert res[0]["key"].endswith("port-5433") and "semantic_similarity" in res[0]
    with pytest.raises(MindrepoError):
        repo.search("x", semantic=True)


def test_py_and_cmd_embedders(repo, tmp_path, monkeypatch):
    (tmp_path / "myemb.py").write_text("def embed(t):\n    return [float(len(t) % 7), 1.0]\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    assert get_embedder("py:myemb:embed").embed("abc") == [3.0, 1.0]
    cmd = "python3 -c \"import sys,json;print(json.dumps([len(sys.stdin.read()),1]))\""
    assert get_embedder("cmd:" + cmd).embed("abcd") == [4.0, 1.0]
    with pytest.raises(EmbedderError):
        get_embedder("cmd:false").embed("x")
