---
title: Several agents, release 1 — merges (pmdocs 0.5.0)
status: shipped
spec: superpowers/specs/2026-10-09-several-agents-design.md
---

# Several agents, release 1: merges (pmdocs 0.5.0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Branches that both changed a project's docs merge without hand-resolving generated files or appended backlog items, and every merge is checked and leaves a correct site.

**Architecture:** Two git merge drivers configured by `install-hooks`: `pmdocs-generated`, which keeps our side of `docs/site/**` and `docs/roadmap.md`, and `pmdocs-ledger`, a per-record three-way merge of backlog, gates and decisions run by the doc root's own `pmdocs.py merge-ledger`. The sh dispatcher gains three thin wrappers (pre-merge-commit, post-merge, post-rewrite). These check automatic merges and rebuild the site afterwards. `hook pre-commit` now checks and builds during a conflicted merge, without fixing anything. `renumber` repairs a duplicate ID on one branch.

**Tech Stack:** Python 3.11+ (single file `tool/pmdocs.py`; dependencies markdown-it-py and pyyaml only), POSIX sh hooks, git ≥ 2.24 (`pre-merge-commit`), pytest, uv.

**Spec:** `docs/superpowers/specs/2026-10-09-several-agents-design.md`. Release 1 covers rules 1–4, the Merge drivers, Checking merges and Renumbering sections, and decisions D12, D13 and D15. Release 2 (next-id, claims, status, guidance) is a separate plan.

## Global Constraints

- `tool/pmdocs.py` stays one file. Only `markdown-it-py` and `pyyaml` may be imported beyond the standard library.
- Edit `tool/`, never the copies. After any change to `tool/`, run `uv run scripts/sync_assets.py`. A test fails if `scripts/` or `skill/project-docs/assets/` differ.
- Exit code **10** means "block" (D04). Hooks never block on any other status.
- Hook scripts are POSIX sh, LF only, with `#!/bin/sh\n` first (`.gitattributes` enforces LF).
- A git hook that cannot run pmdocs (uv missing, tool crash, old tool) never blocks git and never loses content. The merge driver falls back to `git merge-file`.
- Every rule is per doc root (D11). Paths in `.gitattributes` lines are relative to the doc root.
- Merges are checked and built, never fixed (D15): no archive moves, no frontmatter insertion while `MERGE_HEAD` exists.
- Docs duty: update `docs/architecture.md` (mapped to `tool/**`) and `docs/product.md` (mapped to the skill) in the same commit as the code they describe (Task 10 collects what is left).
- Commit messages end with the session's attribution lines.

## Review Focus

- **CRLF ledger files** (Windows, `core.autocrlf=true`): the merge driver must merge them per record exactly as LF files, and write LF. Test in Task 4.
- **Conflict markers inside fenced code blocks**, for example a page that documents merges (this plan is one): these are not errors. Test in Task 1.
- **The driver cannot run pmdocs** (uv missing, a crash, a doc root whose tool predates 0.5): git must still get a normal line merge, with conflict markers, and never lose theirs. Test in Task 8.
- **Mixed versions**: core.hooksPath points at a 0.4 doc root's hooks, which have no wrappers. `install-hooks` must say so instead of silently leaving merges unchecked. A 0.5 dispatcher calling a 0.4 tool for a new event must skip it quietly. Tests in Tasks 6 and 7.
- **Merging inside a linked worktree** (the multi-agent setup itself): the driver path from `git rev-parse --show-toplevel` must resolve there. Test in Task 8.

---

### Task 1: Conflict markers are errors; duplicate IDs say how to fix them

**Files:**
- Modify: `tool/pmdocs.py` (section `# === model ===` after `FILL_MARKER`; `validate()`, page loop and the three duplicate messages)
- Test: `tests/test_model.py`

**Interfaces:**
- Produces: `conflict_marker_lines(text: str) -> list[int]` (1-based line numbers outside fenced code). Error finding `ERROR <rel>:<n>: unresolved merge conflict marker`. Duplicate messages keep the prefix `"<ID> duplicates <file>:<line>"`, and Task 2 matches on `" duplicates "`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_model.py`; it already imports `pmdocs`, `has`, `write` and has the `model(repo)` helper used by the existing duplicate tests)

```python
def test_conflict_markers_in_a_page_are_errors(repo):
    write(repo, "docs/notes.md", "---\ntitle: Notes\nparent: overview\n---\n\n# Notes\n\n"
                                 "<<<<<<< ours\nmine\n=======\nyours\n>>>>>>> theirs\n")
    f = pmdocs.validate(model(repo))
    assert has(f, "ERROR", "unresolved merge conflict marker")
    assert [x.where for x in f if "conflict marker" in x.msg] == ["docs/notes.md:8", "docs/notes.md:12"]


def test_conflict_markers_inside_code_fences_are_fine(repo):
    write(repo, "docs/notes.md", "---\ntitle: Notes\nparent: overview\n---\n\n# Notes\n\n"
                                 "```\n<<<<<<< ours\n>>>>>>> theirs\n```\n\n"
                                 "~~~~\n<<<<<<< a\n~~~\n>>>>>>> b\n~~~~\n")
    assert not has(pmdocs.validate(model(repo)), "ERROR", "conflict marker")


def test_conflict_marker_lines_ignores_lookalikes():
    assert pmdocs.conflict_marker_lines("<<<<<<<< eight\n <<<<<<< indented\n<<<<<<<\n") == [3]


def test_duplicate_id_message_names_renumber(repo):
    write(repo, "docs/backlog.md", "---\ntitle: Backlog\n---\n\n# Backlog\n\n"
                                   "## B2. One\nStatus: open · Added: 2026-10-09\n\n"
                                   "## B2. Two\nStatus: open · Added: 2026-10-09\n")
    f = pmdocs.validate(model(repo))
    assert has(f, "ERROR", "B2 duplicates docs/backlog.md:7")
    assert has(f, "ERROR", "pmdocs.py renumber B2")
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_model.py -k "conflict or renumber" -v`
Expected: FAIL. `conflict_marker_lines` is not defined, and no "renumber" text is in the message.

- [ ] **Step 3: Implement.** In `tool/pmdocs.py`, after the `FILL_MARKER` line:

```python
CONFLICT_MARKER = re.compile(r"^(?:<{7}|>{7})(?: |$)")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def conflict_marker_lines(text: str) -> list:
    """1-based lines holding a git conflict marker (<<<<<<< or >>>>>>> at the start of a
    line), outside fenced code blocks — a page that documents merges may show them."""
    out, fence = [], None
    for n, line in enumerate(text.split("\n"), 1):
        m = FENCE.match(line)
        if fence is None and m:
            fence = (m.group(1)[0], len(m.group(1)))
        elif fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not line[m.end():].strip():
                fence = None
        elif CONFLICT_MARKER.match(line):
            out.append(n)
    return out
```

In `validate()`, make the page loop check markers first, for every page including extras:

```python
    for rel, page in model.pages.items():
        if rel in GENERATED:
            continue
        for n in conflict_marker_lines(page.text):
            err(f"{rel}:{n}", "unresolved merge conflict marker")
        if is_extra(rel):
            continue  # extra files are rendered, not held to the docs convention
        if page.fm_error:
```

(The rest of the loop body is unchanged. The old first line, `if rel in GENERATED or is_extra(rel): continue`, is replaced by the two checks above.)

Add the helper above `validate()`:

```python
def _dup_msg(ident: str, first: str) -> str:
    return (f"{ident} duplicates {first}; give one a new ID with `uv run scripts/pmdocs.py "
            f"renumber {ident}` on the branch that added it")
```

and use it in the three duplicate checks: `err(where, _dup_msg(it.id, seen[it.key]))`, `err(where, _dup_msg(g.id, gseen[g.key]))` and `err(where, _dup_msg(d.id, dseen[d.key]))`.

- [ ] **Step 4: Run the tests to verify they pass, then the whole suite**

Run: `uv run pytest tests/test_model.py -v`, then `uv run pytest`
Expected: PASS. The existing `"B2 duplicates docs/backlog.md:"` and `"G3 duplicates"` assertions still match.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_model.py
git commit -m "feat(check): conflict markers are errors; duplicate IDs point at renumber"
```

---

### Task 2: pre-commit checks and builds during a merge, without fixing

**Files:**
- Modify: `tool/pmdocs.py`, section `# === hooks ===` (`_operation_in_progress`, `hook_pre_commit`)
- Test: `tests/test_pre_commit.py`

