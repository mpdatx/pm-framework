---
title: Gates board — implementation plan
status: shipped
created: 2026-10-11
spec: superpowers/specs/2026-10-10-gates-board-design.md
---

# Gates board Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Gates tab to the local board (`docs/site/board.html`). It has four
columns of gates (Not ready, Ready to check, Partly checked, Answered) gathered from the
whole workspace, and links that switch between gate cards and work cards.

**Architecture:** Everything lives in the `# === board ===` section of `tool/pmdocs.py`.

- `verdict_lines` reads a gate's dated verdicts and the pass, fail or unclear word in
  each.
- `board_cards` also groups gate copies by ID and picks the most advanced copy.
  `gate_columns` then derives the four columns.
- `render_board` renders two views (`section.view`), switched by tab buttons whose state
  `BOARD_JS` keeps in `sessionStorage`.

**Tech Stack:** Python 3.11+, markdown-it-py and pyyaml only (the vendored single
file), pytest.

**Spec:** `docs/superpowers/specs/2026-10-10-gates-board-design.md` (approved 2026-10-11)

## Global Constraints

- `tool/pmdocs.py` stays one file, with no dependencies beyond markdown-it-py and pyyaml.
- Edit `tool/`, then run `uv run scripts/sync_assets.py`. A test fails if the copies
  differ.
- There is no new configuration. The Gates tab is on whenever `[board] enabled = true`,
  and `recent` caps the Answered column too.
- With the board off, nothing changes: the site stays byte-for-byte what 0.7 produces.
- The page stays self-contained: no external scripts, stylesheets or fonts.
- Without the script, both views show.
- `VERSION = "0.8.0"`.
- Update the mapped pages (convention.md, architecture.md, product.md, SKILL.md) in the
  same change, and run `uv run scripts/pmdocs.py check` before finishing.
- Commit trailer, on every commit:
  `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>` and the
  session's `Claude-Session:` link.

## Review Focus

1. **`Needs:` naming several gates, only some still waiting.** Only the waiting ones
   block, and the card names just those. Pinned in Task 2's column test (G10).
2. **A quote inside `Checked:`, or text between the quote and the word.** The word is
   still read right. Pinned in Task 1.
3. **A gate whose `For:` item has no card on the board** (archived beyond `recent`, or
   mistyped). The tag is plain text, not a dead link. Pinned in Task 3's page test
   (`for B99`).
4. **HTML in a gate's question** (`<`, `&`). It is escaped on the card. Pinned in Task 3.
5. **A project with no `docs/gates.md` at all.** The Gates tab shows 0 and "Nothing
   here." Pinned in Task 3.

---

### Task 1: Verdict lines and their word

**Files:**
- Modify: `tool/pmdocs.py` (the `# === board ===` section, after `BOARD_IGNORE`)
- Test: `tests/test_board.py` (append)

**Interfaces:**
- Produces: `verdict_lines(block: list[str]) -> list[tuple[str, str]]`: `(date, word)`
  per verdict, where `word` is `pass`, `fail`, `unclear` or `?`. Also the constants
  `GATE_COLUMNS`, `GATE_REF` and `VERDICT_WORDS` for Tasks 2 and 3.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_board.py`:

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_board.py -k verdict_lines -q`
Expected: FAIL with `AttributeError: module 'pmdocs' has no attribute 'verdict_lines'`

- [ ] **Step 3: Write the implementation**

In `tool/pmdocs.py`, right after the line
`BOARD_IGNORE = "board.html\n.board-*.tmp\n"  # docs/site/.gitignore while the board is on`,
add:

