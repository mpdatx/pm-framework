"""The kanban board (B13): a live, local view of the whole workspace."""
import json
import re
import threading
from datetime import datetime, timezone

import pytest

import pmdocs
from helpers import commit_all, git, has, run_cli, write
from test_doc_roots import doc_root, mono  # noqa: F401  (mono is a fixture)
from test_merges import ok, setup
from test_pre_commit import PY, fake_uv, needs_sh
from test_workspace import HEAD, item, ws  # noqa: F401  (ws is a fixture)

CONFIG = '[site]\ntitle = "demo"\n'


def enable(root, extra=""):
    write(root, "docs/pmdocs.toml", CONFIG + "\n[board]\nenabled = true\n" + extra)
    return pmdocs.load_config(root)


def test_the_board_is_off_by_default(repo):
    cfg = pmdocs.load_config(repo)
    assert cfg.board == pmdocs.BoardConfig(False, 10, 10) and cfg.board_errors == []


def test_board_settings_are_read(repo):
    cfg = enable(repo, "refresh = 5\nrecent = 3\n")
    assert cfg.board == pmdocs.BoardConfig(True, 5, 3)


@pytest.mark.parametrize("table, msg", [
    ("enabled = 1\n", "enabled must be true or false"),
    ("enabled = true\nrefresh = 1\n", "refresh must be"),
    ("enabled = true\nrefresh = 2.5\n", "refresh must be"),
    ("enabled = true\nrecent = 0\n", "recent must be"),
    ("enabled = true\ncolour = 'red'\n", "no setting 'colour'"),
])
def test_bad_board_settings_are_errors_and_leave_the_board_off(repo, table, msg):
    write(repo, "docs/pmdocs.toml", CONFIG + "\n[board]\n" + table)
    cfg = pmdocs.load_config(repo)
    assert cfg.board.enabled is False
    assert has(pmdocs.validate(pmdocs.load_model(cfg)), "ERROR", msg)


def test_a_page_named_board_collides_with_the_board(repo):
    # Review Focus: docs/board.md would be overwritten by the board in the site
    write(repo, "docs/board.md", "---\ntitle: Our board\nparent: overview\n---\n")
    assert not has(pmdocs.validate(pmdocs.load_model(pmdocs.load_config(repo))), "ERROR", "board")
    cfg = enable(repo)
    assert has(pmdocs.validate(pmdocs.load_model(cfg)), "ERROR", "rename the page or turn the board off")


GATES = "---\ntitle: Waiting on you\n---\n\n# Waiting on you\n\n## G1. Ship it?\nStatus: waiting · Asked: 2026-10-09\n"
ARCHIVE = "---\ntitle: Backlog archive\n---\n\n# Backlog archive\n"


def ids(board, column):
    return [c.id for c in board.columns[column]]


def card(board, ident, column=None):
    cols = [column] if column else list(board.columns)
    return next(c for col in cols for c in board.columns[col] if c.id == ident)


def test_columns_follow_the_status(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One") + item(2, "Two", "in-progress", " · Owner: x")
          + item(3, "Three", "blocked", " · Gate: G1") + item(4, "Four", "done", " · Closed: 2026-10-01")
          + item(5, "Five", "dropped", " · Closed: 2026-10-02"))
    write(repo, "docs/backlog-archive.md", ARCHIVE + item(6, "Six", "done", " · Closed: 2026-09-01"))
    write(repo, "docs/gates.md", GATES)
    commit_all(repo)
    board = pmdocs.board_cards(repo, cfg)
    assert ids(board, "planned") == ["B1"]
    assert ids(board, "in-progress") == ["B2", "B3"]
    assert ids(board, "completed") == ["B5", "B4", "B6"]  # newest Closed: first
    assert card(board, "B2").owners == ["x"]
    assert (card(board, "B3").gate, card(board, "B3").gate_title) == ("G1", "Ship it?")
    assert card(board, "B6").archived and not card(board, "B4").archived
    assert board.read == [". (main)"] and board.skipped == [] and board.conflicts == []


def test_completed_keeps_the_most_recent_and_counts_the_rest(repo):
    cfg = enable(repo, "recent = 2\n")
    write(repo, "docs/backlog.md", HEAD + item(4, "Four", "done", " · Closed: 2026-10-01")
          + item(5, "Five", "done", " · Closed: 2026-10-02") + item(6, "Six", "done", " · Closed: 2026-10-03")
          + item(7, "Seven", "done"))                     # no Closed: left out
    commit_all(repo)
    board = pmdocs.board_cards(repo, cfg)
    assert ids(board, "completed") == ["B6", "B5"] and board.more_completed == 2


def test_an_item_without_a_known_status_is_planned(repo):
    # Review Focus: a typo or a missing field line must not break the board
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + "\n## B1. No fields\n\nJust prose.\n" + item(2, "Typo", "wip"))
    commit_all(repo)
    board = pmdocs.board_cards(repo, cfg)
    assert ids(board, "planned") == ["B1", "B2"]
    assert card(board, "B1").prose == "Just prose."


