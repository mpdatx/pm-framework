---
title: Releases
summary: Versions of pmdocs — what each holds, and when it shipped.
order: 7
---

# Releases

Versioning scheme: semver, before 1.0. The version is `VERSION` in `tool/pmdocs.py`
(other projects' **update** compares it). Bump it once per release, not per change; ship
with `uv run scripts/release.py`, which tags `v<version>` and moves the `release` branch
(D08). Only the squashed `public` branch is pushed to GitHub.

Each release is `## Rnn. <version>`, a field line, then a sentence or two on what it is
for. Schedule a backlog item with `Release: Rnn`; new IDs come from
`uv run scripts/pmdocs.py next-id R`.

Versioning: a breaking change is a major bump (a minor one before 1.0), a new capability
a minor bump, a fix a patch.

## R01. 0.5.0
Status: shipped · Added: 2026-10-11 · Shipped: 2026-10-09

Several agents, part 1: merges. Ledger files merge record by record, the generated site
merges by rebuilding, and a duplicate ID stops a merge with instructions.

## R02. 0.6.0
Status: shipped · Added: 2026-10-11 · Shipped: 2026-10-10

Several agents, part 2: coordination. IDs reserved across worktrees (`next-id`,
`new-item`), claims with an owner, and `status` across the workspace.

## R03. 0.7.0
Status: shipped · Added: 2026-10-11 · Shipped: 2026-10-10

The live kanban board of the whole workspace, local to the clone.

## R04. 0.8.0
Status: shipped · Added: 2026-10-11 · Shipped: 2026-10-11

The board's Gates tab: what waits on the user, at a glance.

## R05. 0.9.0
Status: shipped · Added: 2026-10-11 · Shipped: 2026-10-11

Themes and releases (B18, spec 1), and guidance for recording progress in an item.

## R06. 0.10.0
Status: shipped · Shipped: 2026-10-13 · Added: 2026-10-11

Shipping a release with its changelog and release notes (B18, spec 2), releasing a
claim, an item's design stage, and the gates board's polish.

Release notes: [0.10.0](releases/0.10.0.md)

## R07. 0.11.0
Status: shipped · Shipped: 2026-10-16 · Added: 2026-10-11

The gates page named "Gates" in the sidebar and linked from the board. Priority and
ranking (B12) and theming (B16), first planned here, moved to R08 on 2026-10-16.

Release notes: [0.11.0](releases/0.11.0.md)

## R08. 0.12.0
Status: shipped · Shipped: 2026-11-29 · Added: 2026-10-16

The status line (B27): every Claude Code round ends with the claimed or next item and
the current release's state. Priority and ranking (B12) and theming (B16), first planned
here, moved to R09 on 2026-11-28.

Release notes: [0.12.0](releases/0.12.0.md)

## R09. 0.13.0
Status: planned · Added: 2026-11-28

Priority and ranking for backlog items, and theming for the site and board.