```python
GATE_COLUMNS = (("not-ready", "Not ready"), ("ready", "Ready to check"),
                ("partly", "Partly checked"), ("answered", "Answered"))
GATE_REF = re.compile(r"\bG\d+\b")
VERDICT_WORDS = ("pass", "fail", "unclear")
VERDICT_HEAD = re.compile(r"^- (\d{4}-\d{2}-\d{2})\b(.*)$")
QUOTE_WORD = re.compile(r"[\"”]\s*[—–-]\s*(pass|fail|unclear)\b", re.I)
VERDICT_WORD = re.compile(r"\b(pass|fail|unclear)\b", re.I)


def _verdict_word(text: str) -> str:
    """Spec "Verdicts": the word straight after the quoted words (`" — pass`), else the
    first one after the last quote, else '?'."""
    m = QUOTE_WORD.search(text)
    if not m:
        m = VERDICT_WORD.search(text[max(text.rfind('"'), text.rfind("”")) + 1:])
    return m.group(1).lower() if m else "?"


def verdict_lines(block: list) -> list:
    """[(date, word)] for each dated verdict line (`- YYYY-MM-DD …`) of a gate's block; a
    verdict continues on the indented lines below it."""
    found, cur = [], None
    for line in block:
        m = VERDICT_HEAD.match(line)
        if m:
            cur = [m.group(1), m.group(2)]
            found.append(cur)
        elif cur and line[:1] in (" ", "\t") and line.strip():
            cur[1] += " " + line.strip()
        else:
            cur = None
    return [(d, _verdict_word(text)) for d, text in found]
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `uv run pytest tests/test_board.py -k verdict_lines -q`
Expected: `1 passed`

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_board.py
git commit -m "feat(board): read gate verdicts and their pass/fail/unclear word (B15)"
```

(With the trailer from Global Constraints.)

---

### Task 2: Gathering the gates

**Files:**
- Modify: `tool/pmdocs.py`:
  - add the `GateCard` dataclass after `Card`;
  - add fields to `Board`;
  - add the conflict-marker files to `_board_places`;
  - add `_split_titles`, `_gate_card` and `gate_columns`;
  - change `board_cards`.
- Test: `tests/test_board.py` (append)

**Interfaces:**
- Consumes: `verdict_lines`, `GATE_COLUMNS`, `GATE_REF` (Task 1); `_Copy`, `Card`,
  `_board_places`, `id_key`, `ISO_DATE`, `GATE_STATUSES` (existing).
- Produces, for Task 3:
  - `GateCard` with fields: `id`, `key`, `title`, `status` (`waiting`, `answered` or
    `dropped`), `column` (a `GATE_COLUMNS` key), `verdict` (`str | None`), `needs`
    (`str | None`), `needs_gates` (list of IDs as written), `for_` (`str | None`), `asked`
    (`str | None`), `last_date` (`str | None`), `where` (`str | None`), `new`, `conflict`,
    `archived`, `prose`, `place`, `blocking` (list of item IDs), `sort`.
  - `Board.gates: dict` (column key to `[GateCard]`) and `Board.more_answered: int`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_board.py`:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_board.py -k "gates or gate_card or answered or partly" -q`
Expected: FAIL. Most fail with `AttributeError: 'Board' object has no attribute 'gates'`.
The conflicted-gates test fails on `board.skipped == []`.

- [ ] **Step 3: Write the implementation**

(a) After the `Card` dataclass, add:

```python
@dataclass
class GateCard:
    """One gate on the board's Gates tab (B15), from its most advanced copy."""
    id: str
    key: str
    title: str
    status: str            # waiting | answered | dropped (an unknown status counts as waiting)
    column: str            # a GATE_COLUMNS key
    verdict: str | None    # the last verdict's word: pass | fail | unclear | ?
    needs: str | None      # the Needs: field as written
    needs_gates: list      # the still-waiting gates Needs: names (set by gate_columns)
    for_: str | None       # the For: field
    asked: str | None
    last_date: str | None  # the last verdict's date, else a valid Asked:
    where: str | None      # the winning copy's place, unless it is place 0
    new: bool              # the default branch doesn't have this ID
    conflict: bool         # the ID is used for different gates
    archived: bool
    prose: str             # Markdown below the field line
    place: int
    blocking: list = field(default_factory=list)   # IDs of items blocked on this gate
    sort: tuple = ()
```

(b) Add two fields at the end of `Board`:

```python
    gates: dict = field(default_factory=dict)      # gate column -> [GateCard] (B15)
    more_answered: int = 0                         # answered gates not shown