def test_cards_carry_their_prose(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + "\n## B1. One\nStatus: open · Added: 2026-10-09\n\nWhat and why.\n\n- a criterion\n")
    commit_all(repo)
    assert card(pmdocs.board_cards(repo, cfg), "B1").prose == "What and why.\n\n- a criterion"


def test_the_workspace_is_merged_one_card_per_item(ws):
    repo, wt = ws
    cfg = enable(repo)
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: a") + item(2, "Two"))
    board = pmdocs.board_cards(repo, cfg)
    assert board.read == [". (main)", "../wt-a (a)", "branch b"]
    b1, b2, b3 = card(board, "B1"), card(board, "B2"), card(board, "B3")
    assert (b1.column, b1.where, b1.new, b1.owners) == ("in-progress", "../wt-a (a)", False, ["a"])
    assert (b2.column, b2.where, b2.new) == ("planned", "../wt-a (a)", True)
    assert (b3.column, b3.where, b3.new) == ("planned", "branch b", True)


def test_labels_do_not_depend_on_which_worktree_builds_the_board(ws):
    repo, wt = ws
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: a"))
    enable(repo)
    cfg_wt = enable(wt)
    board = pmdocs.board_cards(wt, cfg_wt)
    assert board.read == [". (main)", "../wt-a (a)", "branch b"]
    assert card(board, "B1").where == "../wt-a (a)"


def test_a_lagging_snapshot_cannot_drag_a_done_item_back(ws):
    repo, wt = ws
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "done", " · Closed: 2026-10-10"))
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: a"))
    b1 = card(pmdocs.board_cards(repo, cfg), "B1")
    assert (b1.column, b1.where, b1.owners) == ("completed", None, ["a"])


def test_two_owners_are_claimed_twice_and_ties_go_to_the_default_branch(ws):
    repo, wt = ws
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: main"))
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: a"))
    board = pmdocs.board_cards(repo, cfg)
    b1 = card(board, "B1")
    assert (b1.where, b1.owners) == (None, ["main", "a"])
    assert board.conflicts == ["B1 is claimed by different owners: main, a"]


def test_an_ownerless_active_copy_is_not_a_claim(ws):
    repo, wt = ws
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: main"))
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress"))
    board = pmdocs.board_cards(repo, cfg)
    assert card(board, "B1").owners == ["main"] and board.conflicts == []


def test_one_new_id_for_two_items_gives_two_flagged_cards(ws):
    repo, wt = ws
    cfg = enable(repo)
    write(wt, "docs/backlog.md", HEAD + item(1, "One") + item(3, "Drei"))
    board = pmdocs.board_cards(repo, cfg)
    threes = [c for c in board.columns["planned"] if c.id == "B3"]
    assert sorted(c.title for c in threes) == ["Drei", "Three"] and all(c.conflict for c in threes)
    assert board.conflicts == ['B3 is used for different items: "Drei" in ../wt-a (a); "Three" in branch b']


def test_a_title_edited_elsewhere_is_one_card(ws):
    repo, wt = ws
    cfg = enable(repo)
    write(wt, "docs/backlog.md", HEAD + item(1, "Uno"))
    board = pmdocs.board_cards(repo, cfg)
    assert [c.title for c in board.columns["planned"] if c.id == "B1"] == ["One"]
    assert board.conflicts == []


@pytest.mark.parametrize("text, reason", [
    (HEAD + "<<<<<<< ours\n## B1. One\nStatus: open\n=======\n## B1. Uno\nStatus: open\n>>>>>>> theirs\n",
     "docs/backlog.md has conflict markers"),
    (None, "docs/backlog.md is not UTF-8"),
])
def test_a_place_that_cannot_be_read_is_left_out_and_named(ws, text, reason):
    repo, wt = ws
    cfg = enable(repo)
    path = wt / "docs/backlog.md"
    if text is None:
        path.write_bytes(b"## B1. One\nStatus: open \xff\n")
    else:
        write(wt, "docs/backlog.md", text)
    board = pmdocs.board_cards(repo, cfg)
    assert board.skipped == [f"../wt-a (a): {reason}"]
    assert "../wt-a (a)" not in board.read and card(board, "B1").where is None


def spec(title, status, backlog=""):
    return f"---\ntitle: {title}\nstatus: {status}\n{backlog}---\n\n# {title}\n"


def plan(title, status, spec_rel):
    return f"---\ntitle: {title}\nstatus: {status}\nspec: {spec_rel}\n---\n\n# {title}\n"


