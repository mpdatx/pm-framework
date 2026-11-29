---
title: Several agents, release 2 — coordination (pmdocs 0.6.0)
status: shipped
spec: superpowers/specs/2026-10-09-several-agents-design.md
---

# Several agents, release 2: coordination (pmdocs 0.6.0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Agents working in several worktrees of one clone get distinct IDs, see each other's claims and waiting gates before anything is merged, and the skill tells them how to work together.

**Architecture:** A new `# === workspace ===` section in `tool/pmdocs.py` reads this doc root's ledger files from every worktree's working tree and, when asked, from every local branch tip without a worktree (one `git cat-file --batch`). On top of it:
- `next-id` allocates IDs from everything it sees, plus reservations kept in `<git common dir>/pmdocs/ids.json` under an `O_EXCL` lock.
- `new-item` appends an item skeleton with the next ID.
- `claim` writes `Status: in-progress · Owner:` into this worktree's backlog.
- `status` prints the workspace.
- The SessionStart hook adds what other worktrees have claimed.

Release 1 (merges, 0.5.0) is shipped; this plan does not change it.

**Tech Stack:** Python 3.11+ (single file `tool/pmdocs.py`; dependencies markdown-it-py and pyyaml only), git ≥ 2.24 (`git worktree list --porcelain`, `git cat-file --batch`), pytest, uv.

**Spec:** `docs/superpowers/specs/2026-10-09-several-agents-design.md`. This plan covers rules 5, 6, 7, 8 and 9, the "Allocating IDs", "Claims", "Seeing the workspace" and "Guidance" sections, D14, and the settled `new-item` question.

## Global Constraints

