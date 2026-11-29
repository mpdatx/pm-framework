---
title: Several agents at once — claims, IDs and merges
status: shipped
created: 2026-10-09
backlog: [B14]
gates: [G01]
---

# Several agents at once: claims, IDs and merges

## Problem

project-docs assumes one agent at a time. When several agents work in one repository at
once — each in its own git worktree or branch, or as subagents of one coordinator — the
docs layer causes collisions and confusion:

- **Duplicate IDs.** Two agents each add "the next B-number" (one more than the highest
  in their own checkout) and both write B15. `check` already reports a duplicate
  (`B15 duplicates docs/backlog.md:40`), but only once both copies are in one checkout,
  i.e. after the merge, and with no way to tell which references meant which item.
- **Generated files always conflict.** `docs/site/` and `docs/roadmap.md` are committed
  and rebuilt by every commit (by design, see the project-docs spec). Any two branches
  that touch docs both change them, so every such merge stops on conflicts in HTML that
  nobody should resolve by hand.
- **Merges are never checked.** `hook_pre_commit` returns early while a merge, rebase
  or cherry-pick is in progress (`_operation_in_progress`). A merge commit that
  introduces a duplicate ID, a dangling `Spec:` or conflict markers in a page goes in
  unchecked, and its generated files are whatever the merge left.
- **Ledger files conflict.** Every agent appends to the end of `docs/backlog.md`,
  `decisions.md`, `gates.md` and `TODO.md`, so two appends always conflict, and the
  hook's archive move rewrites both files.
- **Nobody can see a claim.** `in-progress` doesn't say who has an item, and a worktree's
  backlog is invisible to the others until it is merged, so two agents can start the
  same item. The SessionStart note lists only this checkout's items in flight.
- **Gates are duplicated or orphaned.** Two agents may open gates for the same question;
  a gate opened in one worktree is invisible to a session in another, where the user may
  answer it.
- **Doc duties fall between agents.** When a coordinator splits a task among subagents,
  it isn't said who updates the pages mapped to the changed code, so stale-page warnings
  read as someone else's problem.

## Scope

- **In:** several agents on **one machine and one repository**: git worktrees of one
  clone (the normal Claude Code setup for parallel agents), branches in one worktree
  taken in turn, and subagents sharing a coordinator's worktree.
- **Prevention is local; detection is everywhere.** Agents in other clones or on other
  machines (cloud sessions, teammates) share no state with these until they push. For
  them this spec only guarantees detection at merge time, with a clear way to fix it.
- **Out:** locking through a remote, a server, or any network service; the kanban board
  itself (B13), which consumes the state defined here.
- Every rule is per doc root (D11). Nothing here applies across doc roots.

## Definitions

- **Ledger files** of a doc root: `docs/backlog.md`, `docs/backlog-archive.md`,
  `docs/gates.md`, `docs/gates-archive.md`, `docs/decisions.md` and `TODO.md`. They hold
  IDs and status; everything else under `docs/` is pages.
- **Generated files**: `docs/site/**` and `docs/roadmap.md`.
- **Workspace**: all worktrees of the repository (`git worktree list`), their
  working-tree files (uncommitted edits included), and all local branches.
- **Coordinator**: the session that splits a task among subagents and commits their
  work. **Worker**: an agent working in its own worktree on its own branch.

## Rules

1. **Generated files never conflict.** They merge with a driver that keeps our side and
   reports success; they are rebuilt right after (rule 3). They are never hand-merged.
2. **Merges are checked.** A merge commit is validated like any commit: an ERROR (a
   duplicate ID, a dangling reference, a malformed item) blocks it.
3. **A merge leaves a correct site.** The merge commit carries a correct site when git
   allows it (a merge concluded by `git commit` after conflicts); otherwise the rebuilt
   site is left staged for the next commit, and the tool says so.
4. **Ledger files merge per record.** Two sides adding different records, or changing
   different records, merge cleanly. Only the same record changed differently on both
   sides conflicts, and only that record is marked.
5. **IDs are allocated across the workspace.** The next ID is one more than the highest
   seen in any worktree's files, any local branch, the archives, or any ID reserved
   earlier. Allocation reserves the ID, so two agents asking at once get different ones.
6. **A claim is visible before it is merged.** Claiming an item sets `Status:
   in-progress` and `Owner:` in this worktree's backlog. Every agent's session start
   and the `status` command read every worktree's backlog, so the claim shows at once.
   Claiming an item another worktree has in progress is refused.
7. **One writer per ledger file per worktree.** With subagents in one worktree, only
   the coordinator edits ledger files. Subagents report what to record — new work found,
   decisions made, questions for the user — in their results.
