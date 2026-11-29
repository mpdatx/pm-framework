---
title: Themes
summary: Long-lived groupings of backlog items — what each arc is for and how far along it is.
order: 6
---

# Themes

Each theme is `## Tnn. Title`, a field line, then a sentence or two: what the theme is
for, and what "done" looks like. A backlog item joins one with `Theme: Tnn`. Closed themes
stay in this file. New IDs come from `uv run scripts/pmdocs.py next-id T`.

## T01. Doc roots and monorepos
Status: active · Added: 2026-10-11

Several doc roots in one repository (B09's design) that are checked completely and stay
fast. Done when no file in a nested or new doc root slips past the checks, and the hooks
cost little in a large monorepo.

## T02. Site and board
Status: active · Added: 2026-10-11

The generated site and the live board: how they look and how pleasant they are to keep
open while work happens. Done when the board's known rough edges are fixed and a project
can give its site and board a look of its own.

## T03. Planning
Status: active · Added: 2026-10-11

The levels and signals for planning work: themes and releases, priority and ranking, an
item's stage while it is designed, and shipping a release with its notes. Done when this
project plans and ships its own releases with them.

## T04. Several agents
Status: done · Added: 2026-10-11 · Closed: 2026-10-11

Agents in several worktrees working at once without stepping on each other: claims, IDs
and merges (B14's design). Done when every claim can be made and given back cleanly, with
a trace.
