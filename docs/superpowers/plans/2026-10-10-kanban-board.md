---
title: Kanban board (pmdocs 0.7.0)
status: shipped
spec: superpowers/specs/2026-10-10-kanban-board-design.md
---

# Kanban board (pmdocs 0.7.0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An optional, live, whole-workspace kanban board (`docs/site/board.html` in every worktree, never committed) that the user keeps open while agents work.

**Architecture:** A new `# === board ===` section in `tool/pmdocs.py`, after `# === workspace ===`. It reads the workspace through `snapshots` (release 2) and merges every copy of an item into one card in its most advanced state. It renders one self-contained HTML page and writes it atomically into each worktree's site. The page is rebuilt from the hooks that already run: Claude's post-edit hook, pre-commit, post-merge and post-rewrite, plus a new post-checkout hook. A `board [--open]` command rebuilds it by hand. The site gains a sidebar entry and a generated `docs/site/.gitignore`.

**Tech Stack:** Python 3.11+ (single file `tool/pmdocs.py`; deps markdown-it-py and pyyaml only; adds the stdlib `webbrowser`), POSIX sh hooks, git ≥ 2.24, pytest, uv.

**Spec:** `docs/superpowers/specs/2026-10-10-kanban-board-design.md` (B13; decision D16 reserved with `next-id`).

## Global Constraints

- `tool/pmdocs.py` stays one file. Only `markdown-it-py` and `pyyaml` may be imported beyond the standard library.
- Edit `tool/`, never the copies. After any change to `tool/` (including `tool/hooks/`), run `uv run scripts/sync_assets.py`. A test fails if the copies differ.
- `tool/hooks/*` must be LF, start with `#!/bin/sh`, and carry the vendored header lines.
- `[board]` keys: `enabled` (bool, default `false`), `refresh` (int seconds ≥ 2, default `10`), `recent` (int ≥ 1, default `10`). Anything else is an ERROR from `check`, and the board stays off.
- With the board off, or with no `[board]` table, the generated site is byte-for-byte what 0.6 produces: no `board.html`, no `.gitignore`, no sidebar entry. The hooks do no board work.
- The board file is `docs/site/board.html` (doc-root relative) in every worktree whose `docs/site/` exists. It is written through a unique temp file plus `os.replace`, and never committed (D16).
- Rank: done/dropped 2, in-progress/blocked 1, open 0. Ties: the default branch's place, then the main worktree, then other worktrees by path, then branches by name.
- A hook never blocks or fails because of the board: `refresh_board` catches everything.
- Docs duty: `docs/architecture.md` (mapped to `tool/**`) and `docs/product.md` (mapped to the skill) are updated in Task 7. The post-edit and pre-commit hooks warn about them until then, which is expected.
- Commit messages end with the session's attribution lines.

## Review Focus

- **A worktree checked out at a commit from before the board was enabled** has no `docs/site/.gitignore`, so `board.html` would show as an untracked file there. `write_board` also adds the board's paths to the clone's shared `info/exclude`, which every worktree honours. Test in Task 5.
- **A project page `docs/board.md`** would be overwritten by the board in the site. With the board on, that is an ERROR naming the page. Test in Task 1.
- **The board is on, but no worktree has a `docs/site/` yet** (a fresh project before its first build). `board` says to build first, and the hooks stay silent. Test in Task 5.
- **Two agents' hooks write the board at the same moment.** Unique temp names and `os.replace` mean neither leaves a half-written page or a stray temp file. Test in Task 5.
- **An item with no field line or an unknown status** (a typo `validate` will also flag) goes to Planned rather than crashing the board. Test in Task 2.

---

### Task 1: The `[board]` config

**Files:**
- Modify: `tool/pmdocs.py`:
  - `# === core ===`: add `BoardConfig`, `parse_board`; add `board` and `board_errors` to `Config`; parse them in `load_config`.
  - `validate`: add the config errors and the `docs/board.md` collision.
  - Add the `BOARD_REL` constant (put it in `# === core ===` next to `CONFIG_REL`, since `validate` and later sections use it).
- Create: `tests/test_board.py`

**Interfaces:**
- Produces:
  - `BoardConfig(enabled: bool = False, refresh: int = 10, recent: int = 10)`.
  - `parse_board(raw) -> tuple[BoardConfig, list[str]]`.
  - `Config.board: BoardConfig`, `Config.board_errors: list[str]`.
  - `BOARD_REL = "docs/board.md"`: the virtual page behind the sidebar entry. No such file is ever written.

- [ ] **Step 1: Write the failing tests.** Create `tests/test_board.py`:

```python
"""The kanban board (B13): a live, local view of the whole workspace."""
import pytest

import pmdocs
from helpers import has, write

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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_board.py -v`
Expected: FAIL. `pmdocs.BoardConfig` does not exist.

- [ ] **Step 3: Implement.** In `# === core ===`, after `CONFIG_REL = "docs/pmdocs.toml"`:

```python
BOARD_REL = "docs/board.md"  # the sidebar's Board entry (site/board.html); never written (D16)
```

Before `@dataclass class MapEntry`:

```python
@dataclass
class BoardConfig:
    enabled: bool = False
    refresh: int = 10   # seconds between reloads
    recent: int = 10    # completed cards shown


def parse_board(raw) -> tuple:
    """[board] -> (BoardConfig, errors). A bad table leaves the board off, rather than
    failing every command; `check` reports the errors."""
    if not isinstance(raw, dict):
        return BoardConfig(), ["[board] must be a table"]
    errors = [f"[board] has no setting {k!r} (enabled, refresh, recent)" for k in raw
              if k not in ("enabled", "refresh", "recent")]
    enabled, refresh, recent = raw.get("enabled", False), raw.get("refresh", 10), raw.get("recent", 10)
    if not isinstance(enabled, bool):
        errors.append("[board] enabled must be true or false")
    if type(refresh) is not int or refresh < 2:
        errors.append("[board] refresh must be a whole number of seconds, at least 2")
    if type(recent) is not int or recent < 1:
        errors.append("[board] recent must be a whole number, at least 1")
    return (BoardConfig(), errors) if errors else (BoardConfig(enabled, refresh, recent), [])
```

