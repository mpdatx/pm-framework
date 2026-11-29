---
title: Convention reference
summary: The full convention — file layout, frontmatter, backlog and decision formats, every check and its tier, and the tool's commands. The skill loads it before init and adopt.
---

# The project-docs convention

## Layout

The layout lives at a **doc root** — the repository top, or a subfolder for one project
inside a larger repository (see [Doc roots](#doc-roots)). All paths below are relative
to it.

```
TODO.md                  inbox — user-owned, free-form
docs/
  pmdocs.toml            config and doc-map
  index.md               overview + "what to read when"
  product.md             purpose, capabilities, non-goals
  architecture.md        components and code pointers (may grow into architecture/*.md)
  decisions.md           ## Dnn. records
  backlog.md             open work, ## Bnn. items
  backlog-archive.md     closed items (moved, never deleted)
  gates.md               questions waiting on the user, ## Gnn. records with verdicts
  gates-archive.md       answered / dropped gates (moved, never deleted)
  roadmap.md             GENERATED
  changelog.md           GENERATED while releases.md exists
  releases/              release notes, one page per release (<version>.md)
  superpowers/specs/     specs
  superpowers/plans/     plans
  site/                  GENERATED HTML, committed
scripts/pmdocs.py        vendored tool
scripts/hooks/           vendored git hooks and merge driver (core.hooksPath = scripts/hooks)
.claude/settings.json    PostToolUse, Stop and SessionStart hooks (merged by install-hooks)
```

## Doc roots

A doc root is any folder containing `docs/pmdocs.toml`. A repository may hold several:
one at the top, one per package, or both.

- **Everything is relative to the doc root.** Doc-map paths and pages, `[coverage]`,
  `[[site.extra]]`, `TODO.md`, the README, the site, the backlog and the gates. A
  configured path that leaves the doc root (`../…`) is an ERROR; shared code is
  documented by the doc root that contains it.
- **Nested doc roots own their subtree.** A doc root inside another — `packages/a/`
  under a top-level umbrella — takes its files out of the outer one's pages, coverage
  and staleness. Nothing needs excluding by hand.
- **One git hook serves the whole repository.** The vendored `scripts/hooks/pre-commit`
  is a dispatcher: it runs every doc root's own tool for the doc roots a commit
  touches, and blocks if any reports an error. `core.hooksPath` points at whichever doc
  root installed first; the others reuse it (`install-hooks --status` lists the doc
  roots it covers).
- **Claude Code hooks live in the repository top's `.claude/settings.json`**, one set
  per doc root. Each finds its tool through git
  (`"$(git rev-parse --show-toplevel)/<doc root>/scripts/pmdocs.py"`) and answers only
  for its own project; with several doc roots, their notes carry the project's
  `[site] title`.
- **Inbox, backlog, gates and roadmap are per doc root.**

## Merges

Branches that both changed docs would conflict on the generated site and on appended
ledger records. `.gitattributes` (the lines of `assets/gitattributes`, relative to the doc
root) assigns drivers; `install-hooks` configures them in the clone's git config.

| Paths | Attribute | What happens |
|---|---|---|
| `docs/site/**`, `docs/roadmap.md`, `docs/changelog.md` | `merge=pmdocs-generated` | Keeps our side, no conflict; the site is rebuilt right after the merge. A file you keep by hand in `docs/site/` (a `CNAME`) also keeps ours, and is not rebuilt: re-apply theirs by hand. |
| `docs/backlog.md`, `backlog-archive.md`, `gates.md`, `gates-archive.md`, `decisions.md` | `merge=pmdocs-ledger` | Merged record by record: different records merge cleanly, only a record changed differently on both sides is marked. Falls back to a line merge if the tool or its script can't run. |
| `/TODO.md` | `merge=union` | Both sides' lines are kept. Only the doc root's own inbox. |

Merges are checked like commits (a duplicate ID, a dangling reference or conflict markers
block them) but nothing is fixed during one. After an automatic merge or a rebase the
rebuilt site is staged for your next commit. A cherry-pick or a revert does not rebuild
it: the site stays stale until your next commit in the doc root. Conflict markers around
a record are a conflict to resolve: edit the block, don't renumber.

**Renumber rule.** Two branches that each add the same ID (both write B15) end up with
both records, and the merge is blocked with a duplicate error. Abort the merge
(`git merge --abort`), run `uv run scripts/pmdocs.py renumber B15` on the branch whose
item should move (`--to B20` to choose the new ID), commit, and merge again. It rewrites
the heading and the references to it; mentions in prose are listed for you to check. A
rebase is not stopped: it completes and then reports the duplicate. Undo it with
`git reset --hard ORIG_HEAD`, renumber on the branch that added the item, and rebase again.

## Several agents

When several agents work in one repository at once — each in its own git worktree, or as
subagents of one coordinator — these rules keep them from colliding. With one agent they
change nothing.

1. **IDs come from `next-id`.** `uv run scripts/pmdocs.py next-id B` (or `D`, `G`; `--count
   N`) prints the next free ID after everything in every worktree's files, every local
   branch and every earlier reservation, and reserves it. `new-item "Title"` does that and
   appends the item skeleton. Never count IDs by hand. Reservations live in the clone's git
   dir (`pmdocs/ids.json`), shared by its worktrees; an unused ID is a gap, which is fine.
2. **Claim before starting**, when design starts (a brainstorm or spec), not only when
   code does: In progress means someone is working on the item, on its design or its
   code, and a claim keeps two agents from designing the same thing. The roadmap and
   board show how far the design has got: the stage (`spec draft`, `spec approved`,
   `plan approved`, `executing`) comes from the item's specs and plans.
   `uv run scripts/pmdocs.py claim B07` sets `Status:
   in-progress · Owner: <branch>` in this worktree's backlog (`--owner NAME` to name
   someone else). It is refused if another worktree or branch has the item in progress
   under a different owner; `--force` takes over abandoned work and says from whom. It
   doesn't commit; other worktrees see the claim at once anyway. To give a claim back
   (stopping, handing over, a wrong claim), `claim B07 --release` sets the item back to
   `open`, removes `Owner:` and records `Released: <date> (<owner>)`. A blocked item
   keeps its `Gate:`. Releasing another owner's claim needs `--force`.
3. **Look before opening a gate.** `uv run scripts/pmdocs.py status` lists, per worktree
   and branch, the claims, the items not yet on the default branch, the waiting gates,
   and conflicts (an ID used for different items, an item claimed twice). Reuse a waiting
   gate on the same question instead of opening another; commit a new gate promptly so
   the session the user answers in can see it.
4. **One writer per ledger file per worktree.** Subagents sharing a coordinator's
   worktree don't edit `docs/backlog.md`, `decisions.md`, `gates.md` or `TODO.md`: they
   report new work, decisions and questions in their results, and the coordinator records
   them.
5. **Doc duty travels with the code.** Whoever writes code updates the pages mapped to it
   in the same commit. A subagent that doesn't commit lists the pages it updated or
   couldn't; the coordinator checks the Stop hook's stale list before committing.

Each session starts with a note listing what other worktrees have claimed and which gates
wait there; don't start those items.

**Example.** A coordinator in the main worktree splits B07 and B08 between two workers:

    uv run scripts/pmdocs.py status                      # nothing claimed elsewhere
    git worktree add ../app-b07 -b b07
    git worktree add ../app-b08 -b b08
    # brief each worker: "In ../app-b07, run `uv run scripts/pmdocs.py claim B07` first.
    #  Update the pages mapped to the code you change in the same commit. New work you
    #  find: run `uv run scripts/pmdocs.py new-item "…"` (it picks a free ID) or report it."
    # … the workers commit on their branches …
    git merge b07 && git merge b08                       # ledgers merge per record; the site is rebuilt
    uv run scripts/pmdocs.py check

If a merge stops on a duplicate ID anyway (an agent counted by hand, or worked in another
clone), follow the message: abort, `renumber` on one branch, merge again.

## Board

An optional live kanban board of the whole workspace, for keeping open while work
happens. Turn it on in `docs/pmdocs.toml`:

    [board]
    enabled = true   # default false
    refresh = 10     # seconds between reloads (at least 2)
    recent = 10      # completed items shown (at least 1)

- **What it shows.** One card per backlog item, from every worktree's files (uncommitted
  edits included) and every local branch without a worktree, in its most advanced state
  anywhere: Planned (`open`), In progress (`in-progress`, and `blocked` with its gate),
  Completed (the last `recent` closed by `Closed:`, dropped ones struck through). A card
  shows its owners and where its state comes from when that isn't the default branch;
  expanded, it shows the item's text and its spec and plans with their status.
  Conflicts (one ID for two items, an item claimed twice) are listed at the top.
