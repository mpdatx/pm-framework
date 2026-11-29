---
title: Gates archive
summary: Answered and dropped gates, with their verdicts, oldest first.
---

# Gates archive

## G01. Approve the several-agents spec (B14)?
Status: answered · Asked: 2026-10-09 · For: B14 · Needs: the spec read end to end

Setup: read `docs/superpowers/specs/2026-10-09-several-agents-design.md`, especially
Rules, Decisions to record, Delivery and Open questions.
Passes if: the rules and the three-release split are right, and the two open questions
have answers (or "take the recommendations").
Evidence: the spec; the git 2.30 probe of merge drivers and `pre-merge-commit` it cites.

### Verdicts

- 2026-10-09 — "take the recommendations" — pass. Checked: the spec as committed in 68938ae; the recommendations taken are `claim` does not commit, and `new-item "Title"` is added in release 2.

## G02. Approve the release notes for 0.10.0
Status: answered · Asked: 2026-10-12 · For: R06 · Needs: the notes drafted from R06's items

Setup: read `docs/releases/0.10.0.md` (or `docs/site/releases/0.10.0.html` after a build).
Passes if: the highlights, upgrade steps and known issues are right and say what users
of 0.10.0 need; B20 and B21 counted as Added is right.
Evidence: `docs/releases/0.10.0.md`; R06's items B19–B22 and B25.

### Verdicts

- 2026-10-13 — "approve" — pass. Checked: the notes as committed in the B25 fix, with
  B25's highlight added; B20 and B21 as Added.

## G03. Approve the release notes for 0.11.0
Status: answered · Asked: 2026-10-16 · For: R07 · Needs: the notes drafted from R07's items

Setup: read `docs/releases/0.11.0.md` (or `docs/site/releases/0.11.0.html` after a build).
Passes if: the highlight, upgrade step and known issues are right; B26 counted as
Changed, and B12 and B16 moved to R08, are right.
Evidence: `docs/releases/0.11.0.md`; R07's item B26; R08 in `docs/releases.md`.

### Verdicts

- 2026-10-16 — "approve" — pass. Checked: the notes as committed with G03; B26 as
  Changed; B12 and B16 in R08.

## G04. Does the status line spec say what you want?
Status: answered · Asked: 2026-11-27 · For: B27 · Needs: the spec read

Setup: read `docs/superpowers/specs/2026-11-27-status-line-design.md`.
Passes if: the states, wording and scope are what you want; the plan is written from it.
Evidence: the spec.

### Verdicts

- 2026-11-27 — "we should show the counts in ready for release (i.e. ready for release, 5 done or ready for release, 4 done, 1 dropped)." — fail: changes requested; spec revised, asked again. Checked: spec read.
- 2026-11-27 — "approve" — pass. Checked: the revised spec, with counts in "ready for release".

## G05. Approve the release notes for 0.12.0
Status: answered · Asked: 2026-11-28 · For: R08 · Needs: the notes drafted from R08's items

Setup: read `docs/releases/0.12.0.md` (or `docs/site/releases/0.12.0.html` after a build).
Passes if: the highlight, upgrade step and known issues are right; B27 counted as
Added, and B12 and B16 moved to R09, are right.
Evidence: `docs/releases/0.12.0.md`; R08's item B27; R09 in `docs/releases.md`.

### Verdicts

- 2026-11-29 — "approve as written" — pass. Checked: the notes as committed in e51f88a
  (upgrade step: update adds `[status] line = false`); B27 as Added; B12 and B16 in R09.