In `Config`, after `nested`:

```python
    board: BoardConfig = field(default_factory=BoardConfig)
    board_errors: list = field(default_factory=list)  # reported by validate
```

In `load_config`, before `return Config(`: `board, board_errors = parse_board(data.get("board", {}))`. Then add `board=board, board_errors=board_errors,` as the last arguments of `Config(...)`.

In `validate`, right after the `if cfg.nav:` block:

```python
    for msg in cfg.board_errors:
        err(CONFIG_REL, msg)
    if cfg.board.enabled and BOARD_REL in model.pages:
        err(BOARD_REL, "the board is written to docs/site/board.html, where this page would go; "
                       "rename the page or turn the board off")
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_board.py -v`, then `uv run pytest -q`
Expected: PASS.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_board.py
git commit -m "feat(board): [board] settings in pmdocs.toml, checked by check"
```

---

### Task 2: Gathering the cards

**Files:**
- Modify: `tool/pmdocs.py`:
  - `# === workspace ===`: `Snapshot` gains `path` and `unreadable`. `snapshots` gains `strict=True`: when it is `False`, a worktree ledger file that isn't UTF-8 is recorded in `unreadable` instead of raising.
  - New section `# === board ===` after `# === workspace ===` (before `# === renumber ===`), with `RANK`, `Card`, `Board`, `_Copy`, `_board_places`, `_card` and `board_cards`.
- Test: `tests/test_board.py`

**Interfaces:**
- Consumes: `snapshots`, `default_branch`, `common_dir`, `_relative`, `need_git`, `conflict_marker_lines`, `ISO_DATE`, `id_key`, `ITEM_HEAD`, `GATE_HEAD`.
- Produces (Tasks 3–6 rely on these):
  - `RANK = {"open": 0, "in-progress": 1, "blocked": 1, "done": 2, "dropped": 2}`.
  - `Card` fields, in order: `id, key, title, status, column, owners, where, new, conflict, closed, archived, gate, gate_title, prose, spec, place, specs=[], sort=()`.
    - `column` is one of `"planned"`, `"in-progress"` or `"completed"`.
    - `where` is the winning place's label, or `None` when the winner is place 0.
    - `place` is the winning place's index.
    - `spec` is the winning copy's `Spec:` value or `None`.
  - `Board(columns: dict, more_completed: int, conflicts: list, read: list, skipped: list)`.
  - `board_cards(root, cfg) -> Board`.
  - `_board_places(root) -> (places: list[(Snapshot, label)], has_base: bool, skipped: list[str])`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_board.py`; add `from helpers import commit_all, git` and `from test_workspace import HEAD, item, ws  # noqa: F401` to the imports)

```python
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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_board.py -v`
Expected: the Task 1 tests pass; the new ones FAIL because `pmdocs.board_cards` does not exist.

- [ ] **Step 3: Implement.**

In `# === workspace ===`, change `Snapshot` by adding two fields after `is_worktree`:

```python
    path: Path | None = None   # the worktree's top (worktrees only)
    unreadable: list = field(default_factory=list)  # ledger files that aren't UTF-8 (strict=False)
```

Change `snapshots` to take `strict` and fill both fields. The signature becomes `def snapshots(root: Path, branches: bool = True, strict: bool = True) -> list:`. Add one docstring sentence: "With `strict=False`, a worktree's ledger file that isn't UTF-8 is listed in `unreadable` instead of raising (the board leaves that place out)." Replace the worktree loop body with:

```python
    for w in trees:
        base = w.path / prefix
        texts, unreadable = {}, []
        for rel in LEDGER_RELS:
            if (base / rel).is_file():
                try:
                    texts[rel] = read_text(base / rel)
                except UnicodeDecodeError:
                    if strict:
                        raise
                    unreadable.append(rel)
        out.append(Snapshot(_relative(w.path, here), w.branch, w.current, texts,
                            path=w.path, unreadable=unreadable))
```

New section, right before `# === renumber ===`:

```python
# === board ===

RANK = {"open": 0, "in-progress": 1, "blocked": 1, "done": 2, "dropped": 2}
COLUMN_OF = {0: "planned", 1: "in-progress", 2: "completed"}


@dataclass
class Card:
    """One backlog item on the board, from its most advanced copy in the workspace."""
    id: str
    key: str
    title: str
    status: str            # one of RANK's keys
    column: str            # planned | in-progress | completed
    owners: list           # distinct non-empty Owner: of the active copies
    where: str | None      # the winning copy's place, unless it is place 0
    new: bool              # the default branch doesn't have this ID
    conflict: bool         # the ID is used for different items
    closed: str | None
    archived: bool         # the winning copy is in the archive
    gate: str | None       # blocked on this gate
    gate_title: str | None
    prose: str             # Markdown below the field line
    spec: str | None       # the winning copy's Spec: field
    place: int             # index of the winning copy's place
    specs: list = field(default_factory=list)   # [SpecLink], filled by attach_specs
    sort: tuple = ()       # backlog order of the winning copy's place


@dataclass
class Board:
    columns: dict          # column -> [Card]
    more_completed: int    # completed cards not shown
    conflicts: list        # one line each
    read: list             # labels of the places read, in order
    skipped: list          # "label: reason" for places left out


@dataclass
class _Copy:
    order: int             # the place's index
    label: str
    item: Item
    lines: list            # the file's lines
    archived: bool


def _board_places(root: Path) -> tuple:
    """The snapshots the board reads, in tie-break order, with labels relative to the main
    worktree so every worktree's copy of the board reads the same. Order: the default
    branch's place, the main worktree, the other worktrees by label, branches by name.
    Returns (places as [(Snapshot, label)], whether places[0] is the default branch, skipped)."""
    base = default_branch(root)
    main = common_dir(root).resolve().parent

    def label(s):
        return f"{_relative(s.path, main)} ({s.branch or 'detached'})" if s.is_worktree else f"branch {s.branch}"

    def order(s):
        return (not (base and s.branch == base), not s.is_worktree,
                not (s.is_worktree and s.path.resolve() == main), label(s))

    places, skipped = [], []
    for s in sorted(snapshots(root, strict=False), key=order):
        bad = [f"{rel} is not UTF-8" for rel in s.unreadable] + [
            f"{rel} has conflict markers" for rel in (BACKLOG_REL, ARCHIVE_REL)
            if rel in s.texts and conflict_marker_lines(s.texts[rel])]
        if bad:
            skipped.append(f"{label(s)}: {', '.join(bad)}")
        else:
            places.append((s, label(s)))
    has_base = bool(places) and bool(base) and places[0][0].branch == base
    return places, has_base, skipped


def _card(group: list, new: bool, conflict: bool, gates: dict) -> Card:
    win = max(group, key=lambda c: (RANK.get(c.item.status, 0), -c.order))
    it = win.item
    status = it.status if it.status in RANK else "open"
    owners = list(dict.fromkeys(c.item.fields["Owner"] for c in group
                                if RANK.get(c.item.status) == 1 and c.item.fields.get("Owner")))
    first = (it.meta_line if it.meta_line is not None else it.start) + 1
    prose = "\n".join(win.lines[first:it.end]).strip("\n")
    gate = it.fields.get("Gate") if status == "blocked" else None
    g = gates.get(id_key(gate)) if gate else None
    return Card(it.id, it.key, it.title, status, COLUMN_OF[RANK[status]], owners,
                win.label if win.order else None, new, conflict, it.fields.get("Closed"),
                win.archived, g.id if g else gate, g.title if g else None, prose,
                it.fields.get("Spec"), win.order, sort=(win.order, win.archived, it.start))


def board_cards(root: Path, cfg: Config) -> Board:
    """Spec "Gathering the cards": one card per backlog item across every worktree and
    branch, in its most advanced state anywhere (RANK); ties go to the earlier place."""
    need_git(root, "board")
    places, has_base, skipped = _board_places(root)
    base_keys = ({it.key for rel in (BACKLOG_REL, ARCHIVE_REL) for it in places[0][0].items(rel, ITEM_HEAD)}
                 if has_base else set())
    copies, gates = {}, {}
    for n, (s, label) in enumerate(places):
        for rel in (BACKLOG_REL, ARCHIVE_REL):
            lines = s.texts.get(rel, "").split("\n")
            for it in s.items(rel, ITEM_HEAD):
                copies.setdefault(it.key, []).append(_Copy(n, label, it, lines, rel == ARCHIVE_REL))
        for rel in (GATES_REL, GATES_ARCHIVE_REL):
            for g in s.items(rel, GATE_HEAD):
                gates.setdefault(g.key, g)
    cards, conflicts = [], []
    for key, group in copies.items():
        new = has_base and key not in base_keys
        titles = {}
        for c in group:
            titles.setdefault(c.item.title, []).append(c)
        groups = list(titles.values()) if new and len(titles) > 1 else [group]
        if len(groups) > 1:
            conflicts.append(f"{group[0].item.id} is used for different items: " + "; ".join(
                f'"{t}" in {", ".join(dict.fromkeys(c.label for c in cs))}' for t, cs in sorted(titles.items())))
        for g in groups:
            card = _card(g, new, len(groups) > 1, gates)
            if len(card.owners) > 1:
                conflicts.append(f"{card.id} is claimed by different owners: {', '.join(card.owners)}")
            cards.append(card)
    columns = {"planned": [], "in-progress": [], "completed": []}
    for c in sorted(cards, key=lambda c: c.sort):
        columns[c.column].append(c)
    done = sorted((c for c in columns["completed"] if c.closed and ISO_DATE.match(c.closed)),
                  key=lambda c: c.closed, reverse=True)
    shown = done[:cfg.board.recent]
    more = len(columns["completed"]) - len(shown)
    columns["completed"] = shown
    return Board(columns, more, conflicts, [label for _, label in places], skipped)
```

(`sorted(..., reverse=True)` is stable, so equal dates keep backlog order.)

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_board.py tests/test_workspace.py -v`, then `uv run pytest -q`
Expected: PASS.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_board.py
git commit -m "feat(board): one card per item across the workspace, in its most advanced state"
```

---

### Task 3: Specs and plans on a card

**Files:**
- Modify: `tool/pmdocs.py`. In `# === board ===`, add `SpecLink`, `_frontmatters`, `_meta_title` and `attach_specs`, and call `attach_specs` at the end of `board_cards`.
- Test: `tests/test_board.py`

**Interfaces:**
- Consumes: `Card.spec`, `Card.place`, `Card.key`; `_board_places`'s places; `split_frontmatter`, `docs_ref`, `as_list`, `repo_prefix`.
- Produces: `SpecLink(rel: str, title: str, status: str, plans: list[tuple[str, str, str]])`. Paths are doc-root relative, such as `docs/superpowers/specs/x.md`. `Card.specs` is filled in.

- [ ] **Step 1: Write the failing tests** (append)

```python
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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_board.py -k spec -v`
Expected: FAIL. `card.specs` is empty.

- [ ] **Step 3: Implement** (in `# === board ===`, after `board_cards`)