- **Gates tab.** The same page has a Gates tab for what waits on the user, from the
  whole workspace. Its columns are:
  - **Not ready**: `Needs:` names a gate that is still waiting.
  - **Ready to check.**
  - **Partly checked**: a waiting gate that already has a verdict line, such as a fail
    waiting for a re-check or a pass on one platform only. Its last verdict's word is
    shown.
  - **Answered**: the last `recent`, by their last verdict's date.

  The verdict word is read from the convention's `- date — "words" — pass. Checked: …`
  line, so keep that shape. A blocked item's card links to its gate's card, and a gate's
  `For:` links back.
- **Where it is.** `docs/site/board.html` in every worktree whose own `pmdocs.toml` has
  the board on, linked as "Board" in the site's sidebar. It is local to the clone and never committed (D16), so the link is
  dead on a code host.
- **What keeps it current.** Editing the backlog, gates, a spec or a plan through Claude,
  committing, merging, rebasing and switching branches rebuild it;
  `uv run scripts/pmdocs.py board --open` rebuilds and opens it by hand. The page reloads
  itself and keeps your open cards and scroll position; it says when it was built, so a
  stale board shows.
- It only reads: move a card by editing `docs/backlog.md` or `docs/gates.md`.

## Status line

An optional line at the end of every round of a Claude Code session, so the user always
sees what is being worked on. Turn it on in `docs/pmdocs.toml`:

    [status]
    line = true   # default false

