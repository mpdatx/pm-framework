---
title: Status line — implementation plan
status: shipped
created: 2026-11-27
spec: docs/superpowers/specs/2026-11-27-status-line-design.md
backlog: [B27]
---

# Status line Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** With `[status] line = true`, the Stop hook ends every round with the claimed (or next) backlog item and the current release's state; `pmdocs.py now` prints the same line.

**Architecture:** A `[status]` table parsed like `[board]`; a side-effect-free `status_line(root)` in the hooks section that reads `docs/backlog.md`, `docs/backlog-archive.md` and `docs/releases.md`; `hook_stop` puts it first in `systemMessage` only; a `now` command prints it.

**Tech Stack:** Python 3.11+, the single file `tool/pmdocs.py`, pytest, uv.

**Spec:** `docs/superpowers/specs/2026-11-27-status-line-design.md` (approved in G04).

## Global Constraints

- Edit `tool/pmdocs.py`, never its copies; run `uv run scripts/sync_assets.py` before running the suite (`test_assets_in_sync` fails otherwise).
- `tool/pmdocs.py` stays one file, depending only on markdown-it-py and pyyaml.
- Every commit that touches `tool/**` updates `docs/architecture.md` in the same commit; every commit that touches `skill/**` updates `docs/product.md`.
- The status line goes in `systemMessage` only, never in `additionalContext`.
- Off by default: a project without `[status] line = true` sees no change in the Stop hook.
- Titles are cut to 50 characters, ending in `…`, whitespace collapsed.
- "ready for release" always gives the done count and the dropped count only when it is not zero: `ready for release, 5 done (ship R08)`, `ready for release, 4 done, 1 dropped (ship R08)`.
- No version bump: `VERSION` is bumped when R08 ships.
- Naming: the spec's `Config.status_line: bool` is written `Config.status.line` (a `StatusConfig`), following `Config.board`; same meaning.
- Never write files containing escapes through a Bash heredoc; use Write/Edit.

## Review Focus

1. A backlog or archive that isn't UTF-8 → that file's part is dropped, the hook still sends its other parts (Task 2 `test_an_unreadable_backlog_drops_only_the_item_part`).
2. An item whose `Release:` is written `R8` when the heading is `R08` → still counted (Task 2 `test_release_ids_match_with_or_without_leading_zeros`).
3. A repository with no commits yet (unborn branch) → `default_owner` falls back to the directory name; the line still renders without raising (Task 2 `test_a_repository_without_commits_still_renders`).
4. A `status_line` exception inside the Stop hook → the hook's other parts still go out (Task 3 `test_a_failing_status_line_leaves_the_rest_of_the_stop_message`).
5. A `[status]` that isn't a table (`status = true` at top level) → ERROR, line off (Task 1 parametrize case).

---

### Task 1: The `[status]` setting

**Files:**
- Modify: `tool/pmdocs.py` (after `parse_releases`, ~line 172; `Config` ~line 204; `load_config` ~line 250 and ~271; `validate` ~line 878)
- Modify: `docs/architecture.md:50` (core row)
- Create: `tests/test_status_line.py`

**Interfaces:**
- Produces: `StatusConfig(line: bool = False)`; `parse_status(raw) -> tuple[StatusConfig, list[str]]`; `Config.status: StatusConfig`; `Config.status_errors: list[str]`.

- [ ] **Step 1: Write the failing tests** — create `tests/test_status_line.py`:

```python
"""B27: the status line — the claimed or next item and the current release's state."""
import json

import pytest

import pmdocs
from helpers import commit_all, has, run_cli, write

CONFIG = '[site]\ntitle = "demo"\n'


def configure(repo, table):
    write(repo, "docs/pmdocs.toml", CONFIG + table)
    return pmdocs.load_config(repo)


def test_the_status_line_is_off_by_default(repo):
    cfg = pmdocs.load_config(repo)
    assert cfg.status == pmdocs.StatusConfig(False) and cfg.status_errors == []


def test_the_status_line_setting_is_read(repo):
    assert configure(repo, "\n[status]\nline = true\n").status.line is True


@pytest.mark.parametrize("text, msg", [
    (CONFIG + "\n[status]\nline = 'yes'\n", "[status] line must be true or false"),
    (CONFIG + "\n[status]\nline = true\ncolour = 1\n", "[status] has no setting 'colour'"),
    ("status = true\n" + CONFIG, "[status] must be a table"),  # top level, before [site]
])
def test_bad_status_settings_are_errors_and_leave_the_line_off(repo, text, msg):
    write(repo, "docs/pmdocs.toml", text)
    cfg = pmdocs.load_config(repo)
    assert cfg.status.line is False
    assert has(pmdocs.validate(pmdocs.load_model(cfg)), "ERROR", msg)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_status_line.py -v`