- `tool/pmdocs.py` stays one file. Only `markdown-it-py` and `pyyaml` may be imported beyond the standard library.
- Edit `tool/`, never the copies. After any change to `tool/`, run `uv run scripts/sync_assets.py`. A test fails if `scripts/` or `skill/project-docs/assets/` differ.
- Every rule is per doc root (D11). Reservations are keyed by the doc root's prefix (`git rev-parse --show-prefix`: `""` at the top, `"apps/foo/"` below it). Claims and gates are read from that doc root's files in each worktree.
- Reservations live in `$(git rev-parse --git-common-dir)/pmdocs/ids.json` as `{"<prefix>": {"B": <highest reserved>, "D": …, "G": …}}`. The lock is `ids.json.lock`, created with `O_CREAT|O_EXCL`, retried for up to 5 s; a lock older than 30 s is stale and removed. Reservations are never released (D14).
- IDs are formatted like today's `next_id`: kind letter plus at least two digits (`B04`, `B115`).
- Branch tips are read only by `next-id`, `new-item`, `renumber`, `claim` and `status`, never by the SessionStart hook (B11's cost concern).
- `claim` never commits, and it writes only this worktree's `docs/backlog.md`.
- The SessionStart hook never fails because of the workspace. Any error in the new section drops the section, and the rest of the note is unchanged.
- Docs duty: update `docs/architecture.md` (mapped to `tool/**`) and `docs/product.md` (mapped to the skill) in the same commit as the code they describe. Task 7 collects what is left.
- Commit messages end with the session's attribution lines.

## Review Focus

- **Idle snapshot worktrees.** This repository's own `.release/` is a worktree of an older master. An item that a snapshot shows `in-progress` with no `Owner:`, or with the same owner as here, is not a rival claim, and the SessionStart note doesn't repeat what this worktree already says. Tests in Tasks 4 and 6.
- **A worktree directory deleted without `git worktree prune`.** It is skipped, with no crash and no claim read from it. Test in Task 1.
- **A detached-HEAD worktree.** It is labelled `(detached)`, and `claim`'s default owner is the worktree's directory name. Tests in Tasks 1 and 4.
- **A corrupt `ids.json`.** This includes a hand edit or a half-written file. It is a clear error naming the file, never a silent reset that could hand out reserved IDs again. Test in Task 2.
- **A doc root outside git.** `check`, `new-item` and `renumber` still work by counting this checkout, and `next-id` says it needs git. Test in Task 2.

---

### Task 1: Reading the workspace

**Files:**
- Modify: `tool/pmdocs.py`. Add a new section `# === workspace ===` right before `# === renumber ===`.
- Create: `tests/test_workspace.py`

**Interfaces:**
- Consumes:
  - `git(root, *args, check=True)`;
  - `repo_top(root)`, `repo_prefix(root)`, `read_text`, `parse_items`;
  - `ITEM_HEAD`, `GATE_HEAD`, `DECISION_HEAD`;
  - `BACKLOG_REL`, `ARCHIVE_REL`, `GATES_REL`, `GATES_ARCHIVE_REL`, `DECISIONS_REL`.
- Produces (Tasks 2–6 rely on these names):
  - `Worktree(path: Path, branch: str | None, current: bool)`.
  - `worktrees(root) -> list[Worktree]`: existing worktrees only, with the current one first.
  - `local_branches(root) -> list[str]`.
  - `read_blobs(root, specs: list[str]) -> dict[str, str | None]`.
  - `LEDGER_KINDS: dict[str, tuple[tuple[str, ...], re.Pattern]]`.
  - `Snapshot(where: str, branch: str | None, current: bool, texts: dict)`, with:
    - `.items(rel, head) -> list[Item]`;
    - `.label -> str`. A worktree gives `"<where> (<branch or 'detached'>)"` and a branch tip gives `"branch <name> (no worktree)"`.
  - `snapshots(root, branches=True) -> list[Snapshot]`: the current worktree first, then the other worktrees, then branches that no worktree has checked out.

- [ ] **Step 1: Write the failing tests** — `tests/test_workspace.py`:

```python
"""Reading the workspace: every worktree and local branch of one clone (B14 release 2)."""
import shutil

import pytest

import pmdocs
from helpers import commit_all, git, write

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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_workspace.py -v`
Expected: FAIL. `pmdocs.worktrees` does not exist.

- [ ] **Step 3: Implement.** New section before `# === renumber ===`:

```python
# === workspace ===

LEDGER_KINDS = {"B": ((BACKLOG_REL, ARCHIVE_REL), ITEM_HEAD), "G": ((GATES_REL, GATES_ARCHIVE_REL), GATE_HEAD),
                "D": ((DECISIONS_REL,), DECISION_HEAD)}
LEDGER_RELS = (BACKLOG_REL, ARCHIVE_REL, GATES_REL, GATES_ARCHIVE_REL, DECISIONS_REL)


@dataclass
class Worktree:
    path: Path            # the worktree's top
    branch: str | None    # short branch name; None when detached
    current: bool         # the worktree this command runs in


def worktrees(root: Path) -> list:
    """Every worktree of the repository whose directory still exists, this one first.
    Bare entries and deleted-but-unpruned worktrees are skipped."""
    here = repo_top(root).resolve()
    out, cur = [], {}
    for line in git(root, "worktree", "list", "--porcelain").split("\n") + [""]:
        if line.startswith("worktree "):
            cur = {"path": Path(line[len("worktree "):])}
        elif line.startswith("branch "):
            cur["branch"] = line[len("branch "):].removeprefix("refs/heads/")
        elif line == "bare":
            cur["bare"] = True
        elif not line and cur:
            p = cur["path"]
            if not cur.get("bare") and p.is_dir():
                out.append(Worktree(p, cur.get("branch"), p.resolve() == here))
            cur = {}
    return sorted(out, key=lambda w: not w.current)


def local_branches(root: Path) -> list:
    return [b for b in git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads").split("\n") if b]


def read_blobs(root: Path, specs: list) -> dict:
    """`<rev>:<path>` → text (UTF-8, BOM stripped, LF), or None when absent; one
    `git cat-file --batch` for all of them."""
    if not specs:
        return {}
    r = subprocess.run(["git", "cat-file", "--batch"], cwd=root, capture_output=True,
                       input=("\n".join(specs) + "\n").encode("utf-8"))
    if r.returncode != 0:
        raise PmdocsError(f"git cat-file failed: {r.stderr.decode('utf-8', 'replace').strip()}")
    out, data, pos = {}, r.stdout, 0
    for spec in specs:
        nl = data.index(b"\n", pos)
        header = data[pos:nl].decode("utf-8", "replace").split()
        pos = nl + 1
        if header[-1] in ("missing", "ambiguous"):
            out[spec] = None
            continue
        size = int(header[2])
        body = data[pos:pos + size]
        pos += size + 1
        out[spec] = (body.decode("utf-8", "replace").lstrip("﻿").replace("\r\n", "\n")
                     if header[1] == "blob" else None)
    return out


@dataclass
class Snapshot:
    """This doc root's ledger files as one worktree or one branch tip has them."""
    where: str              # worktree: its path from this worktree's top; branch: "branch <name>"
    branch: str | None
    current: bool
    texts: dict             # doc-root-relative ledger path -> text (absent files left out)
    is_worktree: bool = True

    @property
    def label(self) -> str:
        if not self.is_worktree:
            return f"{self.where} (no worktree)"
        return f"{self.where} ({self.branch or 'detached'})"

    def items(self, rel: str, head: re.Pattern) -> list:
        return parse_items(self.texts[rel], rel, head) if rel in self.texts else []


def _relative(path: Path, start: Path) -> str:
    try:
        return norm(os.path.relpath(path.resolve(), start.resolve()))
    except ValueError:  # another drive on Windows
        return path.resolve().as_posix()


def snapshots(root: Path, branches: bool = True) -> list:
    """The ledger files of this doc root in every worktree (working-tree files, uncommitted
    edits included), then, with `branches`, at every local branch tip that no worktree has
    checked out. This worktree comes first."""
    prefix = repo_prefix(root)
    trees = worktrees(root)
    here = next((w.path for w in trees if w.current), repo_top(root))
    out = []
    for w in trees:
        base = w.path / prefix
        texts = {rel: read_text(base / rel) for rel in LEDGER_RELS if (base / rel).is_file()}
        out.append(Snapshot(_relative(w.path, here), w.branch, w.current, texts))
    if branches:
        busy = {w.branch for w in trees}
        names = [b for b in local_branches(root) if b not in busy]
        blobs = read_blobs(root, [f"{b}:{prefix}{rel}" for b in names for rel in LEDGER_RELS])
        for b in names:
            texts = {rel: t for rel in LEDGER_RELS if (t := blobs[f"{b}:{prefix}{rel}"]) is not None}
            out.append(Snapshot(f"branch {b}", b, False, texts, is_worktree=False))
    return out
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_workspace.py -v`, then `uv run pytest`
Expected: PASS.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_workspace.py
git commit -m "feat: read this doc root's ledger files across worktrees and branches"
```

---

### Task 2: next-id with reservations

**Files:**
- Modify: `tool/pmdocs.py`. Changes:
  - `# === workspace ===`: add `next_ids`, `allocate_ids` and the lock;
  - `renumber`: its default `--to` comes from `allocate_ids`;
  - `build_parser`: add `next-id`;
  - add `cmd_next_id`;
  - add `from contextlib import contextmanager` to the imports.
- Test: `tests/test_workspace.py`

**Interfaces:**
- Consumes: `snapshots`, `LEDGER_KINDS` (Task 1); `in_work_tree`, `load_model`, `next_id`.
- Produces:
  - `IDS_REL = "pmdocs/ids.json"`, `LOCK_WAIT = 5.0`, `LOCK_STALE = 30.0`.
  - `common_dir(root) -> Path`.
  - `next_ids(root, kind: str, count: int = 1) -> list[str]`. It reserves the IDs it returns and needs git.
  - `allocate_ids(cfg, kind, count=1) -> list[str]`. It calls `next_ids` inside a git work tree and counts this checkout outside one.
  - CLI `next-id B|D|G [--count N]` prints one ID per line.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_workspace.py`, adding `import json`, `import os`, `import threading`, `import time` at the top and `from helpers import run_cli` to the helpers import)

```python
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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_workspace.py -k "next_id or reserv or lock or corrupt or outside or renumber" -v`
Expected: FAIL. `next_ids` does not exist.

- [ ] **Step 3: Implement.** Append to `# === workspace ===`:

```python
IDS_REL = "pmdocs/ids.json"   # in the git common dir: shared by every worktree, never committed (D14)
LOCK_WAIT = 5.0               # seconds to wait for the lock
LOCK_STALE = 30.0             # a lock older than this was left by a crash


def common_dir(root: Path) -> Path:
    d = Path(git(root, "rev-parse", "--git-common-dir").strip())
    return d if d.is_absolute() else Path(root) / d


@contextmanager
def _locked(path: Path):
    """Hold `<path>.lock`, created with O_CREAT|O_EXCL so one process at a time gets it."""
    lock = path.with_name(path.name + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + LOCK_WAIT
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):  # Windows: PermissionError while it is being deleted
            try:
                if time.time() - lock.stat().st_mtime > LOCK_STALE:
                    lock.unlink()
                    continue
            except FileNotFoundError:
                continue
            if time.time() > deadline:
                raise PmdocsError(f"{lock} is held by another pmdocs; delete it if none is running")
            time.sleep(0.05)
    try:
        yield
    finally:
        try:
            lock.unlink()
        except FileNotFoundError:
            pass


def next_ids(root: Path, kind: str, count: int = 1) -> list:
    """Rule 5: `count` new IDs of kind B, D or G, one more than the highest in any worktree,
    any local branch, or any earlier reservation; reserved before they are returned."""
    if kind not in LEDGER_KINDS:
        raise PmdocsError(f"{kind} is not B, D or G")
    if count < 1:
        raise PmdocsError("--count must be at least 1")
    path = common_dir(root) / IDS_REL
    prefix = repo_prefix(root)
    rels, head = LEDGER_KINDS[kind]
    with _locked(path):
        try:
            data = json.loads(read_text(path)) if path.is_file() else {}
        except ValueError:
            raise PmdocsError(f"{path} is not valid JSON; fix it by hand (it holds the highest reserved "
                              "ID per kind) rather than deleting it") from None
        mine = data.setdefault(prefix, {})
        seen = {it.num for s in snapshots(root) for rel in rels for it in s.items(rel, head)}
        top = max(seen | {int(mine.get(kind, 0))})
        mine[kind] = top + count
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    return [f"{kind}{n:02d}" for n in range(top + 1, top + count + 1)]


def allocate_ids(cfg: Config, kind: str, count: int = 1) -> list:
    """next_ids across the workspace; outside a git work tree, one more than this checkout's highest."""
    if in_work_tree(cfg.root):
        return next_ids(cfg.root, kind, count)
    model = load_model(cfg)
    records = {"B": model.backlog + model.archive, "G": model.gates + model.gates_archive,
               "D": model.decisions}[kind]
    first = int(next_id(records, kind)[1:])
    return [f"{kind}{n:02d}" for n in range(first, first + count)]


def cmd_next_id(args) -> int:
    for ident in next_ids(default_root(), args.kind, args.count):
        print(ident)
    return 0
```

In `renumber`, replace `new = new or next_id(records, kind)` with `new = new or allocate_ids(cfg, kind)[0]`.

In `build_parser`, after the `renumber` entry. Its `--to` help also changes, to "the new ID (default: the next free one across the workspace)":

```python
    n = sub.add_parser("next-id", help="allocate and reserve the next free ID(s) across all worktrees")
    n.add_argument("kind", choices=["B", "D", "G"])
    n.add_argument("--count", type=int, default=1)
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_workspace.py tests/test_renumber.py -v`, then `uv run pytest`
Expected: PASS. In `tests/test_renumber.py`, `new == "B03"` still holds: the fixture repo has no other worktrees or branches, and no reservations.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_workspace.py
git commit -m "feat: next-id allocates and reserves IDs across worktrees and branches"
```

---

### Task 3: new-item

**Files:**
- Modify: `tool/pmdocs.py`. Add `new_item` and `cmd_new_item` in `# === workspace ===`, and the parser entry.
- Test: `tests/test_workspace.py`

**Interfaces:**
- Consumes: `allocate_ids` (Task 2).
- Produces: `new_item(cfg, title: str, today: str | None = None) -> str`, which returns the new ID. CLI `new-item "Title"` prints the ID.

- [ ] **Step 1: Write the failing tests** (append)

```python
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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_workspace.py -k new_item -v`
Expected: FAIL. `new_item` does not exist.

- [ ] **Step 3: Implement** (append to `# === workspace ===`)

```python
def new_item(cfg: Config, title: str, today: str | None = None) -> str:
    """Settled in G01: allocate the next B-ID (next_ids) and append the item skeleton to the
    end of docs/backlog.md in one step. Returns the ID."""
    title = " ".join(title.split())
    if not title:
        raise PmdocsError("the item needs a title")
    path = cfg.root / BACKLOG_REL
    if not path.is_file():
        raise PmdocsError(f"{BACKLOG_REL} does not exist")
    ident = allocate_ids(cfg, "B")[0]
    text = read_text(path).rstrip("\n")
    write_text(path, f"{text}\n\n## {ident}. {title}\nStatus: open · Added: {today or date.today().isoformat()}\n")
    return ident


def cmd_new_item(args) -> int:
    print(new_item(load_config(default_root()), args.title))
    return 0
```

In `build_parser`:

```python
    ni = sub.add_parser("new-item", help="add a backlog item with the next free ID; prints the ID")
    ni.add_argument("title")
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_workspace.py -v`, then `uv run pytest`
Expected: PASS.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_workspace.py
git commit -m "feat: new-item adds a backlog item with a workspace-wide ID"
```

---

### Task 4: Owner and claim

**Files:**
- Modify: `tool/pmdocs.py`:
  - `# === workspace ===`: add `ACTIVE_STATUSES`, `_set_fields`, `default_owner`, `claim`, `claim_findings` and `cmd_claim`;
  - `repo_findings`: add `claim_findings`;
  - `build_parser`: add `claim`.
- Test: `tests/test_claim.py` (new)

**Interfaces:**
- Consumes: `snapshots`, `worktrees` (Task 1).
- Produces:
  - `ACTIVE_STATUSES = ("in-progress", "blocked")`.
  - `_set_fields(line, updates: dict) -> str`.
  - `default_owner(root) -> str`.
  - `claim(cfg, ident, owner=None, force=False) -> tuple[str, str | None]`, returning (owner, the owner taken over or None).
  - `claim_findings(cfg, model) -> list[Finding]`.
  - CLI `claim ID [--owner NAME] [--force]`.
- A rival claim is an item with the same ID in another worktree or on a branch without a worktree, whose status is `in-progress` or `blocked` and whose `Owner:` is set and differs from the claimer's. An item in progress elsewhere with no `Owner:` is not a claim (Review Focus: snapshot worktrees, and items started before 0.6).

- [ ] **Step 1: Write the failing tests** — `tests/test_claim.py`:

```python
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
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_claim.py -v`
Expected: FAIL. `_set_fields` and `claim` do not exist.

- [ ] **Step 3: Implement** (append to `# === workspace ===`)

```python
ACTIVE_STATUSES = ("in-progress", "blocked")


def _set_fields(line: str, updates: dict) -> str:
    """Set fields on an item's field line, keeping its other fields and separators. A new
    field goes right after Status."""
    parts = re.split(r"(\s+[·|]\s+)", line)
    names = [p.split(":", 1)[0].strip() if i % 2 == 0 and ":" in p else None for i, p in enumerate(parts)]
    for key, value in updates.items():
        if key in names:
            parts[names.index(key)] = f"{key}: {value}"
        else:
            at = names.index("Status") + 1 if "Status" in names else len(parts)
            parts[at:at] = [" · ", f"{key}: {value}"]
            names[at:at] = [None, key]
    return "".join(parts)


def default_owner(root: Path) -> str:
    """The worktree's branch, or its directory name when HEAD is detached."""
    branch = git(root, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip()
    return branch if branch and branch != "HEAD" else repo_top(root).name


def claim(cfg: Config, ident: str, owner: str | None = None, force: bool = False):
    """Rule 6: set `Status: in-progress · Owner:` on item `ident` in this worktree's backlog.
    Refused when another worktree or branch has the item in progress or blocked under a
    different Owner, unless `force`. Never commits. Returns (owner, owner taken over or None)."""
    root = cfg.root
    owner = " ".join((owner or default_owner(root)).split())
    if not owner or re.search(r"[·|:]", owner):
        raise PmdocsError(f"Owner {owner!r} must be non-empty, without ·, | or :")
    key = id_key(ident)
    path = root / BACKLOG_REL
    text = read_text(path) if path.is_file() else ""
    mine = next((it for it in parse_items(text, BACKLOG_REL) if it.key == key), None)
    if mine is None:
        raise PmdocsError(f"{ident} is not in {BACKLOG_REL} here")
    if mine.status in CLOSED_STATUSES:
        raise PmdocsError(f"{mine.id} is {mine.status}; reopen it before claiming it")
    rivals = []
    if mine.status in ACTIVE_STATUSES and mine.fields.get("Owner") not in (None, "", owner):
        rivals.append((mine.fields["Owner"], "this worktree"))
    for snap in snapshots(root):
        if snap.current:
            continue
        for it in snap.items(BACKLOG_REL, ITEM_HEAD):
            if it.key == key and it.status in ACTIVE_STATUSES and it.fields.get("Owner") not in (None, "", owner):
                rivals.append((it.fields["Owner"], snap.label))
    if rivals and not force:
        who = "; ".join(f"{o} in {where}" for o, where in rivals)
        raise PmdocsError(f"{mine.id} is already claimed: {who}. Pick another item, or take it over "
                          "with --force if that work is abandoned.")
    lines = text.split("\n")
    if mine.meta_line is None:
        lines.insert(mine.start + 1, f"Status: in-progress · Owner: {owner}")
    else:
        lines[mine.meta_line] = _set_fields(lines[mine.meta_line], {"Status": "in-progress", "Owner": owner})
    write_text(path, "\n".join(lines))
    return owner, (rivals[0][0] if rivals else None)


def claim_findings(cfg: Config, model: Model) -> list:
    """Rule 6: with several worktrees, an in-progress item should say whose it is."""
    try:
        if len(worktrees(cfg.root)) < 2:
            return []
    except PmdocsError:
        return []
    return [Finding("WARN", f"{it.file}:{it.start + 1}",
                    f"{it.id} is in-progress with no Owner: while other worktrees exist; "
                    f"claim it (uv run scripts/pmdocs.py claim {it.id})")
            for it in model.backlog if it.status == "in-progress" and not it.fields.get("Owner")]


def cmd_claim(args) -> int:
    owner, previous = claim(load_config(default_root()), args.id, args.owner, args.force)
    taken = f", taken over from {previous}" if previous else ""
    print(f"pmdocs: {args.id} is in progress, owner {owner}{taken}; written to {BACKLOG_REL}, not committed")
    return 0
```

In `repo_findings`, change the return to `return staleness(cfg, changed) + coverage(cfg) + drift_stale_progress(model, now) + claim_findings(cfg, model)`.

In `build_parser`:

```python
    cl = sub.add_parser("claim", help="mark a backlog item in progress with an Owner (not committed)")
    cl.add_argument("id")
    cl.add_argument("--owner", help="who has it (default: this worktree's branch)")
    cl.add_argument("--force", action="store_true", help="take over another worktree's claim")
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_claim.py -v`, then `uv run pytest`
Expected: PASS. `tests/test_check.py` may assert "no errors or warnings" on a repo with a single worktree, which is unaffected.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_claim.py
git commit -m "feat: claim a backlog item with an Owner, refused when another worktree has it"
```

---

### Task 5: status

**Files:**
- Modify: `tool/pmdocs.py`:
  - `# === workspace ===`: add `default_branch`, `Place`, `Workspace`, `claim_text`, `workspace_state`, `_conflicts`, `format_status` and `cmd_status`;
  - `build_parser`: add `status`.
- Test: `tests/test_status.py` (new)

**Interfaces:**
- Consumes: `snapshots`, `read_blobs`, `ACTIVE_STATUSES`.
- Produces (Task 6 and B13's board rely on these):
  - `Place(snap: Snapshot, active: list[Item], new: list[Item], gates: list[Item])`.
  - `Workspace(places: list[Place], conflicts: list[str])`.
  - `workspace_state(root, branches=True) -> Workspace`.
  - `claim_text(item) -> str`, e.g. `"in-progress, owner: a"` or `"blocked on G04"`.
  - `format_status(ws) -> str`.
  - CLI `status`.

- [ ] **Step 1: Write the failing tests** — `tests/test_status.py`:

```python
"""status: the workspace at a glance (B14 release 2)."""
import pmdocs
from helpers import commit_all, git, run_cli, write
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


def test_status_cli(ws):
    repo, _ = ws
    r = run_cli(repo, "status")
    assert r.returncode == 0 and ". (main) — this worktree" in r.stdout and "branch b (no worktree)" in r.stdout
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_status.py -v`
Expected: FAIL. `workspace_state` does not exist.

- [ ] **Step 3: Implement** (append to `# === workspace ===`)

```python
def default_branch(root: Path):
    """origin's HEAD branch if it exists locally, else main, else master; None if none does."""
    ref = git(root, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD", check=False).strip()
    names = ([ref.split("/", 1)[1]] if "/" in ref else []) + ["main", "master"]
    return next((n for n in names if git(root, "rev-parse", "--verify", "-q", f"refs/heads/{n}",
                                         check=False).strip()), None)


@dataclass
class Place:
    snap: Snapshot
    active: list   # backlog items in-progress or blocked
    new: list      # items (backlog or archive) the default branch doesn't have yet
    gates: list    # gates waiting on the user


@dataclass
class Workspace:
    places: list
    conflicts: list


def claim_text(it) -> str:
    state = f"blocked on {it.fields['Gate']}" if it.status == "blocked" and it.fields.get("Gate") else it.status
    return state + (f", owner: {it.fields['Owner']}" if it.fields.get("Owner") else "")


def _num(key: str) -> tuple:
    return key[0], int(key[1:])


def _conflicts(places: list) -> list:
    out, titles, owners = [], {}, {}
    for p in places:
        for it in p.new:
            titles.setdefault(it.key, {}).setdefault(it.title, []).append(p.snap.label)
        for it in p.active:
            owners.setdefault(it.key, {}).setdefault(it.fields.get("Owner", ""), []).append(p.snap.label)
    for key in sorted(titles, key=_num):
        if len(titles[key]) > 1:
            out.append(f"{key} is used for different items: "
                       + "; ".join(f'"{t}" in {", ".join(w)}' for t, w in sorted(titles[key].items())))
    for key in sorted(owners, key=_num):
        if len(owners[key]) > 1:
            out.append(f"{key} is claimed by different owners: "
                       + "; ".join(f"{o or 'no owner'} in {', '.join(w)}" for o, w in owners[key].items()))
    return out


def workspace_state(root: Path, branches: bool = True) -> Workspace:
    """Per worktree (and, with `branches`, per branch without one): its claims, its items
    the default branch doesn't have, and its waiting gates; plus the conflicts between
    them. SessionStart (branches=False), `status` and B13's board read this."""
    snaps = snapshots(root, branches)
    base, base_keys = (default_branch(root) if branches else None), None
    if base:
        prefix = repo_prefix(root)
        blobs = read_blobs(root, [f"{base}:{prefix}{rel}" for rel in (BACKLOG_REL, ARCHIVE_REL)])
        base_keys = {it.key for t in blobs.values() if t for it in parse_items(t, "", ITEM_HEAD)}
    places = []
    for s in snaps:
        backlog = s.items(BACKLOG_REL, ITEM_HEAD)
        new = ([] if base_keys is None or s.branch == base
               else [it for it in backlog + s.items(ARCHIVE_REL, ITEM_HEAD) if it.key not in base_keys])
        places.append(Place(s, [it for it in backlog if it.status in ACTIVE_STATUSES], new,
                            [g for g in s.items(GATES_REL, GATE_HEAD) if g.status == "waiting"]))
    return Workspace(places, _conflicts(places))


def format_status(ws: Workspace) -> str:
    lines = []
    for p in ws.places:
        lines.append(p.snap.label + (" — this worktree" if p.snap.current else ""))
        lines += [f"  {it.id} {it.title} ({claim_text(it)})" for it in p.active]
        lines += [f"  new: {it.id} {it.title}" for it in p.new]
        lines += [f"  waiting: {g.id} {g.title}" for g in p.gates]
        if not (p.active or p.new or p.gates):
            lines.append("  nothing in flight")
    if ws.conflicts:
        lines.append("Conflicts:")
        lines += [f"  - {c}" for c in ws.conflicts]
    return "\n".join(lines)


def cmd_status(args) -> int:
    print(format_status(workspace_state(default_root())))
    return 0
```

In `build_parser`: `sub.add_parser("status", help="claims, new items and waiting gates in every worktree and branch")`.

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_status.py -v`, then `uv run pytest`
Expected: PASS.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_status.py
git commit -m "feat: status shows claims, new items, waiting gates and conflicts across the workspace"
```

---

### Task 6: SessionStart shows the other worktrees

**Files:**
- Modify: `tool/pmdocs.py`:
  - `# === workspace ===`: add `other_worktrees_note`;
  - `hook_session_start`: add the section, and add owners to the "In flight" lines through `claim_text`.
- Test: `tests/test_agent_hooks.py`

**Interfaces:**
- Consumes: `workspace_state(root, branches=False)`, `claim_text` (Task 5).
- Produces: `other_worktrees_note(root) -> list[str]`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_agent_hooks.py`; add `import pmdocs` and `from test_workspace import HEAD as BHEAD, item, ws  # noqa: F401` at the top)

```python
def session(root):
    r = run_cli(root, "hook", "session-start", input=json.dumps({"cwd": str(root)}))
    assert r.returncode == 0
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout else ""


def test_session_start_lists_claims_and_gates_in_other_worktrees(ws):
    repo, wt = ws
    write(wt, "docs/backlog.md", BHEAD + item(1, "One") + item(2, "Two", "in-progress", " · Owner: a"))
    write(wt, "docs/gates.md", GATES)
    ctx = session(repo)
    assert "In other worktrees (claimed there; don't start these):\n- B2 Two (in-progress, owner: a) — ../wt-a" in ctx
    assert "Waiting gates elsewhere:\n- G04 Pass 8: does Dry/Wet alone explain it? — ../wt-a" in ctx


def test_session_start_does_not_repeat_what_this_worktree_says(ws):
    # Review Focus: an idle snapshot worktree mirrors this one
    repo, wt = ws
    for root in (repo, wt):
        write(root, "docs/backlog.md", BHEAD + item(1, "One", "in-progress", " · Owner: main"))
    ctx = session(repo)
    assert "B1 One (in-progress, owner: main)" in ctx and "In other worktrees" not in ctx


def test_session_start_survives_a_broken_workspace(ws, monkeypatch):
    repo, wt = ws
    write(repo, "docs/backlog.md", BHEAD + item(1, "One", "in-progress"))
    monkeypatch.setattr(pmdocs, "workspace_state", lambda *a, **k: 1 / 0)
    out = json.loads(pmdocs.hook_session_start(json.dumps({"cwd": str(repo)}), repo))
    assert "B1 One (in-progress)" in out["hookSpecificOutput"]["additionalContext"]
```

The existing `test_session_start_silent_when_nothing_is_in_flight` already covers the single-worktree case. Keep it unchanged.

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_agent_hooks.py -k session_start -v`
Expected: the first two new tests FAIL. The third passes, since nothing is called yet.

- [ ] **Step 3: Implement.** Append to `# === workspace ===`:

```python
def other_worktrees_note(root: Path) -> list:
    """SessionStart lines (rule 6 and 9): claims and waiting gates in the other worktrees,
    leaving out what this worktree's own files already say. [] with one worktree. Reads
    working-tree files only, never branch tips."""
    ws = workspace_state(root, branches=False)
    here = next((p for p in ws.places if p.snap.current), None)
    if here is None or len(ws.places) < 2:
        return []
    mine = {(it.key, it.status, it.fields.get("Owner", "")) for it in here.active}
    my_gates = {g.key for g in here.gates}
    claims, gates = [], []
    for p in ws.places:
        if p.snap.current:
            continue
        claims += [f"- {it.id} {it.title} ({claim_text(it)}) — {p.snap.where}" for it in p.active
                   if (it.key, it.status, it.fields.get("Owner", "")) not in mine]
        gates += [f"- {g.id} {g.title} — {p.snap.where}" for g in p.gates if g.key not in my_gates]
    out = []
    if claims:
        out += ["In other worktrees (claimed there; don't start these):", *claims]
    if gates:
        out += ["Waiting gates elsewhere:", *gates]
    return out
```

In `hook_session_start`, make two changes. First, in the "In flight" loop, replace the `state = …` line and the `lines.append(…)` with:

```python
                lines.append(f"- {it.id} {it.title} ({claim_text(it)})")
```

Second, right after that loop (before `n = inbox_count(root)`):

```python
        try:
            lines += other_worktrees_note(root)
        except Exception:
            pass  # the workspace view is extra; the note must never fail because of it
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run pytest tests/test_agent_hooks.py -v`, then `uv run pytest`
Expected: PASS. The existing assertion `"B03 Decide the patch (blocked on G04)"` still holds through `claim_text`.

- [ ] **Step 5: Sync and commit**

```bash
uv run scripts/sync_assets.py
git add tool/pmdocs.py scripts/pmdocs.py skill/project-docs/assets/pmdocs.py tests/test_agent_hooks.py
git commit -m "feat(hook): SessionStart lists claims and waiting gates in other worktrees"
```

---

### Task 7: Guidance, docs, D14, version

**Files:**
- Modify:
  - `skill/project-docs/references/convention.md`: a new "Several agents" section, plus the Backlog items section's `Owner:` field;
  - `skill/project-docs/SKILL.md`: triage step 3, Everyday duties, and a new **coordinate agents** workflow;
  - `skill/project-docs/assets/claude-md-snippet.md` and this repository's `CLAUDE.md` "Docs duties" section: two lines;
  - `docs/decisions.md`: D14;
  - `docs/architecture.md`: a Workspace subsection, components and Code pointers;
  - `docs/product.md`: a capability;
  - `tool/pmdocs.py`: `VERSION = "0.6.0"`, and the module docstring's first line;
  - `tests/test_skill_package.py`.

- [ ] **Step 1: Test that the guidance is there** (append to `tests/test_skill_package.py`)

```python
def test_skill_teaches_several_agents():
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    snippet = (SKILL / "assets" / "claude-md-snippet.md").read_text(encoding="utf-8")
    for text in (skill, snippet):
        assert "next-id" in text and "claim" in text
    assert "## Several agents" in convention and "Owner:" in convention
    assert "coordinate agents" in skill and "new-item" in skill and "pmdocs.py status" in skill
```

Run: `uv run pytest tests/test_skill_package.py -k several -v`. Expected: FAIL.

- [ ] **Step 2: convention.md.** Add `Owner:` to the Backlog items section's list of fields, worded "optional: who has the item, set by `claim`; stays when the item closes". Then add this section after "## Merges":

```markdown
## Several agents

When several agents work in one repository at once — each in its own git worktree, or as
subagents of one coordinator — these rules keep them from colliding. With one agent they
change nothing.

1. **IDs come from `next-id`.** `uv run scripts/pmdocs.py next-id B` (or `D`, `G`; `--count
   N`) prints the next free ID after everything in every worktree's files, every local
   branch and every earlier reservation, and reserves it. `new-item "Title"` does that and
   appends the item skeleton. Never count IDs by hand. Reservations live in the clone's git
   dir (`pmdocs/ids.json`), shared by its worktrees; an unused ID is a gap, which is fine.
2. **Claim before starting.** `uv run scripts/pmdocs.py claim B07` sets `Status:
   in-progress · Owner: <branch>` in this worktree's backlog (`--owner NAME` to name
   someone else). It is refused if another worktree or branch has the item in progress
   under a different owner; `--force` takes over abandoned work and says from whom. It
   doesn't commit; other worktrees see the claim at once anyway.
3. **Look before opening a gate.** `uv run scripts/pmdocs.py status` lists, per worktree
   and branch, the claims, the items not yet on the default branch, the waiting gates,
   and conflicts (an ID used for different items, an item claimed twice). Reuse a waiting
   gate on the same question instead of opening another; commit a new gate promptly so
   the session the user answers in can see it.
4. **One writer per ledger file per worktree.** Subagents sharing a coordinator's
   worktree don't edit `docs/backlog.md`, `decisions.md`, `gates.md` or `TODO.md`: they
   report new work, decisions and questions in their results, and the coordinator records
   them.
5. **Doc duty travels with the code.** Whoever writes code updates the pages mapped to it
   in the same commit. A subagent that doesn't commit lists the pages it updated or
   couldn't; the coordinator checks the Stop hook's stale list before committing.

Each session starts with a note listing what other worktrees have claimed and which gates
wait there; don't start those items.

**Example.** A coordinator in the main worktree splits B07 and B08 between two workers:

    uv run scripts/pmdocs.py status                      # nothing claimed elsewhere
    git worktree add ../app-b07 -b b07
    git worktree add ../app-b08 -b b08
    # brief each worker: "In ../app-b07, run `uv run scripts/pmdocs.py claim B07` first.
    #  Update the pages mapped to the code you change in the same commit. New work you
    #  find: run `uv run scripts/pmdocs.py new-item "…"` (it picks a free ID) or report it."
    # … the workers commit on their branches …
    git merge b07 && git merge b08                       # ledgers merge per record; the site is rebuilt
    uv run scripts/pmdocs.py check

If a merge stops on a duplicate ID anyway (an agent counted by hand, or worked in another
clone), follow the message: abort, `renumber` on one branch, merge again.
```

- [ ] **Step 3: SKILL.md.** Make these edits:
  - Line 15's command list: `<build|check|install-hooks|version|next-id|new-item|claim|status>`.
  - Add a row to the "Which workflow" table: `| Splitting work among several agents (worktrees or subagents) | **coordinate agents** |`.
  - Replace triage step 3's sentence "The next ID is one more than the highest B-number in backlog and archive. Never reuse one." with "Get each ID from `uv run scripts/pmdocs.py next-id B` (or add the item with `new-item "Title"` and fill it in); never count by hand — another worktree may have taken the next number."
  - Add these Everyday duties bullets after the "Backlog:" bullet:
    - "New IDs (B, D, G) come from `uv run scripts/pmdocs.py next-id <kind>`; `new-item "Title"` adds a backlog item in one step."
    - "Before starting an item, `uv run scripts/pmdocs.py claim Bnn`. If it is refused, the item is someone else's: pick another or ask the user."
    - "Several agents: check `uv run scripts/pmdocs.py status` before opening a gate (reuse a waiting one) and commit new gates promptly. As a subagent, don't edit ledger files (`docs/backlog.md`, `decisions.md`, `gates.md`, `TODO.md`); report what to record."
  - Add a new workflow section before "## Everyday duties":

```markdown
## coordinate agents

For splitting work among subagents or among agents in separate worktrees. Read
`SKILL_DIR/references/convention.md` "Several agents" first.

1. `uv run scripts/pmdocs.py status`: see what is already claimed and which gates wait.
2. Give each worker one backlog item. For a worker in its own worktree, the brief says:
   claim the item first (`claim Bnn`); update the pages mapped to the code it changes in
   the same commit; add new work with `new-item` or report it. For a subagent in your
   worktree, the brief says: don't edit ledger files — report new work, decisions and
   questions for the user in the result; list the doc pages you updated or couldn't.
3. Record what subagents report: items via `new-item`, decisions via `next-id D`, gates
   via `next-id G` (after checking `status` for one already waiting).
4. Merge workers' branches one at a time; the ledger files merge per record and the site
   is rebuilt. Run `check`. A duplicate ID stops the merge with instructions.
5. Before committing your own work, read the Stop hook's stale list: those pages are
   yours to update.
```

- [ ] **Step 4: CLAUDE.md snippet.** In `skill/project-docs/assets/claude-md-snippet.md` and in this repository's `CLAUDE.md` "Docs duties" section, add after the "Work status lives in…" bullet:

```markdown
- New IDs come from `uv run scripts/pmdocs.py next-id B|D|G` (or `new-item "Title"` for
  a backlog item); never count them by hand. Claim an item before starting it:
  `uv run scripts/pmdocs.py claim Bnn`.
```

- [ ] **Step 5: decisions.md.** Add D14 between D13 and D15 in number order, in D11's format (Context, Decision, Why, Consequences). Use the spec's wording: "Shared state lives in the git common dir. ID reservations go there: shared by every worktree, not committed, no service. Claims are not stored there; they are read from the worktrees' own files, so they can't go stale or disagree with the backlog." For Consequences, say:
  - reservations are never released, so gaps appear;
  - agents in another clone are covered only by the merge-time duplicate check;
  - a corrupt `ids.json` is an error, not a reset.

- [ ] **Step 6: architecture.md and product.md.** Make these edits:
  - In architecture.md, add a "Workspace (several agents)" subsection after "Merges". It covers:
    - `snapshots` (working-tree files of every worktree; branch tips by one `cat-file --batch`, read only by next-id, new-item, renumber, claim and status);
    - `ids.json` and the lock (5 s wait, 30 s stale);
    - `claim`'s rival rule (same ID, active, a different non-empty `Owner:`);
    - `workspace_state`, shared by status, SessionStart (branches=False) and B13;
    - the `check` WARN.
  - In architecture.md, add Code pointers rows for `# === workspace ===` and the five commands.
  - In product.md, add a capability: "**Several agents at once**: IDs allocated across worktrees (`next-id`, `new-item`), claims visible to every worktree (`claim`, `status`, the session-start note), and guidance for coordinating agents."
  - Verify every claim against the code.

- [ ] **Step 7: Version.** In `tool/pmdocs.py`:
  - set `VERSION = "0.6.0"`;
  - change the docstring's first line to `"""pmdocs — vendored from pm-framework; do not edit, re-run the project-docs skill to update.`. The version lives in `VERSION` only; the docstring said 0.4.0.

  Then run `uv run scripts/sync_assets.py`.

- [ ] **Step 8: Build, check, test, commit**

```bash
uv run scripts/pmdocs.py build
uv run scripts/pmdocs.py check
uv run pytest
git add -A
git commit -m "docs: several agents (pmdocs 0.6.0): guidance, D14, workspace architecture"
```

Expected: every test passes. `check` shows no errors. Its only warnings are the spec/plan status pair and, because this repository has the `.release/` worktree, B14 `in-progress` without `Owner:`. Run `uv run scripts/pmdocs.py claim B14` to clear the latter, and include the backlog change in the commit.

- [ ] **Step 9: After the branch merges to master** (only then): set this plan `status: shipped` and the spec `status: shipped`. Set B14 `Status: done · Closed: <date>`; B14's done criteria are met by release 1's merge tests plus this release's guidance. Then run `check` and commit. Releasing (`scripts/release.py`) and publishing are the user's call.
