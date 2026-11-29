---
title: Themes and releases — implementation plan
status: shipped
created: 2026-10-11
spec: superpowers/specs/2026-10-11-themes-releases-design.md
---

# Themes and releases Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add two planning levels above the backlog, themes (`docs/themes.md`, `## Tnn.`)
and releases (`docs/releases.md`, `## Rnn. <version>`). Items join them with `Theme:`
and `Release:` fields. The tool adds `check` rules, a roadmap organised by release and
theme, `status` filters, and board tags and filters.

**Architecture:**
- Both files are ledgers like `decisions.md`. They reuse `parse_items`, the ID kinds
  (`LEDGER_KINDS`), the per-record merge driver (`LEDGER_HEADS`), duplicate detection
  and `renumber`.
- `Model` gains `themes`, `releases` and a `records(kind)` helper.
- `render_roadmap` picks the 0.8 layout or a new planned layout, depending on whether
  either file has records.
- The board reads both files from the workspace snapshots.

**Tech Stack:** Python 3.11+, markdown-it-py and pyyaml only (the vendored single
file), pytest.

**Spec:** `docs/superpowers/specs/2026-10-11-themes-releases-design.md` (approved
2026-10-11).

## Global Constraints

- `tool/pmdocs.py` stays one file, with no dependencies beyond markdown-it-py and pyyaml.
  Edit `tool/`, then run `uv run scripts/sync_assets.py`. A test fails if the copies
  differ.
- A project with neither `docs/themes.md` nor `docs/releases.md` gets a byte-for-byte 0.8
  roadmap and site. With empty files (no records), the roadmap is byte-for-byte
  unchanged.
- **IDs:** themes `Tnn`, releases `Rnn`. A release's title is its version. Items cite
  them as `Theme: T02` and `Release: R03`. `T2` and `T02` are the same ID (`id_key`).
- **Statuses:** themes `active | done | dropped`; releases `planned | shipped | dropped`.
  A shipped release has `Shipped: YYYY-MM-DD`, and `Target:` is optional.
- **No archive files** for themes or releases.
- **"N of M done"** counts `done` items. Dropped items are left out of both numbers.
  Archived items count.
- `VERSION = "0.9.0"`.
- Update the mapped pages (architecture.md, product.md, convention.md, SKILL.md, the
  snippet) in the change. Run `uv run scripts/pmdocs.py check` before finishing.
- Commit trailer, on every commit:
  `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>` and the
  session's `Claude-Session:` link.

## Review Focus

1. **A field written without the zero, `Theme: T2` for record `T02`.** It resolves
   everywhere: check, roadmap, board and renumber. Pinned in Task 1 (renumber) and
   Task 3 (check).
2. **A planned release with no items yet.** The roadmap says "Nothing scheduled yet."
   rather than leaving the heading bare or crashing. Pinned in Task 4.
3. **An item scheduled for a shipped release and then archived.** It still counts
   toward that release, and its link goes to the archive page. Pinned in Task 4
   (B06/B07).
4. **A board filter saved in `sessionStorage` for a theme that has since been removed.**
   The drop-down falls back to All, and no cards stay hidden. Only the reviewer can
   check this (JS). The code sets `select.value`, which falls back to `""` for an
   unknown value.
5. **Empty template files in a project that uses neither level.** No roadmap change, no
   new errors, and the pages render. Pinned in Task 4 (byte-for-byte) and Task 7
   (templates pass check).

---

### Task 1: Records, IDs, merging, renumbering, sidebar

**Files:**
- Modify: `tool/pmdocs.py`:
  - parsing constants and `id_key`;
  - model constants, `TOP_ORDER`, `Model` and `load_model`;
  - `LEDGER_HEADS`, `LEDGER_KINDS` and `LEDGER_RELS`;
  - `next_ids`, `allocate_ids`, `REF_FIELDS`, `REF_KEYS` and `renumber`;
  - `_board_source`;
  - the `next-id` parser choices.
- Modify: `skill/project-docs/assets/gitattributes` and this repo's `.gitattributes`
- Test: `tests/test_planning.py` (create), `tests/test_merges.py` (append)

**Interfaces:**
- Produces:
  - `THEMES_REL = "docs/themes.md"`, `RELEASES_REL = "docs/releases.md"`;
  - `THEME_HEAD`, `RELEASE_HEAD`, `THEME_STATUSES`, `RELEASE_STATUSES`;
  - `OPEN_STATUSES = ("open", "in-progress", "blocked")`;
  - `Model.themes: list[Item]`, `Model.releases: list[Item]`,
    `Model.records(kind: str) -> list`, `Model.theme(key) -> Item | None`,
    `Model.release(key) -> Item | None`.
- Test helpers in `tests/test_planning.py`, used by Tasks 2–5: `THEMES`, `RELEASES`,
  `theme(n, title, status="active", body=...)`,
  `release(n, version, status="planned", extra="", body=...)`,
  `it(n, title, status="open", extra="")`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_planning.py`:

```python
"""Themes and releases (B18): planning levels above the backlog."""
import pmdocs
from helpers import REPO, commit_all, has, write
from test_model import backlog_text, model

THEMES = "---\ntitle: Themes\n---\n\n# Themes\n"
RELEASES = "---\ntitle: Releases\n---\n\n# Releases\n"


def theme(n, title, status="active", body="What it is for."):
    return f"\n## T{n:02d}. {title}\nStatus: {status} · Added: 2026-10-11\n\n{body}\n"


def release(n, version, status="planned", extra="", body="What it is for."):
    return f"\n## R{n:02d}. {version}\nStatus: {status} · Added: 2026-10-11{extra}\n\n{body}\n"


def it(n, title, status="open", extra=""):
    return f"## B{n:02d}. {title}\nStatus: {status} · Added: 2026-10-01{extra}"