**Interfaces:**
- Consumes: `_dup_msg` text `" duplicates "` (Task 1).
- Produces: `_merging(root) -> bool`, `_replaying(root) -> bool`, `_export(root, cfg, tmpdir) -> Config | None`, `_stage_build(root, icfg) -> list[str]` and `_block(findings, merging) -> bool`. Tasks 3 and 8 use them. `MERGE_DUPLICATE_HINT: str`.

- [ ] **Step 1: Write the failing tests.** Replace `test_pre_commit_skips_during_merge` in `tests/test_pre_commit.py` with:

```python
def test_pre_commit_builds_during_a_merge(repo):
    git(repo, "add", "-A")
    (repo / ".git" / "MERGE_HEAD").write_text("0" * 40, encoding="utf-8")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "docs/site/index.html" in staged(repo)


def test_pre_commit_makes_no_fixes_during_a_merge(repo):
    write(repo, "docs/backlog.md", "---\ntitle: Backlog\n---\n\n# Backlog\n\n"
                                   "## B1. Old\nStatus: done · Added: 2026-10-01\n")
    git(repo, "add", "-A")
    (repo / ".git" / "MERGE_HEAD").write_text("0" * 40, encoding="utf-8")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "## B1. Old" in (repo / "docs/backlog.md").read_text(encoding="utf-8")  # not archived
    assert "docs/backlog-archive.md" not in staged(repo)


def test_pre_commit_blocks_a_merge_with_a_duplicate_and_says_how(repo, capsys):
    write(repo, "docs/backlog.md", "---\ntitle: Backlog\n---\n\n# Backlog\n\n"
                                   "## B2. One\nStatus: open · Added: 2026-10-09\n\n"
                                   "## B2. Two\nStatus: open · Added: 2026-10-09\n")
    git(repo, "add", "-A")
    (repo / ".git" / "MERGE_HEAD").write_text("0" * 40, encoding="utf-8")
    assert pmdocs.hook_pre_commit(repo) == pmdocs.BLOCK_EXIT
    assert "git merge --abort" in capsys.readouterr().err


@pytest.mark.parametrize("marker", ["CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge"])
def test_pre_commit_skips_while_replaying(repo, marker):
    git(repo, "add", "-A")
    target = repo / ".git" / marker
    if marker == "rebase-merge":
        target.mkdir()
    else:
        target.write_text("0" * 40, encoding="utf-8")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "docs/site/index.html" not in staged(repo)
```

(Add `import pytest` at the top of the file if it is not there.)

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_pre_commit.py -k "merge or replaying" -v`
Expected: the three merge tests FAIL (today the hook returns early during a merge); the replaying tests PASS.

- [ ] **Step 3: Implement.** Replace `_operation_in_progress` with:

```python
def _merging(root: Path) -> bool:
    return (_git_dir(root) / "MERGE_HEAD").exists()


def _replaying(root: Path) -> bool:
    """A rebase, cherry-pick or revert: many commits replayed; post-rewrite rebuilds after."""
    gd = _git_dir(root)
    return any((gd / m).exists() for m in ("CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"))
```

Replace `hook_pre_commit` with these helpers and the new body:

```python
MERGE_DUPLICATE_HINT = (
    "pmdocs: an ID was added on both sides of this merge. Abort the merge (git merge --abort), "
    "run `uv run scripts/pmdocs.py renumber <ID>` on one branch, commit, and merge again.")


def _export(root: Path, cfg: Config, tmpdir: str):
    """The index exported into tmpdir and loaded as a doc root, or None when the config
    isn't in the index yet."""
    tmp = export_index(root, Path(tmpdir), extra_patterns(cfg), cfg.nested)
    if not (tmp / CONFIG_REL).is_file():
        return None
    icfg = load_config(tmp, outside_root=root)
    icfg.nested = cfg.nested
    return icfg


def _stage_build(root: Path, icfg: Config) -> list:
    """Build icfg's site, mirror it and the roadmap into root, and stage exactly those
    paths (through stdin, so a large site cannot overflow the Windows command line)."""
    build(icfg)
    site_paths = [f"{SITE_DIR}/{rel}" for rel in _mirror(icfg.root / SITE_DIR, root / SITE_DIR)]
    shutil.copyfile(icfg.root / ROADMAP_REL, root / ROADMAP_REL)
    git(root, "add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul",
        input="\0".join([ROADMAP_REL, *site_paths]))
    return site_paths


def _block(findings: list, merging: bool) -> bool:
    """Report; True (and say how to proceed) if anything blocks."""
    report(findings, sys.stderr)
    if not any(f.level == "ERROR" for f in findings):
        return False
    if merging and any(" duplicates " in f.msg for f in findings):
        print(MERGE_DUPLICATE_HINT, file=sys.stderr)
    print("pmdocs: commit blocked. Fix the errors above, or bypass once with "
          "PMDOCS_SKIP=1 (or git commit --no-verify).", file=sys.stderr)
    return True


def hook_pre_commit(root: Path, today: str | None = None) -> int:
    root = Path(root)
    if os.environ.get("PMDOCS_SKIP") == "1" or _replaying(root):
        return 0
    merging = _merging(root)
    cfg = load_config(root)
    findings = []
    if not merging:  # D15: a merge is checked and built, never fixed
        # Never stage a file the user hasn't fully staged: skip fixes on dirty or untracked files.
        blocked = frozenset(zsplit(git(root, "diff", "--name-only", "-z", "--relative"))) | frozenset(
            zsplit(git(root, "ls-files", "--others", "--exclude-standard", "-z")))
        findings, touched = apply_fixes(cfg, load_model(cfg), today or date.today().isoformat(), blocked)
        if touched:
            git(root, "add", "--", *sorted(set(touched)))
    with tempfile.TemporaryDirectory(prefix="pmdocs-") as tmpdir:
        icfg = _export(root, cfg, tmpdir)
        if icfg is None:
            print(f"pmdocs: {CONFIG_REL} is not in the index yet; skipping", file=sys.stderr)
            return 0
        model = load_model(icfg)
        findings += (doc_findings(model) + staleness(cfg, changed_files(root, True, cfg.nested))
                     + coverage(cfg) + inbox_findings(model))
        if _block(findings, merging):
            return BLOCK_EXIT
        _stage_build(root, icfg)
    return 0
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_pre_commit.py -v`, then `uv run pytest`
Expected: PASS.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_pre_commit.py
git commit -m "feat(hook): check and build conflicted merges; never fix during one (D15)"
```

---

### Task 3: hook events for automatic merges and for after a merge or rebase

**Files:**
- Modify: `tool/pmdocs.py` (`# === hooks ===`: new functions after `hook_pre_commit`; `cmd_hook`; `build_parser`)
- Test: `tests/test_pre_commit.py`

**Interfaces:**
- Consumes: `_export`, `_stage_build`, `_block` (Task 2); `_project_label(root, cfg)` (existing).
- Produces: `hook_pre_merge_commit(root) -> int` (0 or `BLOCK_EXIT`) and `hook_rebuild(root) -> int` (always 0). CLI `hook pre-merge-commit|post-merge|post-rewrite`. The sh dispatcher (Task 6) calls these, and greps the tool for the event name to detect support.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_pre_commit.py`)

```python
def test_pre_merge_commit_blocks_on_errors_only(repo, capsys):
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_merge_commit(repo) == 0
    write(repo, "docs/architecture.md", "# no frontmatter\n")
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_merge_commit(repo) == pmdocs.BLOCK_EXIT
    assert "missing frontmatter" in capsys.readouterr().err
    assert "docs/site/index.html" not in staged(repo)  # it builds nothing


def test_rebuild_stages_the_site_and_says_so(repo, capsys):
    git(repo, "add", "-A")
    assert pmdocs.hook_rebuild(repo) == 0
    assert {"docs/site/index.html", "docs/roadmap.md"} <= staged(repo)
    assert "rebuilt the site" in capsys.readouterr().err


def test_rebuild_is_quiet_when_the_site_is_current(repo, capsys):
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_commit(repo) == 0
    commit_all(repo)
    capsys.readouterr()
    assert pmdocs.hook_rebuild(repo) == 0
    assert "rebuilt" not in capsys.readouterr().err


def test_cli_accepts_the_new_git_hook_events(repo):
    git(repo, "add", "-A")
    for event in ("pre-merge-commit", "post-merge", "post-rewrite"):
        r = run_cli(repo, "hook", event)
        assert r.returncode == 0, (event, r.stderr)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_pre_commit.py -k "merge_commit or rebuild or new_git_hook" -v`
Expected: FAIL. The functions are not defined, and argparse rejects the new choices.

- [ ] **Step 3: Implement.** After `hook_pre_commit`:

```python
def hook_pre_merge_commit(root: Path) -> int:
    """git's pre-merge-commit (an automatic merge): check the merged index, block on ERROR.
    Nothing is built: files staged here do not reach the merge commit (git 2.30), so
    post-merge rebuilds instead."""
    root = Path(root)
    if os.environ.get("PMDOCS_SKIP") == "1":
        return 0
    cfg = load_config(root)
    with tempfile.TemporaryDirectory(prefix="pmdocs-") as tmpdir:
        icfg = _export(root, cfg, tmpdir)
        if icfg is None:
            return 0
        errors = [f for f in doc_findings(load_model(icfg)) if f.level == "ERROR"]
        return BLOCK_EXIT if _block(errors, merging=True) else 0


