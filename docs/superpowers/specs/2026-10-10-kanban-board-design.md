---
title: Kanban board — a live view of the workspace
status: shipped
created: 2026-10-10
backlog: [B13]
---

# Kanban board: a live view of the workspace

## Problem

The roadmap gives an "Open" list and a count of closed items, rebuilt only when a commit
runs. When several agents work at once, each in its own worktree, nothing shows at a
glance what is planned, what is being worked on and by whom, and what has just finished.
An agent that claims an item and has not committed is invisible to every page we
generate. B13 asks for a board the user keeps open while work happens.

## Decisions settled in brainstorming (2026-10-10)

- The board shows the **whole workspace**: every worktree of the clone (working-tree
  files, uncommitted edits included) and every local branch with no worktree, built on
  the release 2 workspace reading (`snapshots`).
- It is a **local file, never committed** (D16): `docs/site/board.html` in every
  worktree, so the committed site can link to it with a relative link.
- It is rebuilt by the **hooks that already run plus a command**; there is no watcher
  process.
- **One card per item**; its column is its most advanced state anywhere.
- Blocked items stay **In progress** with a badge; dropped items are **folded under
  Completed**, dimmed; Completed shows the **last 10 closed**.
- It reloads every **10 seconds** by default; open cards, scroll position and the pause
  state survive every reload.

## Design

### Turning it on

A new `[board]` table in `docs/pmdocs.toml`:

```toml
[board]
enabled = true   # default false
refresh = 10     # seconds between reloads; at least 2
recent = 10      # completed items shown; at least 1
```

An unknown key, or a value of the wrong type or out of range, is an ERROR from `check`,
like other config errors. With `enabled = false` or no `[board]` table, nothing
changes: no board file, no sidebar entry, no `.gitignore`, and the hooks do no board
work. The generated site is byte-for-byte what 0.6 produces.

### The file and where it is written

- One rebuild produces one page, and writes it to `<worktree>/<doc root prefix>docs/site/board.html`
  in **every** worktree of the clone whose `docs/site/` directory exists. Every copy is
  the same page.
- Each copy is written to a temp file beside it and renamed into place (`os.replace`), so
  a browser reload never reads a half-written page. A failure writing one worktree's
  copy does not stop the others.
- It is never committed. When the board is enabled, `build` also produces
  `docs/site/.gitignore` with the line `board.html`. That file is committed with the
  site, works for nested doc roots, and needs no `install-hooks` change. Disabling the
  board removes it on the next build.
- The site build's cleanup (`_mirror` deletes generated files the build no longer
  produces) never deletes `board.html`, and `build --check` ignores it.

### The sidebar

When the board is enabled, the sidebar has a **Board** entry right after Roadmap. It is
a plain relative link to `board.html`, so it works from `file://` in any worktree. On a
code host the link is dead, because the board is never pushed; the board page itself
says it is local to this clone.

### What rebuilds it

- **Claude's post-edit hook**, when the edited file is this doc root's
  `docs/backlog.md`, `docs/backlog-archive.md`, `docs/gates.md`, `docs/gates-archive.md`,
  or a spec or plan page (a page under `docs/` whose frontmatter has `status:` from the
  spec or plan vocabulary).
- **The git hooks**: pre-commit (after the site build), post-merge, post-rewrite, and a
  new **post-checkout**. Switching branches changes what a worktree claims without anyone
  editing a file, and `git worktree add` runs post-checkout in the new worktree, so it
  gets a board at once.
- **`uv run scripts/pmdocs.py board`** rebuilds by hand and prints each path written;
  `--open` also opens this worktree's copy in the default browser (`webbrowser`). With
  the board disabled it says how to enable it (exit 2); outside a git work tree it says
  it needs one (exit 2).

A rebuild from a hook never blocks and never fails the hook: every error is caught and
the board is skipped (`refresh_board`). A vendored tool older than 0.7 has no
`"post-checkout"` event, and the dispatcher skips it as it already skips older tools.

Cost: a rebuild reads every worktree's ledger files and the branch tips (one
`git cat-file --batch`, as `next-id` does) and the specs and plans of every worktree's
working tree. It runs only on the triggers above.

### Gathering the cards

From every snapshot (worktrees, then branches without one), backlog and archive items
are grouped by ID (`id_key`).

**State rank:** done and dropped rank 2; in-progress and blocked rank 1; open rank 0.
The **winning copy** of an item is the one with the highest rank. Ties go to the
default branch's worktree (or, without one, its tip), then to worktrees in
`git worktree list` order, then to branch tips. An idle snapshot such as `.release/`
can therefore never drag a finished item back into In progress.

**Columns**, by the winning copy's status:

| Column | Statuses | Order |
|---|---|---|
| Planned | `open` | backlog order of the winning copy's place |
| In progress | `in-progress`, `blocked` | backlog order; blocked cards carry a badge |
| Completed | `done`, `dropped` | newest `Closed:` first; only the first `recent`; items without a valid `Closed:` date are left out |

Completed ends with a link to the backlog archive page for the rest. Dropped cards are
dimmed and struck through.