The Stop hook then starts its message with two parts:

- **The item:** `now B27 <title> (in progress)` for this worktree's claim (`Owner:` is
  this worktree's branch, as `claim` sets it), `(blocked on G05)` when it waits on a
  gate, `+1 more` for further claims; with no claim, `next B12 <title>`: the first open
  item in the current release, else the first open item; `backlog clear` when nothing
  is open.
- **The release:** for the current release (the first planned one in
  `docs/releases.md`), `R08 0.12.0: 1 of 3 done`, `ready for release, 4 done, 1 dropped
  (ship R08)` once every item in it is closed, or `nothing scheduled`. Left out when no
  release is planned.

Titles are cut to 50 characters. The line goes to the user only, never to the agent.
`uv run scripts/pmdocs.py now` prints it, whatever the setting.

## Frontmatter (YAML, between `---` lines)

Every page under `docs/` except generated files and `[paths] exclude` globs needs a
`title`. Optional on any page: `summary` (shown under the title), `order` (position among
its siblings, default 50).

Specs add `status` (`draft | approved | in-progress | shipped | superseded | abandoned`),
`created`, `backlog` (list of B-ids), `gates` (list of G-ids the spec's acceptance waits
on) and, when superseded, `superseded_by` (a docs/-relative path). Plans add `status`
(`draft | approved | in-progress | shipped | abandoned`) and optionally `spec` (a
docs/-relative path). There is no `updated` field — git history is the authority.

## The sidebar (fixed)

Every adopted project has the same sidebar, so work status is always in the same,
prominent place. Projects cannot reorder it:

```
Overview        index.md          ↳ pages with parent: overview
Gates           gates.md          (always "Gates" here, whatever the page's title)
Roadmap         roadmap.md        (generated; leads with what is waiting on you)
Backlog         backlog.md
Product         product.md        ↳ pages with parent: product
Architecture    architecture.md   ↳ pages with parent: architecture
Decisions       decisions.md      ↳ pages with parent: decisions
Specs · Plans   newest first
extra groups    README ("Repository") and [[site.extra]] groups, in config order
Other           project pages with no usable parent (each a WARN)
Backlog archive, Gates archive    last, below a divider
```

A project's own page attaches with `parent:` in its frontmatter — one of `overview`,
`product`, `architecture`, `decisions` — and is listed, indented, under that category,
sorted by `order` then title. Files stay where they are, in any folder under `docs/`. A
page without a `parent:` is a WARN and appears under "Other"; an unknown parent is an
ERROR; a parent whose category page doesn't exist is a WARN (and the page goes under
"Other"). Category pages that don't exist are simply absent. (`[site] nav`, which let
projects reorder the sidebar, was removed in 0.2.0 and is now an ERROR.)

