---
title: Architecture
summary: The single-file tool, how it is vendored, and how the hooks call it.
order: 20
---

# Architecture

## Overview

`tool/pmdocs.py` is the one source of the tool. `scripts/sync_assets.py` copies it (and
`tool/hooks/*`) byte-for-byte into `skill/project-docs/assets/` — what the skill
vendors into other projects — and into this repository's own `scripts/`, which the hooks
here run. `scripts/release.py` tags a version and moves the release worktree
(`.release/`) to it; `install.py` links the *released* `skill/project-docs/` into
`~/.claude/skills/`, so other projects never see work in progress.

```
tool/pmdocs.py ──sync──▶ skill/project-docs/assets/pmdocs.py
               └─sync──▶ scripts/pmdocs.py (dogfood)

master ──release.py (tag vX.Y.Z)──▶ .release/ (release branch) ◀──link── ~/.claude/skills/project-docs
                                                                              │ init / adopt / update
                                                                              ▼
                                                                  <project>/scripts/pmdocs.py
```

## Releases

Development happens on `master`; nothing there is visible to other projects until it is
released. `uv run scripts/release.py`:

1. refuses unless it is on `master`, the tree is clean, the vendored copies match `tool/`
   (`sync_assets`), `VERSION` is higher than the last `vX.Y.Z` tag, and the tests pass;
2. tags `v<VERSION>`;
3. fast-forwards the `release` branch, checked out as a worktree at `.release/`
   (gitignored), to that tag, creating it on the first release.

`install.py` links `.release/skill/project-docs` by default; `--dev` links the working
tree for trying skill changes before a release. Because an adopted project's **update**
compares its vendored `VERSION` with the installed skill's, "newer" now means "a newer
release". Bump `VERSION` in `tool/pmdocs.py` once per release, not per change.

## Components

### The tool, by section