def hook_rebuild(root: Path) -> int:
    """git's post-merge and post-rewrite: rebuild the site from the index and stage it, so
    the next commit carries it (spec rule 3). Never blocks; stages nothing else."""
    root = Path(root)
    if os.environ.get("PMDOCS_SKIP") == "1":
        return 0
    cfg = load_config(root)
    with tempfile.TemporaryDirectory(prefix="pmdocs-") as tmpdir:
        icfg = _export(root, cfg, tmpdir)
        if icfg is None:
            return 0
        _stage_build(root, icfg)
    if git(root, "diff", "--cached", "--name-only", "--", ROADMAP_REL, SITE_DIR).strip():
        print(f"pmdocs{_project_label(root, cfg)}: rebuilt the site after the merge; "
              "it goes into your next commit", file=sys.stderr)
    return 0


GIT_HOOK_EVENTS = {"pre-commit": hook_pre_commit, "pre-merge-commit": hook_pre_merge_commit,
                   "post-merge": hook_rebuild, "post-rewrite": hook_rebuild}
```

Replace the first branch of `cmd_hook`:

```python
def cmd_hook(args) -> int:
    git_hook = GIT_HOOK_EVENTS.get(args.event)
    if git_hook:
        try:
            return git_hook(default_root())
        except Exception:
            traceback.print_exc()
            print("pmdocs: hook failed; commit allowed", file=sys.stderr)
            return 2
    handler = globals().get("hook_" + args.event.replace("-", "_"))
```

In `build_parser`:

```python
    h.add_argument("event", choices=["pre-commit", "pre-merge-commit", "post-merge", "post-rewrite",
                                     "post-edit", "stop", "session-start"])
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_pre_commit.py -v`, then `uv run pytest`
Expected: PASS.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_pre_commit.py
git commit -m "feat(hook): pre-merge-commit check; post-merge and post-rewrite rebuild"
```

---

### Task 4: the per-record ledger merge

**Files:**
- Modify: `tool/pmdocs.py`. Add a new section `# === ledger merge ===` before `# === hooks ===`, plus `cmd_merge_ledger` and its parser entry.
- Create: `tests/test_merge_ledger.py`

**Interfaces:**
- Consumes: `parse_items`, `ITEM_HEAD`, `GATE_HEAD`, `DECISION_HEAD`, `read_text`, `write_text`.
- Produces: `LEDGER_HEADS: dict[str, re.Pattern]` (keys `docs/backlog.md`, `docs/backlog-archive.md`, `docs/gates.md`, `docs/gates-archive.md`, `docs/decisions.md`). `merge_ledger(base: str, ours: str, theirs: str, rel: str) -> tuple[str, bool, list[str]]` returns (text, conflicted, notes). CLI `merge-ledger BASE OURS THEIRS PATH` writes OURS and exits 0 (clean), 1 (conflict) or 2 (error). The sh wrapper (Task 6) treats any status above 1 as "fall back to a line merge".

- [ ] **Step 1: Write the failing tests** — `tests/test_merge_ledger.py`:

```python
"""The per-record merge driver for backlog, gates and decisions (B14, spec rule 4)."""
import pmdocs
from helpers import run_cli, write

HEAD = "---\ntitle: Backlog\n---\n\n# Backlog\n"


def item(n, title, body="Body."):
    return f"## B{n}. {title}\nStatus: open · Added: 2026-10-09\n\n{body}"


def doc(*items, head=HEAD):
    return head + "".join("\n" + i + "\n" for i in items)


def merge(base, ours, theirs, rel="docs/backlog.md"):
    return pmdocs.merge_ledger(base, ours, theirs, rel)


def ids(text):
    return [it.id for it in pmdocs.parse_items(text, "x")]


def test_items_added_on_both_sides_are_both_kept():
    base = doc(item(1, "One"))
    text, conflicted, _ = merge(base, doc(item(1, "One"), item(2, "Two")), doc(item(1, "One"), item(3, "Three")))
    assert not conflicted and ids(text) == ["B1", "B2", "B3"]
    assert text.startswith(HEAD) and text.endswith("Body.\n") and "<<<<<<<" not in text


def test_a_change_on_one_side_wins():
    base = doc(item(1, "One"), item(2, "Two"))
    theirs = doc(item(1, "One", "Changed."), item(2, "Two"))
    text, conflicted, _ = merge(base, base, theirs)
    assert not conflicted and "Changed." in text


def test_the_same_change_on_both_sides_is_kept_once():
    base = doc(item(1, "One"))
    both = doc(item(1, "One", "Same."))
    text, conflicted, _ = merge(base, both, both)
    assert not conflicted and text.count("Same.") == 1


def test_different_changes_to_one_record_conflict_on_that_record_only():
    base = doc(item(1, "One"), item(2, "Two"))
    ours = doc(item(1, "One", "Mine."), item(2, "Two", "Kept."))
    theirs = doc(item(1, "One", "Yours."), item(2, "Two"))
    text, conflicted, _ = merge(base, ours, theirs)
    assert conflicted
    assert pmdocs.conflict_marker_lines(text)            # markers are present...
    block = text.split("<<<<<<< ours\n", 1)[1].split(">>>>>>> theirs", 1)[0]
    assert "Mine." in block and "Yours." in block and "Kept." not in block   # ...around B1 only
    assert "Kept." in text


def test_the_same_new_id_on_both_sides_keeps_both_for_check_to_report():
    base = doc(item(1, "One"))
    text, conflicted, _ = merge(base, doc(item(1, "One"), item(2, "Two")), doc(item(1, "One"), item(2, "Deux")))
    assert not conflicted and ids(text) == ["B1", "B2", "B2"]
    assert text.index("Two") < text.index("Deux")


def test_an_archived_record_leaves_and_a_changed_deleted_one_conflicts():
    base = doc(item(1, "One"), item(2, "Two"))
    moved = doc(item(2, "Two"))                                 # B1 archived on one side
    text, conflicted, _ = merge(base, moved, base)
    assert not conflicted and ids(text) == ["B2"]
    text, conflicted, _ = merge(base, moved, doc(item(1, "One", "Edited."), item(2, "Two")))
    assert conflicted and "Edited." in text


def test_a_reorder_on_one_side_wins_and_both_reorders_keep_ours():
    base = doc(item(1, "One"), item(2, "Two"), item(3, "Three"))
    theirs = doc(item(3, "Three"), item(1, "One"), item(2, "Two"))
    text, _, notes = merge(base, base, theirs)
    assert ids(text) == ["B3", "B1", "B2"] and not notes
    ours = doc(item(2, "Two"), item(1, "One"), item(3, "Three"))
    text, _, notes = merge(base, ours, theirs)
    assert ids(text) == ["B2", "B1", "B3"] and notes


def test_a_new_record_at_the_top_stays_at_the_top():
    base = doc(item(1, "One"))
    text, _, _ = merge(base, base, doc(item(5, "Urgent"), item(1, "One")))
    assert ids(text) == ["B5", "B1"]


def test_preamble_changes_merge_as_text():
    base = doc(item(1, "One"))
    ours = doc(item(1, "One"), head=HEAD + "\nIntro edited.\n")
    text, conflicted, _ = merge(base, ours, doc(item(1, "One"), item(2, "Two")))
    assert not conflicted and "Intro edited." in text and ids(text) == ["B1", "B2"]


def test_a_file_added_on_both_sides_merges_from_an_empty_base():
    text, conflicted, _ = merge("", doc(item(1, "One")), doc(item(2, "Two")))
    # B2 has no predecessor in theirs, so it goes first (the "top stays top" rule)
    assert not conflicted and ids(text) == ["B2", "B1"]


def test_gate_verdict_subsections_travel_with_their_gate():
    head = "---\ntitle: Waiting on you\n---\n\n# Waiting on you\n"
    gate = "## G1. Q?\nStatus: waiting · Asked: 2026-10-09\n\n### Verdicts\n\n- 2026-10-09 — \"yes\" — pass."
    other = "## G2. R?\nStatus: waiting · Asked: 2026-10-09"
    text, conflicted, _ = merge(doc(head=head), doc(gate, head=head), doc(other, head=head), "docs/gates.md")
    blocks = dict(pmdocs._split_records(text, pmdocs.GATE_HEAD)[1])
    assert not conflicted and "### Verdicts" in blocks["G1"] and "### Verdicts" not in blocks["G2"]


def test_cli_merges_crlf_files_and_writes_lf(tmp_path):
    base = doc(item(1, "One")).replace("\n", "\r\n")
    ours = doc(item(1, "One"), item(2, "Two")).replace("\n", "\r\n")
    theirs = doc(item(1, "One"), item(3, "Three")).replace("\n", "\r\n")
    paths = []
    for name, text in (("base", base), ("ours", ours), ("theirs", theirs)):
        p = tmp_path / name
        p.write_bytes(text.encode("utf-8"))
        paths.append(str(p))
    r = run_cli(tmp_path, "merge-ledger", *paths, "docs/backlog.md")
    assert r.returncode == 0, r.stderr
    out = (tmp_path / "ours").read_bytes()
    assert b"\r" not in out and ids(out.decode("utf-8")) == ["B1", "B2", "B3"]


def test_cli_exits_1_on_conflict_and_2_on_a_non_ledger_path(tmp_path):
    for name, body in (("base", "A."), ("ours", "B."), ("theirs", "C.")):
        write(tmp_path, name, doc(item(1, "One", body)))
    paths = [str(tmp_path / n) for n in ("base", "ours", "theirs")]
    assert run_cli(tmp_path, "merge-ledger", *paths, "docs/backlog.md").returncode == 1
    assert run_cli(tmp_path, "merge-ledger", *paths, "docs/index.md").returncode == 2
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_merge_ledger.py -v`
Expected: FAIL. `merge_ledger` is not defined.

