"""claim and Owner: (B14 release 2, spec rule 6)."""
import pytest

import pmdocs
from helpers import commit_all, git, run_cli, write
from test_workspace import HEAD, item, ws  # noqa: F401  (ws is a fixture)


def cfg(root):
    return pmdocs.load_config(root)


def backlog(root):
    return (root / "docs/backlog.md").read_text(encoding="utf-8")


def test_set_fields_replaces_or_inserts_after_status():
    line = "Status: open · Added: 2026-10-09 · Spec: x.md"
    assert pmdocs._set_fields(line, {"Status": "in-progress", "Owner": "a"}) == (
        "Status: in-progress · Owner: a · Added: 2026-10-09 · Spec: x.md")
    assert pmdocs._set_fields("Status: blocked | Owner: b", {"Owner": "c"}) == "Status: blocked | Owner: c"


def test_claim_sets_status_and_owner_defaulting_to_the_branch(ws):
    _, wt = ws
    assert pmdocs.claim(cfg(wt), "B1") == ("a", None)
    assert "## B1. One\nStatus: in-progress · Owner: a · Added: 2026-10-09\n" in backlog(wt)


def test_claim_is_refused_when_another_worktree_has_it(ws):
    repo, wt = ws
    pmdocs.claim(cfg(wt), "B1")
    with pytest.raises(pmdocs.PmdocsError, match=r"already claimed: a in \.\./wt-a \(a\)"):
        pmdocs.claim(cfg(repo), "B1")
    assert "in-progress" not in backlog(repo)


def test_force_takes_a_claim_over_and_says_from_whom(ws):
    repo, wt = ws
    pmdocs.claim(cfg(wt), "B1")
    assert pmdocs.claim(cfg(repo), "B1", force=True) == ("main", "a")
    assert "Status: in-progress · Owner: main" in backlog(repo)


def test_the_same_owner_elsewhere_is_not_a_rival(ws):
    repo, wt = ws
    pmdocs.claim(cfg(wt), "B1", owner="alice")
    assert pmdocs.claim(cfg(repo), "B1", owner="alice") == ("alice", None)


def test_an_ownerless_in_progress_item_elsewhere_is_not_a_claim(ws):
    # Review Focus: an idle snapshot worktree (like .release/) or an item started before 0.6
    repo, wt = ws
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress") + item(2, "Two"))
    assert pmdocs.claim(cfg(repo), "B1") == ("main", None)


def test_a_branch_without_a_worktree_is_read(ws, tmp_path):
    repo, _ = ws
    tmp = tmp_path / "tmp-b"
    git(repo, "worktree", "add", "-q", str(tmp), "b")
    write(tmp, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: bob"))
    commit_all(tmp)
    git(repo, "worktree", "remove", str(tmp))
    with pytest.raises(pmdocs.PmdocsError, match="bob in branch b"):
        pmdocs.claim(cfg(repo), "B1")


def test_a_detached_worktree_claims_under_its_directory_name(repo, tmp_path):
    # Review Focus: detached HEAD
    write(repo, "docs/backlog.md", HEAD + item(1, "One"))
    commit_all(repo)
    wt = tmp_path / "wt-d"
    git(repo, "worktree", "add", "-q", "--detach", str(wt))
    assert pmdocs.claim(cfg(wt), "B1") == ("wt-d", None)


def test_claim_refuses_missing_closed_and_malformed(ws):
    repo, _ = ws
    with pytest.raises(pmdocs.PmdocsError, match="not in docs/backlog.md"):
        pmdocs.claim(cfg(repo), "B9")
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "done"))
    with pytest.raises(pmdocs.PmdocsError, match="done"):
        pmdocs.claim(cfg(repo), "B1")
    write(repo, "docs/backlog.md", HEAD + item(1, "One"))
    with pytest.raises(pmdocs.PmdocsError, match="Owner"):
        pmdocs.claim(cfg(repo), "B1", owner="a · b")


def test_check_warns_on_an_ownerless_claim_only_with_several_worktrees(ws):
    repo, wt = ws
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress"))
    found = pmdocs.claim_findings(cfg(wt), pmdocs.load_model(cfg(wt)))
    assert [f.level for f in found] == ["WARN"] and "B1" in found[0].msg and "claim" in found[0].msg
    git(repo, "worktree", "remove", "--force", str(wt))
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "in-progress"))
    assert pmdocs.claim_findings(cfg(repo), pmdocs.load_model(cfg(repo))) == []


def test_claim_cli(ws):
    repo, wt = ws
    r = run_cli(wt, "claim", "B1", "--owner", "agent-7")
    assert r.returncode == 0 and "B1" in r.stdout and "agent-7" in r.stdout and "not committed" in r.stdout
    r = run_cli(repo, "claim", "B1")
    assert r.returncode == 2 and "already claimed" in r.stderr


def test_release_gives_a_claim_back_and_leaves_a_trace(ws):
    # B21: claim --release sets the item open, drops Owner: and records Released:
    _, wt = ws
    pmdocs.claim(cfg(wt), "B1")
    assert pmdocs.release_claim(cfg(wt), "B1", today="2026-10-11") == "a"
    assert "## B1. One\nStatus: open · Released: 2026-10-11 (a) · Added: 2026-10-09\n" in backlog(wt)
    pmdocs.claim(cfg(wt), "B1")                                   # a later claim keeps the trace
    pmdocs.release_claim(cfg(wt), "B1", today="2026-10-12")
    assert "Status: open · Released: 2026-10-12 (a) · Added: 2026-10-09" in backlog(wt)


def test_releasing_a_blocked_item_keeps_its_gate(ws):
    _, wt = ws
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "blocked", " · Owner: a · Gate: G1"))
    pmdocs.release_claim(cfg(wt), "B1", today="2026-10-11")
    assert "Status: open · Released: 2026-10-11 (a) · Added: 2026-10-09 · Gate: G1" in backlog(wt)


def test_release_is_refused_for_an_item_nobody_holds_or_someone_else_holds(ws):
    _, wt = ws
    with pytest.raises(pmdocs.PmdocsError, match="B1 is open; there is no claim to release"):
        pmdocs.release_claim(cfg(wt), "B1")
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: someone"))
    with pytest.raises(pmdocs.PmdocsError, match="B1 is claimed by someone, not a"):
        pmdocs.release_claim(cfg(wt), "B1")
    assert pmdocs.release_claim(cfg(wt), "B1", force=True, today="2026-10-11") == "someone"
    assert "Released: 2026-10-11 (someone)" in backlog(wt)


def test_claim_release_cli(ws):
    _, wt = ws
    run_cli(wt, "claim", "B1")
    r = run_cli(wt, "claim", "B1", "--release")
    assert r.returncode == 0 and "B1 released by a; back to open" in r.stdout
    assert "Owner:" not in backlog(wt) and "Released: " in backlog(wt)