```python
@dataclass
class SpecLink:
    rel: str      # doc-root relative, e.g. docs/superpowers/specs/x.md
    title: str
    status: str   # its status:, "?" when unset, "missing" when no worktree has the file
    plans: list   # [(rel, title, status)]


def _meta_title(meta: dict, rel: str) -> str:
    return str(meta.get("title") or posixpath.basename(rel)[:-len(".md")])


def _frontmatters(base: Path, cfg: Config) -> dict:
    """{doc-root-relative path: frontmatter} for the spec and plan pages of one worktree's
    doc root (`base`); a page that can't be read or has no frontmatter maps to {}."""
    out = {}
    for d in (cfg.specs, cfg.plans):
        folder = base / d
        if folder.is_dir():
            for p in sorted(folder.rglob("*.md")):
                try:
                    meta = split_frontmatter(read_text(p))[0]
                except (OSError, UnicodeDecodeError):
                    meta = None
                out[f"{d}/{p.relative_to(folder).as_posix()}"] = meta if isinstance(meta, dict) else {}
    return out


def attach_specs(cards: list, places: list, cfg: Config, prefix: str) -> None:
    """Spec "A card": a card's specs are its Spec: field plus every spec whose backlog:
    lists it; a spec's plans are those whose spec: names it. Read from the worktrees'
    files (not branch tips); for one path, the card's own place wins, then place 0, then
    the first worktree that has it."""
    metas = {n: _frontmatters(s.path / prefix, cfg) for n, (s, _) in enumerate(places) if s.is_worktree}

    def lookup(rel, place):
        for n in (place, 0, *metas):
            if rel in metas.get(n, {}):
                return metas[n][rel]
        return None

    rels = sorted({r for m in metas.values() for r in m})
    specs = [r for r in rels if r.startswith(cfg.specs + "/")]
    plans = [r for r in rels if r.startswith(cfg.plans + "/")]
    for card in cards:
        wanted = [docs_ref(card.spec)] if card.spec else []
        wanted += [r for r in specs
                   if any(id_key(str(b)) == card.key for b in as_list((lookup(r, card.place) or {}).get("backlog")))]
        for rel in dict.fromkeys(wanted):
            meta = lookup(rel, card.place)
            if meta is None:
                card.specs.append(SpecLink(rel, _meta_title({}, rel), "missing", []))
                continue
            linked = []
            for p in plans:
                pm = lookup(p, card.place) or {}
                if pm.get("spec") and docs_ref(pm["spec"]) == rel:
                    linked.append((p, _meta_title(pm, p), str(pm.get("status", "?"))))
            card.specs.append(SpecLink(rel, _meta_title(meta, rel), str(meta.get("status", "?")), linked))
```

At the end of `board_cards`, right before `return Board(...)`, add: `attach_specs(cards, places, cfg, repo_prefix(root))`.

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_board.py -v`, then `uv run pytest -q`
Expected: PASS.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_board.py
git commit -m "feat(board): cards link their specs and plans, each with its status"
```

---

### Task 4: The page

**Files:**
- Modify: `tool/pmdocs.py`. In `# === board ===`, add `BOARD_CSS`, `BOARD_JS`, `BOARD_PAGE`, `_site_href` and `render_board`.
- Test: `tests/test_board.py`

**Interfaces:**
- Consumes: `Board`, `Card`, `SpecLink`; `CSS`, `render_body`, `make_page`, `slugify`, `site_path`, `SITE_DIR`, `ARCHIVE_REL`.
- Produces: `render_board(board: Board, model: Model, built: datetime) -> str`.

- [ ] **Step 1: Write the failing tests** (append; add `import re` and `from datetime import datetime, timezone` at the top)

```python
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
    assert 'href="gates.html#g1-ship-it">blocked on G1: Ship it?</a>' in html
    assert "owner: x" in html
    assert '<details class="card dropped" id="card-B5">' in html
    assert re.search(r"Planned <span class=\"count\">1</span>", html)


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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_board.py -k page -v`
Expected: FAIL. `render_board` does not exist.

- [ ] **Step 3: Implement** (in `# === board ===`)

