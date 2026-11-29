---
title: Backlog archive
summary: Closed backlog items, oldest first.
order: 91
---

# Backlog archive

## B01. Pilot adopt on an existing project
Status: done · Spec: superpowers/specs/2026-09-30-project-docs-design.md · Added: 2026-09-30 · Closed: 2026-09-30

Run the adopt workflow on an existing project on a branch: retire its HTML builder and
sibling `.html` files, exclude its lesson pages, convert backlog and spec status lines.
Done when `check` passes there, a commit goes through the hook, and what the pilot
taught is folded back into `references/adopt.md`.

## B07. Vendored files must not trip their own doc-map
Status: done · Added: 2026-09-30 · Closed: 2026-09-30

Resolved by D07: the tool exempts its own vendored files (pmdocs 0.1.2).

A doc-map entry like `scripts/** -> code-layout.md` also matches the vendored
`scripts/pmdocs.py`, so every `update` commit warns about stale docs (seen in the
pilot project).

- The adopt playbook and the `pmdocs.toml` template tell projects to exclude
  `scripts/pmdocs.py` and `scripts/hooks/**` from broad maps. Alternatively, the
  tool ignores its own vendored files in staleness; decide which when designing.
- The pilot project's map is fixed, and an `update` there commits without a staleness warning.

## B05. Input-hardening fixes from the final review
Status: done · Added: 2026-09-30 · Source: TODO.md · Closed: 2026-09-30

Shipped in pmdocs 0.1.3. Three user-visible edge cases, each fixed test-first.

- An empty frontmatter block (`---` then `---`) parses as frontmatter with no title
  (error "frontmatter has no title"), and `check --fix` never adds a second header.
- `install.py` creates its Windows junction without going through a shell (or with
  explicit quoting), so paths containing `&`, `^`, `%` or spaces work.
- Roadmap link text and table cells escape `*`, `_` and backticks; the status badge's
  CSS class uses only a slug of known status values.

## B08. Release gating: consumers only see tagged releases
Status: done · Added: 2026-09-30 · Closed: 2026-09-30

Done (D08): first release v0.1.5; the installed skill links `.release/`.

Before this, the installed skill is a link to this repository's working tree, so uncommitted
edits to `SKILL.md`, references and templates are live in every session, and
`sync_assets.py` puts an unreleased `pmdocs.py` into the assets during development.
`VERSION` is bumped as work happens, so "newer" means "changed", not "released".

- A `release` branch with its own worktree (settled on `.release/` inside the repo,
  gitignored); `install.py` links the skill to that worktree.
- `scripts/release.py`: refuses a dirty tree, a red suite, stale assets or an
  un-bumped `VERSION`; tags `vX.Y.Z`; fast-forwards `release` to the tag.
- The skill's **update** workflow compares against the released version; the adopt and
  init workflows vendor from the release worktree.
- Documented in `architecture.md` and recorded as a decision.
- Until this lands: don't run init/adopt/update in other projects while pm-framework
  has uncommitted work.

## B06. Test and cleanup debt from the final review
Status: done · Added: 2026-09-30 · Source: TODO.md · Closed: 2026-09-30

Done: `inbox_count()` is shared by the model and the Stop hook (a helper rather than
`load_model`, which would parse every page on every turn); the autocrlf end-to-end test
was confirmed by mutation (it fails with CRLF normalisation removed). No behavior change.

- `hook stop` reuses the shared inbox count instead of re-reading `TODO.md` itself.
- An end-to-end pre-commit test in a repo with `core.autocrlf=true`, with CRLF and
  BOM Markdown, proves that commits pass and `build --check` is clean afterwards.

## B09. Doc roots: project-docs in subfolders and monorepos
Status: done · Spec: superpowers/specs/2026-10-02-doc-roots-design.md · Added: 2026-10-02 · Closed: 2026-10-03 · Theme: T01

Today a project in a subfolder of a larger repo fails silently: staleness never fires
(git paths are repo-top-relative), the git hook is installed where git never looks, and
Claude Code hooks assume Claude was launched in the project folder. The spec defines doc
roots (any folder with `docs/pmdocs.toml`, nesting allowed, paths confined to the
territory), a repo-wide dispatching pre-commit hook, git-located Claude hook commands,
and per-root inbox/backlog/gates.

Done when the spec's test matrix passes (single subfolder, siblings, nested) including
real commits through the dispatcher, and a repo-top doc root behaves exactly as before.
Until then, the skill should refuse to set up a doc root outside the repo top rather
than fail silently — consider shipping that guard first.