```

(c) In `_board_places`, change the tuple in the conflict-marker check
`for rel in (BACKLOG_REL, ARCHIVE_REL)` to
`for rel in (BACKLOG_REL, ARCHIVE_REL, GATES_REL, GATES_ARCHIVE_REL)`. Update its
docstring's mention of "backlog or archive" if one is there.

(d) Before `def _card`, add:

```python
def _split_titles(group: list, new: bool, conflicts: list, noun: str) -> list:
    """Spec "One ID, two items": an ID the default branch lacks, used for different titles
    elsewhere, becomes one group per title (flagged as a conflict); otherwise one group."""
    titles = {}
    for c in group:
        titles.setdefault(c.item.title, []).append(c)
    if not (new and len(titles) > 1):
        return [group]
    conflicts.append(f"{group[0].item.id} is used for different {noun}: " + "; ".join(
        f'"{t}" in {", ".join(dict.fromkeys(c.label for c in cs))}' for t, cs in sorted(titles.items())))
    return list(titles.values())


def _gate_card(group: list, new: bool, conflict: bool) -> GateCard:
    def rank(c):
        if c.item.status in ("answered", "dropped"):
            return 2
        return 1 if verdict_lines(c.lines[c.item.start:c.item.end]) else 0

    win = max(group, key=lambda c: (rank(c), -c.order))
    it = win.item
    verdicts = verdict_lines(win.lines[it.start:it.end])
    status = it.status if it.status in GATE_STATUSES else "waiting"
    column = "answered" if status != "waiting" else ("partly" if verdicts else "ready")
    asked = it.fields.get("Asked")
    last = verdicts[-1][0] if verdicts else (asked if asked and ISO_DATE.match(asked) else None)
    first = (it.meta_line if it.meta_line is not None else it.start) + 1
    prose = "\n".join(win.lines[first:it.end]).strip("\n")
    return GateCard(it.id, it.key, it.title, status, column, verdicts[-1][1] if verdicts else None,
                    it.fields.get("Needs"), [], it.fields.get("For"), asked, last,
                    win.label if win.order else None, new, conflict, win.archived, prose, win.order,
                    sort=(win.order, win.archived, it.start))


def gate_columns(gcopies: dict, base_keys: set, has_base: bool, cards: list,
                 conflicts: list, recent: int) -> tuple:
    """Spec "Gathering the gates" and "Columns": one card per gate in its most advanced
    state anywhere. Returns (column -> [GateCard], answered gates not shown)."""
    gcards = []
    for key, group in gcopies.items():
        new = has_base and key not in base_keys
        groups = _split_titles(group, new, conflicts, "gates")
        gcards += [_gate_card(g, new, len(groups) > 1) for g in groups]
    waiting = {g.key for g in gcards if g.status == "waiting"}
    blocked = {}
    for c in cards:
        if c.status == "blocked" and c.gate:
            blocked.setdefault(id_key(c.gate), []).append(c.id)
    for g in gcards:
        g.needs_gates = list(dict.fromkeys(
            m.group(0) for m in GATE_REF.finditer(g.needs or "")
            if id_key(m.group(0)) in waiting and id_key(m.group(0)) != g.key))
        if g.needs_gates and g.column in ("ready", "partly"):
            g.column = "not-ready"
        g.blocking = blocked.get(g.key, [])
    columns = {k: [] for k, _ in GATE_COLUMNS}
    for g in sorted(gcards, key=lambda g: g.sort):
        columns[g.column].append(g)
    answered = sorted((g for g in columns["answered"] if g.last_date), key=lambda g: g.last_date, reverse=True)
    shown = answered[:recent]
    more = len(columns["answered"]) - len(shown)
    columns["answered"] = shown
    return columns, more
```

(e) In `board_cards`, make five changes:

1. Collect the gate copies. Replace

```python
        for rel in (GATES_REL, GATES_ARCHIVE_REL):
            for g in s.items(rel, GATE_HEAD):
                gates.setdefault(g.key, g)
```

with

```python
        for rel in (GATES_REL, GATES_ARCHIVE_REL):
            lines = s.texts.get(rel, "").split("\n")
            for g in s.items(rel, GATE_HEAD):
                gates.setdefault(g.key, g)
                gcopies.setdefault(g.key, []).append(_Copy(n, label, g, lines, rel == GATES_ARCHIVE_REL))