- [ ] **Step 3: Implement.** New section before `# === hooks ===`:

```python
# === ledger merge ===

LEDGER_HEADS = {BACKLOG_REL: ITEM_HEAD, ARCHIVE_REL: ITEM_HEAD, GATES_REL: GATE_HEAD,
                GATES_ARCHIVE_REL: GATE_HEAD, DECISIONS_REL: DECISION_HEAD}


def _split_records(text: str, head: re.Pattern):
    """(preamble, [(key, block)]): blocks without trailing blank lines. A key repeated
    within one version gets a '#n' suffix, so a duplicate is never merged away."""
    lines = text.split("\n")
    items = parse_items(text, "", head)
    preamble = "\n".join(lines[:items[0].start]) if items else text
    records, seen = [], {}
    for it in items:
        seen[it.key] = seen.get(it.key, 0) + 1
        key = it.key if seen[it.key] == 1 else f"{it.key}#{seen[it.key]}"
        records.append((key, "\n".join(lines[it.start:it.end]).rstrip()))
    return preamble, records


def _merge_text(base: str, ours: str, theirs: str):
    """`git merge-file` on three strings: (merged text, conflicted)."""
    with tempfile.TemporaryDirectory(prefix="pmdocs-") as d:
        paths = []
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            p = Path(d) / name
            p.write_text(text, encoding="utf-8", newline="\n")
            paths.append(str(p))
        r = subprocess.run(["git", "merge-file", "-p", "-L", "ours", "-L", "base", "-L", "theirs", *paths],
                           capture_output=True, text=True, encoding="utf-8")
        return r.stdout, r.returncode != 0


def _conflict_block(ours, theirs) -> str:
    return f"<<<<<<< ours\n{ours or ''}\n=======\n{theirs or ''}\n>>>>>>> theirs"


def _order(primary: list, secondary: list, keep: set) -> list:
    """primary's order; then each of secondary's other keys right after its nearest
    already-placed predecessor in secondary, or at the start if it has none."""
    out = [k for k in primary if k in keep]
    placed = set(out)
    for i, k in enumerate(secondary):
        if k in placed or k not in keep:
            continue
        pos = 0
        for prev in reversed(secondary[:i]):
            if prev in placed:
                pos = out.index(prev) + 1
                break
        out.insert(pos, k)
        placed.add(k)
    return out


def merge_ledger(base: str, ours: str, theirs: str, rel: str):
    """Three-way merge of a ledger file, record by record (spec rule 4).
    Returns (text, conflicted, notes)."""
    head = LEDGER_HEADS[rel]
    bp, b = _split_records(base, head)
    op, o = _split_records(ours, head)
    tp, t = _split_records(theirs, head)
    preamble, conflicted = _merge_text(bp + "\n", op + "\n", tp + "\n")
    B, O, T = dict(b), dict(o), dict(t)
    result, notes = {}, []
    for k in dict.fromkeys([*O, *T]):
        bv, ov, tv = B.get(k), O.get(k), T.get(k)
        if ov is not None and tv is not None:
            if ov == tv or tv == bv:
                result[k] = ov
            elif ov == bv:
                result[k] = tv
            elif bv is None:  # the same new ID on both sides: keep both; check reports it
                result[k] = ov + "\n\n" + tv
            else:
                result[k], conflicted = _conflict_block(ov, tv), True
        elif ov is not None:  # absent in theirs
            if bv is None:
                result[k] = ov
            elif ov != bv:  # theirs deleted it (or archived it), ours changed it
                result[k], conflicted = _conflict_block(ov, None), True
        else:  # absent in ours
            if bv is None:
                result[k] = tv
            elif tv != bv:
                result[k], conflicted = _conflict_block(None, tv), True

    def shared(records):
        return [k for k, _ in records if k in B and k in result]

    if shared(o) == shared(b) and shared(t) != shared(b):
        order = _order([k for k, _ in t], [k for k, _ in o], set(result))
    else:
        if shared(t) not in (shared(b), shared(o)) and shared(o) != shared(b):
            notes.append(f"{rel}: both sides reordered records; kept ours")
        order = _order([k for k, _ in o], [k for k, _ in t], set(result))
    parts = [p for p in [preamble.strip("\n")] if p] + [result[k] for k in order]
    return "\n\n".join(parts) + "\n", conflicted, notes


def cmd_merge_ledger(args) -> int:
    """git merge driver: merge-ledger %O %A %B <doc-root-relative path>; the result goes to %A."""
    if args.path not in LEDGER_HEADS:
        raise PmdocsError(f"{args.path} is not a ledger file ({', '.join(LEDGER_HEADS)})")
    text, conflicted, notes = merge_ledger(read_text(Path(args.base)), read_text(Path(args.ours)),
                                           read_text(Path(args.theirs)), args.path)
    write_text(Path(args.ours), text)
    for note in notes:
        print(f"pmdocs: {note}", file=sys.stderr)
    return 1 if conflicted else 0
```

In `build_parser`, before `return p`:

```python
    m = sub.add_parser("merge-ledger", help="git merge driver for backlog, gates and decisions")
    for name in ("base", "ours", "theirs", "path"):
        m.add_argument(name)
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_merge_ledger.py -v`, then `uv run pytest`
Expected: PASS.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_merge_ledger.py
git commit -m "feat: per-record merge of backlog, gates and decisions (merge-ledger)"
```

---

### Task 5: renumber

**Files:**
- Modify: `tool/pmdocs.py`. Add a new section `# === renumber ===` after `# === ledger merge ===`, plus `cmd_renumber` and its parser entry.
- Create: `tests/test_renumber.py`

**Interfaces:**
- Consumes: `load_model`, `next_id`, `id_key`, `slugify`, `FM_RE`, `META_LINE`, `write_text`.
- Produces: `renumber(cfg, old: str, new: str | None = None) -> tuple[str, list[str], list[str]]` returns (new ID, changed files, prose mentions as `file:line`). CLI `renumber ID [--to NEW]`; exit 2 with a message when the ID is ambiguous, missing or the target exists.

- [ ] **Step 1: Write the failing tests** — `tests/test_renumber.py`:

```python
"""renumber: give a record a new ID and rewrite its structured references (B14)."""
import pytest

import pmdocs
from helpers import run_cli, write

BACKLOG = ("---\ntitle: Backlog\n---\n\n# Backlog\n\n"
           "## B1. One\nStatus: open · Added: 2026-10-09\n\n"
           "## B2. Two\nStatus: blocked · Gate: G1 · Added: 2026-10-09\n\nSee B1 for context.\n")
GATES = ("---\ntitle: Waiting on you\n---\n\n# Waiting on you\n\n"
         "## G1. Q?\nStatus: waiting · Asked: 2026-10-09 · For: B2\n")
SPEC = ("---\ntitle: S\nstatus: draft\nbacklog:\n  - B2\ngates: [G1]\n---\n\n# S\n\n"
        "Covers [B2](../../backlog.md#b2-two).\n")


@pytest.fixture
def docs(repo):
    write(repo, "docs/backlog.md", BACKLOG)
    write(repo, "docs/gates.md", GATES)
    write(repo, "docs/superpowers/specs/s.md", SPEC)
    return repo


def test_renumber_an_item_rewrites_heading_and_references(docs):
    new, changed, mentions = pmdocs.renumber(pmdocs.load_config(docs), "B2")
    assert new == "B03"
    backlog = (docs / "docs/backlog.md").read_text(encoding="utf-8")
    assert "## B03. Two" in backlog and "## B2." not in backlog
    assert "For: B03" in (docs / "docs/gates.md").read_text(encoding="utf-8")
    spec = (docs / "docs/superpowers/specs/s.md").read_text(encoding="utf-8")
    assert "  - B03" in spec and "#b03-two" in spec
    assert set(changed) == {"docs/backlog.md", "docs/gates.md", "docs/superpowers/specs/s.md"}
    assert mentions == ["docs/superpowers/specs/s.md:11"]   # the prose "[B2]" link text


def test_renumber_a_gate_rewrites_gate_fields_and_frontmatter(docs):
    new, _, _ = pmdocs.renumber(pmdocs.load_config(docs), "G1", "G7")
    assert new == "G7"
    assert "Gate: G7" in (docs / "docs/backlog.md").read_text(encoding="utf-8")
    assert "gates: [G7]" in (docs / "docs/superpowers/specs/s.md").read_text(encoding="utf-8")


def test_renumber_leaves_other_ids_alone(docs):
    pmdocs.renumber(pmdocs.load_config(docs), "B1", "B9")
    backlog = (docs / "docs/backlog.md").read_text(encoding="utf-8")
    assert "## B9. One" in backlog and "See B1 for context." in backlog   # prose is listed, not rewritten


def test_renumber_refuses_ambiguous_missing_and_taken(docs):
    cfg = pmdocs.load_config(docs)
    with pytest.raises(pmdocs.PmdocsError, match="does not exist"):
        pmdocs.renumber(cfg, "B42")
    with pytest.raises(pmdocs.PmdocsError, match="already exists"):
        pmdocs.renumber(cfg, "B1", "B2")
    write(docs, "docs/backlog.md", BACKLOG + "\n## B2. Deux\nStatus: open · Added: 2026-10-09\n")
    with pytest.raises(pmdocs.PmdocsError, match="git merge --abort"):
        pmdocs.renumber(pmdocs.load_config(docs), "B2")


def test_renumber_cli(docs):
    r = run_cli(docs, "renumber", "B2", "--to", "B5")
    assert r.returncode == 0, r.stderr
    assert "B2 -> B5" in r.stdout and "check by hand" in r.stdout
    assert run_cli(docs, "check").returncode == 0
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_renumber.py -v`
Expected: FAIL. `renumber` is not defined.

- [ ] **Step 3: Implement.** New section after `# === ledger merge ===`:

```python
# === renumber ===

REF_FIELDS = {"B": ("For",), "G": ("Gate", "For"), "D": ("Status",)}  # field lines that cite an ID
REF_KEYS = {"B": ("backlog",), "G": ("gates",), "D": ()}             # frontmatter keys that do


def _sub_fields(line: str, fields, token: re.Pattern, new: str) -> str:
    parts = re.split(r"(\s+[·|]\s+)", line)
    for i, part in enumerate(parts):
        if ":" in part and part.split(":", 1)[0].strip() in fields:
            parts[i] = token.sub(new, part)
    return "".join(parts)


def renumber(cfg: Config, old: str, new: str | None = None):
    """Give record `old` a new ID; rewrite its heading, the field lines and frontmatter that
    cite it, and links to its anchor. Prose mentions are returned for review, not rewritten.
    Returns (new ID, changed files, mentions as 'file:line')."""
    model = load_model(cfg)
    key = id_key(old)
    kind = key[0]
    if kind not in REF_FIELDS:
        raise PmdocsError(f"{old} is not a B, D or G ID")
    records = {"B": model.backlog + model.archive, "G": model.gates + model.gates_archive,
               "D": model.decisions}[kind]
    hits = [r for r in records if r.key == key]
    if not hits:
        raise PmdocsError(f"{old} does not exist")
    if len(hits) > 1:
        where = ", ".join(f"{h.file}:{h.start + 1}" for h in hits)
        raise PmdocsError(f"{old} appears {len(hits)} times ({where}). If this is a merge, abort it "
                          f"(git merge --abort) and renumber {old} on one branch before merging again.")
    new = new or next_id(records, kind)
    if any(r.key == id_key(new) for r in records):
        raise PmdocsError(f"{new} already exists")
    rec = hits[0]
    token = re.compile(rf"\b{kind}0*{rec.num}\b")
    old_anchor, new_anchor = slugify(f"{rec.id}. {rec.title}"), slugify(f"{new}. {rec.title}")
    meta_lines = {}
    for r in model.backlog + model.archive + model.gates + model.gates_archive + model.decisions:
        if r.meta_line is not None:
            meta_lines.setdefault(r.file, set()).add(r.meta_line)
    changed, mentions = [], []
    for rel, page in sorted(model.pages.items()):
        if rel in GENERATED:
            continue
        lines = page.text.split("\n")
        m = FM_RE.match(page.text)
        fm_last = page.text[:m.end()].rstrip("\n").count("\n") if m else 0
        done, fm_key = set(), None
        for i, line in enumerate(lines):
            new_line = line.replace("#" + old_anchor, "#" + new_anchor)
            if rel == rec.file and i == rec.start:
                new_line = new_line.replace(f"## {rec.id}.", f"## {new}.", 1)
                done.add(i)
            elif 0 < i < fm_last:
                km = re.match(r"^([A-Za-z_]+):", line)
                fm_key = km.group(1) if km else fm_key
                if fm_key in REF_KEYS[kind]:
                    new_line = token.sub(new, new_line)
                    done.add(i)
            elif i in meta_lines.get(rel, ()):
                new_line = _sub_fields(new_line, REF_FIELDS[kind], token, new)
                done.add(i)
            if i not in done and token.search(new_line):
                mentions.append(f"{rel}:{i + 1}")
            lines[i] = new_line
        text = "\n".join(lines)
        if text != page.text:
            write_text(cfg.root / rel, text)
            changed.append(rel)
    return new, changed, mentions


def cmd_renumber(args) -> int:
    cfg = load_config(default_root())
    new, changed, mentions = renumber(cfg, args.id, args.to)
    print(f"pmdocs: {args.id} -> {new} in {', '.join(changed)}")
    if mentions:
        print(f"pmdocs: {args.id} is still mentioned in prose; check by hand:")
        for m in mentions:
            print(f"  {m}")
    return 0
```

In `build_parser`:

```python
    r = sub.add_parser("renumber", help="give a backlog item, gate or decision a new ID")
    r.add_argument("id")
    r.add_argument("--to", help="the new ID (default: the next free one in this checkout)")
```

The test's expected values were checked against the current code. `next_id` pads to two digits (`f"{prefix}{n:02d}"`), so the default after B1 and B2 is `B03`. `slugify("B2. Two")` is `b2-two`, and `slugify("B03. Two")` is `b03-two`.

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_renumber.py -v`, then `uv run pytest`
Expected: PASS.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_renumber.py
git commit -m "feat: renumber a duplicate backlog item, gate or decision"
```

---

### Task 6: hook scripts: dispatcher events, wrappers, merge-driver wrapper

**Files:**
- Modify: `tool/hooks/pre-commit`
- Create: `tool/hooks/pre-merge-commit`, `tool/hooks/post-merge`, `tool/hooks/post-rewrite`, `tool/hooks/merge-ledger` (all LF, `#!/bin/sh`)
- Modify: `scripts/sync_assets.py` (`PAIRS`), `tool/pmdocs.py` (`VENDORED`), `tests/helpers.py`, the `vendor` helpers in `tests/test_pre_commit.py`, `tests/test_doc_roots.py` and `tests/test_install_hooks.py`, and `tests/test_skill_package.py` (asset list)
- Test: `tests/test_pre_commit.py`

**Interfaces:**
- Consumes: `hook pre-merge-commit|post-merge|post-rewrite` (Task 3), `merge-ledger` (Task 4).
- Produces: `GIT_HOOK_FILES = ("pre-commit", "pre-merge-commit", "post-merge", "post-rewrite", "merge-ledger")` in `tool/pmdocs.py`. `tests/helpers.py`: `HOOKS_DIR` and `vendor_hooks(root)`. A wrapper runs the dispatcher with `PMDOCS_EVENT=<event>`. `merge-ledger` is called as `sh <path>/merge-ledger %O %A %B %P`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_pre_commit.py`)

```python
from helpers import HOOKS_DIR