def test_a_card_links_its_specs_and_their_plans(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "open", " · Spec: superpowers/specs/a.md") + item(2, "Two"))
    write(repo, "docs/superpowers/specs/a.md", spec("Spec A", "approved"))
    write(repo, "docs/superpowers/specs/b.md", spec("Spec B", "draft", "backlog: [B1, B02]\n"))
    write(repo, "docs/superpowers/plans/p.md", plan("Plan P", "in-progress", "superpowers/specs/a.md"))
    commit_all(repo)
    board = pmdocs.board_cards(repo, cfg)
    b1, b2 = card(board, "B1"), card(board, "B2")
    assert [(s.rel, s.title, s.status) for s in b1.specs] == [
        ("docs/superpowers/specs/a.md", "Spec A", "approved"), ("docs/superpowers/specs/b.md", "Spec B", "draft")]
    assert b1.specs[0].plans == [("docs/superpowers/plans/p.md", "Plan P", "in-progress")]
    assert [s.rel for s in b2.specs] == ["docs/superpowers/specs/b.md"]   # B02 is B2


def test_a_spec_in_another_worktree_is_found_with_its_status(ws):
    repo, wt = ws
    cfg = enable(repo)
    write(wt, "docs/backlog.md", HEAD + item(1, "One") + item(2, "Two", "in-progress", " · Spec: superpowers/specs/new.md"))
    write(wt, "docs/superpowers/specs/new.md", spec("New idea", "draft"))
    b2 = card(pmdocs.board_cards(repo, cfg), "B2")
    assert [(s.title, s.status) for s in b2.specs] == [("New idea", "draft")]


def test_a_missing_spec_is_listed_as_missing(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "open", " · Spec: superpowers/specs/gone.md"))
    commit_all(repo)
    b1 = card(pmdocs.board_cards(repo, cfg), "B1")
    assert [(s.rel, s.status) for s in b1.specs] == [("docs/superpowers/specs/gone.md", "missing")]


BUILT = datetime(2026, 10, 10, 9, 30, tzinfo=timezone.utc)


def page(root, cfg):
    return pmdocs.render_board(pmdocs.board_cards(root, cfg), pmdocs.load_model(cfg), BUILT)


def test_the_page_shows_columns_cards_and_badges(repo):
    cfg = enable(repo, "refresh = 7\n")
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "open", " · Spec: superpowers/specs/a.md")
          + item(3, "Three", "blocked", " · Gate: G1 · Owner: x")
          + item(5, "Five", "dropped", " · Closed: 2026-10-02"))
    write(repo, "docs/gates.md", GATES)
    write(repo, "docs/superpowers/specs/a.md", spec("Spec A", "approved"))
    commit_all(repo)
    html = page(repo, cfg)
    assert 'data-refresh="7"' in html and 'datetime="2026-10-10T09:30:00+00:00"' in html
    assert '<details class="card" id="card-B1">' in html
    assert 'href="backlog.html#b1-one"' in html
    assert 'href="superpowers/specs/a.html">Spec A</a> <span class="badge s-approved">approved</span>' in html
    assert 'href="#gate-G1">blocked on G1: Ship it?</a>' in html       # opens the gate card
    assert "owner: x" in html
    assert '<details class="card dropped" id="card-B5">' in html
    assert re.search(r"Planned <span class=\"count\">1</span>", html)


def test_the_header_links_the_gates_page_when_there_is_one(repo):
    # B26: the board's header links the gates page beside the roadmap
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One"))
    commit_all(repo)
    assert 'href="gates.html"' not in page(repo, cfg)
    write(repo, "docs/gates.md", GATES)
    commit_all(repo)
    assert '<a href="roadmap.html">Roadmap</a> · <a href="gates.html">Gates</a>' in page(repo, cfg)


def test_the_page_renders_prose_and_rewrites_its_links(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + "\n## B1. One\nStatus: open · Added: 2026-10-09\n\nSee [the spec](superpowers/specs/a.md).\n")
    write(repo, "docs/superpowers/specs/a.md", spec("Spec A", "approved"))
    commit_all(repo)
    assert '<a href="superpowers/specs/a.html">the spec</a>' in page(repo, cfg)


def test_the_page_says_where_and_flags_conflicts(ws):
    repo, wt = ws
    cfg = enable(repo)
    write(wt, "docs/backlog.md", HEAD + item(1, "One", "in-progress", " · Owner: a") + item(3, "Drei"))
    html = page(repo, cfg)
    assert "in-progress in ../wt-a (a)" in html and "new in branch b" in html
    assert 'id="card-B3"' in html and 'id="card-B3-2"' in html and "ID used for different items" in html
    assert "B3 is used for different items" in html


def test_the_page_is_self_contained_and_keeps_its_state(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One"))
    commit_all(repo)
    html = page(repo, cfg)
    assert not re.search(r"<script[^>]*\bsrc=|<link\b|@import|https?://", html)
    assert "sessionStorage" in html and "location.reload()" in html
    assert "local to this clone" in html and 'id="pause"' in html
    assert "GENERATED by scripts/pmdocs.py" in html


def test_completed_links_to_the_archive_for_the_rest(repo):
    cfg = enable(repo, "recent = 1\n")
    write(repo, "docs/backlog.md", HEAD + item(4, "Four", "done", " · Closed: 2026-10-01")
          + item(5, "Five", "done", " · Closed: 2026-10-02"))
    commit_all(repo)
    assert '<a href="backlog-archive.html">1 more in the archive</a>' in page(repo, cfg)


def sites(*roots):
    for r in roots:
        (r / "docs/site").mkdir(parents=True, exist_ok=True)


def test_a_worktree_whose_own_config_has_the_board_off_gets_no_copy(ws):
    # final review: a worktree on an older tool (or with the board off) must not get a
    # board.html its own build would delete and then fail to stage
    repo, wt = ws
    enable(repo)
    sites(repo, wt)
    written, _ = pmdocs.write_board(repo)
    assert [p.resolve() for p in written] == [(repo / "docs/site/board.html").resolve()]
    assert not (wt / "docs/site/board.html").exists()


def test_a_blocked_item_without_a_gate_still_shows_blocked(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "blocked"))
    commit_all(repo)
    assert '<span class="tag">blocked</span>' in page(repo, cfg)


