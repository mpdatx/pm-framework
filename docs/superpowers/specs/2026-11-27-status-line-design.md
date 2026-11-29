---
title: Status line — the current item, the next one, or the release's state
status: shipped
created: 2026-11-27
backlog: [B27]
gates: [G04]
---

# Status line: the current item, the next one, or the release's state

Tracked as B27, planned for R08 (0.12.0).

## Problem

The user wants to "always know the status of the current item, or what the next item
is", without asking. Today that takes `pmdocs.py status`, the board, or reading
`docs/backlog.md`. The user asked for it "in the stop hook so the user always sees it
when a prompt round completes".

Success: with the setting on, every round of a Claude Code session ends with one line
naming the claimed item (or the next one) by ID and title, and the current release's
state, including "ready for release" when its items are all closed. A project without
the setting sees no change.

## Decisions made in brainstorming

- **Where:** the Stop hook's `systemMessage`, which the user already sees at the end of
  each round (stale pages, waiting gates, inbox items). Not a Claude Code `statusLine`,
  not a per-prompt hook.
- **Opt-in:** `[status] line = true` in `docs/pmdocs.toml`, off by default. It is
  committed, so the whole project gets it. `install-hooks` does not change: the Stop hook
  is already registered.
- **Current release:** the first release with `Status: planned` in `docs/releases.md`, in
  file order.
- **Next item:** the first open item scheduled in the current release, in backlog file
  order; if none, the first open item anywhere. (When B12 lands, priority sorts within
  each; that is B12's work, not this spec's.)

## The line

Two parts, joined by ` · `. The line goes first in the Stop hook's message; the
existing parts follow, joined by ` | ` as today.

### The item part

| State | Shows |
|---|---|
| This worktree has a claim: an item `in-progress` or `blocked` whose `Owner:` is this worktree's owner (`default_owner`, as `claim` sets it) | `now B27 <title> (in progress)`, or `(blocked on G05)` when blocked with a `Gate:`, else `(blocked)` |
| More than one such claim | the first in file order, then ` +N more` |
| No claim of ours | `next B12 <title>`: see "Next item" above |
| No open item at all | `backlog clear` |

- Only items with `Status: open` can be "next", so an item another owner has in progress
  or blocked is never offered.
- An item in progress or blocked with no `Owner:` is not a claim of ours (it predates
  claims, or was set by hand): it is skipped for both "now" and "next".
- The title is cut to 50 characters, ending in `…`, whitespace collapsed.

### The release part

| State | Shows |
|---|---|
| The current release has an open (not closed) item | `R08 0.12.0: 1 of 3 done` |
| It has items, and every one is `done` or `dropped` | `R08 0.12.0: ready for release, 5 done (ship R08)`, or with dropped items `ready for release, 4 done, 1 dropped (ship R08)` |
| No item has `Release: R08` | `R08 0.12.0: nothing scheduled` |
| No planned release, or no `docs/releases.md` | the part is left out |

- An item belongs to the release when its `Release:` field is the release's ID, in
  `docs/backlog.md` or `docs/backlog-archive.md` (archived items are closed).
- "done" counts items with `Status: done`; the total counts every item of the release,
  dropped ones included. A dropped item counts as closed for "ready", not as done.
- "ready for release" always gives the done count, and the dropped count only when it is
  not zero (`, 1 dropped`).
- The release's own title (`0.12.0`) is shown as written in its heading.

Example, today, with the setting on:

```
pmdocs: now B27 Status line: the current item, the next o… (in progress) · R08 0.12.0: 0 of 3 done | 1 inbox item(s) in TODO.md awaiting triage
```

## Design

### `status_line(root) -> str`

A new function in `tool/pmdocs.py`'s hooks section, with no side effects. It reads
`docs/backlog.md`, `docs/backlog-archive.md` and `docs/releases.md` with the existing
`_items_in` helper and the existing `ITEM_HEAD` and `RELEASE_HEAD` patterns, and makes
one git call (`default_owner`). It returns the line without the `pmdocs:` prefix, or
`""` when both parts are empty (no backlog and no releases file).

### `[status]` in `docs/pmdocs.toml`

```toml
[status]
line = true   # show the claimed or next item and the release's state when a round ends
```

`parse_status(table) -> (Status, errors)`, modelled on `parse_board`, gives
`Config.status_line: bool`. `line` must be a boolean; any other value, or an unknown
key in `[status]`, is an ERROR in `check`. A missing table or key means off.

### The Stop hook

In `hook_stop`, when `cfg.status_line` is on and `status_line(root)` is not empty, it is
the first part of `systemMessage`, and the message is sent even when no other part has
anything to report. It is never put in `additionalContext`, so it never re-invokes the
agent.

### `pmdocs.py now`

A new command that prints `status_line(root)` (or `nothing to show`) and exits 0,
whatever the setting. It is for checking the line and for wiring it into another
prompt or status bar.

### Errors

- A missing file leaves its part out; an unreadable one too.
- Any exception inside `status_line` drops the line; the Stop hook goes on with its
  other parts. The Stop hook never fails today, and still doesn't.
- `now` reports a `PmdocsError` (no doc root) the way other commands do.

## Testing

New `tests/test_status_line.py`, against `status_line` on a temporary repository:

- each item state: our claim in progress; our claim blocked on a gate; blocked without a
  gate; two claims (`+1 more`); next from the current release; next from the backlog
  when the release has nothing open; `backlog clear`;
- another owner's in-progress item is skipped for "next", and an ownerless in-progress
  item is neither "now" nor "next";
- each release state: `1 of 3 done` with a dropped and an archived item; ready for
  release with all done (`5 done`); ready with dropped items (`4 done, 1 dropped`);
  nothing scheduled; no planned release; no releases file;
- the current release is the first planned one, past a shipped one;
- a title over 50 characters is cut with `…`;
- the Stop hook: the line is in `systemMessage` only when `[status] line = true`; it is
  sent when nothing else is reported; it is never in `additionalContext`;
- `check`: `line = "yes"` and an unknown key in `[status]` are ERRORs;
- `now` prints the line with the setting off.

## Docs

In the same commit as the code:

- `docs/architecture.md`: the hooks row (the Stop hook's status line, `now`).
- `docs/product.md`: the feature, and the `[status]` setting.
- `skill/project-docs/references/convention.md`: `[status]` in the config reference.
- `skill/project-docs/assets/templates/pmdocs.toml`: a commented-out `[status]` table.
- `skill/project-docs/SKILL.md`: `now` in the command list, and a line in everyday
  duties: with `[status] line` on, keep claims truthful, since the user reads them every
  round.

## Out of scope

- Claude Code's `statusLine` setting and per-prompt hooks.
- Claims in other worktrees (that is `status` and the board).
- Priority ordering of "next" (B12).
- Waiting gates in the line: the Stop hook already reports their count.
