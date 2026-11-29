---
title: Themes
summary: Long-lived groupings of backlog items — what each arc is for and how far along it is.
order: 6
---

# Themes

Each theme is `## Tnn. Title`, a field line, then a sentence or two: what the theme is
for, and what "done" looks like.

    ## T01. Formula help
    Status: active · Added: YYYY-MM-DD

Statuses: active, done, dropped. Get a new ID with `uv run scripts/pmdocs.py next-id T`.
A backlog item joins a theme with `Theme: T01` on its field line (one theme per item).
Closed themes stay in this file; the roadmap shows each active theme's progress.