def test_the_board_is_written_into_every_worktrees_site(ws):
    repo, wt = ws
    enable(repo)
    enable(wt)
    sites(repo, wt)
    written, failed = pmdocs.write_board(repo)
    assert sorted(p.resolve() for p in written) == sorted(
        (r / "docs/site/board.html").resolve() for r in (repo, wt)) and failed == []
    assert (wt / "docs/site/board.html").read_text(encoding="utf-8") == (
        repo / "docs/site/board.html").read_text(encoding="utf-8")


def test_the_board_is_ignored_even_where_the_site_predates_it(ws):
    # Review Focus: a worktree checked out before the board was enabled has no .gitignore
    repo, wt = ws
    enable(repo)
    enable(wt)
    sites(repo, wt)
    pmdocs.write_board(repo)
    assert "board.html" not in git(wt, "status", "--porcelain", "--untracked-files=all")
    pmdocs.write_board(repo)                             # the exclude lines are added once
    exclude = (repo / ".git/info/exclude").read_text(encoding="utf-8")
    assert exclude.count("/docs/site/board.html\n") == 1


def test_concurrent_writers_leave_one_whole_page(ws):
    # Review Focus: two agents' hooks rebuild at the same moment
    repo, wt = ws
    enable(repo)
    enable(wt)                                           # each worktree reads its own config
    sites(repo, wt)
    errors = []

    def go(root):
        try:
            pmdocs.write_board(root)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=go, args=(repo if i % 2 else wt,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    for r in (repo, wt):
        text = (r / "docs/site/board.html").read_text(encoding="utf-8")
        assert text.rstrip().endswith("</html>")
        assert not list((r / "docs/site").glob(".board-*.tmp"))


def test_board_command_needs_the_board_on_and_a_site(ws):
    # Review Focus: board on, but no site built yet
    repo, _ = ws
    r = run_cli(repo, "board")
    assert r.returncode == 2 and "enabled = true" in r.stderr
    enable(repo)
    r = run_cli(repo, "board")
    assert r.returncode == 2 and "build" in r.stderr
    sites(repo)
    r = run_cli(repo, "board")
    assert r.returncode == 0 and "board.html" in r.stdout


def test_refresh_board_never_raises(ws, monkeypatch):
    repo, _ = ws
    enable(repo)
    sites(repo)
    monkeypatch.setattr(pmdocs, "board_cards", lambda *a, **k: 1 / 0)
    assert pmdocs.refresh_board(repo) is None
    assert not (repo / "docs/site/board.html").exists()


def test_the_site_links_the_board_and_ignores_it(repo):
    cfg = enable(repo)
    pmdocs.build(cfg)
    assert (repo / "docs/site/.gitignore").read_text(encoding="utf-8") == pmdocs.BOARD_IGNORE
    index = (repo / "docs/site/index.html").read_text(encoding="utf-8")
    assert '<a href="board.html">Board</a>' in index
    (repo / "docs/site/board.html").write_text("live", encoding="utf-8")
    pmdocs.build(cfg)
    assert (repo / "docs/site/board.html").read_text(encoding="utf-8") == "live"
    assert "docs/site/board.html" not in pmdocs.build(cfg, check=True)


def test_turning_the_board_off_removes_it_from_the_site(repo):
    cfg = enable(repo)
    pmdocs.build(cfg)
    (repo / "docs/site/board.html").write_text("live", encoding="utf-8")
    write(repo, "docs/pmdocs.toml", CONFIG + "\n[board]\nenabled = false\n")
    pmdocs.build(pmdocs.load_config(repo))
    assert not (repo / "docs/site/.gitignore").exists() and not (repo / "docs/site/board.html").exists()
    assert "board.html" not in (repo / "docs/site/index.html").read_text(encoding="utf-8")


def test_a_disabled_board_leaves_the_site_byte_for_byte_unchanged(repo):
    pmdocs.build(pmdocs.load_config(repo))
    before = {p: p.read_bytes() for p in (repo / "docs/site").rglob("*") if p.is_file()}
    write(repo, "docs/pmdocs.toml", CONFIG + "\n[board]\nenabled = false\nrefresh = 30\n")
    assert pmdocs.build(pmdocs.load_config(repo)) == []
    assert {p: p.read_bytes() for p in (repo / "docs/site").rglob("*") if p.is_file()} == before


def test_the_mirror_keeps_the_board_and_drops_a_stale_generated_ignore(tmp_path):
    src, dest = tmp_path / "src", tmp_path / "dest"
    write(src, "index.html", "new")
    write(dest, "board.html", "live")
    write(dest, "old.html", "stale")
    write(dest, ".gitignore", pmdocs.BOARD_IGNORE)
    touched = pmdocs._mirror(src, dest)
    assert (dest / "board.html").is_file() and not (dest / "old.html").exists()
    assert not (dest / ".gitignore").exists() and ".gitignore" in touched and "board.html" not in touched


def edit_event(path, cwd):
    return json.dumps({"tool_input": {"file_path": str(path)}, "cwd": str(cwd)})


def test_an_uncommitted_backlog_edit_rebuilds_every_board(ws):
    repo, wt = ws
    enable(repo)
    enable(wt)
    sites(repo, wt)
    write(wt, "docs/backlog.md", HEAD + item(1, "One") + item(9, "Fresh idea"))
    pmdocs.hook_post_edit(edit_event(wt / "docs/backlog.md", wt), wt)
    for r in (repo, wt):
        assert "Fresh idea" in (r / "docs/site/board.html").read_text(encoding="utf-8")


def test_editing_other_files_does_not_rebuild_the_board(ws):
    repo, _ = ws
    enable(repo)
    sites(repo)
    write(repo, "src/a.py", "x = 1\n")
    pmdocs.hook_post_edit(edit_event(repo / "src/a.py", repo), repo)
    assert not (repo / "docs/site/board.html").exists()


def test_post_checkout_rebuilds_and_never_fails(ws, monkeypatch):
    repo, _ = ws
    enable(repo)
    sites(repo)
    assert pmdocs.hook_post_checkout(repo) == 0 and (repo / "docs/site/board.html").is_file()
    monkeypatch.setattr(pmdocs, "write_board", lambda *a, **k: 1 / 0)
    assert pmdocs.hook_post_checkout(repo) == 0


@needs_sh
def test_a_new_worktree_gets_the_board_through_real_hooks(mono, tmp_path):
    root = doc_root(mono, "", "demo")
    with open(root / "docs/pmdocs.toml", "a", encoding="utf-8", newline="\n") as f:
        f.write("\n[board]\nenabled = true\n")
    env = fake_uv(tmp_path, f'shift; shift; exec "{PY}" "$@"')
    setup(root, mono, env)                           # the commit builds the site, then the board
    assert (root / "docs/site/board.html").is_file()
    assert (root / "docs/site/.gitignore").read_text(encoding="utf-8") == pmdocs.BOARD_IGNORE
    wt = tmp_path / "wt-new"
    ok(mono, env, "worktree", "add", "-q", "-b", "new", str(wt))
    assert "B1" in (wt / "docs/site/board.html").read_text(encoding="utf-8")
    assert "board.html" not in ok(mono, env, "status", "--porcelain").stdout


@needs_sh
def test_switching_to_a_new_branch_on_the_same_commit_rebuilds_the_board(mono, tmp_path):
    # final review: `git switch -c` passes the same commit twice and was skipped
    root = doc_root(mono, "", "demo")
    with open(root / "docs/pmdocs.toml", "a", encoding="utf-8", newline="\n") as f:
        f.write("\n[board]\nenabled = true\n")
    env = fake_uv(tmp_path, f'shift; shift; exec "{PY}" "$@"')
    setup(root, mono, env)
    write(root, "docs/backlog.md", HEAD + item(1, "One") + item(9, "Carried along"))
    ok(mono, env, "switch", "-q", "-c", "other")
    assert "Carried along" in (root / "docs/site/board.html").read_text(encoding="utf-8")


@needs_sh
def test_a_checkout_with_the_board_off_starts_no_tool(mono, tmp_path):
    root = doc_root(mono, "", "demo")
    log = tmp_path / "uv.log"
    env = fake_uv(tmp_path, f'echo "$@" >> "{log.as_posix()}"; shift; shift; exec "{PY}" "$@"')
    setup(root, mono, env)
    ok(mono, env, "switch", "-q", "-c", "other")
    assert "post-checkout" not in (log.read_text(encoding="utf-8") if log.exists() else "")


def test_verdict_lines_read_the_word_after_the_quoted_words():
    block = ["## G1. Q?", "Status: waiting", "",
             '- 2026-10-01 — "it does not pass yet" — fail. Checked: build 1.',
             '- 2026-10-02 — "better, but the mac', '  is untested" — unclear.',
             '- 2026-10-03 — "looks right"', "",
             "- 2026-10-04 — no quotes, pass.",
             "- 2026-10-05 — “pass it on” — fail.",
             '- 2026-10-06 — "G02 passes" (Mac testing update) — pass.',
             '- 2026-10-07 — "ok" — pass. Checked: the "Network" tab.']
    assert pmdocs.verdict_lines(block) == [
        ("2026-10-01", "fail"), ("2026-10-02", "unclear"), ("2026-10-03", "?"),
        ("2026-10-04", "pass"), ("2026-10-05", "fail"), ("2026-10-06", "pass"),
        ("2026-10-07", "pass")]


def test_a_verdict_word_survives_quotes_in_checked_and_unindented_wraps():
    # final review: the fallback read after the *last* quote, and an unindented wrap
    # (one Markdown list item) was dropped, so the word could come out opposite
    block = ['- 2026-10-01 — "ok" (Mac) — pass. Checked: "x" fail path.',
             '- 2026-10-02 — "G02 passes" (Mac) — pass. Checked: ran "make test".',
             '- 2026-10-03 — "it does not pass the', 'mac test" — fail.',
             "Setup: not a verdict."]
    assert pmdocs.verdict_lines(block) == [("2026-10-01", "pass"), ("2026-10-02", "pass"),
                                          ("2026-10-03", "fail")]


GHEAD = "---\ntitle: Waiting on you\n---\n\n# Waiting on you\n"
GARCHIVE = "---\ntitle: Gates archive\n---\n\n# Gates archive\n"


def gate(n, title, status="waiting", extra="", body="", asked="2026-10-01"):
    return f"\n## G{n}. {title}\nStatus: {status} · Asked: {asked}{extra}\n{body}"


def verdict(day, word, words="ok"):
    return f'- {day} — "{words}" — {word}. Checked: x.\n'


def gcol(board, column):
    return [g.id for g in board.gates[column]]


def gcard(board, ident):
    return next(g for col in board.gates.values() for g in col if g.id == ident)


def test_gates_fall_into_columns(repo):
    cfg = enable(repo)
    write(repo, "docs/gates.md", GHEAD
          + gate(1, "Ready?")
          + gate(2, "Half done?", body="\n" + verdict("2026-10-03", "fail"))
          + gate(3, "After one?", extra=" · Needs: G1 answered")
          + gate(4, "After itself?", extra=" · Needs: G04 first")      # itself: no block
          + gate(5, "After a missing gate?", extra=" · Needs: G99")
          + gate(6, "After an answered gate?", extra=" · Needs: G7")
          + gate(7, "Done?", "answered", body="\n" + verdict("2026-10-05", "pass"))
          + gate(8, "Dropped?", "dropped", asked="2026-10-02")
          + gate(9, "Typo?", "wating")
          + gate(10, "After two?", extra=" · Needs: G7 and G1"))
    commit_all(repo)
    board = pmdocs.board_cards(repo, cfg)
    assert gcol(board, "not-ready") == ["G3", "G10"]
    assert gcol(board, "ready") == ["G1", "G4", "G5", "G6", "G9"]
    assert gcol(board, "partly") == ["G2"]
    assert gcol(board, "answered") == ["G7", "G8"]                      # newest first
    assert gcard(board, "G2").verdict == "fail"
    assert gcard(board, "G3").needs_gates == ["G1"] and gcard(board, "G10").needs_gates == ["G1"]
    assert gcard(board, "G7").verdict == "pass" and gcard(board, "G8").status == "dropped"
    assert gcard(board, "G9").status == "waiting"


def test_answered_keeps_the_most_recent_and_counts_the_rest(repo):
    cfg = enable(repo, "recent = 2\n")
    write(repo, "docs/gates.md", GHEAD
          + gate(1, "A?", "answered", body="\n" + verdict("2026-10-01", "pass"))
          + gate(2, "B?", "answered", body="\n" + verdict("2026-10-03", "fail")))
    write(repo, "docs/gates-archive.md", GARCHIVE
          + gate(3, "C?", "answered", body="\n" + verdict("2026-10-02", "pass"))
          + gate(4, "D?", "dropped", asked="soon"))                      # no date: left out
    commit_all(repo)
    board = pmdocs.board_cards(repo, cfg)
    assert gcol(board, "answered") == ["G2", "G3"] and board.more_answered == 2
    assert gcard(board, "G3").archived and not gcard(board, "G2").archived


def test_an_answered_copy_elsewhere_wins_and_releases_the_gates_that_need_it(ws):
    repo, wt = ws
    cfg = enable(repo)
    write(repo, "docs/gates.md", GHEAD + gate(1, "First?") + gate(2, "Second?", extra=" · Needs: G1 answered"))
    write(wt, "docs/gates.md", GHEAD + gate(1, "First?", "answered", body="\n" + verdict("2026-10-10", "pass"))
          + gate(2, "Second?", extra=" · Needs: G1 answered"))
    board = pmdocs.board_cards(repo, cfg)
    g1, g2 = gcard(board, "G1"), gcard(board, "G2")
    assert (g1.column, g1.where) == ("answered", "../wt-a (a)")
    assert (g2.column, g2.needs_gates, g2.where) == ("ready", [], None)


def test_a_partly_checked_copy_beats_an_unchecked_one(ws):
    repo, wt = ws
    cfg = enable(repo)
    write(repo, "docs/gates.md", GHEAD + gate(1, "First?"))
    write(wt, "docs/gates.md", GHEAD + gate(1, "First?", body="\n" + verdict("2026-10-10", "unclear")))
    g1 = gcard(pmdocs.board_cards(repo, cfg), "G1")
    assert (g1.column, g1.verdict, g1.where) == ("partly", "unclear", "../wt-a (a)")


def two_g2(ws):
    """main has G1; branch b commits G2 "Theirs?"; worktree a adds G2 "Mine?"."""
    repo, wt = ws
    git(repo, "switch", "-q", "b")
    write(repo, "docs/gates.md", GHEAD + gate(2, "Theirs?"))
    commit_all(repo)
    git(repo, "switch", "-q", "main")
    write(repo, "docs/gates.md", GHEAD + gate(1, "First?"))
    write(wt, "docs/gates.md", GHEAD + gate(1, "First?") + gate(2, "Mine?"))
    return repo, wt


def test_new_gates_and_one_new_id_for_two_gates(ws):
    repo, _ = two_g2(ws)
    cfg = enable(repo)
    board = pmdocs.board_cards(repo, cfg)
    twos = [g for g in board.gates["ready"] if g.id == "G2"]
    assert sorted((g.title, g.where) for g in twos) == [("Mine?", "../wt-a (a)"), ("Theirs?", "branch b")]
    assert all(g.new and g.conflict for g in twos) and not gcard(board, "G1").new
    assert 'G2 is used for different gates: "Mine?" in ../wt-a (a); "Theirs?" in branch b' in board.conflicts


def test_a_gate_card_lists_the_items_blocked_on_it(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "blocked", " · Gate: G01") + item(2, "Two"))
    write(repo, "docs/gates.md", GHEAD + gate(1, "Ship it?", extra=" · For: B1"))
    commit_all(repo)
    g1 = gcard(pmdocs.board_cards(repo, cfg), "G1")
    assert g1.blocking == ["B1"] and g1.for_ == "B1"


