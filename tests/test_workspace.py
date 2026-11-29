"""Reading the workspace: every worktree and local branch of one clone (B14 release 2)."""
import json
import os
import shutil
import threading
import time

import pytest

import pmdocs
from helpers import commit_all, git, run_cli, write

HEAD = "---\ntitle: Backlog\n---\n\n# Backlog\n"


def item(n, title, status="open", extra=""):
    return f"\n## B{n}. {title}\nStatus: {status} · Added: 2026-10-09{extra}\n"


@pytest.fixture
def ws(repo, tmp_path):
    """main has B1 committed; branch b (no worktree) commits B3; worktree wt-a (branch a)
    adds B2 without committing."""
    write(repo, "docs/backlog.md", HEAD + item(1, "One"))
    commit_all(repo)
    git(repo, "switch", "-q", "-c", "b")
    write(repo, "docs/backlog.md", HEAD + item(1, "One") + item(3, "Three"))
    commit_all(repo)
    git(repo, "switch", "-q", "main")
    wt = tmp_path / "wt-a"
    git(repo, "worktree", "add", "-q", "-b", "a", str(wt))
    write(wt, "docs/backlog.md", HEAD + item(1, "One") + item(2, "Two"))
    return repo, wt


def ids(snap):
    return [it.id for it in snap.items("docs/backlog.md", pmdocs.ITEM_HEAD)]


def test_worktrees_lists_this_one_first(ws):
    repo, wt = ws
    found = pmdocs.worktrees(wt)
    assert [(w.branch, w.current) for w in found] == [("a", True), ("main", False)]
    assert found[1].path.resolve() == repo.resolve()


def test_a_deleted_worktree_is_skipped(ws):
    repo, wt = ws
    shutil.rmtree(wt)                                   # no `git worktree prune`
    assert [w.branch for w in pmdocs.worktrees(repo)] == ["main"]


def test_a_detached_worktree_has_no_branch(repo, tmp_path):
    commit_all(repo)
    git(repo, "worktree", "add", "-q", "--detach", str(tmp_path / "wt-d"))
    found = pmdocs.worktrees(repo)
    assert [w.branch for w in found] == ["main", None]
    assert pmdocs.snapshots(repo)[1].label == "../wt-d (detached)"


def test_snapshots_read_working_trees_and_branches_without_a_worktree(ws):
    repo, wt = ws
    snaps = pmdocs.snapshots(repo)
    assert {s.label: ids(s) for s in snaps} == {
        ". (main)": ["B1"], "../wt-a (a)": ["B1", "B2"], "branch b (no worktree)": ["B1", "B3"]}
    assert snaps[0].current and not snaps[1].current
    assert [s.label for s in pmdocs.snapshots(repo, branches=False)] == [". (main)", "../wt-a (a)"]


def test_read_blobs_reports_missing_paths_and_revisions(ws):
    repo, _ = ws
    got = pmdocs.read_blobs(repo, ["b:docs/backlog.md", "b:docs/nope.md", "nosuch:docs/backlog.md"])
    assert "## B3. Three" in got["b:docs/backlog.md"]
    assert got["b:docs/nope.md"] is None and got["nosuch:docs/backlog.md"] is None


def test_a_nested_doc_root_reads_its_own_files(ws):
    repo, wt = ws
    write(repo, "packages/p/docs/pmdocs.toml", '[site]\ntitle = "p"\n')
    write(repo, "packages/p/docs/backlog.md", HEAD + item(7, "Seven"))
    snap = pmdocs.snapshots(repo / "packages/p", branches=False)[0]
    assert ids(snap) == ["B7"]


def test_next_id_sees_every_worktree_every_branch_and_reservations(ws):
    repo, wt = ws
    assert pmdocs.next_ids(repo, "B") == ["B04"]          # B2 uncommitted in wt-a, B3 on branch b
    assert pmdocs.next_ids(wt, "B", 2) == ["B05", "B06"]  # B04 is reserved now
    assert pmdocs.next_ids(repo, "G") == ["G01"]


def test_reservations_live_in_the_common_git_dir(ws):
    repo, wt = ws
    pmdocs.next_ids(wt, "B")
    data = json.loads((repo / ".git" / "pmdocs" / "ids.json").read_text(encoding="utf-8"))
    assert data == {"": {"B": 4}}
    assert not (repo / ".git" / "pmdocs" / "ids.json.lock").exists()


