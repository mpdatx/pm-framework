"""Merging branches that both changed the docs (B14 release 1), through real git."""
import subprocess

import pytest

import pmdocs
from helpers import REPO, git, write
from test_doc_roots import doc_root, mono, vendor  # noqa: F401  (mono is a fixture)
from test_pre_commit import PY, fake_uv, needs_sh

pytestmark = needs_sh
ATTRS = (REPO / "skill/project-docs/assets/gitattributes").read_text(encoding="utf-8")
HEAD = "---\ntitle: Backlog\n---\n\n# Backlog\n"


def item(n, title, body="Body."):
    return f"\n## B{n}. {title}\nStatus: open · Added: 2026-10-09\n\n{body}\n"


def run(repo, env, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", env=env)


def ok(repo, env, *args):
    r = run(repo, env, *args)
    assert r.returncode == 0, f"git {args}: {r.stdout}{r.stderr}"
    return r


def setup(root, top, env):
    vendor(root)
    write(root, ".gitattributes", ATTRS)
    write(root, "docs/backlog.md", HEAD + item(1, "One"))
    write(root, "TODO.md", "# TODO\n\n- first\n")
    pmdocs.install_hooks(root)
    ok(top, env, "add", "-A")
    ok(top, env, "commit", "-q", "-m", "base")


@pytest.fixture
def project(mono, tmp_path):
    root = doc_root(mono, "", "demo")
    env = fake_uv(tmp_path, f'shift; shift; exec "{PY}" "$@"')
    setup(root, mono, env)
    return root, env


def on_branch(repo, env, name, edits):
    ok(repo, env, "switch", "-q", "-c", name)
    for rel, text in edits.items():
        write(repo, rel, text)
    ok(repo, env, "add", "-A")
    ok(repo, env, "commit", "-q", "-m", name)
    ok(repo, env, "switch", "-q", "main")


def staged(repo):
    return set(git(repo, "diff", "--cached", "--name-only").split())


def test_items_added_on_both_branches_merge_cleanly_and_the_site_is_rebuilt(project):
    root, env = project
    on_branch(root, env, "a", {"docs/backlog.md": HEAD + item(1, "One") + item(2, "Two")})
    write(root, "docs/backlog.md", HEAD + item(1, "One") + item(3, "Three"))
    ok(root, env, "commit", "-q", "-am", "main")
    r = ok(root, env, "merge", "--no-edit", "a")
    assert "CONFLICT" not in r.stdout + r.stderr          # site, roadmap and backlog all merged
    backlog = (root / "docs/backlog.md").read_text(encoding="utf-8")
    assert "## B2. Two" in backlog and "## B3. Three" in backlog and "<<<<<<<" not in backlog
    assert "docs/site/backlog.html" in staged(root)       # post-merge rebuilt it
    html = git(root, "show", ":docs/site/backlog.html")
    assert "Two" in html and "Three" in html


def test_the_same_new_id_on_both_branches_blocks_the_merge(project):
    root, env = project
    on_branch(root, env, "a", {"docs/backlog.md": HEAD + item(1, "One") + item(2, "Two")})
    write(root, "docs/backlog.md", HEAD + item(1, "One") + item(2, "Deux"))
    ok(root, env, "commit", "-q", "-am", "main")
    r = run(root, env, "merge", "--no-edit", "a")
    assert r.returncode != 0
    assert "B2 duplicates" in r.stderr and "git merge --abort" in r.stderr
    run(root, env, "merge", "--abort")   # if git left the merge in progress


def test_a_conflicted_merge_commit_carries_the_built_site(project):
    root, env = project
    on_branch(root, env, "a", {"docs/backlog.md": HEAD + item(1, "One", "Theirs.")})
    write(root, "docs/backlog.md", HEAD + item(1, "One", "Ours."))
    ok(root, env, "commit", "-q", "-am", "main")
    assert run(root, env, "merge", "--no-edit", "a").returncode != 0      # B1 conflicts
    write(root, "docs/backlog.md", HEAD + item(1, "One", "Resolved."))
    ok(root, env, "add", "docs/backlog.md")
    ok(root, env, "commit", "-q", "--no-edit")
    assert "Resolved." in git(root, "show", "HEAD:docs/site/backlog.html")


def test_conflict_markers_left_in_a_page_block_the_merge_commit(project):
    root, env = project
    on_branch(root, env, "a", {"docs/backlog.md": HEAD + item(1, "One", "Theirs.")})
    write(root, "docs/backlog.md", HEAD + item(1, "One", "Ours."))
    ok(root, env, "commit", "-q", "-am", "main")
    run(root, env, "merge", "--no-edit", "a")
    ok(root, env, "add", "docs/backlog.md")                                # markers still in it
    r = run(root, env, "commit", "-q", "--no-edit")
    assert r.returncode != 0 and "unresolved merge conflict marker" in r.stderr
    # the block holds B1's heading on both sides: resolve it, don't renumber or abort
    assert "renumber" not in r.stderr and "git merge --abort" not in r.stderr


def test_todo_appends_on_both_branches_keep_both_lines(project):
    root, env = project
    on_branch(root, env, "a", {"TODO.md": "# TODO\n\n- first\n- from a\n"})
    write(root, "TODO.md", "# TODO\n\n- first\n- from main\n")
    ok(root, env, "commit", "-q", "-am", "main")
    ok(root, env, "merge", "--no-edit", "a")
    todo = (root / "TODO.md").read_text(encoding="utf-8")
    assert "- from a" in todo and "- from main" in todo


def test_the_merge_attributes_name_only_the_doc_roots_own_files(project):
    root, env = project
    out = git(root, "check-attr", "merge", "--", "TODO.md", "src/notes/TODO.md",
              "docs/backlog.md", "x/docs/backlog.md", "docs/site/a.html", "x/docs/site/a.html")
    assert out.splitlines() == ["TODO.md: merge: union", "src/notes/TODO.md: merge: unspecified",
                                "docs/backlog.md: merge: pmdocs-ledger", "x/docs/backlog.md: merge: unspecified",
                                "docs/site/a.html: merge: pmdocs-generated",
                                "x/docs/site/a.html: merge: unspecified"]


def test_a_merge_inside_a_linked_worktree_uses_the_driver(project, tmp_path):
    root, env = project
    wt = tmp_path / "wt"
    ok(root, env, "worktree", "add", "-q", "-b", "a", str(wt))
    write(wt, "docs/backlog.md", HEAD + item(1, "One") + item(2, "Two"))
    ok(wt, env, "commit", "-q", "-am", "a")
    write(root, "docs/backlog.md", HEAD + item(1, "One") + item(3, "Three"))
    ok(root, env, "commit", "-q", "-am", "main")
    r = ok(wt, env, "merge", "--no-edit", "main")
    assert "CONFLICT" not in r.stdout + r.stderr
    backlog = (wt / "docs/backlog.md").read_text(encoding="utf-8")
    assert "## B2. Two" in backlog and "## B3. Three" in backlog


def test_a_rebase_merges_the_ledger_and_stages_a_rebuilt_site(project):
    root, env = project
    on_branch(root, env, "a", {"docs/backlog.md": HEAD + item(1, "One") + item(2, "Two")})
    write(root, "docs/backlog.md", HEAD + item(1, "One") + item(3, "Three"))
    ok(root, env, "commit", "-q", "-am", "main")
    ok(root, env, "switch", "-q", "a")
    ok(root, env, "rebase", "-q", "main")
    assert "docs/site/backlog.html" in staged(root)
    assert "Two" in git(root, "show", ":docs/site/backlog.html")


def test_a_rebase_that_brings_in_a_duplicate_id_says_so_and_how_to_undo(project):
    root, env = project
    on_branch(root, env, "a", {"docs/backlog.md": HEAD + item(1, "One") + item(2, "Two")})
    write(root, "docs/backlog.md", HEAD + item(1, "One") + item(2, "Deux"))
    ok(root, env, "commit", "-q", "-am", "main")
    ok(root, env, "switch", "-q", "a")
    r = ok(root, env, "rebase", "main")                        # post-rewrite never blocks
    assert "B2 duplicates" in r.stderr
    assert "git reset --hard ORIG_HEAD" in r.stderr and "renumber <ID>" in r.stderr
    assert "git merge --abort" not in r.stderr                 # nothing to abort after the fact
    with pytest.raises(pmdocs.PmdocsError, match="added on two branches"):
        pmdocs.renumber(pmdocs.load_config(root), "B2")


def test_a_nested_doc_root_merges_its_own_ledger(mono, tmp_path):
    env = fake_uv(tmp_path, f'shift; shift; exec "{PY}" "$@"')
    pkg = doc_root(mono, "packages/a", "pkg-a")
    setup(pkg, mono, env)
    on_branch(mono, env, "x", {"packages/a/docs/backlog.md": HEAD + item(1, "One") + item(2, "Two")})
    write(pkg, "docs/backlog.md", HEAD + item(1, "One") + item(3, "Three"))
    ok(mono, env, "commit", "-q", "-am", "main")
    r = ok(mono, env, "merge", "--no-edit", "x")
    assert "CONFLICT" not in r.stdout + r.stderr
    assert "## B2. Two" in (pkg / "docs/backlog.md").read_text(encoding="utf-8")


def test_a_configured_driver_whose_script_is_gone_still_keeps_both_sides(project):
    # the driver is configured, then the script vanishes (another checkout, a removed doc root)
    root, env = project
    on_branch(root, env, "a", {"docs/backlog.md": HEAD + item(1, "One") + item(2, "Two")})
    write(root, "docs/backlog.md", HEAD + item(1, "One") + item(3, "Three"))
    ok(root, env, "commit", "-q", "-am", "main")
    (root / "scripts/hooks/merge-ledger").unlink()
    r = run(root, env, "merge", "--no-edit", "a")
    backlog = (root / "docs/backlog.md").read_text(encoding="utf-8")
    assert "Two" in backlog and "Three" in backlog            # never ours only
    assert r.returncode == 0 or "<<<<<<< ours" in backlog     # merged, or a line conflict
    run(root, env, "merge", "--abort")


def test_without_pmdocs_the_driver_falls_back_to_a_line_merge(project, tmp_path):
    # Review Focus: uv present but pmdocs can't run -> git's line merge, nothing lost
    root, env = project
    on_branch(root, env, "a", {"docs/backlog.md": HEAD + item(1, "One") + item(2, "Two")})
    write(root, "docs/backlog.md", HEAD + item(1, "One") + item(3, "Three"))
    ok(root, env, "commit", "-q", "-am", "main")
    (tmp_path / "broken").mkdir()
    broken = fake_uv(tmp_path / "broken", "exit 7")
    r = run(root, broken, "merge", "--no-edit", "a")
    assert r.returncode != 0                                  # a line-level conflict...
    backlog = (root / "docs/backlog.md").read_text(encoding="utf-8")
    assert "Two" in backlog and "Three" in backlog            # ...with both sides present
    run(root, env, "merge", "--abort")


def test_themes_added_on_both_branches_merge_cleanly(project):
    root, env = project
    themes = "---\ntitle: Themes\n---\n\n# Themes\n"
    write(root, "docs/themes.md", themes)
    ok(root, env, "add", "-A")
    ok(root, env, "commit", "-q", "-m", "themes")
    on_branch(root, env, "a", {"docs/themes.md": themes + "\n## T01. Board\nStatus: active · Added: 2026-10-11\n"})
    write(root, "docs/themes.md", themes + "\n## T02. Doc roots\nStatus: active · Added: 2026-10-11\n")
    ok(root, env, "commit", "-q", "-am", "main")
    r = ok(root, env, "merge", "--no-edit", "a")
    assert "CONFLICT" not in r.stdout + r.stderr
    text = (root / "docs/themes.md").read_text(encoding="utf-8")
    assert "## T01. Board" in text and "## T02. Doc roots" in text and "<<<<<<<" not in text