```

2. Change `copies, gates = {}, {}` to `copies, gates, gcopies = {}, {}, {}`.
3. Add `base_gates` next to `base_keys`:

```python
    base_gates = ({g.key for rel in (GATES_REL, GATES_ARCHIVE_REL) for g in places[0][0].items(rel, GATE_HEAD)}
                  if has_base else set())
```

4. Replace the title-splitting block inside `for key, group in copies.items():`:

```python
        new = has_base and key not in base_keys
        groups = _split_titles(group, new, conflicts, "items")
        for g in groups:
```

It replaces everything from `new = …` up to and including the `if len(groups) > 1:`
conflicts append. The body `card = _card(g, new, len(groups) > 1, gates)` and the
claimed-twice check stay as they are.

5. Replace the final `return` with:

```python
    gate_cols, more_answered = gate_columns(gcopies, base_gates, has_base, cards, conflicts, cfg.board.recent)
    return Board(columns, more, conflicts, [label for _, label in places], skipped, gate_cols, more_answered)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_board.py -q`
Expected: all pass, the existing board tests included. The item conflict message is
still `"B3 is used for different items: …"`.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_board.py
git commit -m "feat(board): gather gates from the whole workspace into four columns (B15)"
```

---

### Task 3: The Gates tab on the page

**Files:**
- Modify: `tool/pmdocs.py`:
  - `BOARD_CSS`, `BOARD_JS` and `BOARD_PAGE`;
  - a new `_asked_ago`;
  - `render_board`.
- Test: `tests/test_board.py`. Append, and change the one assertion in
  `test_the_page_shows_columns_cards_and_badges` that expects the old `gates.html` link.

**Interfaces:**
- Consumes: `Board.gates`, `Board.more_answered`, `GateCard` (Task 2), `GATE_COLUMNS`,
  `VERDICT_WORDS` (Task 1).
- Produces: the page. The work view is `<section class="view" id="view-work">` and the
  gates view `<section class="view" id="view-gates">`. Gate cards are
  `<details class="card gate" id="gate-Gn">`. The tab buttons are
  `<button type="button" class="tab" data-tab="work|gates">`.

- [ ] **Step 1: Write the failing tests**

In `test_the_page_shows_columns_cards_and_badges`, replace

```python
    assert 'href="gates.html#g1-ship-it">blocked on G1: Ship it?</a>' in html
```

with

```python
    assert 'href="#gate-G1">blocked on G1: Ship it?</a>' in html       # opens the gate card
```

Append:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_board.py -k "page or tab or gate_cards or archive_for" -q`
Expected: FAIL. The new tests find no `view-gates` section, and the changed assertion
finds no `#gate-G1` link.

- [ ] **Step 3: Write the implementation**

(a) Replace `BOARD_CSS` with:

```python
BOARD_CSS = """
main.board{max-width:none}
main.board button{font:inherit;padding:0 .6rem;border:1px solid var(--line);border-radius:4px;background:var(--bg);color:var(--fg);cursor:pointer}
main.board button.tab[aria-pressed="true"]{background:var(--line);font-weight:600}
.tabs{margin:.75rem 0 0}
.columns{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem;align-items:start}
.columns.gates{grid-template-columns:repeat(4,minmax(0,1fr))}
.col h2{margin-top:1rem;font-size:1.1rem}
.col .count,.tab .count{color:var(--muted);font-weight:400}
details.card{border:1px solid var(--line);border-radius:6px;padding:.4rem .6rem;margin:.5rem 0}
details.card summary{cursor:pointer}
details.card .body{font-size:.9rem;border-top:1px solid var(--line);margin-top:.4rem}
.card .tag{display:inline-block;font-size:.75rem;color:var(--muted);margin-left:.4rem}
.card .badge{font-size:.75rem;margin-left:.4rem}
.badge.v-pass{background:#d9f0dc;color:#1d4d24}
.badge.v-fail{background:#f6dcd6;color:#6b1f12}
.badge.v-unclear{background:#f3ecd6;color:#5a4712}
.board .warn{color:#a3361b}
details.card.dropped{opacity:.6}
details.card.dropped summary{text-decoration:line-through}
@media (max-width:48rem){.columns,.columns.gates{grid-template-columns:1fr}}
""".strip()
```