def test_a_place_with_conflicted_gates_is_left_out(ws):
    repo, wt = ws
    cfg = enable(repo)
    write(wt, "docs/gates.md", GHEAD + "<<<<<<< ours\n## G1. A?\nStatus: waiting\n=======\n"
          "## G1. B?\nStatus: waiting\n>>>>>>> theirs\n")
    board = pmdocs.board_cards(repo, cfg)
    assert board.skipped == ["../wt-a (a): docs/gates.md has conflict markers"]
    assert board.gates["ready"] == []


def test_the_gates_tab_shows_gate_cards_and_cross_links(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "blocked", " · Gate: G1"))
    write(repo, "docs/gates.md", GHEAD
          + gate(1, "Ship it?", extra=" · For: B01", asked="2026-10-02",
                 body="\nSetup: run it.\n\n" + verdict("2026-10-09", "fail", "not yet"))
          + gate(2, "After?", extra=" · Needs: G1 answered · For: B99", asked="2026-10-10")
          + gate(3, "Done?", "answered", body="\n" + verdict("2026-10-05", "pass"))
          + gate(4, "Is <b> & ok?", "dropped", asked="2026-10-04"))
    commit_all(repo)
    html = page(repo, cfg)
    assert '<button type="button" class="tab" data-tab="gates">Gates <span class="count">2</span></button>' in html
    assert '<section class="view" id="view-work">' in html and '<section class="view" id="view-gates">' in html
    assert '<details class="card gate" id="gate-G1">' in html
    assert '<a class="tag" href="#card-B1">for B01</a>' in html           # gate card -> work card
    assert '<span class="tag">for B99</span>' in html                     # no card: no dead link
    assert '<span class="badge v-fail">fail</span>' in html and '<span class="badge v-pass">pass</span>' in html
    assert '<span class="badge s-dropped">dropped</span>' in html
    assert "asked 8 days ago" in html and "asked today" in html
    assert '<span class="tag">needs G1</span>' in html
    assert '<p class="meta">Needs: G1 answered · For: B99</p>' not in html  # Needs: alone
    assert '<p class="meta">Needs: G1 answered</p>' in html
    assert "Setup: run it." in html and "&quot;not yet&quot;" in html
    assert '<p class="meta">Blocks: <a href="#card-B1">B1</a></p>' in html
    assert 'href="gates.html#g1-ship-it">G1 on the gates page</a>' in html
    assert "Is &lt;b&gt; &amp; ok?" in html and "<b> & ok" not in html
    assert re.search(r'Partly checked <span class="count">1</span>', html)
    assert re.search(r'Not ready <span class="count">1</span>', html)