Expected: FAIL with `AttributeError: module 'pmdocs' has no attribute 'StatusConfig'` (and `'Config' object has no attribute 'status'`).

- [ ] **Step 3: Implement** — in `tool/pmdocs.py`, after `parse_releases`:

```python
@dataclass
class StatusConfig:
    line: bool = False  # B27: the Stop hook's status line


def parse_status(raw) -> tuple:
    """[status] -> (StatusConfig, errors). A bad table leaves the line off; `check` reports
    the errors."""
    if not isinstance(raw, dict):
        return StatusConfig(), ["[status] must be a table"]
    errors = [f"[status] has no setting {k!r} (line)" for k in raw if k != "line"]
    line = raw.get("line", False)
    if not isinstance(line, bool):
        errors.append("[status] line must be true or false")
    return (StatusConfig(), errors) if errors else (StatusConfig(line), [])
```

In `Config`, after `releases_errors`:

```python
    status: StatusConfig = field(default_factory=StatusConfig)
    status_errors: list = field(default_factory=list)  # reported by validate
```

In `load_config`, after `releases, releases_errors = …`:

```python
    status, status_errors = parse_status(data.get("status", {}))
```

and in the `Config(...)` call, after `releases_errors=releases_errors,`:

```python
        status=status,
        status_errors=status_errors,
```

In `validate`, after `for msg in cfg.releases_errors: err(CONFIG_REL, msg)`:

```python
    for msg in cfg.status_errors:
        err(CONFIG_REL, msg)
```

In `docs/architecture.md` line 50, the core row becomes:

```
| core | `norm`, globs, `read_text` (BOM/CRLF), `load_config` (its tables parsed by `parse_board`, `parse_releases` and `parse_status`, B27), frontmatter |
```

- [ ] **Step 4: Run them to verify they pass**

