---
title: Gates board — what waits on the user, at a glance
status: shipped
created: 2026-10-10
backlog: [B15]
---

# Gates board: what waits on the user, at a glance

## Problem

`docs/gates.md` lists every question waiting on the user, one after another. With many
open (one project had 19 waiting on 2026-10-10), the list doesn't show:

- which gates the user can check right now;
- which wait on another gate first;
- which are half checked: a fail awaiting a re-check, or a pass on one platform only;
- what was just answered.

A gate opened in another worktree isn't on this worktree's page at all. B15 asks for a
board of gates, like B13's board of work.

## Decisions settled with the user (2026-10-10, recorded in B15)

- **Placement.** A **Gates tab on the existing `board.html`**, beside the work view. It
  is the same page, with the same refresh loop and sidebar entry.
- **Partly checked is derived.** A waiting gate with any verdict line is partly checked.
  There is no new status and no new field.
- **Not ready** means only this: `Needs:` names a gate that is still waiting. A gate
  whose `For:` item is unfinished still counts as ready.

## Design

### No new configuration

The Gates tab is part of the board: it is on whenever `[board] enabled = true`.
`recent` caps the Answered column too. With the board off, nothing changes.

### Columns

A gate's column comes from its status, its verdict lines and its `Needs:`:

| Column | Rule | Order |
|---|---|---|
| Not ready | `waiting`, and `Needs:` names a gate (`G\d+`, not itself) whose card is waiting | gates.md order |
| Ready to check | `waiting`, no verdict line, not Not ready | gates.md order |
| Partly checked | `waiting`, at least one verdict line, not Not ready | gates.md order |
| Answered | `answered` or `dropped` | newest last verdict first; only the first `recent` |

Notes:

- A gate with an unknown status (a `check` ERROR) shows as Ready to check, the same
  way the work board treats an unknown backlog status as open.
- "Whose card is waiting" uses the merged state described in "Gathering the gates", so
  a gate answered in another worktree releases the gates that need it.
- If the named gate isn't found anywhere, it doesn't block. The card still shows its
  `Needs:` text.
- Answered gates are sorted by their last verdict's date. A gate with no verdict line
  (a dropped gate, say) uses its `Asked:` date, and one with neither is left out, like
  closed items without `Closed:`.
- Answered ends with "N more in the archive", linking the gates archive page.

### Verdicts

A verdict line is a line of the gate's block that matches the existing `VERDICT_LINE`
(`- YYYY-MM-DD`), plus any indented lines that continue it. Its **word** is found in
up to two tries:

1. `pass`, `fail` or `unclear` straight after a closing quote and a dash, as in the
   convention: `- date — "words" — pass. Checked: …`. This way a quote inside `Checked:`
   doesn't hide the word.
2. If that fails, the first such word after the first quoted span, which is the user's
   words. This catches `"G02 passes" (Mac testing update) — pass`, even when
   `Checked:` quotes something too. (Before the final review, this rule read after the
   last quote, and a quote in `Checked:` could flip the word.)

A verdict continues, as a Markdown list item does, on the non-blank lines that follow
it, indented or not, until a blank line, another `- ` item, a heading or a field line.

If neither finds a word, it is `?`.

- A Partly checked card shows its last verdict's word as a badge: fail, unclear or pass.
- An Answered card shows its last verdict's word: pass, fail or dropped.

### Gathering the gates

Gathering reuses B13's places, in the same tie-break order, with the same labels and the
same skip rules. Each place's `docs/gates.md` and `docs/gates-archive.md` are read and
copies grouped by ID (`id_key`).

- **State rank**:
  - 2: `answered` and `dropped`;
  - 1: waiting with verdicts;
  - 0: waiting without verdicts.

  The winning copy has the highest rank, and ties go to the earlier place. A lagging
  worktree can't drag an answered gate back into Ready to check.
- **Where.** When the winning copy isn't from place 0, the card says where it is:
  - "answered in ../wt-a";
  - "partly checked in branch b";
  - "new in ../wt-a" for an ID the default branch doesn't have.
- **One ID, two gates.** These are the same rules as for items: one card per title,
  flagged, and listed in the header's conflicts.
- **Skipped places.** A place is left out if any of these four files has conflict
  markers: `gates.md`, `gates-archive.md`, `backlog.md` or `backlog-archive.md`. Today
  only the backlog files are checked. The whole place is left out because both tabs read
  the same places.

