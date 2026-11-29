---
title: Releases
summary: Versions of the project — what each holds, and when it shipped.
order: 7
---

# Releases

Versioning scheme: write it here when the first release is added — semver suits most
projects — and where the version lives (`pyproject.toml`, `package.json`, a `VERSION`
constant).

Each release is `## Rnn. <version>`, a field line, then a sentence or two on what it is
for.

    ## R01. 0.1.0
    Status: planned · Added: YYYY-MM-DD · Target: YYYY-MM-DD

Statuses: planned, shipped (add `Shipped: YYYY-MM-DD`), dropped. Get a new ID with
`uv run scripts/pmdocs.py next-id R`. Schedule a backlog item with `Release: R01`. If the
version changes before it ships, edit the title; the ID stays.

Versioning: a breaking change is a major bump (a minor one before 1.0), a new capability
a minor bump, a fix a patch. Bump once per release, not per change, and tag it
`v<version>`.