(b) Replace `BOARD_JS` (and its comment) with:

```python
# Keeps the chosen tab, open cards, scroll position and the pause across reloads
# (sessionStorage works from file://), switches tabs on links to a card in the other view,
# shows the board's age, and reloads every data-refresh seconds.
BOARD_JS = """
(function(){
  var KEY="pmdocs-board", s={};
  try{s=JSON.parse(sessionStorage.getItem(KEY)||"{}")}catch(e){}
  var tab=s.tab||"work", paused=!!s.paused, btn=document.getElementById("pause");
  function show(t){
    if(!document.getElementById("view-"+t))t="work";
    tab=t;
    [].forEach.call(document.querySelectorAll("section.view"),function(v){v.hidden=v.id!=="view-"+t});
    [].forEach.call(document.querySelectorAll("button.tab"),function(b){b.setAttribute("aria-pressed",String(b.getAttribute("data-tab")===t))});
  }
  function save(){try{sessionStorage.setItem(KEY,JSON.stringify({
    open:[].map.call(document.querySelectorAll("details.card[open]"),function(d){return d.id}),
    y:window.scrollY,paused:paused,tab:tab}))}catch(e){}}
  show(tab);
  (s.open||[]).forEach(function(id){var d=document.getElementById(id);if(d)d.open=true});
  if(s.y)window.scrollTo(0,s.y);
  [].forEach.call(document.querySelectorAll("button.tab"),function(b){b.onclick=function(){show(b.getAttribute("data-tab"));save()}});
  document.addEventListener("click",function(e){
    var a=e.target.closest?e.target.closest("a[href^='#']"):null;if(!a)return;
    var d=document.getElementById(decodeURIComponent(a.getAttribute("href").slice(1)));
    var v=d&&d.closest("section.view");if(!v)return;
    e.preventDefault();show(v.id.slice(5));d.open=true;d.scrollIntoView();save()});
  function label(){btn.textContent=paused?"Resume":"Pause"}
  btn.onclick=function(){paused=!paused;label();save()};label();
  var built=Date.parse(document.body.getAttribute("data-built")), age=document.getElementById("age");
  function tick(){var m=Math.round((Date.now()-built)/60000);age.textContent=m<1?"just now":m+" min ago"}
  tick();setInterval(tick,5000);
  setInterval(function(){if(!paused){save();location.reload()}},Number(document.body.getAttribute("data-refresh"))*1000);
  window.addEventListener("pagehide",save);
})();
""".strip()
```

(c) In `BOARD_PAGE`:

- change the line `<div class="columns">$columns</div>` to two lines, `$tabs` and
  `$views`;
- change `It only reads: to move a card, edit docs/backlog.md.` to
  `It only reads: to move a card, edit docs/backlog.md or docs/gates.md.`

(d) Before `render_board`, add:

```python
def _asked_ago(asked, built: datetime):
    """'asked 8 days ago' from an Asked: date, or None when it isn't one."""
    try:
        days = (built.date() - date.fromisoformat(asked)).days
    except (TypeError, ValueError):
        return None
    return "asked today" if days <= 0 else f"asked {days} day{'s' if days != 1 else ''} ago"
```

(e) Replace `render_board` with:

```python
def render_board(board: Board, model: Model, built: datetime) -> str:
    """The board page (spec "A card", "The page"; B15's "A gate card", "The tabs"):
    self-contained, read-only."""
    esc, seen = html.escape, {}

    def dom_id(prefix, ident, key):
        seen[(prefix, key)] = seen.get((prefix, key), 0) + 1
        n = seen[(prefix, key)]
        return f"{prefix}-{ident}" + (f"-{n}" if n > 1 else "")

    work_dom = {id(c): dom_id("card", c.id, c.key) for col in board.columns.values() for c in col}
    gate_dom = {id(g): dom_id("gate", g.id, g.key) for col in board.gates.values() for g in col}
    work_at, gate_at = {}, {}
    for col in board.columns.values():
        for c in col:
            work_at.setdefault(c.key, work_dom[id(c)])
    for col in board.gates.values():
        for g in col:
            gate_at.setdefault(g.key, gate_dom[id(g)])

    def badge(status):
        return f'<span class="badge s-{esc(status)}">{esc(status)}</span>'

    def item_ref(ref):
        target = work_at.get(id_key(ref))
        return f'<a href="#{esc(target)}">{esc(ref)}</a>' if target else esc(ref)

    def card_html(c):
        tags = []
        if c.owners:
            tags.append(f'<span class="tag">owner: {esc(", ".join(c.owners))}</span>')
        if len(c.owners) > 1:
            tags.append('<span class="tag warn">claimed twice</span>')
        if c.gate:
            question = f": {esc(c.gate_title)}" if c.gate_title else ""
            target = gate_at.get(id_key(c.gate))
            if target:
                href = f"#{target}"
            else:
                href = "gates.html" + (f"#{slugify(f'{c.gate}. {c.gate_title}')}" if c.gate_title else "")
            tags.append(f'<a class="tag" href="{esc(href)}">blocked on {esc(c.gate)}{question}</a>')
        elif c.status == "blocked":
            tags.append('<span class="tag">blocked</span>')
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
        return (f'<details class="{cls}" id="{esc(work_dom[id(c)])}"><summary><b>{esc(c.id)}</b> {esc(c.title)}'
                f'{"".join(tags)}</summary><div class="body">{prose}{item_link}{spec_list}</div></details>')

    def gate_html(g):
        tags = []
        for m in re.finditer(r"\bB\d+\b", g.for_ or ""):
            target = work_at.get(id_key(m.group(0)))
            tags.append(f'<a class="tag" href="#{esc(target)}">for {esc(m.group(0))}</a>' if target
                        else f'<span class="tag">for {esc(m.group(0))}</span>')
        ago = _asked_ago(g.asked, built)
        if ago:
            tags.append(f'<span class="tag">{ago}</span>')
        word = ("dropped" if g.status == "dropped" else g.verdict or "?") if g.column == "answered" else g.verdict
        if word:
            cls = "s-dropped" if word == "dropped" else (f"v-{word}" if word in VERDICT_WORDS else "")
            tags.append(f'<span class="badge {cls}">{esc(word)}</span>')
        tags += [f'<span class="tag">needs {esc(n)}</span>' for n in g.needs_gates]
        if g.where:
            state = ("new" if g.new and g.status == "waiting"
                     else {"partly": "partly checked", "answered": g.status}.get(g.column, "waiting"))
            tags.append(f'<span class="tag">{esc(state)} in {esc(g.where)}</span>')
        if g.conflict:
            tags.append('<span class="tag warn">ID used for different gates</span>')
        src = GATES_ARCHIVE_REL if g.archived else GATES_REL
        needs = f'<p class="meta">Needs: {esc(g.needs)}</p>' if g.needs else ""
        prose = render_body(make_page(src, g.prose), model)[0] if g.prose.strip() else ""
        blocks = (f'<p class="meta">Blocks: {", ".join(item_ref(b) for b in g.blocking)}</p>'
                  if g.blocking else "")
        page_name = "gates archive" if g.archived else "gates"
        link = (f'<p class="meta"><a href="{_site_href(src)}#{esc(slugify(f"{g.id}. {g.title}"))}">'
                f"{esc(g.id)} on the {page_name} page</a></p>")
        cls = "card gate dropped" if g.status == "dropped" else "card gate"
        return (f'<details class="{cls}" id="{esc(gate_dom[id(g)])}"><summary><b>{esc(g.id)}</b> {esc(g.title)}'
                f'{"".join(tags)}</summary><div class="body">{needs}{prose}{blocks}{link}</div></details>')

    def column(name, cards, render, more):
        body = "".join(render(c) for c in cards) or '<p class="meta">Nothing here.</p>'
        return f'<section class="col"><h2>{name} <span class="count">{len(cards)}</span></h2>{body}{more}</section>'

    work = []
    for key, name in (("planned", "Planned"), ("in-progress", "In progress"), ("completed", "Completed")):
        more = (f'<p class="meta"><a href="{_site_href(ARCHIVE_REL)}">{board.more_completed} more in the archive</a></p>'
                if key == "completed" and board.more_completed else "")
        work.append(column(name, board.columns[key], card_html, more))
    gates = []
    for key, name in GATE_COLUMNS:
        more = (f'<p class="meta"><a href="{_site_href(GATES_ARCHIVE_REL)}">{board.more_answered} more in the archive</a></p>'
                if key == "answered" and board.more_answered else "")
        gates.append(column(name, board.gates.get(key, []), gate_html, more))
    waiting = sum(len(board.gates.get(k, [])) for k in ("not-ready", "ready", "partly"))
    tabs = ('<p class="tabs"><button type="button" class="tab" data-tab="work">Work</button> '
            f'<button type="button" class="tab" data-tab="gates">Gates <span class="count">{waiting}</span></button></p>')
    views = (f'<section class="view" id="view-work"><div class="columns">{"".join(work)}</div></section>\n'
             f'<section class="view" id="view-gates"><div class="columns gates">{"".join(gates)}</div></section>')
    skipped = f'<p class="warn">Left out: {esc("; ".join(board.skipped))}</p>\n' if board.skipped else ""
    conflicts = ('<p class="warn">Conflicts:</p><ul class="warn">'
                 + "".join(f"<li>{esc(x)}</li>" for x in board.conflicts) + "</ul>\n") if board.conflicts else ""
    iso = built.isoformat(timespec="seconds")
    return BOARD_PAGE.substitute(
        title=esc(model.cfg.title), css=CSS + "\n" + BOARD_CSS, built=esc(iso), time=built.strftime("%H:%M"),
        refresh=model.cfg.board.refresh, count=len(board.read), read=esc(", ".join(board.read)),
        skipped=skipped, conflicts=conflicts, tabs=tabs, views=views, js=BOARD_JS)
```