8. **Doc duty travels with the code.** Whoever writes the code updates the pages mapped
   to it, in the same commit as the code. A subagent that does not commit returns the
   pages it updated (or could not), and the coordinator checks the Stop hook's stale
   list before committing.
9. **One gate per question.** Before opening a gate, look for a waiting gate on the
   same question in the workspace (`status` lists them). A worker commits a new gate
   promptly so the session the user answers in can see it. The verdict is recorded in
   the worktree that holds the gate; if the user answers elsewhere, that session records
   it there.

## Design

### Merge drivers (rules 1 and 4)

`.gitattributes` (added by init and update, like the LF lines today, relative to the
doc root):

    docs/site/** merge=pmdocs-generated
    docs/roadmap.md merge=pmdocs-generated
    docs/backlog.md merge=pmdocs-ledger
    docs/backlog-archive.md merge=pmdocs-ledger
    docs/gates.md merge=pmdocs-ledger
    docs/gates-archive.md merge=pmdocs-ledger
    docs/decisions.md merge=pmdocs-ledger
    /TODO.md merge=union

Every pattern is anchored to the `.gitattributes` file's directory: those with a slash
already are, and the leading `/` anchors `TODO.md`, which would otherwise match a
`TODO.md` at any depth.

Drivers are git config, not committable, so `install-hooks` sets them in the clone's
config (shared by all its worktrees), and `uninstall` removes them when the last doc
root goes:

    merge.pmdocs-generated.name   = pmdocs: keep ours, rebuilt after the merge
    merge.pmdocs-generated.driver = true
    merge.pmdocs-ledger.name      = pmdocs: merge backlog, gates and decisions per record
    merge.pmdocs-ledger.driver    = f="<repo top>/<prefix>scripts/hooks/merge-ledger";
                                    if [ -f "$f" ]; then sh "$f" %O %A %B %P;
                                    else echo "pmdocs: $f is missing; merging" %P "line by line" >&2;
                                    git merge-file -L ours -L base -L theirs %A %O %B; fi

(one line in the config; `install-hooks` writes `$(git rev-parse --show-toplevel)` for the
repo top, or an absolute `core.hooksPath` as is). The fallback is in the command itself:
if the script is missing when git runs the driver, `sh <missing>` would exit 127 and git
would keep ours alone, losing theirs.

Without the config (a clone where `install-hooks` never ran) git ignores an unknown
driver and merges as text: today's behaviour, no worse.

Verified on git 2.30: a `true` driver resolves a both-sides change to our side with no
conflict, in merges and rebases (where "ours" is the branch being rebased onto; the
replayed commit is then stale until rule 3 rebuilds it).

**`TODO.md`** uses git's built-in `union`: it is append-only for agents (D06), and the
worst case of a union is a line kept twice, which the user sees at triage.

**The ledger driver** (`pmdocs.py merge-ledger BASE OURS THEIRS PATH`, called through
a small sh wrapper so `uv` and the doc root resolve like the pre-commit dispatcher):

- Parse the three versions with `parse_items` for the file's heading pattern. The
  preamble (text before the first record) merges as text with `git merge-file`.
- Per record ID, three-way: added on one side → kept; added on both with identical text
  → kept once; changed on one side → that side; changed identically → once; changed
  differently, or deleted on one side and changed on the other → that record only is
  written with conflict markers and the driver exits 1 (a conflict).
- **Same ID added on both sides with different text** → both kept, ours first, the
  driver exits 0. The merge then stops at rule 2's check with the duplicate error and
  the renumber hint (below). The driver never renumbers: it can't know which references
  on each side meant which item.
- Order: ours' order, with records new from theirs inserted after the nearest record
  that precedes them in theirs and is already placed (or at the start, if none: an item
  added at the top of the backlog stays at the top). Order matters once B12 makes file
  order the rank, so a reordering on one side wins over no reordering; reorderings on
  both sides keep ours and print a note.
- A record moved to the archive on one side (the hook's archive move) is a deletion in
  `backlog.md` and an addition in `backlog-archive.md`; per record that merges cleanly
  unless the other side changed the same record, which is then a conflict in
  `backlog.md` to resolve by hand — rare, and visible.

### Checking merges (rules 2 and 3)

- **Conflicted merges.** The merge is concluded by `git commit`, which runs pre-commit
  with `MERGE_HEAD` present. `hook_pre_commit` no longer returns early for a merge: it
  runs every check, builds the site and stages it, so the merge commit carries a correct
  site. It still makes **no fixes** during a merge (no archive moves, no frontmatter),
  so the merge result is not rewritten under the user. Rebase, cherry-pick and revert
  keep the early return: they replay many commits. After a rebase, rule 3's rebuild
  follows (`post-rewrite`). git runs no `post-rewrite` for cherry-pick or revert, so their
  commits carry the site as it was, and it stays stale until the next commit that
  touches the doc root rebuilds it.
- **Automatic merges** (no conflicts) run git's `pre-merge-commit` hook instead.
  Verified on git 2.30: that hook can block the merge, but files it stages do **not**
  go into the merge commit (they stay staged after), and `MERGE_HEAD` is absent while it
  runs. So a new dispatcher `scripts/hooks/pre-merge-commit` runs the checks only and
  blocks on ERROR (exit 10, as D04).
- **After the merge** a new `scripts/hooks/post-merge` (and `post-rewrite` for rebases)
  runs `build` for each touched doc root and stages the generated files. Nothing else is
  staged. It prints `pmdocs: rebuilt the site after the merge; it goes into your next
  commit`. Staged generated files never block anything; the next commit's pre-commit
  rebuilds everything anyway, so this only shortens the stale window. A rebase, a
  fast-forward or a `--no-verify` merge is never checked before it lands, so this hook
  also reports any ERROR in the result, without blocking, worded for after the fact: a
  duplicate ID says to undo with `git reset --hard ORIG_HEAD`, renumber on the branch
  that added it, and merge or rebase again.
- `check` gains one error during or after a merge: conflict markers (`<<<<<<<`,
  `>>>>>>>` at line start) in any page. A file with conflict markers gets no duplicate-ID
  errors: a conflicted record's block holds its heading on both sides, which is a
  conflict to resolve, not an ID to renumber.

### Allocating IDs (rule 5)

New command `pmdocs.py next-id B|D|G [--count N]` prints the next free ID(s) and
reserves them.

- **Seen IDs**: this doc root's ledger files in every worktree's working tree (from
  `git worktree list --porcelain`, skipping missing worktrees), plus the same files at
  every local branch tip (`git for-each-ref refs/heads` then one `git cat-file --batch`
  for all blobs), plus reservations.
- **Reservations** live in the clone's common git dir, so every worktree shares them:
  `$(git rev-parse --git-common-dir)/pmdocs/ids.json`, keyed by doc-root prefix:
  `{"apps/foo/": {"B": 17, "D": 12, "G": 3}}` (the highest reserved per kind). Read,
  compute, write under a lock file created with `O_CREAT|O_EXCL` (retried for up to 5 s;
  a lock older than 30 s is stale and removed). Reservations are never released: an
  unused ID is a gap, and gaps are allowed (IDs are never reused anyway).
- The skill's triage, everyday duties and gate instructions say to get IDs from
  `next-id` instead of counting. A project with one agent loses nothing: `next-id`
  gives the same answer as counting.

### Claims (rule 6)

- New optional item field **`Owner:`**: who has the item, free text. `claim` fills in
  the worktree's branch name; a person may write their name. It stays on the item when
  it closes, as history.
- New command `pmdocs.py claim Bnn [--owner NAME]`: refuses if the item is
  `in-progress` or `blocked` with a different `Owner:` in another worktree's backlog or
  on another local branch; otherwise sets `Status: in-progress · Owner: NAME` in this
  worktree's `docs/backlog.md`. It does not commit. `--force` takes over a claim (and
  says from whom), for an abandoned worktree.
- `check` gains a WARN: an `in-progress` item without `Owner:` when the workspace has
  more than one worktree.

### Seeing the workspace

New command `pmdocs.py status` prints, per worktree (branch and path): items
`in-progress` or `blocked` with owners, items added there that the default branch
doesn't have yet, waiting gates, and conflicts across the workspace (an ID used with
different titles; the same item in progress in two worktrees). One function computes
this state; the SessionStart hook, `status` and B13's board all use it.

The **SessionStart** note gains a section when other worktrees exist:

    In other worktrees (claimed there; don't start these):
    - B12 Optional priority and ranking (in-progress, owner: wt/b12) — ../pm-b12
    Waiting gates elsewhere: G03 … — ../pm-b13

It stays one `git worktree list` plus reading the ledger files; branch tips are read
only by `next-id`, `claim` and `status`, not on every session start (B11's cost
concern).

### Renumbering a duplicate

New command `pmdocs.py renumber Bnn [--to Bmm]` (default `--to` is `next-id`), run on
the branch whose item should move, before merging again. It changes the record's
heading and every structured reference in this doc root: item `Spec:`/`Gate:` fields,
gate `For:`, spec `backlog:` and `gates:` frontmatter, `superseded by Dnn`, links to the
heading's anchor. Mentions in prose are listed for review, not rewritten. Refuses if
the ID is ambiguous in this checkout (both copies present): during a merge it says to
abort the merge first; otherwise (a rebase or a finished merge brought both in) it says
to renumber on one of the two branches before merging or rebasing again, after undoing
with `git reset --hard ORIG_HEAD`.

The duplicate error during a merge says how:

    docs/backlog.md:52: B15 duplicates docs/backlog.md:40 (added on both sides of this
    merge). Abort the merge (git merge --abort), run `uv run scripts/pmdocs.py renumber
    B15` on one branch, commit, and merge again.

### Guidance (skill and convention)

- `references/convention.md` gains a **Several agents** section: these rules, the
  commands, and a worked example (a coordinator, two workers in worktrees, a merge).
- `SKILL.md` everyday duties: get IDs from `next-id`; `claim` before starting an item;
  check `status` before opening a gate; as a subagent, don't edit ledger files — report;
  commit gates promptly. A **coordinating agents** workflow row: how to brief workers
  (the item ID to claim, "update the pages mapped to your code in the same commit",
  "report new work instead of editing the backlog") and how to merge their branches.
- The `CLAUDE.md` snippet gains two lines: IDs come from `next-id`; claim before
  starting.

## Decisions to record

- **D12. Generated files merge as "ours" and are rebuilt.** Not stop committing them
  (the site is read from the repository without building; the original design); not
  `merge=union` (corrupts HTML).
- **D13. Ledger files merge per record with a pmdocs driver.** Not `merge=union` for
  the backlog: a status line changed on both sides would be kept twice, silently. Not
  hand-merging: every parallel append conflicts.
- **D14. Shared state lives in the git common dir.** ID reservations go there: shared by
  every worktree, not committed, no service. Claims are not stored there; they are read
  from the worktrees' own files, so they can't go stale or disagree with the backlog.
- **D15. Merges are checked but not fixed.** Validation and the site rebuild run on
  merges; the automatic fixes (archive moves, frontmatter) wait for the next ordinary
  commit.

## Compatibility

- One agent, one worktree: no behaviour change except that merges are now checked and
  rebuilt. `next-id` and counting give the same ID.
- The new hooks (`pre-merge-commit`, `post-merge`, `post-rewrite`) are dispatchers like
  pre-commit, vendored and installed by `install-hooks` into the same hooks path. A
  repository whose hooks path holds other, non-pmdocs hooks is refused as today.
- Mixed versions: a doc root on 0.4 has no drivers configured for its paths, so its
  files merge as text (today's behaviour). The `.gitattributes` lines are per doc root.

## Testing

Real repositories, real `git worktree add`, real merges, with the `fake_uv` shim the
dispatcher tests use.

- Generated files: two branches that each change docs merge with no conflict; after an
  automatic merge the rebuilt site is staged; after a conflicted merge the merge commit
  holds the correct site.
- Ledger driver: both sides append different items → clean, both present, order as
  specified; same item changed differently → conflict markers around that record only;
  same ID with different titles → both kept, the merge is blocked by the duplicate
  error naming `renumber`; archive move on one side, untouched on the other → clean.
- `TODO.md`: two appends merge with both lines.
- Merge checks: an automatic merge introducing a duplicate is blocked by
  pre-merge-commit; conflict markers left in a page block the conflicted merge's commit.
- `next-id`: sees an uncommitted item in another worktree, an item on a branch with no
  worktree, and a reservation; two concurrent calls (threads) never return the same ID;
  a stale lock is broken.
- `claim`: refused for an item in progress in another worktree; `--force` takes it over;
  `Owner:` defaults to the branch.
- `renumber`: rewrites the heading and each structured reference kind; lists prose
  mentions; refuses when ambiguous.
- SessionStart: lists another worktree's claims and waiting gates; silent with one
  worktree.
- Doc roots: a nested doc root's drivers, reservations and claims are its own.

## Delivery

One spec, three releases, each useful alone:

1. **0.5.0, merges.** `.gitattributes` lines and driver config; the ledger driver;
   checked merges (pre-commit during merges, pre-merge-commit, post-merge,
   post-rewrite); conflict-marker check; `renumber`; D12, D13, D15.
2. **0.6.0, coordination.** `next-id` with reservations and `new-item`; `Owner:`,
   `claim`; `status`; the SessionStart section; D14.
3. **Same release as 2, guidance.** Convention section, SKILL.md duties and the
   coordinating-agents workflow, CLAUDE.md snippet lines.

## Settled questions

Settled at approval (see G01):

- `claim` does not commit. Working-tree files are already read across worktrees, and
  an unasked commit surprises.
- `pmdocs.py new-item "Title"` allocates the ID with `next-id` and appends the item
  skeleton (`Status: open · Added: <today>`) in one step. It ships in release 2.