**Where the state comes from.** When the winning copy is not on the default branch, the
card says where: "in progress in ../wt-a", "done in branch b", "new in ../wt-a" (an ID
the default branch doesn't have). Places are labelled as `status` labels them.

**Owners.** The card lists each distinct non-empty `Owner:` among the item's active
copies (rank 1). Two or more different owners add a "claimed twice" badge, the conflict
`status` reports. An ownerless active copy is not a claim.

**One ID, two items.** If the default branch does not have an ID and two or more places
use it with different titles, the board shows one card per title, each flagged "ID used
for different items", and lists the conflict in the header. If the default branch has
the ID, a title edited elsewhere is not a conflict: one card, the winning copy's title.

**Blocked.** A blocked card shows "blocked on Gnn" and, when that gate is found in any
snapshot's gates, its question; the badge links to the gate on the gates page.

### A card

Collapsed: the ID, the title, owners, and badges (blocked, claimed twice, where it comes
from, conflict). When B12 adds priority, the collapsed card shows it too; until then
there is nothing to show.

Expanded (`<details id="card-B07">`):

- The item's prose below its field line, from the winning copy, rendered with the
  site's Markdown renderer and link rewriting as if it were on the backlog page.
- A link to the item on the backlog page (or the archive page, for archived items).
- Its specs, each with its `status:`. A spec belongs to the item if the item's `Spec:`
  field names it, or if the spec's `backlog:` frontmatter lists the item (union of
  both).
- Each spec's plans, with their `status:`: plans whose `spec:` names that spec. Plans
  reach an item only through its spec.

Spec and plan frontmatter is read from the worktrees' working trees, not from branch
tips. For a given spec path, the copy in the winning card's worktree is used, else the
default branch's worktree, else the first worktree that has it. Links are relative site
paths (`superpowers/specs/….html`); a spec that exists only in another worktree is listed
with its status, but its link may not open in the reader's checkout.

### The page

- **Header:** the project title; "Built HH:MM" plus a relative age ("3 min ago") updated
  every few seconds by the page itself, so a stale board is obvious; how many worktrees
  and branches were read, and any place left out (see Failures); a Pause/Resume button;
  the conflicts, if any; a note that the board is local to this clone; a link to the
  roadmap.
- **Reload:** every `refresh` seconds unless paused. Just before reloading, and on
  `pagehide`, an inline script saves the open card IDs, `scrollY` and the pause state to
  `sessionStorage` (per tab, works from `file://`); on load it restores them.
- **Self-contained:** inline CSS (the site's CSS plus the board's) and inline JS; no
  external scripts, stylesheets or fonts. At phone width the columns stack.
- **Read-only:** moving a card means editing the backlog; the page says so.
- The page itself carries the generated banner, like the roadmap, and is never
  hand-edited.

### Failures

- A ledger file in some place that can't be parsed (conflict markers, invalid UTF-8):
  that place is left out and the header names it; the rest of the board renders.
- One worktree's copy can't be written: the others still are; `board` prints the
  failure, hooks stay silent.
- No hook blocks or fails because of the board.

## Code structure

A new `# === board ===` section in `tool/pmdocs.py`, after `# === workspace ===`. One
file, no new dependencies.

- `Config.board`: the parsed `[board]` table (`enabled`, `refresh`, `recent`), validated
  in `load_config`.
- `board_cards(root, cfg) -> Board`: the gathering rules; returns the cards per column,
  the conflicts, the places read and the places left out. Pure data, tested without HTML.
- `render_board(board, cfg, built: datetime) -> str`: the page.
- `write_board(root) -> list`: builds and writes every worktree's copy; returns the paths
  written and the failures.
- `refresh_board(root)`: the hook entry point; returns at once when the board is off and
  catches every error.
- `cmd_board`: the `board [--open]` command.
- `nav_groups`: the Board entry when enabled. `site_outputs`: `docs/site/.gitignore` when
  enabled. `_mirror` and `build --check`: leave `board.html` alone.
- `tool/hooks/post-checkout`: a wrapper like `post-merge`, setting
  `PMDOCS_EVENT=post-checkout`; added to `GIT_HOOK_FILES`, so `install-hooks` stages it
  executable.

## Guidance and docs

- convention.md: a "Board" section — the `[board]` table, what it shows, where it lives,
  what rebuilds it, `board --open`.
- SKILL.md: `board` in the command list, and an Everyday duties line: "If the board is
  on, `uv run scripts/pmdocs.py board --open` shows the workspace."
- D16 in `docs/decisions.md`: the board is local and never committed, because it must
  show uncommitted claims in every worktree, which a committed page cannot; consequences:
  the sidebar link is dead on a code host, and each worktree holds a copy.
- architecture.md (board section, code pointers, post-checkout) and product.md (a
  capability) in the same change as the code.
- `VERSION = "0.7.0"`.

## Testing

- **Columns:** open, in-progress, blocked (badge, gate question and link), done,
  dropped (dimmed), archived items; the `recent` cap, newest first, items without
  `Closed:` left out.
- **Merging:** a lagging snapshot cannot drag a done item back; ties go to the default
  branch; "in progress in …", "done in branch …" and "new in …" labels; different owners
  give "claimed twice"; an ownerless active copy is no claim; one ID with two titles off
  the default branch gives two flagged cards; a title edited on a branch whose ID is on
  the default branch is one card.
- **Cards:** the spec found by `Spec:` and by `backlog:`, the plans by `spec:`, each with
  its status; the prose rendered.
- **Freshness:** an uncommitted backlog edit through the post-edit hook rebuilds every
  worktree's copy; post-checkout rebuilds; `git worktree add` gives the new worktree a
  board; the site build keeps `board.html` and produces `.gitignore`; disabling removes
  `.gitignore` on the next build.
- **Disabled:** the generated site is byte-for-byte unchanged, with no `board.html` and no
  sidebar entry; `board` says how to enable it.
- **Failures:** a place with a conflicted backlog is left out and named; a hook with a
  broken board returns normally.
- **Page:** no external script, stylesheet or font references; the configured refresh
  interval; the `sessionStorage` save and restore; the local-only note; config errors
  for bad `[board]` values.