def test_every_hook_script_is_lf_sh():
    for name in pmdocs.GIT_HOOK_FILES:
        data = (HOOKS_DIR / name).read_bytes()
        assert data.startswith(b"#!/bin/sh\n") and b"\r" not in data, name


def test_wrappers_hand_their_event_to_the_dispatcher():
    for event in ("pre-merge-commit", "post-merge", "post-rewrite"):
        text = (HOOKS_DIR / event).read_text(encoding="utf-8")
        assert f"PMDOCS_EVENT={event}" in text and '/pre-commit"' in text


@needs_sh
def test_dispatcher_skips_a_doc_root_whose_tool_predates_the_event(repo, tmp_path):
    vendor(repo)
    write(repo, "scripts/pmdocs.py", "raise SystemExit(99)\n")   # an "old" tool: knows no post-merge
    skip = {"PMDOCS_SKIP": "1"}
    commit_all(repo, env=skip)
    write(repo, "docs/index.md", INDEX.replace("Hello.", "Changed."))
    commit_all(repo, env=skip)
    git(repo, "update-ref", "ORIG_HEAD", "HEAD~1")   # as after a merge: the doc root changed
    env = {**fake_uv(tmp_path, f'shift; shift; exec "{PY}" "$@"'), "PMDOCS_EVENT": "post-merge"}
    r = subprocess.run(["sh", "scripts/hooks/pre-commit"], cwd=repo, capture_output=True,
                       text=True, encoding="utf-8", env=env)
    # without the version guard the old tool would run and print "tool failed (exit 99)"
    assert r.returncode == 0 and "tool failed" not in r.stderr
```

Change `tests/helpers.py`:

```python
HOOK = REPO / "tool" / "hooks" / "pre-commit"
HOOKS_DIR = REPO / "tool" / "hooks"


def vendor_hooks(root):
    """Copy every vendored hook script into root/scripts/hooks, as the skill's init does."""
    d = Path(root) / "scripts" / "hooks"
    d.mkdir(parents=True, exist_ok=True)
    for src in HOOKS_DIR.iterdir():
        if src.is_file():
            (d / src.name).write_bytes(src.read_bytes())
            (d / src.name).chmod(0o755)
```

Then, in the `vendor`/`vendored` helpers of `tests/test_pre_commit.py`, `tests/test_doc_roots.py` and `tests/test_install_hooks.py`, replace the three lines that copy `HOOK` into `scripts/hooks/pre-commit` with `vendor_hooks(root)` (or `vendor_hooks(repo)`), and import it from `helpers`. In `tests/test_skill_package.py`, extend the checked asset list:

```python
    for rel in ("assets/pmdocs.py", *(f"assets/hooks/{n}" for n in pmdocs.GIT_HOOK_FILES)):
```

(Add `import pmdocs` there if it is missing.)

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_pre_commit.py -k "hook_script or wrappers or predates" -v`
Expected: FAIL. `GIT_HOOK_FILES` is not defined, and the wrapper files do not exist.

- [ ] **Step 3: Implement.** In `tool/hooks/pre-commit`, change the header comment and the loop. The full new file:

```sh
#!/bin/sh
# pmdocs pre-commit hook — vendored from pm-framework; do not edit, re-run the project-docs skill to update.
# SPDX-License-Identifier: MIT — Copyright (c) 2026 Matthew Daniels — https://github.com/mpdatx/pm-framework
#
# A dispatcher: git has one hooks path per repository, so this hook serves every doc root
# in it (each folder with docs/pmdocs.toml — the repo top, a subfolder, or both). For each
# doc root with staged changes it runs that project's own scripts/pmdocs.py. It blocks the
# commit only when a project reports a documentation error (exit 10); anything else —
# uv missing, a tool crash — lets the commit through with a message.
# The pre-merge-commit, post-merge and post-rewrite hooks beside it run this script with
# PMDOCS_EVENT set to their event.
[ "$PMDOCS_SKIP" = "1" ] && exit 0
event=${PMDOCS_EVENT:-pre-commit}
[ "$event" = post-rewrite ] && [ "$1" = amend ] && exit 0   # an amend already ran pre-commit
if ! command -v uv >/dev/null 2>&1; then
  echo "pmdocs: uv not found; docs not checked (install uv to enable)" >&2
  exit 0
fi
top=$(git rev-parse --show-toplevel) || exit 0
cd "$top" || exit 0
# core.quotePath=false: by default git quotes and octal-escapes non-ASCII paths
# ("apps/caf\303\251/…"), which would silently skip that doc root. (A path containing
# a double quote or backslash is still quoted; don't name doc roots that way.)
git -c core.quotePath=false ls-files --cached -- '*docs/pmdocs.toml' | {
  rc=0
  while IFS= read -r cfg; do
    case "$cfg" in
      docs/pmdocs.toml) root=. ;;
      */docs/pmdocs.toml) root=${cfg%/docs/pmdocs.toml} ;;
      *) continue ;;
    esac
    # only doc roots this commit (or this merge or rebase) touches
    case "$event" in
      pre-*) git diff --cached --quiet -- "$root" && continue ;;
      *) git diff --quiet ORIG_HEAD HEAD -- "$root" 2>/dev/null && continue ;;
    esac
    if [ ! -f "$root/scripts/pmdocs.py" ]; then
      echo "pmdocs: $root has docs/pmdocs.toml but no scripts/pmdocs.py; not checked" >&2
      continue
    fi
    # a doc root whose pmdocs predates this event (before 0.5) is skipped, not failed
    if [ "$event" != pre-commit ] && ! grep -q "\"$event\"" "$root/scripts/pmdocs.py"; then
      continue
    fi
    (cd "$root" && uv run --quiet scripts/pmdocs.py hook "$event" </dev/null)
    status=$?
    if [ "$status" -eq 10 ]; then
      rc=1
    elif [ "$status" -ne 0 ]; then
      echo "pmdocs ($root): tool failed (exit $status); commit allowed" >&2
    fi
  done
  exit $rc
}
```

The grep looks for the quoted event name (`"post-merge"`), which appears in `GIT_HOOK_EVENTS` from Task 3 onwards. A 0.4 tool has no such string. Keep the `DISPATCHER_MARKER` text ("this hook serves every doc root") unchanged.

`tool/hooks/pre-merge-commit` (and the same for `post-merge` and `post-rewrite`, with the event name changed in both places):

```sh
#!/bin/sh
# pmdocs pre-merge-commit hook — vendored from pm-framework; do not edit, re-run the project-docs skill to update.
# SPDX-License-Identifier: MIT — Copyright (c) 2026 Matthew Daniels — https://github.com/mpdatx/pm-framework
# Runs the pmdocs dispatcher (pre-commit, beside this file) for git's pre-merge-commit event.
PMDOCS_EVENT=pre-merge-commit exec sh "$(dirname "$0")/pre-commit" "$@"
```

`tool/hooks/merge-ledger`:

```sh
#!/bin/sh
# pmdocs merge driver — vendored from pm-framework; do not edit, re-run the project-docs skill to update.
# SPDX-License-Identifier: MIT — Copyright (c) 2026 Matthew Daniels — https://github.com/mpdatx/pm-framework
#
# git calls it as `merge-ledger %O %A %B %P` for backlog, gates and decisions files
# (.gitattributes: merge=pmdocs-ledger). It merges record by record with the owning doc
# root's own pmdocs, and falls back to git's line merge whenever that can't run, so a
# merge never loses either side.
base=$1 ours=$2 theirs=$3 path=$4
case "$path" in
  docs/*) root=. rel=$path ;;
  */docs/*) root=${path%/docs/*} rel=docs/${path##*/docs/} ;;
  *) root= ;;
esac
top=$(git rev-parse --show-toplevel 2>/dev/null)
tool="$top/$root/scripts/pmdocs.py"
if [ -n "$root" ] && [ -n "$top" ] && command -v uv >/dev/null 2>&1 \
   && [ -f "$tool" ] && grep -q '"merge-ledger"' "$tool"; then
  uv run --quiet "$tool" merge-ledger "$base" "$ours" "$theirs" "$rel"
  status=$?
  [ "$status" -le 1 ] && exit "$status"
  echo "pmdocs: per-record merge of $path failed (exit $status); merging it line by line" >&2
fi
git merge-file -L ours -L base -L theirs "$ours" "$base" "$theirs"
```