```python
BOARD_CSS = """
main.board{max-width:none}
main.board button{font:inherit;padding:0 .6rem;border:1px solid var(--line);border-radius:4px;background:var(--bg);color:var(--fg);cursor:pointer}
.columns{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem;align-items:start}
.col h2{margin-top:1rem;font-size:1.1rem}
.col .count{color:var(--muted);font-weight:400}
details.card{border:1px solid var(--line);border-radius:6px;padding:.4rem .6rem;margin:.5rem 0}
details.card summary{cursor:pointer}
details.card .body{font-size:.9rem;border-top:1px solid var(--line);margin-top:.4rem}
.card .tag{display:inline-block;font-size:.75rem;color:var(--muted);margin-left:.4rem}
.board .warn{color:#a3361b}
details.card.dropped{opacity:.6}
details.card.dropped summary{text-decoration:line-through}
@media (max-width:48rem){.columns{grid-template-columns:1fr}}
""".strip()

# Keeps open cards, scroll position and the pause across reloads (sessionStorage works
# from file://), shows the board's age, and reloads every data-refresh seconds.
BOARD_JS = """
(function(){
  var KEY="pmdocs-board", s={};
  try{s=JSON.parse(sessionStorage.getItem(KEY)||"{}")}catch(e){}
  (s.open||[]).forEach(function(id){var d=document.getElementById(id);if(d)d.open=true});
  if(s.y)window.scrollTo(0,s.y);
  var paused=!!s.paused, btn=document.getElementById("pause");
  function save(){try{sessionStorage.setItem(KEY,JSON.stringify({
    open:[].map.call(document.querySelectorAll("details.card[open]"),function(d){return d.id}),
    y:window.scrollY,paused:paused}))}catch(e){}}
  function label(){btn.textContent=paused?"Resume":"Pause"}
  btn.onclick=function(){paused=!paused;label();save()};label();
  var built=Date.parse(document.body.getAttribute("data-built")), age=document.getElementById("age");
  function tick(){var m=Math.round((Date.now()-built)/60000);age.textContent=m<1?"just now":m+" min ago"}
  tick();setInterval(tick,5000);
  setInterval(function(){if(!paused){save();location.reload()}},Number(document.body.getAttribute("data-refresh"))*1000);
  window.addEventListener("pagehide",save);
})();
""".strip()

BOARD_PAGE = Template("""<!doctype html>
<!-- GENERATED by scripts/pmdocs.py — the board, local to this clone and never committed; do not edit by hand -->
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Board — $title</title>
<style>$css</style>
</head>
<body data-built="$built" data-refresh="$refresh">
<main class="board">
<h1>Board</h1>
<p class="meta"><a href="index.html">$title</a> · built <time datetime="$built">$time</time> (<span id="age">just now</span>) from $count place(s): $read · <button id="pause" type="button">Pause</button></p>
<p class="meta">This board is local to this clone and never committed; it reloads every $refresh s. It only reads: to move a card, edit docs/backlog.md. <a href="roadmap.html">Roadmap</a></p>
$skipped$conflicts
<div class="columns">$columns</div>
</main>
<script>$js</script>
</body>
</html>
""")


def _site_href(rel: str) -> str:
    """A doc-root-relative docs page -> its href from docs/site/board.html."""
    return quote(posixpath.relpath(site_path(rel), SITE_DIR), safe="/")


def render_board(board: Board, model: Model, built: datetime) -> str:
    """The board page (spec "A card" and "The page"): self-contained, read-only."""
    esc, seen = html.escape, {}

    def badge(status):
        return f'<span class="badge s-{esc(status)}">{esc(status)}</span>'

    def card_html(c):
        seen[c.key] = seen.get(c.key, 0) + 1
        dom = f"card-{c.id}" + (f"-{seen[c.key]}" if seen[c.key] > 1 else "")
        tags = []
        if c.owners:
            tags.append(f'<span class="tag">owner: {esc(", ".join(c.owners))}</span>')
        if len(c.owners) > 1:
            tags.append('<span class="tag warn">claimed twice</span>')
        if c.gate:
            anchor = f"#{slugify(f'{c.gate}. {c.gate_title}')}" if c.gate_title else ""
            question = f": {esc(c.gate_title)}" if c.gate_title else ""
            tags.append(f'<a class="tag" href="gates.html{esc(anchor)}">blocked on {esc(c.gate)}{question}</a>')
        if c.where:
            state = "new" if c.new and c.status == "open" else c.status
            tags.append(f'<span class="tag">{esc(state)} in {esc(c.where)}</span>')
        if c.conflict:
            tags.append('<span class="tag warn">ID used for different items</span>')
        src = ARCHIVE_REL if c.archived else BACKLOG_REL
        prose = render_body(make_page(src, c.prose), model)[0] if c.prose.strip() else ""
        where_page = "archive" if c.archived else "backlog"
        item_link = (f'<p class="meta"><a href="{_site_href(src)}#{esc(slugify(f"{c.id}. {c.title}"))}">'
                     f"{esc(c.id)} on the {where_page} page</a></p>")
        specs = []
        for sp in c.specs:
            plans = "".join(f'<li>plan: <a href="{_site_href(p)}">{esc(t)}</a> {badge(st)}</li>'
                            for p, t, st in sp.plans)
            specs.append(f'<li>spec: <a href="{_site_href(sp.rel)}">{esc(sp.title)}</a> {badge(sp.status)}'
                         + (f"<ul>{plans}</ul>" if plans else "") + "</li>")
        spec_list = f'<ul class="specs">{"".join(specs)}</ul>' if specs else ""
        cls = "card dropped" if c.status == "dropped" else "card"
        return (f'<details class="{cls}" id="{esc(dom)}"><summary><b>{esc(c.id)}</b> {esc(c.title)}'
                f'{"".join(tags)}</summary><div class="body">{prose}{item_link}{spec_list}</div></details>')

    columns = []
    for key, name in (("planned", "Planned"), ("in-progress", "In progress"), ("completed", "Completed")):
        cards = board.columns[key]
        body = "".join(card_html(c) for c in cards) or '<p class="meta">Nothing here.</p>'
        more = (f'<p class="meta"><a href="{_site_href(ARCHIVE_REL)}">{board.more_completed} more in the archive</a></p>'
                if key == "completed" and board.more_completed else "")
        columns.append(f'<section class="col"><h2>{name} <span class="count">{len(cards)}</span></h2>{body}{more}</section>')
    skipped = f'<p class="warn">Left out: {esc("; ".join(board.skipped))}</p>\n' if board.skipped else ""
    conflicts = ('<p class="warn">Conflicts:</p><ul class="warn">'
                 + "".join(f"<li>{esc(x)}</li>" for x in board.conflicts) + "</ul>\n") if board.conflicts else ""
    iso = built.isoformat(timespec="seconds")
    return BOARD_PAGE.substitute(
        title=esc(model.cfg.title), css=CSS + "\n" + BOARD_CSS, built=esc(iso), time=built.strftime("%H:%M"),
        refresh=model.cfg.board.refresh, count=len(board.read), read=esc(", ".join(board.read)),
        skipped=skipped, conflicts=conflicts, columns="".join(columns), js=BOARD_JS)
```

The page's banner deliberately differs from `GENERATED_BANNER`, because it says the board is local. The test checks only the shared prefix `GENERATED by scripts/pmdocs.py`.

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_board.py -v`, then `uv run pytest -q`
Expected: PASS. The anchors `b1-one` and `g1-ship-it` are what `slugify` gives, and the backlog and gates pages use the same function.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_board.py
git commit -m "feat(board): the board page: columns, cards, badges, reload that keeps open cards"
```

---

### Task 5: Writing the board, the `board` command, and the site

**Files:**
- Modify: `tool/pmdocs.py`:
  - imports: add `import webbrowser`;
  - `# === board ===`: add `BOARD_FILE`, `BOARD_IGNORE`, `_exclude_locally`, `write_board`, `refresh_board` and `cmd_board`;
  - `nav_groups`: the Board entry;
  - `site_outputs`: `docs/site/.gitignore`;
  - `build` and `_mirror`: leave `board.html` alone, and remove a generated `.gitignore` that is no longer produced;
  - `build_parser`: add `board`.