## B14. Guidance and support for several agents working at once
Status: done · Closed: 2026-10-10 · Owner: several-agents-coordination · Gate: G01 · Spec: superpowers/specs/2026-10-09-several-agents-design.md · Added: 2026-10-09 · Source: user request · Theme: T04 · Release: R02

The convention assumes one agent at a time. With several agents on separate branches or
worktrees, the docs layer itself causes collisions and confusion. The skill's only rule
today is that agents append to `TODO.md`. Write the guidance, and fix in the tool what
guidance alone can't.

Known problems:

- **ID collisions.** Two agents each add "the next B-number" (or D, G) on their own
  branch; both pick B15. Nothing catches it until the merge, and maybe not then.
- **Generated files always conflict.** `docs/site/` and `docs/roadmap.md` are committed
  and rebuilt on every commit, so any two branches that touch docs conflict on them.
  They should be regenerated after a merge, never resolved by hand (a `merge=ours`
  attribute plus a rebuild, or a post-merge hook, or not committing them).
- **Claiming work.** `in-progress` doesn't say who has the item, and it is invisible to
  other worktrees until merged. Decide on an optional `Owner:` field (agent, branch or
  worktree name) and where an agent records its claim so others see it before starting.
- **Shared files.** `docs/backlog.md`, `decisions.md`, `gates.md` and `TODO.md` are edited
  by everyone; appends at the end of a file conflict. The hook's archive move adds more.
- **Gates.** Several agents may open gates for the same question, or wait on a gate
  another agent's user answer settles.
- **Docs duty across a split task.** When a coordinator splits work among subagents,
  say who updates the mapped pages (each subagent in its own commit, or the coordinator
  once at the end) so stale-page warnings are not ignored as "someone else's".

Deliver:

- A "Several agents" section in `references/convention.md`, the SKILL.md duties and the
  `CLAUDE.md` snippet: how to claim an item, allocate IDs, handle generated-file
  conflicts and divide doc duties.
- Tool support where it matters: `check` flags duplicate IDs after a merge (verify what
  it does today); generated-file conflicts resolve themselves by rebuild.
- Coordinate with B13: the board is how a person watches several agents, so claims
  must be visible there.
- Done when two worktrees adding items and committing docs in parallel merge with no
  hand-resolved conflicts in generated files, a duplicate ID is reported, and the
  guidance is in the skill.

## B13. Optional HTML kanban board of project activity
Status: done · Closed: 2026-10-10 · Spec: superpowers/specs/2026-10-10-kanban-board-design.md · Added: 2026-10-09 · Source: user request · Theme: T02 · Release: R03

A generated page for a quick look at where the project stands, kept open while work
happens, especially when several agents work at once. Columns: **planned** (open),
**in progress** and **completed** (done). Today the roadmap gives only an "Open" list
and a count of closed items.

- **Cards are backlog items only.** A collapsed card shows the ID and title, plus the
  priority when B12 is in use. Expanding it shows the item's description (its prose
  below the field line, rendered) and links to the item, its spec and the spec's plans,
  each with its `status:`. The links already exist: an item's `Spec:` field and a
  spec's `backlog:` list (union of both), and each plan's `spec:`. Plans reach an item
  only through its spec. Expanding is in-page (`<details>` or a little inline script),
  and an expanded card stays expanded across a refresh.
- **Auto-refresh.** The page reloads itself periodically (default interval set in
  `docs/pmdocs.toml`, with an on-page pause), keeping scroll position and expanded
  cards. It must work from `file://`, where `fetch()` of a sibling JSON file is blocked
  in Chrome, so a timed reload of the page is the likely mechanism; decide that in the
  design.
- **Freshness is the real problem.** A reload shows a new state only if something
  rebuilt the page. Today `build` runs from the pre-commit hook, so an agent that marks
  an item `in-progress` and has not committed is invisible. Decide how the board stays
  current: rebuild the board (cheaply, board only) from the post-edit hook whenever
  `docs/backlog.md`, the archive or a spec or plan changes; and/or a `pmdocs.py watch`
  command that rebuilds on file changes. With several agents in separate git worktrees,
  each worktree has its own backlog; decide whether the board shows one checkout
  only (simplest) or merges worktrees. The page shows when it was built, so a stale
  board is visible.
- **Optional.** Off by default; a setting in `docs/pmdocs.toml` turns it on. It is
  generated into `docs/site/` and never hand-edited, like the roadmap.
- **Other states.** Decide where `blocked` goes (its own column, or a marked card in
  in-progress with its gate linked) and whether `dropped` is hidden or folded under
  completed.