| Section | Responsibility |
|---|---|
| core | `norm`, globs, `read_text` (BOM/CRLF), `load_config` (its tables parsed by `parse_board`, `parse_releases` and `parse_status`, B27), frontmatter |
| parsing | backlog items and decisions (`parse_items`), `next_id`, inbox count |
| model | `load_model`, `validate`, link and anchor checking |
| git, drift, staleness | `changed_files`, `staleness`, `coverage`, `drift_static`, `drift_stale_progress`; staleness and coverage skip the tool's own `VENDORED` files |
| fixes and check | archive closed items, add draft frontmatter, `cmd_check` |
| roadmap | `render_roadmap` (deterministic: static drift only) |
| site | markdown-it rendering (raw HTML passes through, except a raw-text tag such as `<style>` or `<script>`, which `render_body` shows as text so it cannot swallow the rest of the page, B25), link rewriting, the fixed sidebar tree (`nav_groups`; project pages nest under a category via `parent:`; `NAV_LABELS` names the gates page "Gates" whatever its title, B26), collapsible TOC, `[site] extra` pages under `site/extra/` (named groups, each page showing its group's `about` and its source path; the root README by default), `build` |
| ledger merge | `merge_ledger`: three-way merge of a backlog, gates or decisions file record by record (`cmd_merge_ledger`, the `merge-ledger` command) |
| workspace | `snapshots` of this doc root's ledger files in every worktree and branch; `next_ids` / `allocate_ids` (reserved IDs), `new_item`, `claim` / `release_claim`, `claim_findings`, `workspace_state` / `format_status`, `other_worktrees_note` (`cmd_next_id`, `cmd_new_item`, `cmd_claim`, `cmd_status`) |
| board | `board_cards` (one card per item across the workspace, `RANK`, `attach_specs`; gates via `gate_columns`, `verdict_lines`), `render_board` (its header links the roadmap and, when there is one, the gates page), `write_board` / `refresh_board` (`cmd_board`) |
| planning | `THEMES_REL`/`RELEASES_REL` ledgers in `Model.themes`/`releases` (`Model.records`), the B18 rules in `validate`, `_roadmap_planned` |
| renumber | `renumber`: give a record a new ID and rewrite what cites it (`cmd_renumber`) |
| hooks | `hook_pre_commit` (exit 10 blocks), `hook_pre_merge_commit`, `hook_rebuild` (post-merge, post-rewrite), `hook_post_edit`, `hook_stop` (stale pages, waiting gates, inbox; with `[status] line` on, `status_line` first: the claimed or next item and the current release's state, from three ledgers and one git call; an unreadable ledger drops the parts built from it, B27), `hook_session_start` (open gates and in-flight backlog items with their owners, read cheaply via `waiting_gates` / `_items_in`, plus `other_worktrees_note`) |
| install-hooks | `core.hooksPath`, the git merge drivers and `.claude/settings.json` merge/removal |
| cli | argparse; `cmd_*` dispatch (`cmd_now` prints `status_line`, B27); errors exit 2 |

### Doc roots

The tool serves one **doc root**, the folder holding `docs/pmdocs.toml`, which may be
the repository top or a subfolder (B09, D11). A vendored copy finds its doc root from
its own location (`own_root`: `<root>/scripts/pmdocs.py`), so it doesn't matter where
git or Claude was started. All git output is made doc-root-relative: `diff --relative`
for changed files, while `ls-files` already is. Files inside nested doc roots
(`Config.nested`, discovered from tracked and untracked `*/docs/pmdocs.toml`) are
dropped by `in_territory`. `checkout-index` writes at repo-top paths, so the index
export of a doc root at `apps/foo/` lives at `<tmp>/apps/foo/` (`export_index` returns
it). The git hook is a dispatcher over every doc root a commit touches. Claude Code hook
entries, one set per doc root in the repo top's settings, locate their tool via
`git rev-parse --show-toplevel`.

### The pre-commit flow

0. The sh dispatcher (`scripts/hooks/pre-commit`) runs, from each doc root a commit
   touches, that root's `scripts/pmdocs.py hook pre-commit`. It blocks if any returns 10.
   The same dispatcher serves `pre-merge-commit`, `post-merge`, `post-rewrite` and
   `post-checkout`: each is a short wrapper that sets `PMDOCS_EVENT` and runs it (an
   unset event means pre-commit). A doc root whose vendored tool predates the event (no
   `"<event>"` in its `scripts/pmdocs.py`) is skipped, not failed. `post-checkout` only
   rebuilds the board, so a doc root without a `[board]` line in its `pmdocs.toml` is
   skipped before Python starts; otherwise it runs unless git passed two different
   commits between which its files didn't change. So it runs after `git worktree add`
   (the old commit is null), `git switch -c` and a restored file (both commits the same).
1. Skip on `PMDOCS_SKIP=1`, or during a rebase, cherry-pick or revert (`_replaying`;
   post-rewrite rebuilds after a rebase; see Merges for cherry-pick and revert). A merge (`MERGE_HEAD`) is not skipped, but runs no
   fixes: no archive moves, no frontmatter (D15). Everything after this still runs.
2. Apply fixes to files the user has fully staged; stage the fixed files.
3. Export the index's `docs/` and `TODO.md` to a temp dir; validate there.
4. Any ERROR → exit 10 (the sh hook turns that into a blocked commit). Validation
   there sees only the export, so any check of a path outside `docs/` must also consult
   `outside_root` (the working tree); `test_check_and_hook_report_the_same_errors`
   guards that `check` and the hook agree.
5. Build in the temp dir; copy the generated files (`.html` and assets) and
   `roadmap.md` back, deleting only generated files that are no longer produced — any
   other file in `docs/site/` is left alone — and stage exactly those paths.

### Merges

Branches that both changed docs would otherwise stop on the generated site and on
appended backlog items (D12, D13). `.gitattributes` (from the skill's
`assets/gitattributes`, relative to the doc root) names two drivers and `union` for the
inbox: `docs/site/**` and `docs/roadmap.md` use `pmdocs-generated`; `backlog.md`,
`backlog-archive.md`, `gates.md`, `gates-archive.md` and `decisions.md` use
`pmdocs-ledger`; `/TODO.md` uses git's `union` (append-only for agents, D06). Every
pattern is anchored to the doc root: a pattern with a slash already is, and the leading
`/` keeps `union` off any other `TODO.md` deeper in the tree. `docs/site/**` also keeps
ours for files kept by hand in `docs/site/` (a `CNAME`, say), and the rebuild does not
restore those: a both-sides change to one stays ours, silently, and theirs must be
re-applied by hand.

**Drivers are clone config, not committed.** `install-hooks` writes them with
`git config` (`set_merge_drivers`), so every worktree of the clone shares them;
`--uninstall` removes them with the last doc root. `pmdocs-generated` is `true`: keep
ours and report success, because the site is rebuilt right after. `pmdocs-ledger` is one
line of sh:
`f="$(git rev-parse --show-toplevel)/<hooks path>/merge-ledger"; if [ -f "$f" ]; then sh "$f" %O %A %B %P; else echo … >&2; git merge-file -L ours -L base -L theirs %A %O %B; fi`
(`ledger_script`; an absolute `core.hooksPath` is written as is). git runs it with
`sh -c` from the top of the worktree being merged, after replacing `%O %A %B` with the
temp files' names and `%P` with the path, shell-quoted, and `%%` with `%`; so the hooks
path is escaped for both. `--show-toplevel` resolves to the linked worktree inside one.
The fallback is in the command, not the script, because the script can be missing when
git runs it (a checkout that predates it, a removed doc root): `sh <missing>` exits 127
and git keeps ours alone, losing theirs. The ledger driver is configured only if
`<hooks path>/merge-ledger` exists; otherwise any existing one is removed and
`install-hooks` says the ledger files merge line by line until the doc root is updated
(`--status` then reports `merge drivers: missing`). A clone where `install-hooks` never
ran ignores the attributes and merges as text, as before.

**`merge-ledger` merges per record** (`merge_ledger`; records come from `parse_items`
with the file's heading pattern, keyed by ID). The text before the first record merges
with `git merge-file`. For each ID, present on both sides: identical, or changed on one
side only, takes the changed side; changed differently on both is a conflict, and only
that record gets `<<<<<<< ours` markers. Present on one side: kept if new, a conflict if
the other side deleted it (or archived it) while this one changed it. The same new ID
with different text on both sides keeps both, ours first, and exits 0: the driver cannot
know which references meant which item, so the merge is stopped later by the duplicate
check, which names `renumber` (`MERGE_DUPLICATE_HINT`). A file with conflict markers gets
no duplicate findings (`validate`), since a conflicted record's block holds its heading on
both sides: the markers are the error to fix, not the ID. Order is ours; a record new on one
side goes after its nearest already-placed predecessor from its own side, and after any of
the other side's records that directly follow that predecessor, or first if it has none
(an item added at the top stays at the top). A reordering on one side only wins; both
sides reordering keeps ours and prints a note. Text outside any record (a stray `## Notes`,
an H1 after the records) would be dropped, so `merge-ledger` fails with exit 2 and the
wrapper falls back to a line merge. Exit 1 is a conflict.

**The sh wrapper never loses a side.** `tool/hooks/merge-ledger` finds the owning doc
root's own `scripts/pmdocs.py` from the path git passes, copies OURS first, then runs the
tool. Exit 0 is clean. Exit 1 is trusted as a conflict only if OURS changed and now holds a
`<<<<<<< ` line, since a crash can also exit 1. Anything else (no `uv`, an old tool
without `merge-ledger`, a crash, exit 2) restores OURS and runs `git merge-file`, which
reports statuses 1-127 as conflict counts.

**Checking and rebuilding.** A merge stopped by conflicts is concluded with `git commit`,
so pre-commit runs with `MERGE_HEAD` set: it checks everything, builds the site and
stages it, but fixes nothing (D15). An automatic merge never reaches pre-commit; git runs
`pre-merge-commit` instead. That hook (`hook_pre_merge_commit`) only checks and blocks on
ERROR with exit 10: files staged inside it do not reach the merge commit (verified on git
2.30), and `MERGE_HEAD` is absent while it runs. So `post-merge` and `post-rewrite`
(`hook_rebuild`) rebuild from the index and stage exactly the site and roadmap, print that
the site goes into the next commit, and never block. A rebase, a fast-forward or a
`--no-verify` merge lands unchecked, so `hook_rebuild` also reports any ERROR in the index
(`doc_findings`) and says the next commit is blocked until it is fixed; a duplicate ID
gets `LANDED_DUPLICATE_HINT`, worded for after the fact (undo with
`git reset --hard ORIG_HEAD`, renumber, merge or rebase again). `post-rewrite amend` is
skipped because the amend already ran pre-commit. git runs no `post-rewrite` for a
cherry-pick or a revert, and pre-commit skips them: their commits carry the site as it
was, stale until the next commit that touches the doc root rebuilds it.

**Duplicate IDs.** `renumber Bnn [--to Bmm]` (run on one branch, before merging or
rebasing again) rewrites the heading, the field lines that cite the ID (`For:`, `Gate:`, a
decision's `Status:`), spec frontmatter `backlog:` and `gates:`, and links to the
heading's anchor. Other mentions, including in free-text field lines such as `Source:`,
are listed for review, not rewritten. It refuses when the ID appears more than once in the
checkout: during a merge (`MERGE_HEAD`) it says to abort; otherwise to undo with
`git reset --hard ORIG_HEAD` if a merge or rebase just brought both in, and renumber on one
of the two branches. Without `--to`, the new ID comes from `allocate_ids` (see Workspace).

### Workspace (several agents)

Agents in several worktrees of one clone share IDs, claims and gates (B14, D14). The
`# === workspace ===` section reads them without any service:

- **`snapshots(root, branches)`** gives this doc root's ledger files (backlog, archive,
  gates, gates archive, decisions) as each place has them. Worktrees come from
  `git worktree list --porcelain`, this one first; a worktree whose directory is gone
  (deleted, not pruned) or a bare entry is skipped, and a detached one is labelled
  `(detached)`. Their working-tree files are read, uncommitted edits included. With
  `branches`, every local branch that no worktree has checked out is read at its tip,
  all files in one `git cat-file --batch` (`read_blobs`). Branch tips are read only by
  `next-id`, `new-item`, `renumber`, `claim` and `status`; the SessionStart hook passes
  `branches=False`.
- **`next_ids(root, kind, count)`** returns one more than the highest ID of that kind in
  any snapshot or earlier reservation, and records the new highest in
  `<git common dir>/pmdocs/ids.json` (`{"<doc root prefix>": {"B": n, …}}`, written to a
  temp file and replaced) before returning. The snapshots are read before the lock is
  taken, since git is slow: an ID another `next-id` hands out meanwhile is in the
  reservations, which are read under the lock. The file is guarded by `ids.json.lock`,
  created with `O_CREAT|O_EXCL`; a caller waits up to `LOCK_WAIT` (5 s) and is then told
  the lock is busy, and a lock older than `LOCK_STALE` (30 s) is taken as left by a crash
  and removed. A lock that can't be created at all is an error once the wait runs out. An
  `ids.json` that isn't valid JSON or isn't `{prefix: {kind: int}}` is an error naming the
  file, never a reset. `allocate_ids` uses it inside a git work tree and counts this
  checkout outside one; `new_item` and `renumber` call `allocate_ids`. The `next-id`,
  `claim` and `status` commands say they need a git work tree outside one (`need_git`).
- **`claim(cfg, id, owner, force)`** writes `Status: in-progress · Owner: <owner>` (the
  branch by default, the worktree's directory name when detached) into this worktree's
  `docs/backlog.md` only, and never commits. A rival is the same ID in another worktree
  or branch tip, `in-progress` or `blocked`, with a non-empty `Owner:` different from
  ours; an `in-progress` item with no `Owner:` (an idle snapshot worktree such as
  `.release/`, or work started before 0.6) is not one. Rivals refuse the claim unless
  `--force`, which reports whose claim it took. `check` WARNs (`claim_findings`) on an
  `in-progress` item without `Owner:` when the repository has more than one worktree.
  `claim --release` (`release_claim`, B21) gives a claim back: an in-progress or blocked
  item goes to `open`, loses `Owner:` (`_drop_field`) and gets `Released: <date> (<owner>)`;
  a blocked item keeps `Gate:`. Another owner's claim needs `--force`.
- **`workspace_state(root, branches)`** gives a `Place` per snapshot: its active items
  (in-progress or blocked), its items the default branch (origin's HEAD, else `main`,
  else `master`) lacks, and its waiting gates; plus conflicts between places (an ID used
  for different titles among new items; one item claimed under different non-empty
  owners — an ownerless copy is no claim). `status` prints it (`format_status`). The
  SessionStart hook's `other_worktrees_note` uses it with `branches=False` and leaves out
  what this worktree has settled or already says: any gate it has (waiting, answered or
  archived), any item it has closed, and its own claims as another worktree repeats them
  (same `Owner:`, or none). An idle snapshot such as `.release/` lags this worktree, so
  its copies would otherwise show as live. Any error there drops the section, never the
  note. `status` shows each place as it is, the snapshot's stale gates included.

### Board (B13, B15)

An optional live kanban page of the whole workspace (`[board]` in `docs/pmdocs.toml`,
`Config.board`; bad settings are `check` ERRORs and leave it off). It is local and never
committed (D16). The `# === board ===` section:

- **`_board_places`** reads `snapshots(root, strict=False)`: a place whose ledger file
  isn't UTF-8 or whose backlog, gates or their archives have conflict markers is left
  out and named in the page's header (`next-id`, `claim` and `status` stay strict).
  Places are ordered
  for tie-breaks (the default branch's place, the main worktree, other worktrees by
  label, branches by name) and labelled relative to the main worktree (the common dir's
  parent), so every worktree's copy reads the same.
- **`board_cards`** groups backlog and archive items by ID. The winning copy has the
  highest `RANK` (done/dropped 2, in-progress/blocked 1, open 0; an unknown status counts
  as open), ties going to the earlier place, so a lagging snapshot can't drag a finished
  item back. Columns follow the winner's status; Completed keeps the `recent` newest by
  `Closed:` and counts the rest. A card lists its active copies' owners (two or more →
  "claimed twice", a conflict) and the winner's place when it isn't place 0. An ID the
  default branch lacks, used for different titles, becomes one card per title, flagged.
  `attach_specs` adds the item's `Spec:` and every spec whose `backlog:` lists it, read
  from the worktrees' files (`_frontmatters`), with the plans whose `spec:` names each.
- **Gates (B15).** `board_cards` also groups the gates and gates-archive records by ID.
  `gate_columns` picks each one's winning copy (`_gate_card`): answered or dropped rank 2,
  waiting with a verdict line 1, waiting without 0, with ties going to the earlier place.
  It then sorts the gates into Not ready (`Needs:` names a still-waiting gate, not
  itself), Ready to check, Partly checked (waiting with a verdict) and Answered (the
  `recent` newest by their last verdict's date, else `Asked:`). `verdict_lines` reads
  each `- YYYY-MM-DD` line, with its continuation lines (as a Markdown list item), and
  its pass, fail or unclear word: straight after `" —`, else after the first quoted span. A gate card lists the items
  blocked on it. `_split_titles` gives items and gates the same one-ID-two-titles rule.
- **`render_board`** writes one self-contained page with a Work and a Gates view (tab
  buttons, hidden until the script runs; without it both views show): the site's CSS
  plus `BOARD_CSS`, and `BOARD_JS`, which reloads every `refresh` seconds unless paused,
  keeps the tab, open cards, scroll position and the pause in `sessionStorage` (works
  from `file://`), and switches tabs on links to a card in the other view (not on
  ctrl, meta, shift or middle clicks). A blocked card links its gate's card, or, with
  no card, the gate on the gates page or the gates archive page (`Card.gate_archived`).
  A gate's `For:` that names no item shows as plain text.
- **`write_board`** renders once and writes `docs/site/board.html` into every worktree
  whose site exists and whose own `pmdocs.toml` has the board on (`_board_on`): an
  older pmdocs's `_mirror` there would delete `board.html` as a stale page and then fail
  to stage the missing path. Each copy goes through a unique `.board-*.tmp` file and
  `os.replace`. It adds
  the board's paths to the clone's `info/exclude` (`_exclude_locally`), which covers
  checkouts whose `docs/site/.gitignore` predates the board. While the board is on,
  `site_outputs` also emits `docs/site/.gitignore` (`BOARD_IGNORE`) and `nav_groups`
  adds a "Board" link after Roadmap. `_mirror` never deletes `board.html` (the hook's
  index build never has it, and staging a missing path would fail); `build` leaves it
  alone while the board is on and removes it, and a generated `.gitignore`, when it is off.
- **Triggers.** `refresh_board`, which never raises, runs from `hook_post_edit` when
  `_board_source` says the edited file can change the board (backlog, archive, gates,
  gates archive, themes, releases, or Markdown under the specs or plans folder), at the
  end of `hook_pre_commit` and `hook_rebuild`, and from `hook_post_checkout`. The `board`
  command (`cmd_board`) rebuilds by hand; `--open` opens this worktree's copy.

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
  `_by_theme`, `N of M done`, waiting gates; owners shown only on active items),
  Unscheduled (unfinished items outside a planned release) and Shipped (newest first,
  same-day ties by record order), then the active themes with their goal, open items and
  specs (taken from items), Unthemed specs, and Done themes with their specs. Releases
  without themes keep the Initiatives table; themes without releases end with "Open
  work" (open items outside an active theme). No unfinished item or spec drops off.
- **Status and board:** `format_status` filters by `Theme:` and `Release:`. Board cards
  carry theme and release tags and `data-*` attributes, and `BOARD_JS` filters them.
  The tags and filters appear only when a level has records.
- `new-item --theme --release` refuses an ID its file doesn't have.

### Design stage (B20)

`design_stage(spec_statuses, plan_statuses)` names how far an unfinished item's design
has got, with the most advanced winning: `executing` (a plan or spec in progress), `plan
approved`, `spec approved`, `spec draft`, or nothing. `item_stage(model, it)` feeds it the
item's `Spec:` plus every spec whose `backlog:` lists it, and those specs' plans. Both
roadmap layouts append the stage to open, in-progress and blocked item lines
(`_backlog_by_status`, `_item_line`), and the board tags the work card from its
`attach_specs` result. `status` doesn't show it: it reads only ledger files.

### Shipping (B22)

- **Version file:** `[releases]` (`parse_releases`, `Config.releases`) names the
  project's `version_file` and an optional `version_pattern`. `read_version` reads it —
  a pattern's first group, or `pyproject.toml`/`package.json` without one — falling back
  to `outside_root` in the hook's index export. `validate` warns when the version is not
  a shipped or planned release, or is older (`version_key`) than the latest of
  `shipped_releases`, which the roadmap's Shipped list also uses.
- **Changelog:** `build` also writes `docs/changelog.md` (`CHANGELOG_REL`, in
  `GENERATED` and `TOP_ORDER`) while `docs/releases.md` exists, and removes it with that
  file. `render_changelog` gives one section per shipped release, its done items under
  `CHANGE_KINDS` by `change_kind` (an item's `Change:`, Added when absent), each with the
  decisions its text mentions (`item_decisions`) and the gates whose `For:` names it
  (`item_gates`). `_write_changelog` never writes over a file without the banner
  (`_generated`); `validate` reports such a file as an ERROR. `_stage_build` mirrors,
  stages or deletes it beside the roadmap, and leaves an unstaged hand-written one in
  the work tree alone (with a warning).
- **Release notes:** pages under `docs/releases/` (`NOTES_DIR`, `is_notes`) with
  `release: Rnn` and `status: draft | approved`. `notes_for(model, rec)` finds a
  release's page; the changelog section and the roadmap's Shipped line link it.
  `nav_groups` nests them under Releases, newest release first (under Other when there is
  no `docs/releases.md`), and they need no `parent:`. `validate` checks the release they
  name (missing, unknown or already taken is an ERROR) and warns on a file name that is
  not the release's version or an unknown status.
- **`ship Rnn [--move-to Rmm]`:** `ship(cfg, ident, move_to, today)` goes as far as it
  safely can and returns `(shipped, lines)`; `cmd_ship` exits 1 at a stop, 0 once
  shipped. In order it needs a planned release; no unfinished items with its
  `Release:` (`--move-to` another planned release rewrites them, `_move_items`); a notes
  page (the first run writes `notes_skeleton` — candidate highlights, upgrade prompts
  for `changed`/`removed` items, waiting gates and moved items as known issues — and
  `_link_notes` adds one link line to the record; it refuses when a file already sits at
  that path naming another release); approved notes with no `pmdocs:fill`
  marker; and a version file that says the release's version. Then `_mark_shipped` sets
  `Status: shipped · Shipped: <today>` and it runs `build`. It writes files but never
  commits or tags: tagging stays with the project's own release tooling.

### The installer

`install.py` (standard library only) links the released `skill/project-docs/`
(`.release/…`, or the working tree with `--dev`) into `~/.claude/skills/project-docs`:
a symlink where the OS allows it, a directory junction (created through the Win32 API,
never a shell) on Windows without symlink privilege, or a marked copy with `--copy`. It
refuses to replace or remove a directory it did not create. With no `.release/`, it
links the checkout if this is a user's clone of the published repository — the checkout
*is* a release — and refuses with instructions in a maintainer's clone, so B08's
guarantee holds there. A maintainer's clone is recognised by its local `release` branch,
which only `release.py` creates and which is never pushed; version tags don't count,
because they are published and arrive with every clone.

## Code pointers

| Area | Where |
|---|---|
| Tool | `tool/pmdocs.py` |
| Git hook dispatcher | `tool/hooks/pre-commit` |
| Event wrappers | `tool/hooks/pre-merge-commit`, `tool/hooks/post-merge`, `tool/hooks/post-rewrite`, `tool/hooks/post-checkout` |
| Ledger merge driver | `tool/hooks/merge-ledger` (sh wrapper), the `# === ledger merge ===` section of `tool/pmdocs.py` |
| Renumber | the `# === renumber ===` section of `tool/pmdocs.py` |
| Workspace: `next-id`, `new-item`, `claim`, `status`, the SessionStart note | the `# === workspace ===` section of `tool/pmdocs.py` |
| Board | the `# === board ===` section of `tool/pmdocs.py`; `tool/hooks/post-checkout` |
| Merge attributes | `skill/project-docs/assets/gitattributes` |
| Asset sync | `scripts/sync_assets.py` |
| Releases | `scripts/release.py`, worktree `.release/` |
| Installer | `install.py` |
| Tests | `tests/` (one module per tool section) |