def test_themes_and_releases_are_read_into_the_model(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board") + theme(2, "Doc roots", "done"))
    write(repo, "docs/releases.md", RELEASES + release(3, "0.9.0", extra=" · Target: 2026-10-20"))
    m = model(repo)
    assert [(t.id, t.title, t.status) for t in m.themes] == [("T01", "Board", "active"), ("T02", "Doc roots", "done")]
    r = m.release("R3")
    assert (r.title, r.status, r.fields["Target"]) == ("0.9.0", "planned", "2026-10-20")
    assert m.theme("T1").title == "Board" and m.records("R") == m.releases and m.records("T") == m.themes


def test_next_id_hands_out_theme_and_release_ids(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board") + theme(4, "Later"))
    write(repo, "docs/releases.md", RELEASES)
    commit_all(repo)
    assert pmdocs.next_ids(repo, "T") == ["T05"]
    assert pmdocs.next_ids(repo, "R", 2) == ["R01", "R02"]


def test_renumbering_a_theme_or_release_rewrites_the_items_that_cite_it(repo):
    write(repo, "docs/themes.md", THEMES + theme(2, "Board"))
    write(repo, "docs/releases.md", RELEASES + release(3, "0.9.0"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Theme: T02 · Release: R03"),
                                                it(2, "Two", extra=" · Theme: T2")))
    commit_all(repo)
    new, changed, _ = pmdocs.renumber(pmdocs.load_config(repo), "T02", "T07")
    assert new == "T07" and set(changed) == {"docs/themes.md", "docs/backlog.md"}
    text = (repo / "docs/backlog.md").read_text(encoding="utf-8")
    assert "Theme: T07 · Release: R03" in text and "Theme: T07\n" in text
    pmdocs.renumber(pmdocs.load_config(repo), "R03", "R04")
    assert "Release: R04" in (repo / "docs/backlog.md").read_text(encoding="utf-8")
    assert "## R04. 0.9.0" in (repo / "docs/releases.md").read_text(encoding="utf-8")


def test_two_worktrees_editing_different_records_merge_per_record():
    base = THEMES + theme(1, "Board")
    text, conflicted, _ = pmdocs.merge_ledger(base, base + theme(2, "Doc roots"), base + theme(3, "Planning"),
                                              "docs/themes.md")
    assert not conflicted and "## T02. Doc roots" in text and "## T03. Planning" in text
    base = RELEASES + release(1, "0.9.0")
    text, conflicted, _ = pmdocs.merge_ledger(base, base + release(2, "0.10.0"),
                                              RELEASES + release(1, "0.9.0", "shipped", " · Shipped: 2026-10-12"),
                                              "docs/releases.md")
    assert not conflicted and "## R02. 0.10.0" in text and "Shipped: 2026-10-12" in text


def test_the_two_pages_sit_after_the_roadmap_in_the_sidebar(repo):
    write(repo, "docs/themes.md", THEMES)
    write(repo, "docs/releases.md", RELEASES)
    pmdocs.build(pmdocs.load_config(repo))
    m = model(repo)
    rels = [rel for rel, _, _ in pmdocs.nav_groups(m)[0][1]]
    at = rels.index(pmdocs.ROADMAP_REL)
    assert rels[at + 1:at + 3] == ["docs/themes.md", "docs/releases.md"]
    assert not has(pmdocs.validate(m), "WARN", "no parent")


def test_the_merge_driver_covers_both_files():
    for path in (REPO / "skill/project-docs/assets/gitattributes", REPO / ".gitattributes"):
        attrs = path.read_text(encoding="utf-8")
        assert "docs/themes.md merge=pmdocs-ledger" in attrs and "docs/releases.md merge=pmdocs-ledger" in attrs
```

Append to `tests/test_merges.py`:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_planning.py tests/test_merges.py -k "theme or release or records or sidebar or merge_driver" -q --tb=line`
Expected: FAIL. Most fail with `AttributeError: 'Model' object has no attribute 'themes'`.
`next_ids` fails with "T is not B, D or G". The gitattributes test and the real merge fail
on the missing lines.

- [ ] **Step 3: Write the implementation**

(a) In `# === parsing ===`, after `GATE_STATUSES = …`:

```python
THEME_HEAD = re.compile(r"^## (T)(\d+)\. (.+?)\s*$")
RELEASE_HEAD = re.compile(r"^## (R)(\d+)\. (.+?)\s*$")
THEME_STATUSES = ("active", "done", "dropped")
RELEASE_STATUSES = ("planned", "shipped", "dropped")
```

After `CLOSED_STATUSES = ("done", "dropped")`:

```python
OPEN_STATUSES = ("open", "in-progress", "blocked")
```

In `id_key`, change `r"([BDG])0*(\d+)"` to `r"([BDGTR])0*(\d+)"`.

(b) In `# === model ===`, after `GATES_ARCHIVE_REL = …`:

```python
THEMES_REL = "docs/themes.md"                # long-lived groupings of items (B18)
RELEASES_REL = "docs/releases.md"            # the versions items are scheduled for (B18)
```

Change `TOP_ORDER` to:

```python
TOP_ORDER = ["docs/index.md", GATES_REL, ROADMAP_REL, THEMES_REL, RELEASES_REL, BACKLOG_REL,
             "docs/product.md", "docs/architecture.md", DECISIONS_REL]
```

(`nav_groups` puts the Board right after Roadmap, so the order becomes Roadmap, Board,
Themes, Releases.)

(c) At the end of the `Model` dataclass's fields, after `gates_archive: list`, add:

```python
    themes: list = field(default_factory=list)     # docs/themes.md records (B18)
    releases: list = field(default_factory=list)   # docs/releases.md records (B18)
```

and the methods:

```python
    def records(self, kind: str) -> list:
        """Every record of one ID kind, closed ones included."""
        return {"B": self.backlog + self.archive, "G": self.gates + self.gates_archive,
                "D": self.decisions, "T": self.themes, "R": self.releases}[kind]

    def theme(self, key: str):
        k = id_key(str(key))
        return next((t for t in self.themes if t.key == k), None)

    def release(self, key: str):
        k = id_key(str(key))
        return next((r for r in self.releases if r.key == k), None)
```

In `load_model`, change the `return Model(…)` to pass the new fields:

```python
    return Model(cfg, pages, specs, plans, items(BACKLOG_REL), items(ARCHIVE_REL),
                 items(DECISIONS_REL, DECISION_HEAD), inbox,
                 items(GATES_REL, GATE_HEAD), items(GATES_ARCHIVE_REL, GATE_HEAD),
                 themes=items(THEMES_REL, THEME_HEAD), releases=items(RELEASES_REL, RELEASE_HEAD))
```

(d) `LEDGER_HEADS` becomes:

```python
LEDGER_HEADS = {BACKLOG_REL: ITEM_HEAD, ARCHIVE_REL: ITEM_HEAD, GATES_REL: GATE_HEAD,
                GATES_ARCHIVE_REL: GATE_HEAD, DECISIONS_REL: DECISION_HEAD,
                THEMES_REL: THEME_HEAD, RELEASES_REL: RELEASE_HEAD}
```

`LEDGER_KINDS` and `LEDGER_RELS` become:

```python
LEDGER_KINDS = {"B": ((BACKLOG_REL, ARCHIVE_REL), ITEM_HEAD), "G": ((GATES_REL, GATES_ARCHIVE_REL), GATE_HEAD),
                "D": ((DECISIONS_REL,), DECISION_HEAD), "T": ((THEMES_REL,), THEME_HEAD),
                "R": ((RELEASES_REL,), RELEASE_HEAD)}
LEDGER_RELS = (BACKLOG_REL, ARCHIVE_REL, GATES_REL, GATES_ARCHIVE_REL, DECISIONS_REL, THEMES_REL, RELEASES_REL)
```

(e) In `next_ids`, change the docstring's "of kind B, D or G" to "of kind B, D, G, T or R",
and the error to:

```python
        raise PmdocsError(f"{kind} is not one of {', '.join(LEDGER_KINDS)}")
```

In `allocate_ids`, replace the `records = {…}[kind]` expression with
`records = model.records(kind)`.

(f) Replace `REF_FIELDS` and `REF_KEYS` with:

```python
REF_FIELDS = {"B": ("For",), "G": ("Gate", "For"), "D": ("Status",),     # field lines that cite an ID
              "T": ("Theme",), "R": ("Release",)}
REF_KEYS = {"B": ("backlog",), "G": ("gates",), "D": (), "T": (), "R": ()}  # frontmatter keys that do
```

In `renumber`, make three changes:
- Change the error to `raise PmdocsError(f"{old} is not a B, D, G, T or R ID")`.
- Replace `records = {…}[kind]` with `records = model.records(kind)`.
- Replace the meta-line loop header
  `for r in model.backlog + model.archive + model.gates + model.gates_archive + model.decisions:`
  with `for r in (rec for k in REF_FIELDS for rec in model.records(k)):`.

(g) In `_board_source`, change the tuple to
`(BACKLOG_REL, ARCHIVE_REL, GATES_REL, GATES_ARCHIVE_REL, THEMES_REL, RELEASES_REL)`.

(h) In the argument parser, change `n.add_argument("kind", choices=["B", "D", "G"])` to
`n.add_argument("kind", choices=["B", "D", "G", "T", "R"])`.

(i) In `skill/project-docs/assets/gitattributes` and this repo's `.gitattributes`, add
these lines right after `docs/decisions.md merge=pmdocs-ledger`:

```
docs/themes.md merge=pmdocs-ledger
docs/releases.md merge=pmdocs-ledger
```

In the asset, change the comment line "the backlog, gates and decisions merge record by
record" to "the backlog, gates, decisions, themes and releases merge record by record".

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_planning.py tests/test_merges.py tests/test_renumber.py tests/test_workspace.py tests/test_merge_ledger.py -q`
Expected: all pass.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool scripts skill .gitattributes tests
git commit -m "feat(planning): themes and releases as ledgers: IDs, merging, renumbering, sidebar (B18)"
```

---

### Task 2: `new-item --theme --release`

**Files:**
- Modify: `tool/pmdocs.py` (`new_item`, `cmd_new_item`, the `new-item` parser)
- Test: `tests/test_planning.py` (append)

**Interfaces:**
- Consumes: `Model.theme`, `Model.release`, `THEMES_REL` and `RELEASES_REL` (Task 1).
- Produces: `new_item(cfg, title, today=None, theme=None, release=None) -> str`.

- [ ] **Step 1: Write the failing test**

```python
def test_new_item_sets_theme_and_release(repo):
    write(repo, "docs/backlog.md", backlog_text(it(1, "One")))
    write(repo, "docs/themes.md", THEMES + theme(2, "Board"))
    write(repo, "docs/releases.md", RELEASES + release(3, "0.9.0"))
    commit_all(repo)
    cfg = pmdocs.load_config(repo)
    ident = pmdocs.new_item(cfg, "Two", today="2026-10-11", theme="T2", release="R03")
    assert f"## {ident}. Two\nStatus: open · Added: 2026-10-11 · Theme: T02 · Release: R03\n" in (
        repo / "docs/backlog.md").read_text(encoding="utf-8")
    import pytest
    with pytest.raises(pmdocs.PmdocsError, match="T09 is not in docs/themes.md"):
        pmdocs.new_item(cfg, "Three", theme="T09")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_planning.py -k new_item -q --tb=line`
Expected: FAIL with `TypeError: new_item() got an unexpected keyword argument 'theme'`

- [ ] **Step 3: Write the implementation**

Replace `new_item` and `cmd_new_item` with:

```python
def new_item(cfg: Config, title: str, today: str | None = None, theme: str | None = None,
             release: str | None = None) -> str:
    """Settled in G01: allocate the next B-ID (next_ids) and append the item skeleton to the
    end of docs/backlog.md in one step; `theme` and `release` set its Theme:/Release: (B18).
    Returns the ID."""
    title = " ".join(title.split())
    if not title:
        raise PmdocsError("the item needs a title")
    path = cfg.root / BACKLOG_REL
    if not path.is_file():
        raise PmdocsError(f"{BACKLOG_REL} does not exist")
    extra = ""
    if theme or release:
        model = load_model(cfg)
        for name, ref, rel, find in (("Theme", theme, THEMES_REL, model.theme),
                                     ("Release", release, RELEASES_REL, model.release)):
            if ref:
                rec = find(ref)
                if rec is None:
                    raise PmdocsError(f"{ref} is not in {rel}")
                extra += f" · {name}: {rec.id}"
    ident = allocate_ids(cfg, "B")[0]
    text = read_text(path).rstrip("\n")
    write_text(path, f"{text}\n\n## {ident}. {title}\nStatus: open · Added: {today or date.today().isoformat()}{extra}\n")
    return ident


def cmd_new_item(args) -> int:
    print(new_item(load_config(default_root()), args.title, theme=args.theme, release=args.release))
    return 0
```

In the parser, after `ni.add_argument("title")`:

```python
    ni.add_argument("--theme", help="set Theme: to this theme (B18)")
    ni.add_argument("--release", help="set Release: to this release (B18)")
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `uv run pytest tests/test_planning.py tests/test_claim.py -q`
Expected: all pass.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool scripts skill tests
git commit -m "feat(planning): new-item --theme and --release (B18)"
```

---

### Task 3: `check` rules

**Files:**
- Modify: `tool/pmdocs.py` (`validate`)
- Test: `tests/test_planning.py` (append)

**Interfaces:**
- Consumes: `Model.themes`, `Model.releases`, `THEME_STATUSES`, `RELEASE_STATUSES` and
  `OPEN_STATUSES` (Task 1).
- Produces: `validate(model, today: str | None = None)`. `today` defaults to
  `date.today().isoformat()`, and only the `Target:` INFO uses it.

- [ ] **Step 1: Write the failing tests**

```python
def findings(repo, today="2026-10-25"):
    return pmdocs.validate(model(repo), today=today)


def test_a_field_needs_its_file_and_a_known_id(repo):
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Theme: T01 · Release: R01")))
    f = findings(repo)
    assert has(f, "ERROR", "B01 has Theme: T01, but docs/themes.md does not exist")
    assert has(f, "ERROR", "B01 has Release: R01, but docs/releases.md does not exist")
    write(repo, "docs/themes.md", THEMES + theme(2, "Board"))
    write(repo, "docs/releases.md", RELEASES + release(2, "0.9.0"))
    f = findings(repo)
    assert has(f, "ERROR", "B01 theme T01 does not exist") and has(f, "ERROR", "B01 release R01 does not exist")
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Theme: T2 · Release: R2")))  # no zero
    f = findings(repo)
    assert not [x for x in f if x.level == "ERROR"]


def test_statuses_dates_and_duplicates_are_checked(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board", "paused") + theme(1, "Again"))
    write(repo, "docs/releases.md", RELEASES + release(1, "0.9.0", "released") + release(2, "0.8.0", "shipped"))
    f = findings(repo)
    assert has(f, "ERROR", "T01 status 'paused' is not one of active, done, dropped")
    assert has(f, "ERROR", "T01 duplicates")
    assert has(f, "ERROR", "R01 status 'released' is not one of planned, shipped, dropped")
    assert has(f, "ERROR", "R02 is shipped and needs 'Shipped: YYYY-MM-DD'")


def test_closed_levels_with_unfinished_items_are_warned(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board", "done") + theme(2, "Empty"))
    write(repo, "docs/releases.md", RELEASES + release(1, "0.8.0", "shipped", " · Shipped: 2026-10-11")
          + release(2, "0.9.0", "dropped") + release(3, "0.10.0", extra=" · Target: 2026-10-20"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Theme: T01 · Release: R01"),
                                                it(2, "Two", extra=" · Release: R02")))
    write(repo, "docs/backlog-archive.md", backlog_text(
        it(3, "Three", "done", " · Theme: T01 · Release: R01 · Closed: 2026-10-10"), title="Backlog archive"))
    f = findings(repo)
    assert has(f, "WARN", "T01 is done but still has unfinished items: B01")
    assert has(f, "WARN", "R01 (0.8.0) is shipped but still has unfinished items: B01")
    assert has(f, "WARN", "B02 is scheduled for R02 (0.9.0), which was dropped")
    assert has(f, "INFO", "T02 has no items")
    assert has(f, "INFO", "R03 (0.10.0) is past its target 2026-10-20")
    assert not has(findings(repo, today="2026-10-19"), "INFO", "past its target")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_planning.py -k "needs_its_file or statuses_dates or unfinished" -q --tb=line`
Expected: FAIL with `TypeError: validate() got an unexpected keyword argument 'today'`.

- [ ] **Step 3: Write the implementation**

Change the signature to `def validate(model: Model, today: str | None = None) -> list:`,
and below the `warn` helper add:

```python
    def info(where, msg):
        out.append(Finding("INFO", where, msg))
```

Right after the decisions block (the loop ending with `… which does not exist")` for
`superseded by`), add:

```python
    # Themes and releases (B18)
    today = today or date.today().isoformat()
    items = model.backlog + model.archive
    for recs, statuses, seen in ((model.themes, THEME_STATUSES, {}), (model.releases, RELEASE_STATUSES, {})):
        for r in recs:
            where = check_dup(r, seen)
            if r.status not in statuses:
                err(where, f"{r.id} status {r.fields.get('Status')!r} is not one of {', '.join(statuses)}")
    for r in model.releases:
        if r.status == "shipped" and not ISO_DATE.match(r.fields.get("Shipped", "")):
            err(f"{r.file}:{r.start + 1}", f"{r.id} is shipped and needs 'Shipped: YYYY-MM-DD'")
    for i in items:
        where = f"{i.file}:{i.start + 1}"
        for name, rel, find, noun in (("Theme", THEMES_REL, model.theme, "theme"),
                                      ("Release", RELEASES_REL, model.release, "release")):
            ref = i.fields.get(name)
            if not ref:
                continue
            if rel not in model.pages:
                err(where, f"{i.id} has {name}: {ref}, but {rel} does not exist")
            elif find(ref) is None:
                err(where, f"{i.id} {noun} {ref} does not exist")
        r = model.release(i.fields.get("Release", ""))
        if r is not None and r.status == "dropped" and i.status != "dropped":
            warn(where, f"{i.id} is scheduled for {r.id} ({r.title}), which was dropped; "
                        "move it to another release or unschedule it")
    for t in model.themes:
        members = [i for i in items if id_key(i.fields.get("Theme", "")) == t.key]
        left = [i.id for i in members if i.status in OPEN_STATUSES]
        if t.status == "done" and left:
            warn(f"{t.file}:{t.start + 1}", f"{t.id} is done but still has unfinished items: {', '.join(left)}")
        if t.status == "active" and not members:
            info(f"{t.file}:{t.start + 1}", f"{t.id} has no items")
    for r in model.releases:
        left = [i.id for i in items if id_key(i.fields.get("Release", "")) == r.key and i.status in OPEN_STATUSES]
        if r.status == "shipped" and left:
            warn(f"{r.file}:{r.start + 1}", f"{r.id} ({r.title}) is shipped but still has unfinished items: "
                                            f"{', '.join(left)}; move them to a later release or unschedule them")
        target = r.fields.get("Target", "")
        if r.status == "planned" and ISO_DATE.match(target) and target < today:
            info(f"{r.file}:{r.start + 1}", f"{r.id} ({r.title}) is past its target {target}")
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_planning.py tests/test_check.py tests/test_model.py tests/test_gates.py -q`
Expected: all pass.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool scripts skill tests
git commit -m "feat(planning): check rules for themes and releases (B18)"
```

---

### Task 4: The roadmap

**Files:**
- Modify: `tool/pmdocs.py` (`render_roadmap`, plus new helpers just above it)
- Test: `tests/test_planning.py` (append)

**Interfaces:**
- Consumes: `Model.themes`, `releases`, `theme`, `release` and `OPEN_STATUSES` (Task 1),
  and `claim_text` (existing, in `# === workspace ===`).
- Produces: `render_roadmap(model)`, unchanged in signature.

- [ ] **Step 1: Write the failing tests**

```python
SPEC_X = "docs/superpowers/specs/2026-09-01-x-design.md"
SPEC_Y = "docs/superpowers/specs/2026-09-05-y-design.md"


def planned(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board", body="The live board.") + theme(2, "Doc roots")
          + theme(3, "Old", "done"))
    write(repo, "docs/releases.md", RELEASES + release(1, "0.8.0", "shipped", " · Shipped: 2026-10-11")
          + release(2, "0.9.0", extra=" · Target: 2026-10-20") + release(3, "0.10.0"))
    write(repo, "docs/backlog.md", backlog_text(
        it(1, "One", extra=" · Theme: T01 · Release: R02"),
        it(2, "Two", "in-progress", " · Owner: a · Theme: T01 · Release: R02"),
        it(3, "Three", extra=" · Release: R02"),
        it(4, "Four", extra=" · Theme: T02"),
        it(5, "Five", "dropped", " · Theme: T01 · Release: R02")))
    write(repo, "docs/backlog-archive.md", backlog_text(
        it(6, "Six", "done", " · Theme: T01 · Release: R02 · Closed: 2026-10-10"),
        it(7, "Seven", "done", " · Release: R01 · Closed: 2026-10-09"), title="Backlog archive"))
    write(repo, "docs/gates.md", "---\ntitle: Waiting on you\n---\n\n# Waiting on you\n\n"
          "## G01. Ship it?\nStatus: waiting · Asked: 2026-10-10 · For: B01\n")
    write(repo, SPEC_X, "---\ntitle: X\nstatus: approved\ncreated: 2026-09-01\nbacklog: [B01]\n---\n\n# X\n")
    write(repo, SPEC_Y, "---\ntitle: Y\nstatus: draft\ncreated: 2026-09-05\n---\n\n# Y\n")
    return pmdocs.render_roadmap(model(repo))


def test_the_roadmap_leads_with_releases_grouped_by_theme(repo):
    text = planned(repo)
    block = text[text.index("### [0.9.0 (R02)]"):text.index("### [0.10.0 (R03)]")]
    assert block.startswith("### [0.9.0 (R02)](releases.md#r02-090) — target 2026-10-20 — 1 of 4 done")
    assert block.index("[Board (T01)](themes.md#t01-board):") < block.index("**B01**") < block.index("Unthemed:")
    assert block.index("Unthemed:") < block.index("**B03**")
    assert "- **B02** [Two](backlog.md#b02-two) — in-progress, owner: a" in block
    assert "- **B06** [Six](backlog-archive.md#b06-six) — done" in block
    assert "**B05**" not in block                                    # dropped
    assert "Waiting on you:\n\n- **G01** [Ship it?](gates.md#g01-ship-it)" in block
    assert "### [0.10.0 (R03)](releases.md#r03-0100) — no target — 0 of 0 done\n\nNothing scheduled yet." in text
    unscheduled = text[text.index("### Unscheduled"):text.index("### Shipped")]
    assert "[Doc roots (T02)](themes.md#t02-doc-roots):" in unscheduled and "**B04**" in unscheduled
    assert "- [0.8.0 (R01)](releases.md#r01-080) — shipped 2026-10-11 — 1 item" in text
    assert "## Initiatives" not in text and "### In progress" not in text
    assert "Closed items: 2 in [the archive](backlog-archive.md)." in text


def test_the_themes_section_shows_progress_open_items_and_specs(repo):
    text = planned(repo)
    themes = text[text.index("## Themes"):text.index("Closed items:")]
    assert "### [Board (T01)](themes.md#t01-board) — 1 of 3 done\n\nThe live board." in themes
    assert "- **B01** [One](backlog.md#b01-one) — open · 0.9.0" in themes
    assert "- [X](superpowers/specs/2026-09-01-x-design.md) — approved" in themes
    assert "- **B04** [Four](backlog.md#b04-four) — open · unscheduled" in themes
    unthemed = themes[themes.index("### Unthemed specs"):]
    assert "[Y](superpowers/specs/2026-09-05-y-design.md) — draft" in unthemed and "[X]" not in unthemed
    assert "- [Old (T03)](themes.md#t03-old) — 0 items" in themes
    assert text.index("## Releases") < text.index("## Themes")


def test_releases_only_keeps_the_specs_table(repo):
    write(repo, "docs/releases.md", RELEASES + release(1, "0.9.0"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Release: R01"), it(2, "Two")))
    text = pmdocs.render_roadmap(model(repo))
    assert "- **B01** [One](backlog.md#b01-one) — open" in text and "Unthemed:" not in text
    assert "### Unscheduled\n\n- **B02**" in text
    assert "## Initiatives" in text and "## Themes" not in text


def test_themes_only_lists_the_loose_open_work(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Theme: T01"), it(2, "Two")))
    text = pmdocs.render_roadmap(model(repo))
    assert "### Open work\n\n- **B02** [Two](backlog.md#b02-two) — open" in text
    assert "## Releases" not in text and "- **B01** [One](backlog.md#b01-one) — open\n" in text


def test_empty_files_leave_the_roadmap_byte_for_byte_unchanged(repo):
    write(repo, "docs/backlog.md", backlog_text(it(1, "One"), it(2, "Two", "in-progress")))
    before = pmdocs.render_roadmap(model(repo))
    write(repo, "docs/themes.md", THEMES)
    write(repo, "docs/releases.md", RELEASES)
    assert pmdocs.render_roadmap(model(repo)) == before
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_planning.py -k "roadmap or releases_only or themes_only or empty_files" -q --tb=line`
Expected: FAIL: no `### [0.9.0 (R02)]` and no `## Themes` in the text. The empty-files
test passes already, which is right: it guards the switch you're about to add.

- [ ] **Step 3: Write the implementation**

Replace `render_roadmap` (from `def render_roadmap` through its `return "\n".join(out)`)
with the following. The header, Waiting on you, closed-items, inbox, drift and limits
lines are the 0.8 code unchanged. `_initiatives` and `_backlog_by_status` are the 0.8
Initiatives and Backlog code, moved.

```python
def _plans_by_spec(model: Model) -> dict:
    out = {}
    for rel, p in sorted(model.plans.items()):
        if p.meta and p.meta.get("spec"):
            out.setdefault(docs_ref(p.meta["spec"]), []).append((rel, p))
    return out


def _initiatives(model: Model, plans_by_spec: dict) -> list:
    out = ["## Initiatives", ""]
    if model.specs:
        out += ["| Spec | Status | Plans | Backlog |", "|---|---|---|---|"]
        for rel, s in sorted(model.specs.items(), reverse=True):
            meta = s.meta or {}
            plans = ", ".join(f"{_link(r, (p.meta or {}).get('title', r))} ({(p.meta or {}).get('status', '?')})"
                              for r, p in plans_by_spec.get(rel, [])) or "—"
            backlog = ", ".join(str(b) for b in as_list(meta.get("backlog"))) or "—"
            out.append(f"| {_link(rel, meta.get('title', rel))} | {meta.get('status', '?')} | {plans} | {backlog} |")
    else:
        out.append("No specs yet.")
    return out + [""]


def _backlog_by_status(model: Model) -> list:
    out = ["## Backlog", ""]
    any_open = False
    for heading, status in (("In progress", "in-progress"), ("Blocked", "blocked"), ("Open", "open")):
        items = [it for it in model.backlog if it.status == status]
        if not items:
            continue
        any_open = True
        out += [f"### {heading}", ""]
        for it in items:
            spec = f" — {_link(docs_ref(it.fields['Spec']), 'spec')}" if it.fields.get("Spec") else ""
            out.append(f"- **{it.id}** {_link(BACKLOG_REL, it.title, slugify(f'{it.id}. {it.title}'))}{spec}")
        out.append("")
    if not any_open:
        out += ["Nothing open.", ""]
    return out


def _record_link(rel: str, rec) -> str:
    return _link(rel, f"{rec.title} ({rec.id})", slugify(f"{rec.id}. {rec.title}"))


def _members(model: Model, name: str, key: str) -> list:
    """The items (backlog and archive) whose `name` field cites `key`, dropped ones left out."""
    return [it for it in model.backlog + model.archive
            if id_key(it.fields.get(name, "")) == key and it.status != "dropped"]


def _progress(items: list) -> str:
    return f"{sum(it.status == 'done' for it in items)} of {len(items)} done"


def _item_line(model: Model, it, with_release: bool = False) -> str:
    rel = ARCHIVE_REL if it.file == ARCHIVE_REL else BACKLOG_REL
    line = f"- **{it.id}** {_link(rel, it.title, slugify(f'{it.id}. {it.title}'))} — {claim_text(it)}"
    if with_release and model.releases:
        r = model.release(it.fields.get("Release", ""))
        line += f" · {_md_text(r.title)}" if r else " · unscheduled"
    return line


def _by_theme(model: Model, items: list) -> list:
    """Item lines grouped by theme (themes.md order, then Unthemed); flat without themes."""
    if not model.themes:
        return [_item_line(model, it) for it in items] + [""]
    out = []
    groups = [(t, [it for it in items if id_key(it.fields.get("Theme", "")) == t.key]) for t in model.themes]
    groups.append((None, [it for it in items if model.theme(it.fields.get("Theme", "")) is None]))
    for t, its in groups:
        if its:
            out += [f"{_record_link(THEMES_REL, t) if t else 'Unthemed'}:", ""]
            out += [_item_line(model, it) for it in its] + [""]
    return out


def _goal(model: Model, rec) -> str:
    """The first paragraph below a record's field line."""
    lines = model.pages[rec.file].text.split("\n")
    para = []
    for line in lines[(rec.meta_line if rec.meta_line is not None else rec.start) + 1:rec.end]:
        if line.strip():
            para.append(line.strip())
        elif para:
            break
    return " ".join(para)


def _spec_line(model: Model, rel: str, plans_by_spec: dict) -> str:
    meta = model.specs[rel].meta or {}
    plans = ", ".join(f"{_link(r, (p.meta or {}).get('title', r))} ({(p.meta or {}).get('status', '?')})"
                      for r, p in plans_by_spec.get(rel, []))
    return f"- {_link(rel, meta.get('title', rel))} — {meta.get('status', '?')}" + (f"; plans: {plans}" if plans else "")


def _roadmap_planned(model: Model, plans_by_spec: dict) -> list:
    """Spec "The roadmap": releases (by theme), then themes; replaces Initiatives/Backlog."""
    out = []
    if model.releases:
        out += ["## Releases", ""]
        for r in model.releases:
            if r.status != "planned":
                continue
            items = _members(model, "Release", r.key)
            target = r.fields.get("Target")
            out += [f"### {_record_link(RELEASES_REL, r)} — {'target ' + target if target else 'no target'}"
                    f" — {_progress(items)}", ""]
            out += _by_theme(model, items) if items else ["Nothing scheduled yet.", ""]
            keys = {it.key for it in items}
            waiting = [g for g in model.gates if g.status == "waiting"
                       and any(id_key(ref) in keys for ref in re.findall(r"B\d+", g.fields.get("For", "")))]
            if waiting:
                out += ["Waiting on you:", ""]
                out += [f"- **{g.id}** {_link(GATES_REL, g.title, slugify(f'{g.id}. {g.title}'))}" for g in waiting]
                out.append("")
        loose = [it for it in model.backlog if it.status in OPEN_STATUSES and not it.fields.get("Release")]
        if loose:
            out += ["### Unscheduled", ""] + _by_theme(model, loose)
        shipped = sorted((r for r in model.releases if r.status == "shipped"),
                         key=lambda r: r.fields.get("Shipped", ""), reverse=True)
        if shipped:
            out += ["### Shipped", ""]
            for r in shipped:
                n = len(_members(model, "Release", r.key))
                out.append(f"- {_record_link(RELEASES_REL, r)} — shipped {r.fields.get('Shipped', '?')}"
                           f" — {n} item{'s' if n != 1 else ''}")
            out.append("")
    if not model.themes:
        return out + _initiatives(model, plans_by_spec)
    out += ["## Themes", ""]
    themed = set()
    for t in model.themes:
        items = _members(model, "Theme", t.key)
        keys = {it.key for it in items}
        specs = [rel for rel, s in sorted(model.specs.items(), reverse=True)
                 if any(id_key(str(b)) in keys for b in as_list((s.meta or {}).get("backlog")))]
        themed.update(specs)
        if t.status != "active":
            continue
        out += [f"### {_record_link(THEMES_REL, t)} — {_progress(items)}", ""]
        goal = _goal(model, t)
        if goal:
            out += [goal, ""]
        open_items = [it for it in items if it.status in OPEN_STATUSES]
        if open_items:
            out += [_item_line(model, it, with_release=True) for it in open_items] + [""]
        if specs:
            out += ["Specs:", ""] + [_spec_line(model, rel, plans_by_spec) for rel in specs] + [""]
    rest = [rel for rel in sorted(model.specs, reverse=True) if rel not in themed]
    if rest:
        out += ["### Unthemed specs", ""] + [_spec_line(model, rel, plans_by_spec) for rel in rest] + [""]
    if not model.releases:
        loose = [it for it in model.backlog if it.status in OPEN_STATUSES and model.theme(it.fields.get("Theme", "")) is None]
        if loose:
            out += ["### Open work", ""] + [_item_line(model, it) for it in loose] + [""]
    done = [t for t in model.themes if t.status == "done"]
    if done:
        out += ["### Done themes", ""]
        for t in done:
            n = len(_members(model, "Theme", t.key))
            out.append(f"- {_record_link(THEMES_REL, t)} — {n} item{'s' if n != 1 else ''}")
        out.append("")
    return out


def render_roadmap(model: Model) -> str:
    out = ["---", "title: Roadmap", "summary: Generated from gates, specs, plans, the backlog and the inbox.",
           "order: 5", "---", "", GENERATED_BANNER, "", "# Roadmap", "", "## Waiting on you", ""]
    waiting = [g for g in model.gates if g.status == "waiting"]
    for g in waiting:
        details = [f"{k.lower()}: {g.fields[k]}" for k in ("Needs", "For") if g.fields.get(k)]
        details.append(f"asked {g.fields.get('Asked', '?')}")
        out.append(f"- **{g.id}** {_link(GATES_REL, g.title, slugify(f'{g.id}. {g.title}'))} — "
                   + " · ".join(details))
    out += [""] if waiting else ["Nothing is waiting on you.", ""]
    plans_by_spec = _plans_by_spec(model)
    if model.themes or model.releases:   # B18: only once either level has records
        out += _roadmap_planned(model, plans_by_spec)
    else:
        out += _initiatives(model, plans_by_spec) + _backlog_by_status(model)
    if model.archive:
        out += [f"Closed items: {len(model.archive)} in {_link(ARCHIVE_REL, 'the archive')}.", ""]
    else:
        out += ["Closed items: none yet.", ""]
    out += ["## Inbox", "",
            f"{model.inbox} item(s) in `TODO.md` awaiting triage." if model.inbox else "Empty.", ""]
    out += ["## Drift", ""]
    out += [f"- `{f.where}`: {f.msg}" for f in drift_static(model)] or ["No drift detected."]
    out += ["", "## What this cannot tell you", "",
            "- Whether a `shipped` spec delivered everything it claims.",
            "- Work that was never written down in a spec, the backlog or `TODO.md`.",
            "- Whether a page is accurate — only whether it changed alongside the code it covers.", ""]
    return "\n".join(out)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_planning.py tests/test_roadmap.py tests/test_gates.py -q`
Expected: all pass. The 0.8 roadmap tests prove the flat layout is unchanged.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool scripts skill tests
git commit -m "feat(planning): the roadmap leads with releases by theme, then themes (B18)"
```

---

### Task 5: `status --theme --release`

**Files:**
- Modify: `tool/pmdocs.py` (`format_status`, `cmd_status`, the `status` parser)
- Test: `tests/test_status.py` (append)

**Interfaces:**
- Produces: `format_status(ws, theme=None, release=None) -> str`.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_status.py`. It already imports `pmdocs`, `run_cli` and `write`, and
`HEAD`, `item` and `ws` from `test_workspace`.

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_status.py -k filters -q --tb=line`
Expected: FAIL with `TypeError: format_status() got an unexpected keyword argument 'theme'`.

- [ ] **Step 3: Write the implementation**

Replace `format_status` and `cmd_status` with:

```python
def _matches(it, theme, release) -> bool:
    return ((theme is None or id_key(it.fields.get("Theme", "")) == id_key(theme))
            and (release is None or id_key(it.fields.get("Release", "")) == id_key(release)))


def format_status(ws: Workspace, theme: str | None = None, release: str | None = None) -> str:
    filtering = theme is not None or release is not None
    lines = []
    if filtering:
        lines.append("Filtered: " + ", ".join(f"{n} {v}" for n, v in (("theme", theme), ("release", release)) if v))
    for p in ws.places:
        active = [it for it in p.active if _matches(it, theme, release)]
        new = [it for it in p.new if _matches(it, theme, release)]
        gates = p.gates
        if filtering:  # a gate stays when one of the items it is for matches
            keys = {it.key for rel in (BACKLOG_REL, ARCHIVE_REL) for it in p.snap.items(rel, ITEM_HEAD)
                    if _matches(it, theme, release)}
            gates = [g for g in p.gates if any(id_key(r) in keys for r in re.findall(r"B\d+", g.fields.get("For", "")))]
        lines.append(p.snap.label + (" — this worktree" if p.snap.current else ""))
        lines += [f"  {it.id} {it.title} ({claim_text(it)})" for it in active]
        lines += [f"  new: {it.id} {it.title}" for it in new]
        lines += [f"  waiting: {g.id} {g.title}" for g in gates]
        if not (active or new or gates):
            lines.append("  nothing in flight")
    if ws.conflicts:
        lines.append("Conflicts:")
        lines += [f"  - {c}" for c in ws.conflicts]
    return "\n".join(lines)


def cmd_status(args) -> int:
    print(format_status(workspace_state(default_root()), args.theme, args.release))
    return 0
```

In the parser, replace
`sub.add_parser("status", help="claims, new items and waiting gates in every worktree and branch")`
with:

```python
    st = sub.add_parser("status", help="claims, new items and waiting gates in every worktree and branch")
    st.add_argument("--theme", help="only items with this Theme: (B18)")
    st.add_argument("--release", help="only items with this Release: (B18)")
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_status.py tests/test_workspace.py tests/test_agent_hooks.py -q`
Expected: all pass. The unfiltered output is unchanged.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool scripts skill tests
git commit -m "feat(planning): status --theme and --release (B18)"
```

---

### Task 6: Board tags and filters

**Files:**
- Modify: `tool/pmdocs.py`:
  - `Card` and `Board`;
  - `_card` and `board_cards`;
  - `render_board`;
  - `BOARD_JS` and `BOARD_CSS`.
- Test: `tests/test_board.py` (append)

**Interfaces:**
- Consumes: `THEMES_REL`, `RELEASES_REL`, `THEME_HEAD` and `RELEASE_HEAD` (Task 1). The
  snapshots now read both files, because `LEDGER_RELS` includes them.
- Produces:
  - `Card.theme` and `Card.release` (`str | None`, raw field values);
  - `Board.themes` and `Board.releases` (`dict`, key such as `"T1"` to title).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_board.py`:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_board.py -k "theme_and_release or only_the_filters" -q --tb=line`
Expected: FAIL with `AttributeError: 'Board' object has no attribute 'themes'`.

- [ ] **Step 3: Write the implementation**

(a) Add two fields at the end of `Card`, after `sort: tuple = ()`:

```python
    theme: str | None = None    # the winning copy's Theme: (B18)
    release: str | None = None  # the winning copy's Release: (B18)
```

In `_card`, add `theme=it.fields.get("Theme"), release=it.fields.get("Release")` to the
`Card(…)` call, after `sort=(…)`.

(b) Add two fields at the end of `Board`:

```python
    themes: dict = field(default_factory=dict)     # theme key -> title (B18)
    releases: dict = field(default_factory=dict)   # release key -> version (B18)
```

(c) In `board_cards`, replace the final `return Board(…)` with:

```python
    def titles(rel, head):  # the default branch's place first, else the first place with the file
        for s, _ in places:
            if rel in s.texts:
                return {r.key: r.title for r in s.items(rel, head)}
        return {}

    return Board(columns, more, conflicts, [label for _, label in places], skipped, gate_cols, more_answered,
                 titles(THEMES_REL, THEME_HEAD), titles(RELEASES_REL, RELEASE_HEAD))
```

(d) In `render_board`, right after `esc, seen = html.escape, {}`, add:

```python
    levels = bool(board.themes or board.releases)   # B18: tags and filters only when used
```

In `card_html`, after the `if c.conflict:` tag block, add:

```python
        th, rl = id_key(c.theme or ""), id_key(c.release or "")
        if th in board.themes:
            tags.append(f'<span class="tag theme">{esc(board.themes[th])}</span>')
        if rl in board.releases:
            tags.append(f'<span class="tag release">{esc(board.releases[rl])}</span>')
        data = (f' data-key="{esc(c.key)}" data-theme="{esc(th if th in board.themes else "none")}"'
                f' data-release="{esc(rl if rl in board.releases else "none")}"') if levels else ""
```

Change the work card's opening tag from
`f'<details class="{cls}" id="{esc(work_dom[id(c)])}"><summary>…'` to
`f'<details class="{cls}" id="{esc(work_dom[id(c)])}"{data}><summary>…'`.

In `gate_html`, before its `return`, add:

```python
        fors = " ".join(dict.fromkeys(id_key(m) for m in re.findall(r"\bB\d+\b", g.for_ or "")))
        data = f' data-for="{esc(fors)}"' if levels else ""
```

Change the gate card's opening tag to `f'<details class="{cls}" id="{esc(gate_dom[id(g)])}"{data}><summary>…'`.

After `tabs = (…)` is built, add:

```python
    def select(name, label, records):
        opts = "".join(f'<option value="{esc(k)}">{esc(t)}</option>' for k, t in records.items())
        return (f'<label>{label} <select id="f-{name}"><option value="">All</option>'
                f'<option value="none">None</option>{opts}</select></label>')

    if levels:
        parts = ([select("theme", "Theme", board.themes)] if board.themes else []) + (
            [select("release", "Release", board.releases)] if board.releases else [])
        tabs += f'\n<p class="filters" id="filters" hidden>{" ".join(parts)}</p>'
```

(e) In `BOARD_JS`:
- Add `theme:ft?ft.value:"",release:fr?fr.value:""` to the object `save` writes, after
  `tab:tab`.
- Insert this block right before the `function label()` line:

```javascript
  var ft=document.getElementById("f-theme"), fr=document.getElementById("f-release"), fl=document.getElementById("filters");
  function filt(){
    var t=ft?ft.value:"", r=fr?fr.value:"", shown={};
    [].forEach.call(document.querySelectorAll("details.card[data-key]"),function(d){
      var ok=(!t||d.getAttribute("data-theme")===t)&&(!r||d.getAttribute("data-release")===r);
      d.hidden=!ok;if(ok)shown[d.getAttribute("data-key")]=1});
    [].forEach.call(document.querySelectorAll("details.gate[data-for]"),function(g){
      var f=g.getAttribute("data-for").split(" ").filter(Boolean);
      g.hidden=!!(t||r)&&f.length>0&&!f.some(function(k){return shown[k]})});
  }
  if(fl){fl.hidden=false;
    if(ft){ft.value=s.theme||"";ft.onchange=function(){filt();save()}}
    if(fr){fr.value=s.release||"";fr.onchange=function(){filt();save()}}
    filt()}
```

(f) Append to `BOARD_CSS`, before the `@media` line:

```css
.filters{margin:.4rem 0 0;font-size:.9rem}
.filters label{margin-right:1rem}
.card .tag.theme,.card .tag.release{border:1px solid var(--line);border-radius:999px;padding:0 .4rem}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_board.py -q`
Expected: all pass. The 0.8 board tests prove the page is unchanged without levels.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool scripts skill tests
git commit -m "feat(planning): board cards show theme and release; Theme and Release filters (B18)"
```

---

### Task 7: Templates, guidance, docs, version

**Files:**
- Create: `skill/project-docs/assets/templates/themes.md`,
  `skill/project-docs/assets/templates/releases.md`
- Modify:
  - `skill/project-docs/references/convention.md`;
  - `skill/project-docs/SKILL.md`;
  - `skill/project-docs/assets/claude-md-snippet.md` and this repo's `CLAUDE.md` (its
    duties section);
  - `docs/architecture.md`, `docs/product.md`, `docs/decisions.md` (D17);
  - `tool/pmdocs.py` (`VERSION`).
- Test: `tests/test_skill_package.py`

**Interfaces:**
- Consumes everything above. Produces no code.

- [ ] **Step 1: Write the failing tests**

In `tests/test_skill_package.py`:
- In `test_templates_pass_check`, add `"themes.md", "releases.md"` to the tuple of
  template names.
- Rename `test_version_is_0_8` to `test_version_is_0_9`, asserting `"0.9.0"`.
- Append:

```python
def test_skill_teaches_themes_and_releases():
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    snippet = (SKILL / "assets" / "claude-md-snippet.md").read_text(encoding="utf-8")
    releases = (TEMPLATES / "releases.md").read_text(encoding="utf-8")
    assert "## Themes" in convention and "## Releases" in convention and "### Versioning" in convention
    assert "`themes.md`, `releases.md`" in skill and "next-id T" in skill and "Release:" in skill
    assert "Theme:" in snippet and "Release:" in snippet
    assert "pmdocs:fill" in releases and "semver" in releases
    assert "docs/themes.md merge=pmdocs-ledger" in (SKILL / "assets" / "gitattributes").read_text(encoding="utf-8")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_skill_package.py -q --tb=line`
Expected: FAIL. The templates are missing (`FileNotFoundError`), the version is 0.8.0,
and the guidance is absent.

- [ ] **Step 3: Write the templates, guidance and docs**

`skill/project-docs/assets/templates/themes.md`:

```markdown
---
title: Themes
summary: Long-lived groupings of backlog items — what each arc is for and how far along it is.
order: 6
---

# Themes

Each theme is `## Tnn. Title`, a field line, then a sentence or two: what the theme is
for, and what "done" looks like.

    ## T01. Formula help
    Status: active · Added: YYYY-MM-DD

Statuses: active, done, dropped. Get a new ID with `uv run scripts/pmdocs.py next-id T`.
A backlog item joins a theme with `Theme: T01` on its field line (one theme per item).
Closed themes stay in this file; the roadmap shows each active theme's progress.
```

`skill/project-docs/assets/templates/releases.md`:

```markdown
---
title: Releases
summary: Versions of the project — what each holds, and when it shipped.
order: 7
---

# Releases

<!-- pmdocs:fill — the versioning scheme (semver suits most projects) and where the
version lives (pyproject.toml, package.json, a VERSION constant) -->

Each release is `## Rnn. <version>`, a field line, then a sentence or two on what it is
for.

    ## R01. 0.1.0
    Status: planned · Added: YYYY-MM-DD · Target: YYYY-MM-DD

Statuses: planned, shipped (add `Shipped: YYYY-MM-DD`), dropped. Get a new ID with
`uv run scripts/pmdocs.py next-id R`. Schedule a backlog item with `Release: R01`. If the
version changes before it ships, edit the title; the ID stays.

Versioning: a breaking change is a major bump (a minor one before 1.0), a new capability
a minor bump, a fix a patch. Bump once per release, not per change, and tag it
`v<version>`.
```

`skill/project-docs/references/convention.md`: after the "### Recording progress"
subsection (the end of "## Backlog items"), add:

```markdown
## Themes

A theme groups backlog items that belong to one arc of work ("Formula help"). It has no
dates and is not a release. Themes live in `docs/themes.md`:

    ## T02. Board
    Status: active · Added: 2026-10-11

    What the theme is for, and what "done" looks like.

- `Status`: `active | done | dropped`. Closed themes stay in the file (no archive).
- An item joins with `Theme: T02` on its field line, at most one theme per item.
  Membership is explicit.
- A spec belongs to the themes of the items in its `backlog:` list, and a plan follows
  its spec. Specs don't carry a theme.
- `check`:
  - an unknown theme, or `Theme:` without `docs/themes.md`, is an ERROR;
  - a done theme with unfinished items is a WARN;
  - an active theme with no items is an INFO.
- When a new item fits no theme, say so and offer a new one (`next-id T`).

## Releases

A release is a version of the project, `docs/releases.md`, `## Rnn. <version>`:

    ## R03. 0.9.0
    Status: planned · Added: 2026-10-11 · Target: 2026-10-20

- `Status`: `planned | shipped | dropped`. A shipped release adds `Shipped: YYYY-MM-DD`.
  `Target:` is optional. Closed releases stay in the file.
- An item is scheduled with `Release: R03`, at most one release per item. Moving work
  is an edit to that field. `new-item "Title" --theme T02 --release R03` sets both.
- Shipping is by hand for now: move or unschedule unfinished items, then set
  `Status: shipped · Shipped: <date>`.
- `check`:
  - an unknown release, `Release:` without the file, or a shipped release without
    `Shipped:` is an ERROR;
  - a shipped release with unfinished items, or an item scheduled for a dropped
    release, is a WARN;
  - a planned release past its target is an INFO.
- **The roadmap**, once either file has records:
  - **Releases:** each planned release with its items grouped by theme, then
    Unscheduled, then Shipped.
  - **Themes:** each active theme's progress, open items and specs.
- `status --theme T02 --release R03` filters, and the board has Theme and Release
  filters.

### Versioning

- Pick a scheme (semver suits most projects), and write it in the `releases.md`
  preamble with where the version lives.
- What bumps what:
  - a breaking change is a major bump (a minor one before 1.0);
  - a new capability is a minor bump;
  - a fix is a patch.
- Bump once per release, not per change. Tag `v<version>`.
- A release's title is its version. If the version changes before shipping, edit the
  title; the ID and every `Release:` stay.
```

In "## Backlog items", change the optional-fields line to
``- `Spec`, `Source`, `Gate`, `Closed`, `Theme` and `Release` are optional. Separator ` · ` (`|` also accepted).``

`skill/project-docs/SKILL.md`:
- In **init** step 4, change
  `` `gates.md`, `gates-archive.md` → `docs/`; `` to
  `` `gates.md`, `gates-archive.md`, `themes.md`, `releases.md` → `docs/`; ``.
- In **update** step 4, append:
  `Moving to 0.9.0 or later: copy \`themes.md\` and \`releases.md\` from the templates if absent (init step 3 brings their \`.gitattributes\` lines), and offer to set up themes and releases for the open backlog.`
- In **Everyday duties**, after the Backlog bullet, add:

```markdown
- Themes and releases (`docs/themes.md`, `docs/releases.md`): give new work a `Theme:`
  and, when it is planned for one, a `Release:` (`new-item "Title" --theme T02 --release
  R03`). If it fits no theme, offer a new one (`next-id T`). New releases come from
  `next-id R`. Before marking a release shipped, move or unschedule its unfinished
  items.
```


`skill/project-docs/assets/claude-md-snippet.md` and this repo's `CLAUDE.md` duties
section: after the "Work status lives in frontmatter…" bullet, add:

```markdown
- Group work with `Theme: Tnn` and schedule it with `Release: Rnn` (`docs/themes.md`,
  `docs/releases.md`); offer a new theme when an item fits none.
```

Change the "New IDs come from `uv run scripts/pmdocs.py next-id B|D|G`" bullet to
`next-id B|D|G|T|R`.

`docs/decisions.md`: append D17:

```markdown
## D17. Themes and releases keep no archive; specs take their theme from their items

**Context.** B18 adds two planning levels above the backlog. The backlog and gates each
have an archive file, and the B18 draft gave specs a `theme:` of their own.
**Decision.** `docs/themes.md` and `docs/releases.md` keep closed records in the file,
like `decisions.md`. A spec's themes and releases are those of the items in its
`backlog:` list, and a plan follows its spec.
**Why.** There are only ever a handful of themes and releases, and the closed ones are
the history these levels exist to show. A spec's own `theme:` would be a second place to
keep in sync with its items' fields, and would need a mismatch rule.
**Consequences.** A spec with no items, or whose items have no theme, is listed under
"Unthemed specs". Items are the only thing scheduled.
```

`docs/architecture.md`:
- In the code table, add a row after the board row:
  `| planning | \`THEMES_REL\`/\`RELEASES_REL\` ledgers in \`Model.themes\`/\`releases\` (\`Model.records\`), the B18 rules in \`validate\`, \`_roadmap_planned\` |`
- Add a subsection after "### Board (B13, B15)":

```markdown
### Themes and releases (B18)

Two more ledgers, `docs/themes.md` (`## Tnn.`) and `docs/releases.md` (`## Rnn. <version>`).
They are parsed with the other records into `Model.themes` and `Model.releases`;
`Model.records(kind)` returns every record of one ID kind. They join `LEDGER_HEADS` (the
per-record merge driver), `LEDGER_KINDS` (`next-id T|R`) and `LEDGER_RELS` (the
workspace snapshots, so the board sees them), and `renumber` rewrites `Theme:` and
`Release:` (`REF_FIELDS`). There are no archive files (D17).

- **Check:** `validate` holds the B18 rules: unknown IDs, fields without their file,
  statuses, `Shipped:`, closed levels with unfinished items, empty themes, and targets
  past due (`today`).
- **Roadmap:** `render_roadmap` uses `_roadmap_planned` once either file has records,
  and the 0.8 `_initiatives` and `_backlog_by_status` otherwise, byte-for-byte.
  `_roadmap_planned` lists the planned releases (items grouped by theme with
  `_by_theme`, `N of M done`, waiting gates), Unscheduled and Shipped, then the active
  themes with their goal, open items and specs (taken from items), Unthemed specs and
  Done themes. Releases without themes keep the Initiatives table.
- **Status and board:** `format_status` filters by `Theme:` and `Release:`. Board cards
  carry theme and release tags and `data-*` attributes, and `BOARD_JS` filters them.
  The tags and filters appear only when a level has records.
```

`docs/product.md`: after the "Readable progress" bullet, add:

```markdown
- **Themes and releases** (optional): group backlog items into long-lived themes and
  schedule them into releases. The roadmap then leads with what each release holds and
  how far along it is, and shows each theme's progress across releases, with versioning
  guidance for naming them.
```

`tool/pmdocs.py`: `VERSION = "0.9.0"`.

- [ ] **Step 4: Sync, run the full suite and check**

```bash
uv run scripts/sync_assets.py
uv run pytest -q
uv run scripts/pmdocs.py check
```

Expected: every test passes, and `check` prints `pmdocs: no errors or warnings`. This
repo has no `themes.md` yet, so no INFO lines appear. Run the suite in the background
(about 3 minutes) and read its tail.

- [ ] **Step 5: Commit**

```bash
git add -A tool scripts skill docs tests CLAUDE.md
git commit -m "docs: themes and releases (pmdocs 0.9.0): templates, convention, skill, D17"
```