def test_concurrent_calls_never_share_an_id(ws):
    repo, wt = ws
    got, errors = [], []

    def take(root):
        try:
            got.extend(pmdocs.next_ids(root, "B"))
        except Exception as e:  # surfaced below
            errors.append(e)

    threads = [threading.Thread(target=take, args=(repo if i % 2 else wt,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors and len(got) == 8 and len(set(got)) == 8


def test_a_stale_lock_is_broken(ws):
    repo, _ = ws
    lock = repo / ".git" / "pmdocs" / "ids.json.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text("", encoding="utf-8")
    old = time.time() - 60
    os.utime(lock, (old, old))
    assert pmdocs.next_ids(repo, "B") == ["B04"]


def test_a_held_lock_times_out_with_a_clear_error(ws, monkeypatch):
    repo, _ = ws
    monkeypatch.setattr(pmdocs, "LOCK_WAIT", 0.2)
    lock = repo / ".git" / "pmdocs" / "ids.json.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text("", encoding="utf-8")
    with pytest.raises(pmdocs.PmdocsError, match="held by another pmdocs"):
        pmdocs.next_ids(repo, "B")


def test_a_corrupt_reservation_file_is_an_error_not_a_reset(ws):
    # Review Focus: resetting would hand out reserved IDs again
    repo, _ = ws
    path = repo / ".git" / "pmdocs" / "ids.json"
    path.parent.mkdir(parents=True)
    path.write_text("{", encoding="utf-8")
    with pytest.raises(pmdocs.PmdocsError, match="ids.json"):
        pmdocs.next_ids(repo, "B")


@pytest.mark.parametrize("bad", ["[]", '{"": 5}', '{"": {"B": "x"}}', '{"": {"B": null}}'])
def test_a_reservation_file_of_the_wrong_shape_is_an_error(ws, bad):
    repo, _ = ws
    path = repo / ".git" / "pmdocs" / "ids.json"
    path.parent.mkdir(parents=True)
    path.write_text(bad, encoding="utf-8")
    with pytest.raises(pmdocs.PmdocsError, match="ids.json"):
        pmdocs.next_ids(repo, "B")


def test_a_lock_held_by_a_live_process_is_not_called_abandoned(ws, monkeypatch):
    repo, _ = ws
    monkeypatch.setattr(pmdocs, "LOCK_WAIT", 0.2)
    lock = repo / ".git" / "pmdocs" / "ids.json.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text("", encoding="utf-8")              # fresh: another pmdocs is working
    with pytest.raises(pmdocs.PmdocsError) as e:
        pmdocs.next_ids(repo, "B")
    assert "busy" in str(e.value) and "delete" not in str(e.value)


def test_a_lock_that_cannot_be_created_fails_instead_of_spinning(ws, monkeypatch):
    repo, _ = ws
    monkeypatch.setattr(pmdocs, "LOCK_WAIT", 0.2)

    def refuse(*a, **k):
        raise PermissionError("denied")

    monkeypatch.setattr(pmdocs.os, "open", refuse)
    with pytest.raises(pmdocs.PmdocsError, match="lock"):
        pmdocs.next_ids(repo, "B")


@pytest.mark.parametrize("cmd", [("next-id", "B"), ("status",), ("claim", "B1", "--owner", "me")])
def test_workspace_commands_outside_git_say_they_need_git(tmp_path, cmd):
    write(tmp_path, "docs/pmdocs.toml", '[site]\ntitle = "x"\n')
    write(tmp_path, "docs/backlog.md", HEAD + item(1, "One"))
    r = run_cli(tmp_path, *cmd)
    assert r.returncode == 2 and "needs a git work tree" in r.stderr


def test_each_doc_root_reserves_its_own_ids(ws):
    repo, _ = ws
    write(repo, "packages/p/docs/pmdocs.toml", '[site]\ntitle = "p"\n')
    assert pmdocs.next_ids(repo / "packages/p", "B") == ["B01"]
    assert pmdocs.next_ids(repo, "B") == ["B04"]
    data = json.loads((repo / ".git" / "pmdocs" / "ids.json").read_text(encoding="utf-8"))
    assert data == {"": {"B": 4}, "packages/p/": {"B": 1}}


def test_outside_git_ids_are_counted_in_this_checkout(tmp_path):
    # Review Focus: a doc root outside git keeps working
    write(tmp_path, "docs/pmdocs.toml", '[site]\ntitle = "x"\n')
    write(tmp_path, "docs/backlog.md", HEAD + item(1, "One"))
    assert pmdocs.allocate_ids(pmdocs.load_config(tmp_path), "B") == ["B02"]
    r = run_cli(tmp_path, "next-id", "B")
    assert r.returncode == 2 and "git" in r.stderr


def test_next_id_cli(ws):
    repo, _ = ws
    r = run_cli(repo, "next-id", "B", "--count", "2")
    assert r.returncode == 0 and r.stdout == "B04\nB05\n"


def test_renumber_defaults_to_a_workspace_id(ws):
    repo, _ = ws
    new, _, _ = pmdocs.renumber(pmdocs.load_config(repo), "B1")
    assert new == "B04"


def test_new_item_appends_a_skeleton_with_a_workspace_id(ws):
    repo, wt = ws
    assert pmdocs.new_item(pmdocs.load_config(repo), "  Four  things ", "2026-10-10") == "B04"
    text = (repo / "docs/backlog.md").read_text(encoding="utf-8")
    assert text.endswith(
        "## B1. One\nStatus: open · Added: 2026-10-09\n\n## B04. Four things\nStatus: open · Added: 2026-10-10\n")


def test_new_item_needs_a_title_and_a_backlog(ws):
    repo, _ = ws
    with pytest.raises(pmdocs.PmdocsError, match="title"):
        pmdocs.new_item(pmdocs.load_config(repo), "   ")
    (repo / "docs/backlog.md").unlink()
    with pytest.raises(pmdocs.PmdocsError, match="docs/backlog.md"):
        pmdocs.new_item(pmdocs.load_config(repo), "X")


def test_new_item_cli_and_check(ws):
    repo, _ = ws
    r = run_cli(repo, "new-item", "From the CLI")
    assert r.returncode == 0 and r.stdout == "B04\n"
    assert run_cli(repo, "check").returncode == 0