The old blocked link to `gates.html` built its anchor from the gate's title. That stays
the fallback when the gate has no card. `test_the_page_shows_columns_cards_and_badges`
pins the new `#gate-G1` link.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_board.py -q`
Expected: all pass.

- [ ] **Step 5: Look at it**

Render a sample board and screenshot it with headless Edge. Check the four gate columns,
the tab buttons and a card with every tag.

```bash
uv run pytest tests/test_board.py -k gates_tab -q
```

Write a scratch script, `scratchpad/gates_page.py`. It builds the
`test_the_gates_tab_shows_gate_cards_and_cross_links` fixture in a temporary repo,
writes the page with every `<details` opened and the `<script>` removed, and points
`msedge --headless --screenshot`, at window size 1400×1000, at the result. Read the PNG.
Expected: the Work and Gates sections both show (no script), the gates grid has four
columns, and the badges are coloured.

- [ ] **Step 6: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_board.py
git commit -m "feat(board): a Gates tab with four columns and cross-links to work cards (B15)"
```

---

### Task 4: Docs, version, full suite

**Files:**
- Modify: `tool/pmdocs.py` (`VERSION`)
- Modify: `skill/project-docs/references/convention.md` ("## Board")
- Modify: `skill/project-docs/SKILL.md` (the board duty line)
- Modify: `docs/architecture.md` ("### Board (B13)" and the code table row)
- Modify: `docs/product.md` ("Live board")
- Test: `tests/test_skill_package.py` (`test_skill_teaches_the_board`)

**Interfaces:**
- Consumes: everything above. Produces nothing in code.

- [ ] **Step 1: Write the failing test**

In `tests/test_skill_package.py`, add to the end of `test_skill_teaches_the_board`:

```python
    assert "Gates tab" in convention and "Partly checked" in convention and "Not ready" in convention
    assert "Gates tab" in skill
```

and add a new test after it:

```python
def test_version_is_0_8():
    assert pmdocs.VERSION == "0.8.0"
```