Markdown that must live outside `docs/` (a skill's own files, a README, an ADR folder)
can join the site with `[site] extra`. Give each set a group name and a sentence saying
what it is:

```toml
[[site.extra]]
group = "Decision records"
about = "Architecture decision records, kept beside the code in adr/."
paths = ["adr/*.md"]
```

(A plain list of globs, `extra = ["CHANGELOG.md"]`, is one untitled "Reference" group.)

By convention the root `README.md` is rendered without any configuration, as a
"Repository" group. `readme = false` under `[site]` turns that off; listing `README.md`
in a `[[site.extra]]` group of your own replaces the default name and text.
Pages render under `docs/site/extra/<path>.html`, in the listed order. Each shows its
group's `about` text and a "Source:" line naming the file, so a reader knows where it
lives. They need no frontmatter — the title falls back to `name`, then the first H1 —
and their links are checked like any page's.

## Doc-map

`[[map]]` entries in `pmdocs.toml` pair source globs (`paths`) with the pages that
describe them (`pages`). Every path is relative to the repository root, and a page may
live outside `docs/` — a `LICENSE.md`, `CONTRIBUTING.md` or provenance table is often the
page that must change with a source directory. Such pages are checked for staleness but
not rendered into the site.

## Backlog items

```
## B07. Title
Status: in-progress · Spec: superpowers/specs/2026-09-29-x-design.md · Added: 2026-09-20 · Source: TODO.md

Free prose: what and why, acceptance criteria, open questions.
```

- `Status` (`open | in-progress | blocked | done | dropped`) and `Added` are required.
- `Spec`, `Source`, `Gate`, `Closed`, `Theme`, `Release` and `Change` are optional.
  Separator ` · ` (`|` also accepted).
- `Change: added | changed | fixed | removed` says what kind of change the item is, for
  the changelog; without it, it counts as Added. Set it when closing the item.
- `Owner:` is optional: who has the item, set by `claim`; stays when the item closes.
  `Released: <date> (<owner>)` records the last time a claim was given back
  (`claim Bnn --release`).
- IDs are never reused; get the next one from `next-id B` (see "Several agents"). `B7` and
  `B07` are the same item.
- Work that can't proceed until the user answers a gate: `Status: blocked · Gate: G04`.

### Recording progress

An item that ships in parts records its progress as a list, with one bullet per part,
under a `**Progress:**` line below its what-and-why:

```
**Progress:**
- A, measure + gzip: shipped 2026-10-02 (D106). Numbers: G14.
- B, windowed routes: shipped 2026-10-02 (D107). Compared in G15.
- C, server-side filtering: parked 2026-10-03 (user). See "Why C is parked" below.
```

- Each bullet gives the part's state, the date it reached that state, and then the IDs
  of its decisions and gates.
- Reasoning goes in a decision (`## Dnn.`), or in a short section of the item's own,
  never in the progress line.
- When a part changes, edit its bullet rather than adding a sentence. Earlier states
  stay on the bullet with their dates (`parked 2026-10-03, resumed 2026-10-12, shipped
  2026-10-15`), so the history survives.
- **Closing.** When an item is set to `done` or `dropped`, its progress may be tidied:
  bullets merged or reworded, and reasoning moved into decisions. A tidy must
  keep every part and every dated state.
- An item that keeps growing parts that ship separately is usually several items:
  suggest splitting it.

## Themes

A theme groups backlog items that belong to one arc of work ("Formula help"). It has no
dates and is not a release. Themes live in `docs/themes.md`:

    ## T02. Board
    Status: active · Added: 2026-10-11

    What the theme is for, and what "done" looks like.

- `Status`: `active | done | dropped`. Closed themes stay in the file (no archive).
- An item joins with `Theme: T02` on its field line, at most one theme per item.
  Membership is explicit.
- A spec belongs to the themes of the items in its `backlog:` list, and a plan follows
  its spec. Specs don't carry a theme.
- `check`:
  - an unknown theme, or `Theme:` without `docs/themes.md`, is an ERROR;
  - a done theme with unfinished items is a WARN;
  - an active theme with no items is an INFO.
- When a new item fits no theme, say so and offer a new one (`next-id T`).

## Releases

A release is a version of the project, `docs/releases.md`, `## Rnn. <version>`:

    ## R03. 0.9.0
    Status: planned · Added: 2026-10-11 · Target: 2026-10-20

- `Status`: `planned | shipped | dropped`. A shipped release adds `Shipped: YYYY-MM-DD`.
  `Target:` is optional. Closed releases stay in the file.
- An item is scheduled with `Release: R03`, at most one release per item. Moving work
  is an edit to that field. `new-item "Title" --theme T02 --release R03` sets both.
- Ship a release with `ship Rnn` (see [Shipping a release](#shipping-a-release)).
- `check`:
  - an unknown release, `Release:` without the file, or a shipped release without
    `Shipped:` is an ERROR;
  - a shipped release with unfinished items, or an item scheduled for a dropped
    release, is a WARN;
  - a planned release past its target is an INFO.
- **The roadmap**, once either file has records:
  - **Releases:** each planned release with its items grouped by theme, then
    Unscheduled, then Shipped.
  - **Themes:** each active theme's progress, open items and specs.
- `status --theme T02 --release R03` filters, and the board has Theme and Release
  filters.

### Versioning

- Pick a scheme (semver suits most projects), and write it in the `releases.md`
  preamble with where the version lives.
- What bumps what:
  - a breaking change is a major bump (a minor one before 1.0);
  - a new capability is a minor bump;
  - a fix is a patch.
- Bump once per release, not per change. Tag `v<version>`.
- A release's title is its version. If the version changes before shipping, edit the
  title; the ID and every `Release:` stay (rename its notes page to match).
- Order: ship the record, then tag. `ship Rnn` marks the release shipped; commit that,
  and your own release tooling tags `v<version>` from the commit.

## Shipping a release

Two documents come out of a release:

- **The changelog**, `docs/changelog.md`: complete and mechanical, for maintainers and
  upgraders. `build` generates it while `docs/releases.md` exists — never hand-edit it.
  One section per shipped release, newest first; its done items under Added, Changed,
  Fixed and Removed, each with the decisions its text mentions and the gates whose
  `For:` names it. A hand-written `docs/changelog.md` is an ERROR once `releases.md`
  exists: move it (e.g. to `docs/history.md`) so `build` can write the generated one.
- **The release notes**, `docs/releases/<version>.md`: curated, for the people using the
  release — highlights and why they matter, upgrade steps, known issues. Frontmatter
  `title`, `release: Rnn`, `status: draft | approved`; no `parent:` needed (they sit
  under Releases). Approving them is a gate.

An item says what kind of change it is with `Change: added | changed | fixed | removed`
in its field line; without it, it counts as Added. Set it when closing the item.

`[releases]` in `docs/pmdocs.toml` names where the version lives:

    [releases]
    version_file = "pyproject.toml"          # or package.json, or any file with a pattern
    version_pattern = 'VERSION = "(.+)"'     # optional; its first group is the version

`check` then warns when that version is not a shipped or planned release, or is older
than the latest shipped one.

`uv run scripts/pmdocs.py ship Rnn [--move-to Rmm]` ships a release in steps; each run
stops (exit 1) at the first one not met and says what is next:

1. the release is planned;
2. no unfinished items are scheduled for it (`--move-to Rmm` moves them on);
3. its notes page exists (the first run drafts a skeleton and links it from the record);
4. the notes are `approved` and have no `pmdocs:fill` marker;
5. the version file, if configured, says the release's version.

Then it sets `Status: shipped · Shipped: <today>` and rebuilds, so the changelog gains
the release. It never commits or tags.

## Gates

A gate is a question only the user can answer — an in-person look, a listening pass,
an A/B choice, an approval, a decision. It is recorded **once**, in `docs/gates.md`;
specs (`gates: [G04]`), backlog items (`Gate: G04`), CLAUDE.md and commit messages refer
to it by ID instead of restating the verdict.

```
## G04. The question, as the user will read it
Status: waiting · Asked: 2026-09-28 · For: B03 · Needs: Live running, playback healthy

Setup: exactly what to look at or run.
Passes if: what a "yes" looks like.
Evidence: paths to the build, render, demo or log.

### Verdicts

- 2026-09-29 — "the user's words, verbatim" — pass. Checked: playback healthy.
```

- `Status` (`waiting | answered | dropped`) and `Asked` are required; `For` (B- or
  G-ids) and `Needs` (preconditions) are optional.
- A verdict is a dated line under the gate, quoting the user; record it the moment it is
  given. Answered gates need at least one. To retract, add a new dated line saying what
  is withdrawn and set the gate back to `waiting` (move it back from the archive).
- Answered and dropped gates move to `docs/gates-archive.md` (the hook does it).
- The roadmap leads with "Waiting on you"; each Claude session starts with a note listing
  open gates and in-flight work; the end-of-turn note tells the user how many gates wait.

## Decisions

`## Dnn. Title`, then **Context / Decision / Why / Consequences**. A reversed decision
gets `Status: superseded by Dmm` directly under its heading; its text is not rewritten.

## Inbox

`TODO.md` at the root belongs to the user. Any format. Agents append, never rewrite.
Items leave only through triage, with approval. The tool only counts items: top-level
list items, or — in a file with no list — the paragraphs after its first section
heading (the first heading after the `# TODO` title). Text above or directly under the
title, `---` rules, comments and code blocks never count, so a `TODO.md` of a title, a
description and empty sections is empty. A file with no headings counts every paragraph.

## Checks and tiers

| Finding | Tier |
|---|---|
| Missing/invalid frontmatter or title; status outside vocabulary | ERROR (blocks commit) |
| Broken link or anchor; missing B-id, D-id, G-id, spec or plan reference; duplicate ID | ERROR |
| Open item or waiting gate in an archive; `[[map]]` page missing | ERROR |
| Spec/plan without frontmatter | FIXED by the hook (draft header), else ERROR |
| Done/dropped item still in the backlog; answered/dropped gate still in `gates.md` | FIXED by the hook (moved to the archive) |
| Answered gate with no dated verdict | WARN |
| Spec shipped while one of its gates is waiting; item blocked on an answered gate | WARN |
| Code changed but none of its mapped pages did | WARN |
| Tracked source file not covered by any `[[map]]` | WARN |
| Spec draft while its plan moved; plan shipped but spec not; spec shipped but backlog item open | WARN |
| `pmdocs:fill` marker left in a page | WARN |
| Item in-progress >30 days without a touching commit | WARN (`check` only) |

Plan checkboxes are never read. The vendored `scripts/pmdocs.py` and
`scripts/hooks/*` are exempt from staleness and coverage: they change on every
update and are documented by pm-framework, so no `[[map]]` needs to exclude them.

## Tool

| Command | Purpose |
|---|---|
| `build [--check]` | Roadmap + site. `--check` exits 1 if stale, writes nothing. |
| `check [--staged] [--fix]` | All checks. Exit 1 on any ERROR. `--fix` applies FIXED-tier fixes. |
| `hook pre-commit` | Fix → check index → block (exit 10) or build from the index and stage the site. |
| `hook pre-merge-commit` / `hook post-merge` / `hook post-rewrite` | Git hooks for merges: check (blocks on ERROR) / rebuild and stage the site, and report errors the merge or rebase brought in (never blocks). |
| `hook post-edit` / `hook stop` / `hook session-start` | Claude Code hooks; never block. |
| `merge-ledger BASE OURS THEIRS PATH` | The ledger merge driver; git calls it, you don't. |
| `renumber ID [--to ID]` | Give a record a new ID and rewrite what cites it. |
| `install-hooks [--status\|--uninstall]` | `core.hooksPath`, merge drivers + `.claude/settings.json`. |
| `version` | Vendored version. |

Bypass the git hook once with `PMDOCS_SKIP=1 git commit …` or `git commit --no-verify`.

After `git commit <paths>` (or `-o`), the commit itself is right — its HTML matches the
Markdown it contains — but git keeps the real index locked during such a commit, so the
hook cannot stage the rebuilt site there. `git status` then shows `docs/site/` as
modified. Run `git add docs/site docs/roadmap.md` (or just make the next commit normally)
before any `--no-verify` commit, or that commit would carry the older site.