- Test: `tests/test_board.py`

**Interfaces:**
- Consumes: `board_cards`, `render_board`, `worktrees`, `common_dir`, `repo_prefix`, `need_git`.
- Produces:
  - `BOARD_FILE = "board.html"`.
  - `BOARD_IGNORE = "board.html\n.board-*.tmp\n"`.
  - `write_board(root) -> tuple[list[Path], list[str]]`, returning (paths written, failures).
  - `refresh_board(root) -> None`, which never raises.
  - CLI `board [--open]`.

- [ ] **Step 1: Write the failing tests** (append; add `import threading` at the top and `run_cli` to the helpers import)

```python
def sites(*roots):
    for r in roots:
        (r / "docs/site").mkdir(parents=True, exist_ok=True)


def test_the_board_is_written_into_every_worktrees_site(ws):
    repo, wt = ws
    enable(repo)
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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_board.py -v`
Expected: the new tests FAIL. `write_board` does not exist, there is no Board link, and so on.

- [ ] **Step 3: Implement.**

Add `import webbrowser` to the imports, in alphabetical order after `import traceback`.

In `# === board ===`, at the top below `COLUMN_OF`:

```python
BOARD_FILE = "board.html"                    # in docs/site/ of every worktree; never committed (D16)
BOARD_IGNORE = "board.html\n.board-*.tmp\n"  # docs/site/.gitignore while the board is on
```

After `render_board`:

```python
def _exclude_locally(root: Path, prefix: str) -> None:
    """Ignore the board in every worktree through the clone's info/exclude, which also
    covers checkouts whose docs/site/.gitignore predates the board."""
    path = common_dir(root) / "info" / "exclude"
    lines = [f"/{prefix}{SITE_DIR}/{BOARD_FILE}", f"/{prefix}{SITE_DIR}/.board-*.tmp"]
    text = read_text(path) if path.is_file() else ""
    missing = [line for line in lines if line not in text.split("\n")]
    if missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(("" if not text or text.endswith("\n") else "\n") + "\n".join(missing) + "\n")


def write_board(root: Path) -> tuple:
    """Build the board once and write it into docs/site/ of every worktree whose site
    exists, each through a unique temp file and os.replace, so a reload never sees half a
    page. Returns (paths written, failures as 'path: error')."""
    cfg = load_config(root)
    if not cfg.board.enabled:
        raise PmdocsError(f"the board is off; set enabled = true under [board] in {CONFIG_REL}")
    need_git(root, "board")
    page = render_board(board_cards(root, cfg), load_model(cfg), datetime.now().astimezone())
    prefix = repo_prefix(root)
    _exclude_locally(root, prefix)
    written, failed = [], []
    for w in worktrees(root):
        site = w.path / prefix / SITE_DIR
        if not site.is_dir():
            continue
        target = site / BOARD_FILE
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=site,
                                             prefix=".board-", suffix=".tmp", delete=False) as f:
                f.write(page)
            os.replace(f.name, target)
            written.append(target)
        except OSError as e:
            failed.append(f"{target}: {e}")
            try:
                os.unlink(f.name)
            except (OSError, NameError):
                pass
    if not written and not failed:
        raise PmdocsError(f"no worktree has {prefix}{SITE_DIR}/ yet; run uv run scripts/pmdocs.py build first")
    return written, failed


def refresh_board(root: Path) -> None:
    """The hooks' entry point (spec "What rebuilds it"): rebuild the board if it is on.
    Never raises; a hook must not block or fail because of the board."""
    try:
        if load_config(root).board.enabled:
            write_board(root)
    except Exception:
        pass


def cmd_board(args) -> int:
    root = default_root()
    written, failed = write_board(root)
    for p in written:
        print(f"pmdocs: board written to {p}")
    for msg in failed:
        print(f"pmdocs: board not written: {msg}", file=sys.stderr)
    here = root / SITE_DIR / BOARD_FILE
    if args.open:
        if here.is_file():
            webbrowser.open(here.resolve().as_uri())
        else:
            print(f"pmdocs: {here} was not written; run uv run scripts/pmdocs.py build here first", file=sys.stderr)
    return 0 if written else 2
```

In `nav_groups`, right after `tree = [...]` is built and before `sections = ...`:

```python
    if cfg.board.enabled:  # the live board (D16): a link, not a page of the site
        at = next((i + 1 for i, (rel, _, _) in enumerate(tree) if rel == ROADMAP_REL), len(tree))
        tree.insert(at, (BOARD_REL, make_page(BOARD_REL, "---\ntitle: Board\n---\n"), []))
```

In `site_outputs`, before `return out`:

```python
    if model.cfg.board.enabled:
        out[f"{SITE_DIR}/.gitignore"] = BOARD_IGNORE
```

In `build`, replace the `existing = (...)` statement with:

```python
    existing = set()
    if site.is_dir():
        for p in site.rglob("*"):
            rel = p.relative_to(cfg.root).as_posix()
            if p.is_file() and (is_generated_file(p.name) or _generated_ignore(p)):
                existing.add(rel)
        if cfg.board.enabled:
            existing.discard(f"{SITE_DIR}/{BOARD_FILE}")  # the live board is written by write_board
```

Add this helper just above `build`:

```python
def _generated_ignore(path: Path) -> bool:
    """docs/site/.gitignore exactly as the board generates it (anyone else's is left alone)."""
    try:
        return path.name == ".gitignore" and path.read_text(encoding="utf-8") == BOARD_IGNORE
    except (OSError, UnicodeDecodeError):
        return False
```

In `_mirror`, change the deletion condition from
`if p.is_file() and is_generated_file(p.name) and rel not in produced:` to:

```python
            if (p.is_file() and rel not in produced and rel != BOARD_FILE
                    and (is_generated_file(p.name) or _generated_ignore(p))):
```

The hook's index build never has the live board, and staging a path that doesn't exist would fail. So `_mirror` always keeps `board.html`; `build` removes it only when the board is off.

In `build_parser`, after the `status` entry:

```python
    bo = sub.add_parser("board", help="rebuild the live board in every worktree's site (when [board] is on)")
    bo.add_argument("--open", action="store_true", help="open this worktree's board in the browser")
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_board.py -v`, then `uv run pytest -q`
Expected: PASS. Before the Board link existed, the existing site tests asserted the exact sidebar for a project without `[board]`. They must not change, because the board is off there.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_board.py
git commit -m "feat(board): write the board into every worktree's site; board command; sidebar link"
```

---

### Task 6: Hooks rebuild the board

**Files:**
- Create: `tool/hooks/post-checkout`
- Modify:
  - `tool/hooks/pre-commit`: the dispatcher's `post-checkout` filter, and its comment;
  - `tool/pmdocs.py`:
    - add `"post-checkout"` to `GIT_HOOK_FILES`;
    - add `_board_source` and `hook_post_checkout`;
    - `GIT_HOOK_EVENTS`: add `"post-checkout"`;
    - the `hook` parser's choices: add `"post-checkout"`;
    - call `refresh_board` in `hook_pre_commit`, `hook_rebuild` and `hook_post_edit`.
- Test: `tests/test_board.py`

**Interfaces:**
- Consumes: `refresh_board` (Task 5).
- Produces:
  - `hook_post_checkout(root) -> int` (always 0);
  - `_board_source(cfg, rel) -> bool`. It covers the backlog, archive, gates and gates archive files, and Markdown under `cfg.specs` or `cfg.plans`. The spec says "a page whose frontmatter has a spec/plan status"; the folders are how the model already defines specs and plans, so they decide here.

- [ ] **Step 1: Write the failing tests** (append; add `import json` at the top, and `from test_merges import ok, setup` and `from test_doc_roots import doc_root, mono  # noqa: F401` and `from test_pre_commit import PY, fake_uv, needs_sh` to the imports)

```python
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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_board.py -k "rebuild or checkout or real_hooks" -v`
Expected: FAIL. The hooks don't rebuild yet, and `hook_post_checkout` does not exist.

- [ ] **Step 3: Implement.**

Create `tool/hooks/post-checkout` (LF line endings):

```sh
#!/bin/sh
# pmdocs post-checkout hook — vendored from pm-framework; do not edit, re-run the project-docs skill to update.
# SPDX-License-Identifier: MIT — Copyright (c) 2026 Matthew Daniels — https://github.com/mpdatx/pm-framework
# Runs the pmdocs dispatcher (pre-commit, beside this file) for git's post-checkout event.
PMDOCS_EVENT=post-checkout exec sh "$(dirname "$0")/pre-commit" "$@"
```

In `tool/hooks/pre-commit`:
- Change the comment `# The pre-merge-commit, post-merge and post-rewrite hooks beside it run this script with` to `# The pre-merge-commit, post-merge, post-rewrite and post-checkout hooks beside it run this script with`.
- In the `case "$event" in` block, add before the `*)` line:

```sh
      post-checkout) [ "$1" = "$2" ] && continue                 # a file checkout: no branch moved
                     git diff --quiet "$1" "$2" -- "$root" 2>/dev/null && continue ;;
```

`git worktree add` passes the null commit as `$1`. The `diff` then fails, so the doc root runs, which is what gives a new worktree its board.

In `tool/pmdocs.py`:
- `GIT_HOOK_FILES = ("pre-commit", "pre-merge-commit", "post-merge", "post-rewrite", "post-checkout", "merge-ledger")`.
- After `hook_rebuild`:

```python
def hook_post_checkout(root: Path) -> int:
    """git's post-checkout (a branch switch, or `git worktree add`): what this worktree
    claims may have changed, so rebuild the board. Never blocks."""
    refresh_board(Path(root))
    return 0
```

- `GIT_HOOK_EVENTS`: add `"post-checkout": hook_post_checkout`.
- In `hook_pre_commit`, the last lines become:

```python
        _stage_build(root, icfg)
    refresh_board(root)
    return 0
```

- In `hook_rebuild`, right after the `with tempfile.TemporaryDirectory(...)` block ends (before `label = _project_label(root, cfg)`): `refresh_board(root)`.
- In `# === board ===`, after `refresh_board`:

```python
def _board_source(cfg: Config, rel: str) -> bool:
    """An edit to this file can change the board."""
    return rel in (BACKLOG_REL, ARCHIVE_REL, GATES_REL, GATES_ARCHIVE_REL) or (
        rel.endswith(".md") and rel.startswith((cfg.specs + "/", cfg.plans + "/")))
```

- In `hook_post_edit`, right after the `if rel.startswith("../") or not in_territory(rel, cfg.nested): return ""` lines:

```python
        if cfg.board.enabled and _board_source(cfg, rel):
            refresh_board(root)
```

- In `build_parser`, the `hook` choices list gains `"post-checkout"` after `"post-rewrite"`.

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_board.py tests/test_install_hooks.py tests/test_pre_commit.py tests/test_merges.py -v`, then `uv run pytest -q`
Expected: PASS. Every `git switch` in the merge tests now also runs the post-checkout dispatcher. With the board off it does nothing but start Python, so those tests get slightly slower and nothing else changes.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/ scripts/ skill/project-docs/assets/ tests/test_board.py
git commit -m "feat(board): post-edit, commit, merge, rewrite and a new post-checkout hook rebuild the board"
```

---

### Task 7: Guidance, docs, D16, version