(`tests/test_skill_package.py` already has `import pmdocs`.)

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_skill_package.py -k "board or version_is_0_8" -q`
Expected: FAIL on `"Gates tab" in convention` and on the version.

- [ ] **Step 3: Write the docs and bump the version**

`tool/pmdocs.py`: `VERSION = "0.8.0"`.

`skill/project-docs/references/convention.md`, in "## Board": after the "What it shows"
bullet, add this bullet:

```markdown
- **Gates tab.** The same page has a Gates tab for what waits on the user, from the
  whole workspace. Its columns are:
  - **Not ready**: `Needs:` names a gate that is still waiting.
  - **Ready to check.**
  - **Partly checked**: a waiting gate that already has a verdict line, such as a fail
    waiting for a re-check or a pass on one platform only. Its last verdict's word is
    shown.
  - **Answered**: the last `recent`, by their last verdict's date.

  The verdict word is read from the convention's `- date — "words" — pass. Checked: …`
  line, so keep that shape. A blocked item's card links to its gate's card, and a gate's
  `For:` links back.
```

Change the line `- It only reads: move a card by editing \`docs/backlog.md\`.` to
`- It only reads: move a card by editing \`docs/backlog.md\` or \`docs/gates.md\`.`

`skill/project-docs/SKILL.md`: change the duty bullet

```markdown
- If `[board]` is on in `docs/pmdocs.toml`, the user may be watching
  `uv run scripts/pmdocs.py board --open`; keep item statuses and `Owner:` truthful as you
  go, since the board shows them live.
```

to

```markdown
- If `[board]` is on in `docs/pmdocs.toml`, the user may be watching
  `uv run scripts/pmdocs.py board --open`; keep item statuses and `Owner:` truthful as you
  go, since the board shows them live. Its Gates tab shows what waits on the user: write
  gate verdicts in the `- date — "words" — pass. Checked: …` shape so the tab reads them.
```

`docs/architecture.md`:

- Rename `### Board (B13)` to `### Board (B13, B15)`.
- In the `_board_places` bullet, change "whose backlog or archive has conflict markers"
  to "whose backlog, gates or their archives have conflict markers".
- After the `board_cards` bullet, add:

```markdown
- **Gates (B15).** `board_cards` also groups the gates and gates-archive records by ID.
  `gate_columns` picks each one's winning copy (`_gate_card`): answered or dropped rank 2,
  waiting with a verdict line 1, waiting without 0, with ties going to the earlier place.
  It then sorts the gates into Not ready (`Needs:` names a still-waiting gate, not
  itself), Ready to check, Partly checked (waiting with a verdict) and Answered (the
  `recent` newest by their last verdict's date, else `Asked:`). `verdict_lines` reads
  each `- YYYY-MM-DD` line, with its indented continuation, and its pass, fail or unclear
  word: straight after `" —`, else after the last quote. A gate card lists the items
  blocked on it. `_split_titles` gives items and gates the same one-ID-two-titles rule.
```

- In the `render_board` bullet, change "writes one self-contained page:" to "writes one
  self-contained page with a Work and a Gates view (tab buttons; without the script both
  show):". Change "keeps open cards, scroll position and the pause" to "keeps the tab,
  open cards, scroll position and the pause, and switches tabs on links to a card in the
  other view".
- In the code table row
  `| board | \`board_cards\` (one card per item across the workspace, \`RANK\`, \`attach_specs\`), …`,
  change `\`attach_specs\`)` to `\`attach_specs\`; gates via \`gate_columns\`, \`verdict_lines\`)`.

`docs/product.md`: change the Live board bullet to:

```markdown
- **Live board** (optional): a kanban page of the whole workspace — planned, in progress
  with owners, recently completed — and a Gates tab of what waits on the user (not
  ready, ready to check, partly checked, answered). It rebuilds as agents work and
  reloads itself; local to the clone, linked from the site.
```

- [ ] **Step 4: Sync, run the full suite and check**

```bash
uv run scripts/sync_assets.py
uv run pytest -q
uv run scripts/pmdocs.py check
```

Expected: every test passes (405 before this plan, plus this plan's new ones), and
`pmdocs: no errors or warnings`. The full suite takes about 3 minutes, so run it in the
background and read the tail.

- [ ] **Step 5: Commit**

```bash
git add -A tool scripts skill docs tests
git commit -m "docs: the Gates tab (pmdocs 0.8.0): convention, skill, architecture, product"
```

(The pre-commit hook rebuilds the site. Stage anything it reports.)