- **Completed stays short.** Recent completions only (closed within N days, or the last
  N, by `Closed:`), with a link to the archive for the rest.
- **Self-contained.** No external scripts, works at phone width. It reads and does not
  edit: moving a card means editing the backlog.
- **Sidebar.** Decide whether it sits beside Roadmap or is a section of the roadmap page.
- Done when an enabled project gets a board page; tests cover the column assignment
  (including blocked, dropped and archived items), the spec and plan links on a card,
  and a rebuild triggered by an uncommitted backlog edit; and a disabled project's site
  is unchanged.

## B15. Gates board: a live view of what waits on the user
Status: done · Owner: gates-board · Added: 2026-10-10 · Source: user request · Closed: 2026-10-11 · Theme: T02 · Release: R04

User: "we should implement a similar board for 'gates' as a better way to see what's
waiting. although i'm not sure how a gate can be 'in progress' but i suppose it can be
partially checked, or needing more information?"

The gates page today is a list. With many gates open (one project had 19 waiting on
2026-10-10), it doesn't show which ones the user can check now, which are half checked,
and which have just been answered.

Findings from the gates in our projects (2026-10-10):

- **Waiting on a precondition.** Every gate has `Needs:`. Most need a build ("the app
  restarted on the B140 commit or later"); some need another gate (G15 "Needs: G14
  answered") or another machine ("the Mac updated too"). Only a named gate is
  machine-checkable.
- **Partly checked.** A gate can hold verdicts and still be waiting:
  - a fail that was fixed and now waits for a re-check (one project's G20);
  - a pass on one platform only ("all gates pass (except those that require a mac)");
  - a pass for some rows and a fail for others (one project's per-row verdicts).
  The verdict line's `pass / fail / unclear` word already carries this, so no new gate
  status is needed. A waiting gate with any verdict line is "partly checked".
- **Answered.** The verdict and its date say what happened and when.

Proposed columns, all derived from what gates already record:

1. **Not ready**: waiting, and `Needs:` names a gate that is still waiting.
2. **Ready to check**: waiting, with no verdict yet.
3. **Partly checked**: waiting, with at least one verdict (its last verdict's word
   shown: fail, unclear or pass).
4. **Answered**: the last N answered or dropped gates, newest verdict first, showing
   pass or fail.

A card shows the question, `For:` (linking the backlog item and its board card),
`Needs:` and the age since `Asked:`. Expanded, it shows the Setup, "Passes if" and
Evidence prose and the verdict lines. It uses the workspace reading (B13): a gate opened
in another worktree shows up, labelled with where it is.

Settled with the user (2026-10-10):

- **Placement:** a Gates tab on the existing `board.html`, beside the work view. Same
  page, same refresh loop, same sidebar entry. The chosen tab survives reloads, like
  open cards.
- **Partly checked:** derived. A waiting gate with any verdict line, with no new status
  or field.
- **Not ready:** only when `Needs:` names a gate that is still waiting. A gate whose
  `For:` item is unfinished still counts as ready.

Done when the Gates tab shows the four columns from every worktree and branch, with
tests for each column rule, as B13's board has.

## B17. Guidance for recording progress in a backlog item
Status: done · Owner: master · Added: 2026-10-10 · Source: user report · Closed: 2026-10-11 · Theme: T03 · Release: R05

**History.** This started as a rendering report: "expanding a backlog card in the kanban
board fails to properly render the text - the words all run together." The board's HTML
and a headless screenshot both rendered correctly (2026-10-10). On 2026-10-11 the user
found the real cause: "the problem was not in card rendering. but it did expose a
problem with how we recorded progress of a backlog item."

**Problem.** Progress on a multi-part item gets written as one running paragraph.
One project's B01 begins: "Progress (2026-10-02): A (measure + gzip) shipped — D106;
its numbers are gate G14. B (windowed routes) shipped — D107; gate G15 compares. C (push
updates) shipped — D108; gate G16. D (server-side filtering) is PARKED…" It continues with
several sentences of reasoning about D, then E, then a closing note, all in one
paragraph. The user:
"That's very hard to read and could easily be split into bullets. we should ship
guidance for this: that is what b17 will do."

The convention says only that an item holds "What and why. Acceptance criteria as a
short list. Open questions." Nothing covers progress, so each agent invents a format,
and appending to a paragraph is the easiest one.

**What to ship.** Guidance, plus an example, in:
- the "Backlog" section of `references/convention.md`;
- `assets/templates/backlog.md`;
- the SKILL.md everyday duties;
- `claude-md-snippet.md`.

The shape to recommend, using B01 as the example (the dates are illustrative):

    **Progress:**
    - A, measure + gzip: shipped 2026-10-02 (D106). Numbers: G14.
    - B, windowed routes: shipped 2026-10-02 (D107). Compared in G15. Known gaps closed.
    - C, push updates: shipped 2026-10-02 (D108). G16.
    - D, server-side filtering: parked 2026-10-03 (user). Decide from Claude Status's
      per-machine split and G14–G16. See "Why D is parked" below.
    - E, client caches: shipped 2026-10-03 (D109). G17.

The rules behind it:
- One bullet per part. Each bullet gives the part's state and the date it reached that
  state, then its decision and gate IDs.
- The reasoning for a decision goes in its decision record (`## Dnn.`), or in a short
  section of its own, not in the progress line.
- When a part changes, edit its bullet rather than adding a sentence. A state the part
  passed through stays on the bullet with its date, for example
  `parked 2026-10-03, resumed 2026-10-12, shipped 2026-10-15`, so the history survives.
- An item that grows several parts that ship separately may be better split into
  items, perhaps under a B18 theme. Say when to suggest that.

Settled with the user (2026-10-11):
- **Guidance only.** `check` doesn't flag long paragraphs or progress notes that aren't
  lists: "i think guidance is ok."
- **Not on the collapsed card.** The board doesn't show progress on a collapsed card:
  "showing progress on a collapsed card might make it way too big."
- **Tidy on close, keep the dates.** Closing an item may tidy its progress notes, but
  the dates stay: "closing an item can tidy the progress notes but don't lose the
  history of when certain things were done." The guidance says when a closing tidy
  happens (when setting `done` or `dropped`) and what it may do: merge or reword
  bullets, and move reasoning into decisions. It must keep every part and every dated
  state.

Done when the guidance and the example are in all four places, with the closing-tidy
rule, a test pins their presence (like `test_skill_teaches_the_board`), and
one project's B01 reads well when rewritten to it.

## B18. Themes and releases: grouping levels above backlog items and specs
Status: done · Owner: master · Added: 2026-10-11 · Source: user request · Theme: T03 · Release: R05 · Closed: 2026-10-11 · Spec: superpowers/specs/2026-10-11-themes-releases-design.md

Two sibling levels, designed together: **themes** group work by subject, and
**releases** group it by when it ships. Releases were folded in on 2026-10-11. The user:
"fold it into b18 as a sibling level. this should include scheduling work for a
specific release, versioning guidance, and release notes (slightly different
semantically from a changelog)".

**Progress:**
- Spec 1, themes and releases (records, fields, check, roadmap, status and board
  filters, versioning guidance): shipped 2026-10-11 (D17), pmdocs 0.9.0, merged to
  master. Spec: superpowers/specs/2026-10-11-themes-releases-design.md.
- Spec 2, shipping (release workflow, generated changelog, release-notes skeleton and its
  gate, version-file checks): split out 2026-10-11 into B22, scheduled for 0.10.0. The
  two parts ship in different releases, so they are two items (B17's guidance). B18
  closes with spec 1, in 0.9.0.

**Problem.** Work comes in arcs. In a spreadsheet project, for example, three backlog
items may all be formula help, and the design work spans many items. The framework has
no level for that. The generated roadmap lists one row per spec, flat, so a project
with 20 specs shows 20 unrelated rows. How the items in an arc relate exists only in
someone's head.

Releases are just as absent:
- Nothing assigns an item to a release.
- Nothing shows what the next release holds.
- Nothing turns closed work into release notes.

`adopt` folds a project's milestone plan into `product.md`, and the structure is lost.
pm-framework's own 0.6–0.8 releases are recorded only in commits and tags. The raw
material is already there: items carry `Closed:` dates, decisions and gates are dated,
and specs say `shipped`.

### Themes

**Definition.** A theme is a named, long-lived grouping of backlog items. It has no
dates and is not a release. It exists to answer "how far along is formula help?" and
"what's left in it?"

**Where it lives.** `docs/themes.md`, with one `## Tnn. Title` section per theme, in
the same record format as backlog, gates and decisions:

    ## T03. Formula help
    Status: active · Added: 2026-10-11

    One or two sentences: what the theme is for and what "done" looks like.

- `Status` is `active`, `done` or `dropped`. Closing a theme is a status change;
  themes are never deleted.
- IDs come from `next-id T`, and the ledger merge driver treats the file per record,
  like the others.
- Closed themes move to `docs/themes-archive.md`, the way closed backlog items do.

**How items join.**
- A backlog item gains an optional field, `Theme: T03`.
- An item has at most one theme, and an item with no theme is allowed.
- A spec may carry `theme: [T03]` in its frontmatter, and a plan inherits through its
  spec.

**What the tool does with it:**
- **check.**
  - An unknown theme ID is an ERROR.
  - A done theme that still has open items is a WARN.
  - An active theme with no items is an INFO.
- **roadmap.md.** One block per active theme replaces the flat "Initiatives" table.
  Each block shows:
  - the theme's goal;
  - a progress line ("4 of 7 items done");
  - its open items, with status and owner;
  - its specs and plans.

  Specs with no theme go in an "Unthemed" block, so the old view isn't lost.
- **status and board.** Both can filter and group by theme. The board gets a theme
  column or swimlane, if that is cheap to add.
- **new-item and next-id.** `new-item "Title" --theme T03` sets the field when the
  item is created, and `next-id T` is the new ID kind.
- **init and update.** `init` adds the `themes.md` and `themes-archive.md` templates,
  and `update` adds them only if absent. Existing projects work unchanged: without a
  `themes.md`, the roadmap renders as it does today.
- **Site.** `themes.md` gets a page under the Roadmap, or sits beside it in the
  sidebar.

### Releases

**Definition.** A release is a version of the project that ships at one moment, such as
`0.9.0`. It answers "what is in the next release?", "is it ready?" and "what changed in
0.9.0, and why does it matter?"

**Where it lives.** `docs/releases.md`, one record per release, in the ledger format:

    ## R04. 0.9.0
    Status: planned · Added: 2026-10-11 · Target: 2026-10-20

    One or two sentences: what this release is for.

- `Status` is `planned`, `shipped` or `dropped`. A shipped release adds
  `Shipped: <date>`.
- IDs come from `next-id R`, and the file merges per record. Shipped releases stay in
  the file, or move to `releases-archive.md` like other closed records.

**Scheduling work.**
- A backlog item gains an optional `Release: R04` field: the release it is planned for.
  An item has at most one release, and an unscheduled item is allowed.
- Moving work to a later release is an edit to that field.
- `new-item "Title" --release R04` sets it when the item is created.
- `check`:
  - An unknown release is an ERROR.
  - A shipped release that still has open or in-progress items scheduled is a WARN:
    move them on or unschedule them.
  - A planned release past its `Target:` is an INFO.
- **The roadmap's release view.** For the next planned release:
  - its target;
  - progress ("5 of 8 items done");
  - the open items, with status, owner and theme;
  - the gates still waiting on them.

  Later releases follow, then "Unscheduled".

**Versioning guidance.** This goes in the convention and the skill. It is guidance, not
enforcement.
- **Pick a scheme and record it,** e.g. `[releases] scheme = "semver"` in
  `docs/pmdocs.toml`, and say where the version lives (`version_file`, such as
  `pyproject.toml` or `package.json`).
- **What bumps what:**
  - a breaking change is a major bump;
  - a new capability is a minor bump;
  - a fix is a patch;
  - before 1.0, a breaking change is a minor bump.
- **One bump per release, not per change.** pm-framework's own rule: "Bump `VERSION`
  once per release".
- **Tag names,** such as `v0.9.0`.
- **Optional checks,** if a `version_file` is configured:
  - a shipped release whose version doesn't match the version file is a WARN;
  - a release that ships breaking work under a patch bump is an INFO.

**Release notes vs changelog.** These are different documents:
- **The changelog** is complete and mechanical, for maintainers and upgraders. It lists
  every change in the release by item, with its decisions and gates, sorted under
  Added, Changed, Fixed and Removed. The tool can generate it from the closed items
  scheduled for the release.
- **The release notes** are curated and written for the people who use the release:
  - the highlights, and why they matter;
  - what to do to upgrade (breaking changes, migrations);
  - known issues, such as gates still waiting or work deferred to the next release.

  The notes are written at release time, by the agent with the user, using the
  changelog as their source. The tool drafts a skeleton but doesn't write the prose.
- **Shipping.** A `release` command, or a skill workflow:
  - checks that the release's items are closed, offering to move the rest on;
  - generates its changelog section;
  - drafts the release notes skeleton for the agent and user to fill in;
  - sets `Status: shipped · Shipped: <date>`.

  Approving the notes is a gate.

### Shared

- Themes and releases cross: an item can have both, and the board and `status` can
  filter by either.
- **init and update.** `init` adds the templates for both, and `update` adds them only
  if absent. Without `themes.md` or `releases.md`, every view renders as it does today.

Done when:
- A project with neither file builds and checks exactly as before.
- **Themes:** themes, item membership, spec membership and the roadmap grouping all
  work, with tests for each check rule above.
- **Releases:**
  - scheduling, the check rules and the release view all work;
  - a release's changelog is generated from its closed items;
  - its release notes skeleton is drafted;
  - the versioning guidance is in the convention.
- A merge that edits two different themes, or two different releases, in parallel
  worktrees merges cleanly.
- `claude-md-snippet.md` and `convention.md` describe both levels, and the snippet's
  capture-work rule offers a theme when a new item doesn't fit an existing one.
- pm-framework itself could record 0.9.0 this way, in place of its commit-message-only
  history.

Open questions:
- **Themes:**
  - Should an item be allowed several themes? The user leans no, to keep progress
    counts honest.
  - Does the roadmap show done themes, collapsed, or hide them?
  - Should an item that names a spec but no theme inherit `Theme:` from the spec, or
    should it always be explicit? The user leans explicit first, with inheritance
    added later if it proves tedious.
- **Releases:**
  - Should a release be keyed by an ID (`R04`) or by its version (`## 0.9.0`)? An ID
    survives renaming a release from 0.9.0 to 1.0.0; a version is what people say.
  - Where do the changelog and notes live? `docs/changelog.md` plus one
    `docs/releases/0.9.0.md` per release, or both inside the release record?
  - Does `release` tag in git, or leave that to the project's own release tooling, as
    pm-framework's `scripts/release.py` does?
  - Does the roadmap lead with the release view or the theme view when both exist?
  - Can a spec or plan be scheduled directly, or only through its items?

Deliberately not included:
- dates, owners or nesting at the theme level;
- release trains, branches per release, or deployment;
- a calendar.

A release's `Target:` date is the only date either level carries.

## B21. No unclaim command
Status: done · Change: added · Owner: claim-release · Added: 2026-10-11 · Source: user request · Theme: T04 · Release: R06 · Closed: 2026-10-11

User: "there's no unclaim command".

**Problem.** `claim Bnn` sets `Status: in-progress · Owner: <branch>`, but nothing undoes
it. An agent that stops work, hands an item back, or claimed the wrong ID must edit the
field line by hand. That means setting `Status` back (to `open`, or to `blocked` with
its `Gate:`) and removing or keeping `Owner:`, and nothing guides either choice. Until
someone does, `status`, the board and the SessionStart note keep showing a claim nobody
holds, and `claim` from another worktree is refused. B18 was claimed at the start of its
brainstorm (B20), so this happens in practice.

Settled with the user (2026-10-11): "claim --release would be better; unclaiming should
leave a trace".

**Shape:**
- `uv run scripts/pmdocs.py claim Bnn --release` sets the item in this worktree's
  backlog back to `open`, removes `Owner:`, and leaves a dated trace. Like `claim`, it
  doesn't commit.
- **The trace** is a field, `Released: 2026-10-11 (gates-board)`: the date and the
  owner who let it go. It is overwritten by the next release, and the history survives
  in git. Settled 2026-10-11, the user: "the field".
- **Blocked items** can be released too, since they are active on the board. They go to
  `open` and keep their `Gate:`, so the gate still says what the item waits on. Settled
  2026-10-11 (the user said yes to this).
- **Refusals:**
  - an item that isn't in progress or blocked (open, done or dropped);
  - an item claimed by a different owner, unless `--force` is given.
- The convention's "Several agents" section, the skill's coordinate-agents workflow and
  the duties say when to release: stopping work, handing back, a wrong claim.

Done when `claim --release` exists with tests for the refusals, the field line it
writes and the trace, and the guidance names it.

## B19. Gates board polish
Status: done · Change: fixed · Owner: gates-polish · Added: 2026-10-11 · Source: TODO.md · Theme: T02 · Release: R06 · Closed: 2026-10-11

**Progress:**
- Archived gate link: fixed 2026-10-11.
- `For:` without an item ID: fixed 2026-10-11.
- Split-title gates in `Needs:`: declined 2026-10-11 (the user approved). The page
  already flags one ID used for two gates as a conflict. Blocking while either waits is
  the safe reading, and renumbering one of them is the real fix.
- Modifier clicks: fixed 2026-10-11.
- Tabs without the script: fixed 2026-10-11. The buttons are hidden until the script
  runs.

Minor findings from the final review of the gates board (B15, pmdocs 0.8.0), left out of
that release.

- **Archived gate link.** A work card's "blocked on Gnn" falls back to `gates.html` when
  the gate has no card (answered, and beyond `recent`), even if the gate has moved to
  `gates-archive.html`. Link the archive page when the gate's winning copy is archived.
- **`For:` without an item ID.** `For: the release` shows nowhere on the gate card.
  Show the raw text as a plain tag when it names no `B` ID.
- **Split-title gates in `Needs:`.** When one new ID is used for two different gates,
  `gate_columns` looks the gate up by key only, so a `Needs:` naming that ID blocks if
  either one is waiting. The page already flags the conflict; decide whether to block
  only when every gate with that ID is waiting.
- **Modifier clicks.** The cross-link click handler also catches ctrl, meta and shift
  clicks, so "open in new tab" switches tabs in place. Return early when a modifier key
  is held.
- **Tabs without the script.** Both views show without the page's script, but the Work
  and Gates buttons still show and do nothing. Hide them until the script runs, or make
  them plain links to the two sections.

Done when each is fixed or deliberately declined, with a test for each fix.

## B20. Item stage while its spec and plan are written
Status: done · Change: added · Owner: item-stage · Added: 2026-10-11 · Source: user request · Theme: T03 · Release: R06 · Closed: 2026-10-11

**Settled 2026-10-11** (the user chose the recommended options):
- the stage is **derived and shown only**, with no new statuses;
- items are **claimed at the start of design**.

**Shipped 2026-10-11:**
- `design_stage`/`item_stage` work out `executing`, `plan approved`, `spec approved` or
  `spec draft` from an item's specs and plans, for open, in-progress and blocked items.
- The roadmap shows it on item lines in both layouts, and the board as a card tag.
- `status` leaves it out, because it reads only ledger files.
- The convention, skill, snippet and CLAUDE.md say to claim when design starts.

User: "a backlog item doesn't transit to 'in progress' when its spec is being written
(fair, because maybe it won't be executed?). does that mean we need to differentiate
backlog items from 'not started' and 'in progress' to 'not started', 'specced', 'ready
to execute', 'executing'? feels too granular. maybe."

**Problem.** An item's status says nothing about where its design stands. An open item
might have no spec, a spec being brainstormed, an approved spec or an approved plan,
and the backlog, roadmap and board show all four the same way. Practice also varies:
the gates board's B15 stayed `open` while its spec was written, but B18 was claimed
(`in-progress`) as soon as its brainstorm began (2026-10-11).

**Most of the stage is already recorded.** Each spec and plan has a `status:`, and
`attach_specs` already finds an item's specs and plans for the board. A stage could be
**derived** instead of adding item statuses:
- no spec;
- a draft spec ("specced");
- an approved spec;
- an approved plan ("ready to execute");
- an in-progress plan or item ("executing").

Options:
1. **Derived stage, shown only.** The board and roadmap show the stage next to `open`
   (for example "open · spec approved"), and statuses stay as they are. Nothing new to
   keep in sync.
2. **New item statuses** (`specced`, `ready`, …). These are explicit, but they're one
   more thing to keep true and they duplicate spec and plan status. The user: "feels too
   granular. maybe."
3. **Guidance only.** Say when to claim an item: at the start of design, or at the start
   of execution. The board's In progress column then means one thing.

Open questions:
- Does claiming an item for design (brainstorm, spec) belong in In progress, or should
  claims wait for execution? A claim also prevents two agents designing the same item.
- If the stage is derived, which views show it: the board card, the roadmap, `status`?
- Does B18's release view want the stage, so "2 of 5 done" can also show "3 of 5
  planned"?

Done when the open questions are settled with the user and the chosen option ships with
tests, or it's declined with the reason recorded here.

## B22. Ship a release: changelog, release notes, version checks
Status: done · Change: added · Owner: master · Added: 2026-10-11 · Source: B18 · Theme: T03 · Release: R06 · Closed: 2026-10-12

Spec 2 of B18, split out when spec 1 shipped in 0.9.0. The user wanted releases to
include "release notes (slightly different semantically from a changelog)". Spec 1 left
shipping as a hand edit (`Status: shipped · Shipped: <date>`); this item adds the
workflow. B18's "Releases" section has the full design notes. In short:

- **Changelog:** complete and mechanical, for maintainers and upgraders. It lists every
  change in the release by item, with its decisions and gates, under Added, Changed,
  Fixed and Removed, and it is generated from the release's closed items.
- **Release notes:** curated, for the people using the release. Highlights and why they
  matter, upgrade steps (breaking changes, migrations), and known issues (waiting gates,
  work deferred). Written at release time by the agent with the user, from the
  changelog; the tool drafts a skeleton. Approving the notes is a gate.
- **Shipping a release** (a command or a skill workflow):
  - checks the release's items are closed, offering to move the rest on;
  - generates its changelog section;
  - drafts the notes skeleton;
  - sets `Status: shipped · Shipped: <date>`.
- **Version-file checks:** with a configured version file, a shipped release whose
  version doesn't match it is a WARN.

Open questions, carried from B18:
- Where do the changelog and notes live? `docs/changelog.md` plus one
  `docs/releases/<version>.md` per release, or both inside the release record?
- Does shipping tag in git, or leave that to the project's own tooling, as
  pm-framework's `scripts/release.py` does?

Both are settled in D18.

**Progress:**
- Design: spec and plan approved 2026-10-11.
- Tool, guidance and this repo's `[releases]`: merged to master 2026-10-12.
- 0.10.0 shipped through it: 2026-10-12.

Done when pm-framework ships 0.10.0 with it: a generated changelog, approved release
notes, and the release record marked shipped by the workflow.

## B25. A raw-text tag in Markdown swallows the rest of the page
Status: done · Change: fixed · Owner: master · Added: 2026-10-13 · Source: user report · Theme: T02 · Release: R06 · Closed: 2026-10-13

User: "trying to view the gates from the board doesn't work. i see a board (in [a project]),
it has 4 gates, but clicking the 'gates' button does nothing".

**Cause.** A backlog note in that project quoted a test name containing a bare `<style>`. Raw HTML
passes through the renderer, and a browser reads everything after an opening `<style>`
(or `<script>`, `<textarea>`, `<title>` and the like) as that element's text until its
closing tag. With none, the rest of the page vanished: the Gates view and the board's
script, so the button had nothing to switch to. The site's backlog page was cut short too.

**Fix.** `render_body` shows those tags as text: inline as escaped text, a block as a
code block. Other raw HTML (`<details>`, comments) still passes through. Turning raw HTML
off would have broken the template markers and pages that use `<details>`.

Done when a quoted raw-text tag renders as text, with a test, and that project's backlog
renders whole (checked 2026-10-13 against its backlog, in memory).

## B26. Name the gates page Gates in the sidebar and link it from the board
Status: done · Change: changed · Owner: master · Added: 2026-10-13 · Source: user report · Theme: T02 · Release: R07 · Closed: 2026-10-13

User: "is there no link the generated gates.html in the sidebar? i can open it manually,
i can view hates on the board, but this feels like a miss". The link was there, labelled
with the page's title, "Waiting on you", which nothing tied to gates; the board's header
linked only the roadmap. Settled with the user 2026-10-13: "name it gates".

- The sidebar names the gates page "Gates" whatever its title (`NAV_LABELS`); the page
  keeps its own title and heading.
- The board's header links the gates page after the roadmap, when there is one.

Done when both show, with a test each.

## B27. Status line: the current item, the next one, or the release's state
Status: done · Owner: master · Added: 2026-11-27 · Source: user request · Theme: T03 · Release: R08 · Change: added · Closed: 2026-11-28

Design: [spec](superpowers/specs/2026-11-27-status-line-design.md), review in G04.

User: "optional hooks that can be installed in a project that show the current claimed
backlog item, current release, or next backlog item (if none is claimed). this should
show both the id of the item (example b10) and its name (i.e. b10 doc-root edge cases).
that way the user always knows the status of the current item, or what the next item
is. if all backlog items in a release are done, it should show ready for release, and
so on"

- **Optional, per project.** Off unless installed; a project that doesn't opt in is
  unaffected.
- **What it shows, in order of precedence:**
  - the claimed item, as ID and title (`B10 Doc-root edge cases`), with its status;
  - with nothing claimed, the next item to take;
  - the current release (`R08 0.12.0`) and how far along it is;
  - "ready for release" when every item scheduled in the current release is closed;
  - and so on for the other states (nothing open, a gate waiting on the user).
- **Open:**
  - the vehicle: a Claude Code status line (`statusLine` in `.claude/settings.json`), a
    hook that prints at session start or each prompt, or both;
  - which release is "current" (the earliest planned one?);
  - what "next item" means before B12 gives priorities: file order, the current
    release's items first, or both;
  - whose claim counts when several agents hold one (this worktree's `Owner:`?);
  - how long titles are shortened, and whether it stays fast enough to run every turn.
- Done when `install-hooks` can install it, it shows each state above, the skill
  documents it, and tests cover each state.