def test_a_project_without_gates_has_an_empty_gates_tab(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One"))
    commit_all(repo)
    html = page(repo, cfg)
    assert 'data-tab="gates">Gates <span class="count">0</span>' in html
    assert re.search(r'Ready to check <span class="count">0</span></h2><p class="meta">Nothing here.</p>', html)


def test_gate_cards_say_where_and_flag_conflicts(ws):
    repo, _ = two_g2(ws)
    cfg = enable(repo)
    html = page(repo, cfg)
    assert "new in ../wt-a (a)" in html and "new in branch b" in html
    assert 'id="gate-G2"' in html and 'id="gate-G2-2"' in html and "ID used for different gates" in html


def test_answered_links_to_the_gates_archive_for_the_rest(repo):
    cfg = enable(repo, "recent = 1\n")
    write(repo, "docs/gates.md", GHEAD
          + gate(1, "A?", "answered", body="\n" + verdict("2026-10-01", "pass"))
          + gate(2, "B?", "answered", body="\n" + verdict("2026-10-02", "pass")))
    commit_all(repo)
    assert '<a href="gates-archive.html">1 more in the archive</a>' in page(repo, cfg)


def test_the_page_keeps_the_chosen_tab_and_switches_on_cross_links(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One"))
    commit_all(repo)
    html = page(repo, cfg)
    assert "tab:tab" in html and 'querySelectorAll("button.tab")' in html
    assert "scrollIntoView" in html and 'closest("section.view")' in html
    assert not re.search(r"<section[^>]*\bhidden", html)                 # both show without the script


PTHEMES = "---\ntitle: Themes\n---\n\n# Themes\n\n## T01. Board\nStatus: active · Added: 2026-10-11\n"
PRELEASES = "---\ntitle: Releases\n---\n\n# Releases\n\n## R02. 0.9.0\nStatus: planned · Added: 2026-10-11\n"


def test_cards_show_their_theme_and_release_and_the_page_can_filter(repo):
    cfg = enable(repo)
    write(repo, "docs/themes.md", PTHEMES)
    write(repo, "docs/releases.md", PRELEASES)
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "open", " · Theme: T1 · Release: R02") + item(2, "Two"))
    write(repo, "docs/gates.md", GHEAD + gate(1, "Ship it?", extra=" · For: B01"))
    commit_all(repo)
    board = pmdocs.board_cards(repo, cfg)
    assert board.themes == {"T1": "Board"} and board.releases == {"R2": "0.9.0"}
    html = page(repo, cfg)
    assert '<span class="tag theme">Board</span>' in html and '<span class="tag release">0.9.0</span>' in html
    assert 'id="card-B1" data-key="B1" data-theme="T1" data-release="R2">' in html
    assert 'id="card-B2" data-key="B2" data-theme="none" data-release="none">' in html
    assert 'id="gate-G1" data-for="B1">' in html
    assert '<p class="filters" id="filters" hidden>' in html
    assert '<select id="f-theme">' in html and '<option value="T1">Board</option>' in html
    assert '<select id="f-release">' in html and '<option value="R2">0.9.0</option>' in html
    assert "theme:ft?ft.value" in html and 'details.card[data-key]' in html


