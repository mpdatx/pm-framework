---
title: Backlog
summary: Open work. Closed items move to the archive.
order: 90
---

# Backlog

## B10. Doc-root edge cases that let files go unchecked
Status: open · Added: 2026-10-04 · Source: TODO.md · Theme: T01

Two gaps found in the 0.4.0 review where a file or path slips past the checks.

- **Only committed doc roots count.** Nested-root discovery (`nested_doc_roots`,
  `repo_doc_roots`) uses tracked files only, like the git dispatcher. A new package's
  files are therefore checked by the outer root until its `docs/pmdocs.toml` is staged;
  today they are excluded by the outer root but not run by the dispatcher, so they commit
  unchecked. `install-hooks --status` lists an untracked doc root as "not yet committed".
- **`leaves_root` normalises first.** A configured path with an interior `..`
  (`docs/../../x`) is caught: normalise with `posixpath.normpath` before checking.
- Done when tests cover both, including a real commit with a new, unstaged nested root
  whose broken page is blocked by the outer root.

## B11. Doc-root hook cost in large monorepos
Status: open · Added: 2026-10-04 · Source: TODO.md · Theme: T01

- **An umbrella doc root runs on every commit** today, even one touching only a nested
  package. The dispatcher should skip a doc root when every staged change lies in a
  nested root (exclude nested roots from its `git diff --cached --quiet` pathspec).
- **Per-turn repository scans.** Each PostToolUse/Stop/SessionStart rediscovers doc roots
  with a repository-wide `ls-files`. B10 drops the untracked scan; measure what remains
  in a large repository and cache per process, or narrow it, if it is noticeable.
- Done when a package-only commit doesn't run the umbrella (a test proves it), and hook
  latency on a repository with many files is measured and acceptable.

## B12. Optional priority and ranking for backlog items
Status: in-progress · Owner: master · Added: 2026-10-09 · Source: user request · Theme: T03 · Release: R09

One project using pmdocs grew a convention on top of ours that is worth making official. Each item carries
`Priority: P1`–`P4` in its field line (`Status: open · Priority: P2 · Added: …`). Open
items sit in the file in the order to take them. A dated paragraph above the first
item ("Order and priority (groomed 2026-10-08): … P1 is next; P2 is …; P3 is later or
low risk; P4 is far future") says what each level means for this project. Today pmdocs
accepts the field (the field line is a free dict) but neither validates nor uses it.

- **Optional, per doc root.** A project without `Priority:` behaves exactly as today.
  Decide whether a `[backlog]` table in `docs/pmdocs.toml` opts in and names the levels,
  or whether the first `Priority:` field turns it on.
- **Validation.** An unknown level is an ERROR. Decide whether, once a project uses
  priorities, an open item without one is a WARN.
- **Ranking is file order.** The order of items in `docs/backlog.md` is the rank, as
  that project does it; no rank numbers to renumber. Decide whether `check` warns when the
  file order contradicts the priorities (a P3 above a P1).
- **Roadmap and site.** The roadmap's open list groups or sorts by priority, keeping file
  order within a level and showing each item's level. The site shows the level beside
  each backlog heading.
- **Grooming.** Document the dated "Order and priority (groomed …)" paragraph in
  `references/convention.md` and the backlog template. Give the skill a **groom**
  workflow (re-rank and re-level with the user) and a triage step that asks for a level.
- Done when that project's backlog validates unchanged and renders its levels, a project
  without priorities is unaffected, and tests cover the error and the roadmap order.

## B16. Site and board theming
Status: open · Added: 2026-10-10 · Source: user request · Theme: T02 · Release: R09

User: "theming - a way to not have the kanban board (and maybe even the rest of the
site) plain black and white."

Today the site's CSS (`CSS` in `tool/pmdocs.py`) has a fixed, nearly grey palette, one
blue accent and a dark variant from `prefers-color-scheme`. The board reuses it, with
status colour only on spec and plan badges.

- **The board:** colour by column and status (blocked, claimed twice, new elsewhere,
  dropped), so the state reads at a glance and not only from tag text.
- **The site:** a choice of palette per project. The likely form is a `[site] theme`
  key naming a built-in theme, and maybe overrides of the CSS custom properties
  (`--accent`, `--bg` and so on) in `docs/pmdocs.toml`. Dark mode must still work.
- Stays self-contained: no external stylesheets or fonts.
- Open: which built-in themes; whether a project may supply its own CSS file; whether
  the board's colours apply when the site's theme is the default.
- Done when a project can pick a theme, the board shows status by colour in light and
  dark mode, and the default stays readable.

## B23. Planning polish: rough edges from the themes and releases review
Status: open · Added: 2026-10-11 · Source: B18 review · Theme: T03

Minor findings from B18's final review, deferred when 0.9.0 shipped. None loses work;
each is a small wrong or confusing result.

- **Board filters:**
  - a card whose theme was removed from `docs/themes.md` gives a blank drop-down entry;
  - filtering hides the targets of cross-links (`#card-Bn`, `#gate-Gn`), so a link goes
    nowhere;
  - column counts ignore the filter;
  - gates for items not on the board are hidden.
- **Consistency:** the `B\d+` pattern differs between places that read item IDs; the
  SKILL's everyday duties still say "New IDs (B, D, G)" without T and R.
- **Escaping:** a release's `Target:` date is not escaped in the site and board.
- **Bad ledgers:** a duplicate theme ID lists the theme twice; a themes or releases file
  that is not UTF-8 silently skips its place in the roadmap instead of reporting it.
- Done when each has a test and `check` reports the duplicate and unreadable cases.

## B24. Shipping polish: rough edges from the ship-release review
Status: open · Added: 2026-10-12 · Source: B22 review · Theme: T03

Minor findings from B22's final review, deferred when the branch merged. None loses
work; each is a small wrong or confusing result.

- **`ship` checks too little:**
  - it skips the version check when `[releases]` is invalid, so the release is marked
    shipped before `check` blocks the commit;
  - it marks a release shipped even when the docs have ERRORs.
- **Notes links:**
  - notes written before `ship` never get a link from the release record;
  - renaming a notes page leaves the record's link broken (`check` catches it);
  - `renumber R` doesn't rewrite a notes page's `release:`.
- **Reserved changelog:** `docs/changelog.md` is reserved in every project, even one
  without `docs/releases.md`; a hand-written one there skips some checks and loses the
  other side's edits in a merge.
- **Skeleton:** item titles go into the notes skeleton unescaped.
- **Dead code:** one branch in `_mark_shipped` can never run.
- Done when each has a test, or a decision says why it stands.
