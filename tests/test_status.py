"""status: the workspace at a glance (B14 release 2)."""
import pmdocs
from helpers import run_cli, write
from test_workspace import HEAD, item, ws  # noqa: F401  (ws is a fixture)

GATES = "---\ntitle: Waiting on you\n---\n\n# Waiting on you\n\n## G1. Ship it?\nStatus: waiting · Asked: 2026-10-09\n"


def test_status_shows_claims_new_items_and_gates_per_place(ws):
    repo, wt = ws
    write(wt, "docs/backlog.md", HEAD + item(1, "One") + item(2, "Two", "in-progress", " · Owner: a"))
    write(wt, "docs/gates.md", GATES)
    state = pmdocs.workspace_state(repo)
    by = {p.snap.label: p for p in state.places}
    assert [it.id for it in by["../wt-a (a)"].active] == ["B2"]
    assert [it.id for it in by["../wt-a (a)"].new] == ["B2"]
    assert [g.id for g in by["../wt-a (a)"].gates] == ["G1"]
    assert [it.id for it in by["branch b (no worktree)"].new] == ["B3"]
    assert by[". (main)"].new == []                     # main is the default branch
    text = pmdocs.format_status(state)
    assert ". (main) — this worktree\n  nothing in flight" in text
    assert "../wt-a (a)\n  B2 Two (in-progress, owner: a)\n  new: B2 Two\n  waiting: G1 Ship it?" in text


def test_status_reports_an_id_used_for_different_items(ws):
    repo, wt = ws
    write(wt, "docs/backlog.md", HEAD + item(1, "One") + item(3, "Drei"))
    conflicts = pmdocs.workspace_state(repo).conflicts
    assert conflicts == ['B3 is used for different items: "Drei" in ../wt-a (a); "Three" in branch b (no worktree)']


def test_status_reports_one_item_claimed_by_two_owners(ws):
    repo, wt = ws
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: main"))
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: a"))
    assert pmdocs.workspace_state(repo).conflicts == [
        "B1 is claimed by different owners: main in . (main); a in ../wt-a (a)"]


def test_identical_claims_in_a_snapshot_worktree_are_not_a_conflict(ws):
    # Review Focus: an idle snapshot worktree (like .release/) repeats this worktree's claims
    repo, wt = ws
    for root in (repo, wt):
        write(root, "docs/backlog.md", HEAD + item(1, "One", "in-progress"))
    assert pmdocs.workspace_state(repo).conflicts == []


def test_an_ownerless_copy_of_a_claim_is_not_a_conflict(ws):
    # Review Focus: .release/ shows B14 in progress with no Owner while this worktree claimed it
    repo, wt = ws
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: main"))
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress"))
    assert pmdocs.workspace_state(repo).conflicts == []


def test_status_cli(ws):
    repo, _ = ws
    r = run_cli(repo, "status")
    assert r.returncode == 0 and ". (main) — this worktree" in r.stdout and "branch b (no worktree)" in r.stdout


def test_status_filters_by_theme_and_release(ws):
    repo, wt = ws
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: a · Theme: T01")
          + item(2, "Two", "in-progress", " · Owner: a · Theme: T02 · Release: R01"))
    text = pmdocs.format_status(pmdocs.workspace_state(repo), theme="T1")
    assert "B1 One" in text and "B2 Two" not in text and "Filtered: theme T1" in text
    text = pmdocs.format_status(pmdocs.workspace_state(repo), release="R01")
    assert "B2 Two" in text and "B1 One" not in text and "Filtered: release R01" in text
    r = run_cli(repo, "status", "--theme", "T1", "--release", "R9")
    assert r.returncode == 0 and "Filtered: theme T1, release R9" in r.stdout