### A gate card

Collapsed:

- the ID and the question (the gate's title);
- `For:`, as a link to that item's work card;
- the age since `Asked:` ("asked 8 days ago");
- badges: the column's verdict word, "needs G14" on a Not ready card, where it comes
  from, and the conflict flag.

Expanded (`<details id="gate-G14">`):

- `Needs:` in full;
- the prose below the field line, rendered like a work card's. That covers Setup,
  "Passes if", Evidence and the verdict lines;
- the backlog items blocked on this gate (`Status: blocked · Gate: Gnn` in any merged
  card), each linking to its work card;
- a link to the gate on the gates page, or the archive page for an archived gate.

### The tabs

- The header gains two tab buttons: **Work** and **Gates**. Gates shows its waiting count:
  Not ready, Ready and Partly checked together.
- Each view is a `<section>`. The script shows the chosen one and hides the other.
- The chosen tab is saved in `sessionStorage` with the open cards, scroll position and
  pause state, and restored on every reload. It starts on Work.
- Without the script, both sections show, one above the other.
- **Cross-links switch tabs.** Each one switches to the other tab, opens the card and
  scrolls to it:
  - a work card's "blocked on G14" tag goes to gate card `gate-G14` (today it links to
    gates.html);
  - a gate card's `For:` goes to work card `card-B01`.

  Plain fragment links keep working without the script.
- The open-card list saves `gate-*` IDs as well as `card-*` IDs.

### Freshness

Unchanged. The post-edit hook already rebuilds on edits to `docs/gates.md` and
`docs/gates-archive.md`, as do the git hooks and `board`.

## Code structure

This all goes in the `# === board ===` section, with no new dependency.

- `GateCard`: id, key, title, column, `verdict` (the last verdict's word or None),
  `needs` (raw text), `needs_gates` (the waiting gate IDs it names), `for_` (item ID),
  `asked`, `last_date`, where, new, conflict, archived, prose, `blocking` (item IDs),
  `sort`.
- `verdict_lines(lines, gate) -> [(date, word)]`.
- `board_cards` also returns the gate cards. `Board` gains `gates: dict` (column to
  `[GateCard]`) and `more_answered: int`.
- `_gate_card(group, new, conflict)`, which mirrors `_card`. The gates whose `Needs:`
  points at a still-waiting gate are worked out after every card is merged.
- `_board_places` checks the gate files for conflict markers too.
- `render_board`: tab buttons, both sections, gate cards, the new cross-links. `BOARD_JS`
  handles tabs, `gate-*` cards and switching on fragment links. `BOARD_CSS` styles the
  tabs.
- `VERSION = "0.8.0"`.

## Guidance and docs

- convention.md "Board" section: the Gates tab, its four columns, what "partly checked"
  and "not ready" mean, and the verdict-word convention it relies on.
- architecture.md: the Board (B13) subsection gains the gates view (B15).
- product.md: the "Live board" capability mentions gates.
- SKILL.md's board duty line also says the Gates tab shows what waits on the user.

## Testing

- **Columns:**
  - a waiting gate with no verdict goes to Ready;
  - one with a fail verdict goes to Partly checked, badged fail;
  - one whose `Needs:` names a waiting gate goes to Not ready;
  - one whose `Needs:` names an answered gate, or a missing gate, goes to Ready;
  - `Needs:` naming the gate itself doesn't block;
  - answered and dropped go to Answered, newest first, capped at `recent`, with the
    archive count.
- **Verdicts:**
  - the word after `" —` wins, so a quote that contains "pass", or a quote in
    `Checked:`, doesn't count;
  - the fallback finds the word after a parenthesis;
  - a continued verdict line works;
  - curly quotes work;
  - no word gives `?`.
- **Merging:**
  - an answered copy in another worktree beats a waiting one in place 0, labelled
    "answered in …";
  - a gate answered elsewhere releases the gates that need it;
  - "new in …" for an ID the default branch doesn't have;
  - two titles under one new ID give two flagged cards.
- **Cross-links:**
  - a blocked work card links to `#gate-Gnn`;
  - a gate card's `For:` links to `#card-Bnn`;
  - a gate card lists the items blocked on it.
- **Skipping:** a place with conflict markers in `gates.md` is left out and named.
- **Page:** both sections render; the tab script saves and restores the tab; the Gates
  button shows the waiting count; there are still no external references.
- **Disabled:** nothing changes, as for B13.
