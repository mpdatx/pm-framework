---
title: Backlog
summary: Open work. Closed items move to the archive.
order: 90
---

# Backlog

Each item is `## Bnn. Title` followed by one line, then free prose:

    Status: open · Added: YYYY-MM-DD · Spec: superpowers/specs/… · Source: TODO.md

`Status` and `Added` are required. Statuses: open, in-progress, blocked, done, dropped.
An optional `Change: added | changed | fixed | removed` says what kind of change the item
is, for the changelog (Added when absent).
Done and dropped items are moved to the [archive](backlog-archive.md) by the pre-commit
hook. IDs are never reused.

An item that ships in parts records its progress as a list, with one bullet per part,
each giving its state with a date and then its decision and gate IDs:

    **Progress:**
    - A, first part: shipped 2026-10-02 (D06). Checked in G04.
    - B, second part: parked 2026-10-03 (user). Resumed 2026-10-12.