**Files:**
- Modify:
  - `skill/project-docs/references/convention.md`: a "Board" section;
  - `skill/project-docs/SKILL.md`: the command list and an Everyday duties line;
  - `docs/decisions.md`: D16;
  - `docs/architecture.md`: a Board subsection, components, Code pointers, and post-checkout in "The pre-commit flow" step 0;
  - `docs/product.md`: a capability;
  - `tool/pmdocs.py`: `VERSION = "0.7.0"`;
  - `tests/test_skill_package.py`.

- [ ] **Step 1: Test that the guidance is there** (append to `tests/test_skill_package.py`)

```python
def test_skill_teaches_the_board():
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    assert "## Board" in convention and "[board]" in convention and "board --open" in convention
    assert "|status|board>" in skill and "board --open" in skill
```

Run: `uv run pytest tests/test_skill_package.py -k board -v`. Expected: FAIL.

- [ ] **Step 2: convention.md.** Add after the "## Several agents" section:

```markdown
## Board

An optional live kanban board of the whole workspace, for keeping open while work
happens. Turn it on in `docs/pmdocs.toml`:

    [board]
    enabled = true   # default false
    refresh = 10     # seconds between reloads (at least 2)
    recent = 10      # completed items shown (at least 1)

- **What it shows.** One card per backlog item, from every worktree's files (uncommitted
  edits included) and every local branch without a worktree, in its most advanced state
  anywhere: Planned (`open`), In progress (`in-progress`, and `blocked` with its gate),
  Completed (the last `recent` closed by `Closed:`, dropped ones struck through). A card
  shows its owners and where its state comes from when that isn't the default branch;
  expanded, it shows the item's text and its spec and plans with their status.
  Conflicts (one ID for two items, an item claimed twice) are listed at the top.
- **Where it is.** `docs/site/board.html` in every worktree, linked as "Board" in the
  site's sidebar. It is local to the clone and never committed (D16), so the link is
  dead on a code host.
- **What keeps it current.** Editing the backlog, gates, a spec or a plan through Claude,
  committing, merging, rebasing and switching branches rebuild it;
  `uv run scripts/pmdocs.py board --open` rebuilds and opens it by hand. The page reloads
  itself and keeps your open cards and scroll position; it says when it was built, so a
  stale board shows.
- It only reads: move a card by editing `docs/backlog.md`.
```

- [ ] **Step 3: SKILL.md.**
  - Line 15's command list becomes `<build|check|install-hooks|version|next-id|new-item|claim|status|board>`.
  - Add an Everyday duties bullet after the "Several agents:" bullet: "If `[board]` is on in `docs/pmdocs.toml`, the user may be watching `uv run scripts/pmdocs.py board --open`; keep item statuses and `Owner:` truthful as you go, since the board shows them live."

- [ ] **Step 4: decisions.md.** Add D16 after D15, in D11's format:
  - **Context:** B13 wants a board kept open while several agents work. The site is built from the index on each commit, so a committed board shows only committed state, and a claim an agent hasn't committed would be invisible.
  - **Decision:** the board is local and never committed. It is written to `docs/site/board.html` in every worktree of the clone, ignored through a generated `docs/site/.gitignore` and the clone's `info/exclude`, and rebuilt by the hooks that already run plus `board`.
  - **Why:** it must show uncommitted claims in every worktree, which only a page written outside the commit can. One copy per worktree keeps the site's relative "Board" link working from `file://` in any checkout.
  - **Consequences:**
    - the sidebar link is dead on a code host;
    - every worktree holds a copy, rewritten on each rebuild;
    - a human editing the backlog outside Claude isn't seen until the next hook or `board` run;
    - turning it off removes it on the next `build`.

- [ ] **Step 5: architecture.md and product.md.**
  - In architecture.md's "The tool, by section" table, add a `board` row after `workspace`: "`board_cards` (one card per item across the workspace, `RANK`, `attach_specs`), `render_board`, `write_board` / `refresh_board` (`cmd_board`)".
  - In architecture.md, add a "Board (B13)" subsection after "Workspace (several agents)". It covers:
    - place order and labels (relative to the main worktree);
    - rank and ties;
    - where the board is written (each worktree's `docs/site/`, through a temp file and `os.replace`), plus `info/exclude` and the generated `.gitignore`;
    - `_mirror` keeping `board.html`, and `build` removing it when the board is off;
    - the triggers (`_board_source` in post-edit; pre-commit, post-merge, post-rewrite, post-checkout through `refresh_board`, which never raises);
    - `strict=False` snapshots, which leave unreadable or conflicted places out.
  - In architecture.md's "The pre-commit flow" step 0, the wrapper list gains `post-checkout`. Note that the dispatcher runs it for a doc root whose files differ between the two commits, and always after `git worktree add`.
  - In architecture.md's Code pointers, add the row "Board | the `# === board ===` section of `tool/pmdocs.py`; `tool/hooks/post-checkout`", and add `tool/hooks/post-checkout` to the Event wrappers row.
  - In product.md, add a capability after "Several agents at once": "**Live board** (optional): a kanban page of the whole workspace — planned, in progress with owners, recently completed — that rebuilds as agents work and reloads itself; local to the clone, linked from the site."
  - Verify every claim against the code.

- [ ] **Step 6: Version.** In `tool/pmdocs.py`, set `VERSION = "0.7.0"`. Then run `uv run scripts/sync_assets.py`.

- [ ] **Step 7: Build, check, test, commit**

```bash
uv run scripts/pmdocs.py build
uv run scripts/pmdocs.py check
uv run pytest
git add -A
git commit -m "docs: the board (pmdocs 0.7.0): guidance, D16, architecture"
```

Expected: every test passes. `check` shows no errors. The board stays off in this repository: turning it on here is the user's call after the release.

- [ ] **Step 8: After the branch merges to master** (only then):
  - set this plan to `status: shipped` and the spec to `status: shipped`;
  - set B13 to `Status: done · Closed: <date>`;
  - run `check` and commit.

  Releasing (`scripts/release.py`) and publishing are the user's call.