(`"merge-ledger"` in quotes appears in the tool's `add_parser("merge-ledger", …)` call from Task 4.)

In `tool/pmdocs.py`, replace the `VENDORED` line:

```python
GIT_HOOK_FILES = ("pre-commit", "pre-merge-commit", "post-merge", "post-rewrite", "merge-ledger")
VENDORED = ("scripts/pmdocs.py", *(f"scripts/hooks/{name}" for name in GIT_HOOK_FILES))
```

In `scripts/sync_assets.py`:

```python
HOOKS = ("pre-commit", "pre-merge-commit", "post-merge", "post-rewrite", "merge-ledger")
PAIRS = [
    ("tool/pmdocs.py", "skill/project-docs/assets/pmdocs.py"),
    ("tool/pmdocs.py", "scripts/pmdocs.py"),
    *((f"tool/hooks/{h}", f"skill/project-docs/assets/hooks/{h}") for h in HOOKS),
    *((f"tool/hooks/{h}", f"scripts/hooks/{h}") for h in HOOKS),
]
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run scripts/sync_assets.py`, then `uv run pytest`
Expected: PASS, including every existing dispatcher test through a real `git commit`.

- [ ] **Step 5: Commit** (the new scripts must be executable in git)

```bash
git add tool/hooks scripts/hooks skill/project-docs/assets/hooks scripts/sync_assets.py tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests
git update-index --chmod=+x tool/hooks/pre-merge-commit tool/hooks/post-merge tool/hooks/post-rewrite tool/hooks/merge-ledger scripts/hooks/pre-merge-commit scripts/hooks/post-merge scripts/hooks/post-rewrite scripts/hooks/merge-ledger skill/project-docs/assets/hooks/pre-merge-commit skill/project-docs/assets/hooks/post-merge skill/project-docs/assets/hooks/post-rewrite skill/project-docs/assets/hooks/merge-ledger
git commit -m "feat(hooks): merge hooks and the ledger merge driver wrapper"
```

---

### Task 7: install-hooks configures the merge drivers

**Files:**
- Modify: `tool/pmdocs.py`, section `# === install-hooks ===` (`install_hooks`, `hooks_status`, `uninstall_hooks`, new `set_merge_drivers` and `remove_merge_drivers`)
- Test: `tests/test_install_hooks.py`, `tests/test_doc_roots.py`

**Interfaces:**
- Consumes: `GIT_HOOK_FILES` (Task 6).
- Produces: `MERGE_DRIVERS: dict[str, tuple[str, str]]`, `set_merge_drivers(root, hooks_path: str) -> list[str]` and `remove_merge_drivers(root) -> list[str]`. Driver commands: `merge.pmdocs-generated.driver = true` and `merge.pmdocs-ledger.driver = sh "$(git rev-parse --show-toplevel)/<hooks path>/merge-ledger" %O %A %B %P`.

- [ ] **Step 1: Write the failing tests.** Append to `tests/test_install_hooks.py`; it has `vendored(repo)`, which after Task 6 copies all hook files:

```python
def config(repo, key):
    return git(repo, "config", "--get", key).strip()


def test_install_configures_both_merge_drivers(repo):
    vendored(repo)
    pmdocs.install_hooks(repo)
    assert config(repo, "merge.pmdocs-generated.driver") == "true"
    assert config(repo, "merge.pmdocs-ledger.driver") == (
        'sh "$(git rev-parse --show-toplevel)/scripts/hooks/merge-ledger" %O %A %B %P')


def test_install_stages_every_hook_script_executable(repo):
    vendored(repo)
    pmdocs.install_hooks(repo)
    modes = git(repo, "ls-files", "-s", "--", "scripts/hooks")
    for name in pmdocs.GIT_HOOK_FILES:
        assert f"100755" in next(l for l in modes.splitlines() if l.endswith("/" + name)), name


def test_status_reports_the_merge_drivers(repo):
    vendored(repo)
    assert "merge drivers: missing" in pmdocs.hooks_status(repo)
    pmdocs.install_hooks(repo)
    assert "merge drivers: configured" in pmdocs.hooks_status(repo)


def test_uninstall_removes_the_merge_drivers(repo):
    vendored(repo)
    pmdocs.install_hooks(repo)
    pmdocs.uninstall_hooks(repo)
    assert pmdocs.git(repo, "config", "--get-regexp", "^merge\\.pmdocs", check=False).strip() == ""


def test_install_warns_when_its_own_merge_hooks_are_missing(repo):
    vendored(repo)
    (repo / "scripts/hooks/post-merge").unlink()
    assert any("post-merge" in m and "re-vendor" in m for m in pmdocs.install_hooks(repo))
```

(`helpers.git` asserts success and has no `check` parameter, which is why the uninstall test calls `pmdocs.git`: `--get-regexp` exits 1 when nothing matches.)

Append to `tests/test_doc_roots.py`:

```python
def test_install_warns_when_the_shared_dispatcher_lacks_merge_hooks(mono):
    # Review Focus: core.hooksPath points at a 0.4 doc root's hooks, which have no wrappers
    foo, bar = doc_root(mono, "apps/foo", "foo"), doc_root(mono, "apps/bar", "bar")
    vendor(foo)
    vendor(bar)
    for name in ("pre-merge-commit", "post-merge", "post-rewrite", "merge-ledger"):
        (foo / "scripts/hooks" / name).unlink()
    git(mono, "config", "core.hooksPath", "apps/foo/scripts/hooks")
    msgs = pmdocs.install_hooks(bar)
    assert any("apps/foo/scripts/hooks lacks" in m and "update the doc root at apps/foo" in m for m in msgs)
    assert "apps/foo/scripts/hooks/merge-ledger" in pmdocs.git(mono, "config", "--get", "merge.pmdocs-ledger.driver")
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_install_hooks.py tests/test_doc_roots.py -k "merge or every_hook" -v`
Expected: FAIL.

- [ ] **Step 3: Implement.** After `DISPATCHER_MARKER`:

```python
MERGE_DRIVERS = {  # git config merge.<name>.{name,driver}; .gitattributes names them (D12, D13)
    "pmdocs-generated": ("pmdocs: keep ours; the site is rebuilt after the merge", "true"),
    "pmdocs-ledger": ("pmdocs: merge backlog, gates and decisions per record",
                      'sh "$(git rev-parse --show-toplevel)/{hooks}/merge-ledger" %O %A %B %P'),
}


def set_merge_drivers(root: Path, hooks_path: str) -> list:
    msgs = []
    for name, (label, driver) in MERGE_DRIVERS.items():
        driver = driver.format(hooks=hooks_path)
        if git(root, "config", "--get", f"merge.{name}.driver", check=False).strip() != driver:
            git(root, "config", f"merge.{name}.driver", driver)
            git(root, "config", f"merge.{name}.name", label)
            msgs.append(f"git merge driver {name} configured")
    return msgs


def remove_merge_drivers(root: Path) -> list:
    msgs = []
    for name in MERGE_DRIVERS:
        if git(root, "config", "--get", f"merge.{name}.driver", check=False).strip():
            git(root, "config", "--remove-section", f"merge.{name}", check=False)
            msgs.append(f"git merge driver {name} removed")
    return msgs
```

In `install_hooks`, keep the existing flow and change the following places:

1. After `if not _is_dispatcher(hook): …`, warn about the doc root's own missing scripts:

```python
    missing = [n for n in GIT_HOOK_FILES[1:] if not (root / HOOKS_PATH / n).is_file()]
    if missing:
        msgs.append(f"WARNING: {HOOKS_PATH}/ lacks {', '.join(missing)}; re-vendor the hooks from the "
                    "project-docs skill (the update workflow), or merges go unchecked")
```

2. In the `if _is_dispatcher(current_hook):` branch, after its message:

```python
            lacking = [n for n in GIT_HOOK_FILES[1:] if not (top / current / n).is_file()]
            if lacking:
                owner = current[:-len(HOOKS_PATH)].rstrip("/") or "."
                msgs.append(f"WARNING: {current} lacks {', '.join(lacking)}: update the doc root at "
                            f"{owner} to pmdocs 0.5 or later so merges are checked in this repository")
```

3. Replace the staging lines (`hook.chmod…`, `git add`, `update-index`, and the "staged as executable" message):

```python
    present = [f"{HOOKS_PATH}/{n}" for n in GIT_HOOK_FILES if (root / HOOKS_PATH / n).is_file()]
    if os.name != "nt":
        for rel in present:
            (root / rel).chmod((root / rel).stat().st_mode | 0o111)
    git(root, "add", "--", *present)
    git(root, "update-index", "--chmod=+x", "--", *present)
    msgs.append(f"{', '.join(present)} staged as executable")
    msgs += set_merge_drivers(root, current or target)
```

(`current or target` is the hooks path in effect: an existing dispatcher's, or this root's.)

In `hooks_status`, after the "Claude Code hooks" line:

```python
    drivers = all(git(root, "config", "--get", f"merge.{n}.driver", check=False).strip() for n in MERGE_DRIVERS)
```

and add `f"merge drivers: {'configured' if drivers else 'missing'}"` to `lines` after the Claude Code entry.

In `uninstall_hooks`, inside the `else:` branch that unsets `core.hooksPath` (the last doc root), add `msgs += remove_merge_drivers(root)`.

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest`
Expected: PASS. Existing messages such as `"scripts/hooks/pre-commit staged as executable"` may be asserted somewhere. If so, update those assertions to the new message, which lists every staged script.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests
git commit -m "feat(install-hooks): configure the generated and ledger merge drivers"
```

---

### Task 8: .gitattributes lines and end-to-end merges

**Files:**
- Modify: `skill/project-docs/assets/gitattributes`, `.gitattributes` (this repository dogfoods it), `tests/test_skill_package.py` (attribute lines)
- Create: `tests/test_merges.py`

**Interfaces:**
- Consumes: everything above, through real `git merge`, `git rebase` and `git worktree add` runs with the `fake_uv` shim.

- [ ] **Step 1: Add the attribute lines.** Append to `skill/project-docs/assets/gitattributes`:

```
# pmdocs: merges (B14). Generated files keep ours and are rebuilt after the merge; the
# backlog, gates and decisions merge record by record; the inbox keeps both sides' lines.
# The drivers are configured by `scripts/pmdocs.py install-hooks`.
docs/site/** merge=pmdocs-generated
docs/roadmap.md merge=pmdocs-generated
docs/backlog.md merge=pmdocs-ledger
docs/backlog-archive.md merge=pmdocs-ledger
docs/gates.md merge=pmdocs-ledger
docs/gates-archive.md merge=pmdocs-ledger
docs/decisions.md merge=pmdocs-ledger
TODO.md merge=union
```

Append the same lines to this repository's `.gitattributes`. In `tests/test_skill_package.py`, extend the tuple of required attribute lines (next to `"scripts/hooks/* text eol=lf"`) with `"docs/site/** merge=pmdocs-generated"`, `"docs/backlog.md merge=pmdocs-ledger"` and `"TODO.md merge=union"`.

- [ ] **Step 2: Write the end-to-end tests** — `tests/test_merges.py`:

```python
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


def test_todo_appends_on_both_branches_keep_both_lines(project):
    root, env = project
    on_branch(root, env, "a", {"TODO.md": "# TODO\n\n- first\n- from a\n"})
    write(root, "TODO.md", "# TODO\n\n- first\n- from main\n")
    ok(root, env, "commit", "-q", "-am", "main")
    ok(root, env, "merge", "--no-edit", "a")
    todo = (root / "TODO.md").read_text(encoding="utf-8")
    assert "- from a" in todo and "- from main" in todo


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
```

- [ ] **Step 3: Run them**

Run: `uv run pytest tests/test_merges.py -v`
Expected: PASS. If the linked-worktree or nested test fails because the driver's `git rev-parse --show-toplevel` resolves differently while git runs a merge driver, make the wrapper fall back to the directory git runs it from. Change `top=$(git rev-parse --show-toplevel 2>/dev/null)` to `top=$(git rev-parse --show-toplevel 2>/dev/null || pwd)`, and print `pwd` from the wrapper in a scratch run to see where git runs drivers. Record what you find in the commit message.

- [ ] **Step 4: Run the whole suite**

Run: `uv run pytest`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add .gitattributes skill/project-docs/assets/gitattributes tests/test_merges.py tests/test_skill_package.py
git commit -m "feat: merge attributes for generated and ledger files; end-to-end merge tests"
```

---

### Task 9: dogfood in this repository

**Files:**
- Modify: local git config only (no tracked file beyond what `install-hooks` stages)

- [ ] **Step 1: Install in this repository**

Run: `uv run scripts/pmdocs.py install-hooks`
Expected output includes `git merge driver pmdocs-generated configured` and `git merge driver pmdocs-ledger configured`, and stages `scripts/hooks/*` as executable.

- [ ] **Step 2: Check status**

Run: `uv run scripts/pmdocs.py install-hooks --status`
Expected: `merge drivers: configured`.

- [ ] **Step 3: A real merge in a scratch worktree of this repo**

Run each command separately:

```bash
git worktree add -q -b merge-probe ../pm-merge-probe
uv run ../pm-merge-probe/scripts/pmdocs.py version
```

Then add a throwaway backlog item on `merge-probe`, with the next free ID plus 100 so it never collides. Add a different one on a second scratch branch from master, and merge one into the other inside the worktree. Expect: no conflict, both items present, `docs/site/backlog.html` staged. Then clean up:

```bash
git worktree remove --force ../pm-merge-probe
git branch -D merge-probe
```

Do not merge the probe branches into master.

- [ ] **Step 4: Commit any staged hook-mode changes**

```bash
git status --short
git commit -m "chore: install the 0.5 merge hooks in this repository"
```

(Skip the commit if `git status --short` shows nothing staged.)

---

### Task 10: docs, decisions, skill, version

**Files:**
- Modify: `docs/architecture.md` (the pre-commit flow and installer sections, plus a new "Merges" subsection and the Code pointers table), `docs/product.md` (capabilities), `docs/decisions.md` (D12, D13, D15), `skill/project-docs/SKILL.md` (init step 2, update step 2), `skill/project-docs/references/convention.md` (merges), `CLAUDE.md` ("Things that look wrong" copies line), `tool/pmdocs.py` (`VERSION`), `docs/backlog.md` (B14 status), and the plan's and spec's `status:`

- [ ] **Step 1: architecture.md.** Under "The pre-commit flow" step 0, add that the same dispatcher serves `pre-merge-commit`, `post-merge` and `post-rewrite` through `PMDOCS_EVENT`, and that a doc root whose tool lacks the event is skipped. Add a step: during a merge (`MERGE_HEAD`), no fixes run; rebase, cherry-pick and revert skip the hook. Add a "Merges" subsection describing:
  - the two drivers and where they are configured (`install-hooks`, clone config);
  - `merge-ledger`'s per-record rules;
  - the sh wrapper's fallback to `git merge-file`;
  - pre-merge-commit checking only, because staged files don't reach an automatic merge commit (verified on git 2.30);
  - post-merge and post-rewrite staging the rebuilt site.
  In Code pointers, add rows for `tool/hooks/merge-ledger`, the wrappers, and the `# === ledger merge ===` and `# === renumber ===` sections.

- [ ] **Step 2: product.md.** Add a capability: "**Parallel branches**: branches that both changed docs merge without hand-resolving the generated site or appended backlog items; merges are checked; `renumber` fixes an ID added on both sides."

- [ ] **Step 3: decisions.md.** Add D12, D13 and D15 using the wording in the spec's "Decisions to record" section, each with **Context.**, **Decision.** and **Why.** paragraphs like D11. D14 belongs to release 2: leave the number unused for now. Its record will be added by the release 2 plan.

- [ ] **Step 4: SKILL.md.** Make these edits:
  - In init step 2, change the hook line to `SKILL_DIR/assets/hooks/` (every file) → `scripts/hooks/`.
  - In update step 2, add: "re-copy every file in `assets/hooks/`, and add the new `.gitattributes` lines; `install-hooks` configures the merge drivers".
  - Under Everyday duties, add: "A merge stopped by a duplicate ID: abort it, run `uv run scripts/pmdocs.py renumber <ID>` on the branch whose item should move, merge again."

- [ ] **Step 5: convention.md.** Add a short "Merges" section listing the attributes, what each driver does, and the renumber rule.

- [ ] **Step 6: CLAUDE.md.** Edit the "Things that look wrong" bullet. It should say that `scripts/hooks/*` and `skill/project-docs/assets/hooks/*` are copies of `tool/hooks/*`.

- [ ] **Step 7: Version and statuses.** Make these changes:
  - `VERSION = "0.5.0"` in `tool/pmdocs.py`, then run `uv run scripts/sync_assets.py`.
  - This plan's `status: shipped`.
  - The spec stays `in-progress`, because release 2 remains.
  - B14 `Status: in-progress`.

- [ ] **Step 8: Build, check, test, commit**

```bash
uv run scripts/pmdocs.py build
uv run scripts/pmdocs.py check
uv run pytest
git add -A
git commit -m "docs: merges (pmdocs 0.5.0) — architecture, product, D12, D13, D15, skill"
```

Expected: `check` reports no errors or warnings, and every test passes.

- [ ] **Step 9: Release locally.** Run `uv run scripts/release.py`. It tags v0.5.0 and fast-forwards `.release/`. Do **not** publish to GitHub unless the user asks. Publishing means only the squashed `public` branch, per the project's memory.