Run: `uv run scripts/sync_assets.py` then `uv run pytest tests/test_status_line.py tests/test_board.py -v`
Expected: PASS (the board's config tests still pass).

- [ ] **Step 5: Commit**

```bash
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_status_line.py docs/architecture.md
git commit -m "feat(config): the [status] table with its line setting (B27)"
```

---

### Task 2: `status_line(root)`

**Files:**
- Modify: `tool/pmdocs.py` (hooks section, after `waiting_gates`, ~line 3836)
- Modify: `docs/architecture.md:62` (hooks row)
- Test: `tests/test_status_line.py`

**Interfaces:**
- Consumes: `_items_in(root, rel, head)`, `default_owner(root)`, `id_key`, `ITEM_HEAD`, `RELEASE_HEAD`, `ACTIVE_STATUSES`, `CLOSED_STATUSES`, `BACKLOG_REL`, `ARCHIVE_REL`, `RELEASES_REL` (all existing).
- Produces: `status_line(root: Path) -> str` (no `pmdocs:` prefix; `""` when there's nothing); `STATUS_TITLE_MAX = 50`.

- [ ] **Step 1: Write the failing tests** — append to `tests/test_status_line.py`:

```python
BACKLOG = "---\ntitle: Backlog\n---\n\n# Backlog\n\n"
ARCHIVE = "---\ntitle: Backlog archive\n---\n\n# Backlog archive\n\n"
RELEASES = "---\ntitle: Releases\n---\n\n# Releases\n\n"


def item(n, title, fields):
    return f"## B{n:02d}. {title}\nStatus: {fields} · Added: 2026-11-27\n\n"


def release(n, version, status):
    return f"## R{n:02d}. {version}\nStatus: {status} · Added: 2026-11-27\n\n"


def line(repo, backlog=None, archive=None, releases=None, commit=True):
    if backlog is not None:
        write(repo, "docs/backlog.md", BACKLOG + backlog)
    if archive is not None:
        write(repo, "docs/backlog-archive.md", ARCHIVE + archive)
    if releases is not None:
        write(repo, "docs/releases.md", RELEASES + releases)
    if commit:
        commit_all(repo)  # the branch, main, is this worktree's owner
    return pmdocs.status_line(repo)


def test_our_claim_is_now(repo):
    assert line(repo, item(1, "Old", "open") + item(2, "Mine", "in-progress · Owner: main")) \
        == "now B02 Mine (in progress)"


def test_our_blocked_claim_names_its_gate(repo):
    assert line(repo, item(2, "Mine", "blocked · Owner: main · Gate: G03")) == "now B02 Mine (blocked on G03)"


def test_our_blocked_claim_without_a_gate(repo):
    assert line(repo, item(2, "Mine", "blocked · Owner: main")) == "now B02 Mine (blocked)"


def test_two_claims_show_the_first_and_a_count(repo):
    assert line(repo, item(1, "A", "in-progress · Owner: main") + item(2, "B", "blocked · Owner: main")) \
        == "now B01 A (in progress) +1 more"


def test_next_comes_from_the_current_release_first(repo):
    # the current release is the first planned one, past a shipped one
    backlog = item(1, "Unscheduled", "open") + item(2, "Scheduled", "open · Release: R02")
    releases = release(1, "0.1.0", "shipped") + release(2, "0.2.0", "planned") + release(3, "0.3.0", "planned")
    assert line(repo, backlog, releases=releases) == "next B02 Scheduled · R02 0.2.0: 0 of 1 done"


def test_next_falls_back_to_the_backlog_when_the_release_has_nothing_open(repo):
    backlog = item(1, "A", "open") + item(2, "B", "done · Release: R01")
    assert line(repo, backlog, releases=release(1, "0.1.0", "planned")) \
        == "next B01 A · R01 0.1.0: ready for release, 1 done (ship R01)"


def test_another_owners_item_is_never_next(repo):
    assert line(repo, item(1, "Theirs", "in-progress · Owner: elsewhere") + item(2, "Free", "open")) \
        == "next B02 Free"


def test_an_ownerless_item_in_progress_is_neither_now_nor_next(repo):
    assert line(repo, item(1, "Old style", "in-progress") + item(2, "Free", "open")) == "next B02 Free"


def test_backlog_clear(repo):
    assert line(repo, item(1, "A", "done")) == "backlog clear"


def test_release_counts_include_archived_and_dropped_items(repo):
    archive = item(1, "Shipped", "done · Release: R01") + item(2, "Gone", "dropped · Release: R01")
    out = line(repo, item(3, "Left", "open · Release: R01"), archive, release(1, "0.1.0", "planned"))
    assert out == "next B03 Left · R01 0.1.0: 1 of 3 done"


def test_ready_for_release_counts_what_is_done(repo):
    archive = "".join(item(n, f"I{n}", "done · Release: R01") for n in range(1, 6))
    assert line(repo, "", archive, release(1, "0.1.0", "planned")) \
        == "backlog clear · R01 0.1.0: ready for release, 5 done (ship R01)"


def test_ready_for_release_counts_dropped_items_too(repo):
    archive = "".join(item(n, f"I{n}", "done · Release: R01") for n in range(1, 5))
    archive += item(5, "Gone", "dropped · Release: R01")
    assert line(repo, "", archive, release(1, "0.1.0", "planned")) \
        == "backlog clear · R01 0.1.0: ready for release, 4 done, 1 dropped (ship R01)"


def test_a_release_with_nothing_scheduled(repo):
    assert line(repo, item(1, "A", "open"), releases=release(1, "0.1.0", "planned")) \
        == "next B01 A · R01 0.1.0: nothing scheduled"


def test_no_planned_release_leaves_the_release_part_out(repo):
    assert line(repo, item(1, "A", "open · Release: R01"), releases=release(1, "0.1.0", "shipped")) == "next B01 A"


def test_no_releases_file_leaves_the_release_part_out(repo):
    assert line(repo, item(1, "A", "open")) == "next B01 A"


def test_nothing_at_all_is_empty(repo):
    assert line(repo) == ""


def test_a_long_title_is_cut_and_whitespace_collapsed(repo):
    assert line(repo, item(1, "a" * 60, "open")) == "next B01 " + "a" * 49 + "…"
    assert line(repo, item(1, "Two   spaces", "open")) == "next B01 Two spaces"


def test_release_ids_match_with_or_without_leading_zeros(repo):
    # Review Focus 2
    assert line(repo, item(1, "A", "done · Release: R8"), releases=release(8, "0.8.0", "planned")) \
        == "backlog clear · R08 0.8.0: ready for release, 1 done (ship R08)"


def test_an_unreadable_backlog_drops_only_the_item_part(repo):
    # Review Focus 1
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "backlog.md").write_bytes(b"\xff\xfe not utf-8")
    assert line(repo, releases=release(1, "0.1.0", "planned")) == "R01 0.1.0: nothing scheduled"


def test_a_repository_without_commits_still_renders(repo):
    # Review Focus 3: an unborn branch; the owner falls back to the directory name
    assert line(repo, item(1, "A", "open"), commit=False) == "next B01 A"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_status_line.py -v`
Expected: Task 1's tests PASS; the new ones FAIL with `AttributeError: module 'pmdocs' has no attribute 'status_line'`.

- [ ] **Step 3: Implement** — in `tool/pmdocs.py`, after `waiting_gates`:

```python
STATUS_TITLE_MAX = 50  # B27: a title in the status line is cut to this many characters


def _short(title: str) -> str:
    t = " ".join(title.split())
    return t if len(t) <= STATUS_TITLE_MAX else t[:STATUS_TITLE_MAX - 1].rstrip() + "…"


def _ledger_or_none(root: Path, rel: str, head: re.Pattern):
    """A ledger's items, or None when the file is missing or unreadable: its part of the
    status line is then left out."""
    try:
        return _items_in(root, rel, head) if (Path(root) / rel).is_file() else None
    except (OSError, ValueError):  # ValueError covers a file that isn't UTF-8
        return None


def status_line(root: Path) -> str:
    """B27: the claimed item (or the next one) and the current release's state, for the
    Stop hook and `now`. Reads three ledgers and asks git for the owner; "" when there is
    nothing to say."""
    backlog = _ledger_or_none(root, BACKLOG_REL, ITEM_HEAD)
    archive = _ledger_or_none(root, ARCHIVE_REL, ITEM_HEAD) or []
    releases = _ledger_or_none(root, RELEASES_REL, RELEASE_HEAD) or []
    current = next((r for r in releases if r.status == "planned"), None)
    parts = []
    if backlog is not None:
        owner = default_owner(root)
        mine = [it for it in backlog if it.status in ACTIVE_STATUSES and it.fields.get("Owner") == owner]
        if mine:
            it = mine[0]
            state = "in progress" if it.status == "in-progress" else (
                f"blocked on {it.fields['Gate']}" if it.fields.get("Gate") else "blocked")
            more = f" +{len(mine) - 1} more" if len(mine) > 1 else ""
            parts.append(f"now {it.id} {_short(it.title)} ({state}){more}")
        else:
            free = [it for it in backlog if it.status == "open"]
            scheduled = [it for it in free if current and id_key(it.fields.get("Release", "")) == current.key]
            nxt = (scheduled or free or [None])[0]
            parts.append(f"next {nxt.id} {_short(nxt.title)}" if nxt else "backlog clear")
    if current is not None:
        items = [it for it in (backlog or []) + archive if id_key(it.fields.get("Release", "")) == current.key]
        done = sum(it.status == "done" for it in items)
        dropped = sum(it.status == "dropped" for it in items)
        name = f"{current.id} {current.title}"
        if not items:
            parts.append(f"{name}: nothing scheduled")
        elif all(it.status in CLOSED_STATUSES for it in items):
            counts = f"{done} done" + (f", {dropped} dropped" if dropped else "")
            parts.append(f"{name}: ready for release, {counts} (ship {current.id})")
        else:
            parts.append(f"{name}: {done} of {len(items)} done")
    return " · ".join(parts)
```

In `docs/architecture.md` line 62, in the hooks row, replace `` `hook_stop`, `` with:

```
`hook_stop` (stale pages, waiting gates, inbox; with `[status] line` on, `status_line` first: the claimed or next item and the current release's state, from three ledgers and one git call, B27),
```

- [ ] **Step 4: Run them to verify they pass**

Run: `uv run scripts/sync_assets.py` then `uv run pytest tests/test_status_line.py -v`
Expected: PASS, all tests.

- [ ] **Step 5: Commit**

```bash
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_status_line.py docs/architecture.md
git commit -m "feat(hooks): status_line, the claimed or next item and the release's state (B27)"
```

---

### Task 3: The Stop hook and `now`

**Files:**
- Modify: `tool/pmdocs.py` (`hook_stop` ~line 3792; `cmd_version` area ~line 4181; `build_parser` ~line 4224)
- Modify: `docs/architecture.md:64` (cli row)
- Test: `tests/test_status_line.py`

**Interfaces:**
- Consumes: `status_line(root) -> str` (Task 2); `Config.status.line` (Task 1).
- Produces: `cmd_now(args) -> int`; the `now` subcommand.

- [ ] **Step 1: Write the failing tests** — add `from test_drift import ARCH, MAPPED` to the imports at the top of `tests/test_status_line.py`, then append:

```python
def stop(repo, **payload):
    r = run_cli(repo, "hook", "stop", input=json.dumps({"cwd": str(repo), **payload}))
    assert r.returncode == 0
    return json.loads(r.stdout) if r.stdout else None


def test_the_stop_hook_shows_the_line_when_nothing_else_is_reported(repo):
    configure(repo, "\n[status]\nline = true\n")
    line(repo, item(1, "A", "open"))
    out = stop(repo)
    assert out["systemMessage"] == "pmdocs: next B01 A"
    assert "hookSpecificOutput" not in out  # never re-invokes the agent


def test_the_stop_hook_has_no_line_when_the_setting_is_off(repo):
    line(repo, item(1, "A", "open"))
    assert stop(repo) is None


def test_the_line_comes_first_and_never_reaches_the_agent(repo):
    write(repo, "docs/pmdocs.toml", MAPPED + "\n[status]\nline = true\n")
    write(repo, "docs/architecture.md", ARCH)
    line(repo, item(1, "A", "open"))
    write(repo, "src/a.py", "1\n")  # stale: the agent is told about it
    write(repo, "TODO.md", "- x\n")
    out = stop(repo)
    assert out["systemMessage"].startswith("pmdocs: next B01 A | docs may be stale: src/a.py")
    assert "1 inbox item(s)" in out["systemMessage"]
    assert "next B01" not in out["hookSpecificOutput"]["additionalContext"]


def test_a_failing_status_line_leaves_the_rest_of_the_stop_message(repo, monkeypatch):
    # Review Focus 4: in-process, so status_line can be made to fail
    configure(repo, "\n[status]\nline = true\n")
    line(repo, item(1, "A", "open"))
    write(repo, "TODO.md", "- x\n")

    def boom(root):
        raise RuntimeError("boom")

    monkeypatch.setattr(pmdocs, "status_line", boom)
    out = json.loads(pmdocs.hook_stop(json.dumps({"cwd": str(repo)}), repo))
    assert out["systemMessage"] == "pmdocs: 1 inbox item(s) in TODO.md awaiting triage"


def test_now_prints_the_line_whatever_the_setting(repo):
    line(repo, item(1, "A", "open"))
    r = run_cli(repo, "now")
    assert r.returncode == 0 and r.stdout == "next B01 A\n"


def test_now_with_nothing_to_show(repo):
    r = run_cli(repo, "now")
    assert r.returncode == 0 and r.stdout == "nothing to show\n"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_status_line.py -v`
Expected: the six new tests FAIL — the Stop hook prints nothing (`None["systemMessage"]` → `TypeError`), and `now` exits 2 with `invalid choice: 'now'`.

- [ ] **Step 3: Implement** — in `hook_stop`, replace

```python
        parts = [p for p in (stale_text,
```

with

```python
        status = ""
        if cfg.status.line:
            try:
                status = status_line(root)
            except Exception:
                status = ""  # the line is extra: the hook's other parts still go out
        parts = [p for p in (status, stale_text,
```

(the rest of the tuple, and the `additionalContext` logic that uses only `stale_text`, are unchanged). Update its docstring to:

```python
    """Claude Code Stop: the status line (when `[status] line` is on), stale pages, waiting
    gates and untriaged inbox items. Never blocks."""
```

After `cmd_version`:

```python
def cmd_now(args) -> int:
    print(status_line(default_root()) or "nothing to show")
    return 0
```

In `build_parser`, after the `status` parser's two `add_argument` lines:

```python
    sub.add_parser("now", help="print the status line: the claimed or next item and the release's state (B27)")
```

In `docs/architecture.md` line 64, the cli row becomes:

```
| cli | argparse; `cmd_*` dispatch (`cmd_now` prints `status_line`, B27); errors exit 2 |
```

- [ ] **Step 4: Run them to verify they pass**

Run: `uv run scripts/sync_assets.py` then `uv run pytest tests/test_status_line.py tests/test_agent_hooks.py tests/test_doc_roots.py -v`
Expected: PASS — the existing Stop hook tests are unchanged (the setting is off there).

- [ ] **Step 5: Commit**

```bash
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_status_line.py docs/architecture.md
git commit -m "feat(hooks): the Stop hook shows the status line; pmdocs now prints it (B27)"
```

---

### Task 4: Docs and the skill

**Files:**
- Modify: `docs/product.md:56-58` (Enforcement bullet)
- Modify: `skill/project-docs/references/convention.md` (new `## Status line` section before `## Frontmatter`, ~line 181)
- Modify: `skill/project-docs/assets/templates/pmdocs.toml` (after the `[releases]` comment, line 17)
- Modify: `skill/project-docs/SKILL.md:15` (command list) and the everyday duties after the `[board]` bullet (~line 240)
- Test: `tests/test_skill_package.py`

**Interfaces:**
- Consumes: the `[status]` setting and `now` command from Tasks 1–3.

- [ ] **Step 1: Write the failing test** — append to `tests/test_skill_package.py`:

```python
def test_skill_teaches_the_status_line():
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    template = (TEMPLATES / "pmdocs.toml").read_text(encoding="utf-8")
    assert "## Status line" in convention and "[status]" in convention and "ready for release" in convention
    assert "|now|" in skill and "[status] line" in skill
    assert "# [status]" in template and "# line = true" in template
```

- [ ] **Step 2: Run it to verify it fails**

Run: `uv run pytest tests/test_skill_package.py::test_skill_teaches_the_status_line -v`
Expected: FAIL on the first assert (`## Status line` not in the convention).

- [ ] **Step 3: Write the docs**

`skill/project-docs/references/convention.md`, a new section before `## Frontmatter (YAML, between `---` lines)`:

```markdown
## Status line

An optional line at the end of every round of a Claude Code session, so the user always
sees what is being worked on. Turn it on in `docs/pmdocs.toml`:

    [status]
    line = true   # default false

The Stop hook then starts its message with two parts:

- **The item:** `now B27 <title> (in progress)` for this worktree's claim (`Owner:` is
  this worktree's branch, as `claim` sets it), `(blocked on G05)` when it waits on a
  gate, `+1 more` for further claims; with no claim, `next B12 <title>`: the first open
  item in the current release, else the first open item; `backlog clear` when nothing
  is open.
- **The release:** for the current release (the first planned one in
  `docs/releases.md`), `R08 0.12.0: 1 of 3 done`, `ready for release, 4 done, 1 dropped
  (ship R08)` once every item in it is closed, or `nothing scheduled`. Left out when no
  release is planned.

Titles are cut to 50 characters. The line goes to the user only, never to the agent.
`uv run scripts/pmdocs.py now` prints it, whatever the setting.
```

`skill/project-docs/assets/templates/pmdocs.toml`, after line 17 (the `version_pattern` comment):

```toml

# Optional: end every Claude Code round with the claimed or next item and the release's state (B27).
# [status]
# line = true
```

`skill/project-docs/SKILL.md` line 15: in the command list, `|claim|ship|` becomes `|claim|now|ship|` (keep `|status|board>` at the end; a test reads it). After the `[board]` everyday-duties bullet, a new bullet:

```markdown
- If `[status] line` is on in `docs/pmdocs.toml`, the user reads the claimed or next item
  and the release's state at the end of every round (`uv run scripts/pmdocs.py now`
  prints it): claim before starting, and close or release a claim as soon as it's true.
```

`docs/product.md` lines 56–58, the Enforcement bullet becomes:

```markdown
- **Enforcement**: pre-commit blocks only on doc errors and builds the site from the
  index; Claude Code hooks name the pages covering each edited file, list stale pages at
  the end of a turn, and brief each new session on open gates and in-flight work.
- **Status line** (optional, `[status] line = true`): every round ends with the item
  you've claimed, or the next one, and the current release's state, through to "ready
  for release" with its counts; `pmdocs.py now` prints the same line.
```

- [ ] **Step 4: Run the suite and the checks**

Run: `uv run scripts/sync_assets.py`, then `uv run pytest` (about 4 minutes; run it in the background and read the tail), then `uv run scripts/pmdocs.py build` and `uv run scripts/pmdocs.py check`.
Expected: all tests pass; `check` reports no errors (an expected WARN may name B27 as in progress).

- [ ] **Step 5: Commit**

```bash
git add skill/project-docs docs/product.md tests/test_skill_package.py docs/site docs/roadmap.md
git commit -m "docs(skill): the status line in the convention, template and duties (B27)"
```

---

## After the tasks

Final whole-branch review, then — on merge — set B27 `Status: done · Change: added`, the spec and this plan to `shipped`, and turn this repository's own `[status] line` on only if the user asks.