def test_the_board_offers_only_the_filters_its_levels_use(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One"))
    commit_all(repo)
    html = page(repo, cfg)
    assert 'id="filters"' not in html and "data-key=" not in html          # no levels: page as in 0.8
    write(repo, "docs/themes.md", PTHEMES)
    commit_all(repo)
    html = page(repo, cfg)
    assert '<select id="f-theme">' in html and 'id="f-release"' not in html


def test_a_blocked_card_links_an_archived_gate_to_the_archive_page(repo):
    # B19: a gate beyond `recent` has no card; its link must not point at gates.html
    cfg = enable(repo, "recent = 1\n")
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "blocked", " · Gate: G1"))
    write(repo, "docs/gates-archive.md", GARCHIVE
          + gate(1, "Ship it?", "answered", body="\n" + verdict("2026-10-01", "pass"))
          + gate(2, "Later?", "answered", body="\n" + verdict("2026-10-05", "pass")))
    commit_all(repo)
    assert 'href="gates-archive.html#g1-ship-it">blocked on G1: Ship it?</a>' in page(repo, cfg)


def test_a_for_without_an_item_id_is_shown_as_text(repo):
    cfg = enable(repo)
    write(repo, "docs/gates.md", GHEAD + gate(1, "Ship it?", extra=" · For: the release"))
    commit_all(repo)
    assert '<span class="tag">for the release</span>' in page(repo, cfg)


def test_modifier_clicks_and_no_script_leave_the_page_alone(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One"))
    commit_all(repo)
    html = page(repo, cfg)
    assert "e.ctrlKey||e.metaKey||e.shiftKey||e.button" in html       # open-in-new-tab works
    assert '<p class="tabs" id="tabs" hidden>' in html               # no dead buttons without the script
    assert 'getElementById("tabs")' in html


def test_a_card_shows_its_design_stage(repo):
    cfg = enable(repo)
    write(repo, "docs/backlog.md", HEAD + item(1, "One", "open", " · Spec: superpowers/specs/a.md")
          + item(2, "Two", "done", " · Spec: superpowers/specs/a.md · Closed: 2026-10-01"))
    write(repo, "docs/superpowers/specs/a.md", spec("Spec A", "approved"))
    commit_all(repo)
    html = page(repo, cfg)
    assert '<span class="tag stage">spec approved</span>' in html
    assert html.count('class="tag stage"') == 1                           # not on the done card
