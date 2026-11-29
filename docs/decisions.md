---
title: Decisions
summary: Why project-docs is the way it is. Records are never rewritten; superseded ones are marked.
order: 30
---

# Decisions

## D01. Vendor the tool into each project

**Context.** The tool must run in every clone, worktree and machine of an adopting project.
**Decision.** The skill copies a versioned single file into `scripts/pmdocs.py`.
**Why.** Projects stay self-contained; a central path couples every project to this
machine; an installed CLI needs an install step on every clone.
**Consequences.** Updating means re-running the skill's update workflow.

## D02. Status in frontmatter plus a generated roadmap

**Context.** The surveyed projects kept status in 3–5 places that drifted apart.
**Decision.** Specs and plans carry `status:` frontmatter; a backlog holds B-nn items; the
roadmap is generated from both and lists drift.
**Why.** One mechanically checked source per fact.
**Consequences.** Specs written by other skills need frontmatter; the hook adds a draft header.

## D03. Tiered enforcement

**Context.** Every surveyed project was warn-only and still drifted; blocking on judgment
calls adds friction to every refactor.
**Decision.** Mechanical problems block or are auto-fixed; staleness warns.
**Why.** Mechanical errors have exactly one right fix; staleness needs judgment.
**Consequences.** The agent must act on warnings — the skill's red flags say so.

## D04. Exit code 10 means "block"

**Context.** `uv` and Python exit 1 or 2 on their own failures.
**Decision.** Only exit 10 from the tool blocks a commit.
**Why.** A broken tool must never stop someone from committing.
**Consequences.** Hooks written by hand to chain pmdocs must test for 10.

## D05. Build from the index

**Context.** A surveyed project rebuilt from the working tree, so partial commits carried
HTML for Markdown that wasn't committed.
**Decision.** The pre-commit hook exports the index to a temp dir and builds there.
**Why.** The commit's HTML matches exactly the Markdown in the commit.
**Consequences.** Links out of `docs/` are resolved against the working tree.

## D06. TODO.md is the user's inbox

**Context.** Users jot ideas ad hoc; in a surveyed project, agents rewriting that file lost notes.
**Decision.** `TODO.md` is free-form and user-owned; items move to the backlog only
through triage with approval.
**Why.** Capture must stay frictionless; the backlog must stay specified.
**Consequences.** The tool only counts inbox items and never blocks on them.

## D07. The tool exempts its own vendored files

**Context.** In the pilot project a broad map (`scripts/** -> code-layout.md`) matched
the vendored `scripts/pmdocs.py`, so every `update` commit warned that docs were stale (B07).
**Decision.** Staleness and coverage skip `scripts/pmdocs.py` and
`scripts/hooks/pre-commit`, built into the tool rather than configured per project.
**Why.** The fix then reaches every adopted project with the next update, and no project
has to remember an exclusion; those files are documented by pm-framework, not by the
project that vendors them.
**Consequences.** A project that deliberately edits its vendored copy gets no staleness
warning for it — but the header already says not to edit it.

## D08. Other projects consume releases, not the working tree

**Context.** The installed skill linked this repository's working tree, so unsaved edits
to `SKILL.md` and unreleased `pmdocs.py` copies were live in every session and could be
vendored mid-change; `VERSION` was bumped as work happened (B08).
**Decision.** A `release` branch checked out as a gitignored worktree at `.release/`;
`scripts/release.py` tags `v<VERSION>` from a clean, tested, synced `master` and
fast-forwards it. `install.py` links the release by default; `--dev` is an explicit
opt-in.
**Why.** A worktree inside the repo adds no second project-like directory beside it; a
branch plus tags gives a history of exactly what was shipped; nothing in the skill's
workflows had to change, because they already read from the installed directory.
**Consequences.** Changes reach other projects only after `release.py`. Testing a skill
change in another project before release needs `install.py --dev` (and a later re-install).

## D09. A fixed sidebar; project pages attach with `parent:`

**Context.** `[site] nav` let each project order its sidebar freely, and adopted
projects' own pages could push the backlog and roadmap far down the list — the opposite
of what the convention is for.
**Decision.** The sidebar is fixed: Overview, Roadmap, Backlog, Product, Architecture,
Decisions, then Specs, Plans, extra groups, "Other" and the archive. A project's pages
nest under a category via `parent:` frontmatter; a page without one warns and goes
under "Other". `[site] nav` is removed (an ERROR since 0.2.0).
**Why.** Work status must be in the same, prominent place in every project; a
project's own documentation still fits, as sub-pages of the categories it belongs to.
Frontmatter rather than folders, so adoption moves no files and breaks no links.
**Consequences.** Projects can order pages only among siblings (`order`). Updating to
0.2.0 means deleting `nav` and giving each project page a parent.

## D10. Gates: work waiting on the user is recorded once, by ID

**Context.** In two surveyed projects, work waiting on the user's eye or ear had no
home: the most important pending listening test existed only inside a JSON notes
string; a "waiting on your eye" list mixed user questions with engineering items; a
single verdict was restated in five places, three of which contradicted it; nothing
told a new session what the user still had to answer, and questions sat for up to two
weeks.
**Decision.** A gate (`## Gnn.` in `docs/gates.md`) records one question only the user
can answer — status, date asked, preconditions, setup, pass condition, evidence — and
its dated, verbatim verdicts. Answered gates are archived. Specs and backlog items
reference gates by ID; drift checks catch a spec shipped while its gate waits and work
still blocked on an answered gate. The roadmap leads with "Waiting on you", a
SessionStart hook briefs each new session, and the Stop note counts open gates for the user.
**Why.** One record per question removes the multi-place drift; a named state makes
"waiting on the user" visible instead of implied; recording the verdict at once, in the
user's words, stops it living only in chat.
**Consequences.** Agents must open a gate before handing something to the user and
record verdicts immediately. Adopting or updating to 0.3.0 means mapping existing
waiting items and verdict logs to gates.

## D11. Doc roots: any folder with docs/pmdocs.toml; nested ones own their subtree

**Context.** Placed in a subfolder of a larger repository, project-docs failed silently
(B09): git reports repo-top paths, so staleness never matched; git resolves
`core.hooksPath` from the repo top, so the hook was never run; Claude hook commands
assumed Claude was launched in the project folder.
**Decision.** A doc root is any folder with `docs/pmdocs.toml`, and every path a doc root
owns is relative to it and may not leave it. Nested doc roots own their subtree. A
vendored tool finds its doc root from its own location. The git hook is a dispatcher
serving every doc root in the repository, and Claude hooks find their tool through git.
Inbox, backlog and gates are per doc root. See the doc-roots spec.
**Why.** Monorepos and umbrella-plus-package layouts are common, and a convention that
silently stops checking is worse than none. Confining paths to the doc root keeps each
project self-contained and makes "which docs are stale" unambiguous.
**Consequences.** A shared library is documented by the doc root that contains it, not
by its users. A repository-wide view across doc roots is out of scope for now. A doc root
at the repo top behaves exactly as before.

## D12. Generated files merge as "ours" and are rebuilt

**Context.** `docs/site/` and `docs/roadmap.md` are committed and rebuilt by every
commit, so any two branches that touch docs both change them and every such merge
stopped on conflicts in HTML that nobody should resolve by hand.
**Decision.** A git merge driver, `pmdocs-generated`, keeps our side and reports success;
the site is rebuilt right after the merge (D15). `install-hooks` configures it in the
clone, and `.gitattributes` assigns it to the generated paths.
**Why.** Not stop committing the site: it is read straight from the repository without
building, which was the original design. Not `merge=union`: it corrupts HTML. Keeping ours
is safe because the rebuild replaces it with the right content.
**Consequences.** Between the merge and the rebuild the generated files are stale; the
rebuild is committed with the merge or staged for the next commit. A clone without the
driver config merges them as text, as before.

## D13. Ledger files merge per record with a pmdocs driver

**Context.** Every agent appends to the end of `docs/backlog.md`, `decisions.md` and
`gates.md`, so two parallel appends always conflicted, and the hook's archive move
rewrites both the backlog and its archive.
**Decision.** `pmdocs-ledger` merges these files record by record (`merge-ledger`):
different records, added or changed on either side, merge cleanly; only a record changed
differently on both sides conflicts, and only that record is marked. The same new ID with
different text is kept twice and left to the duplicate check, with a `renumber` hint.
**Why.** Not `merge=union` for the backlog: a status line changed on both sides would be
kept twice, silently. Not hand-merging: every parallel append conflicts. The driver never
renumbers, because it cannot know which references on each side meant which item. A line
merge remains the fallback, so a failure never loses a side.
**Consequences.** Text outside any record in a ledger file makes the driver fall back to a
line merge. `TODO.md` uses git's `union`, since it is append-only for agents (D06).

## D14. Shared state lives in the git common dir

**Context.** Agents in several worktrees of one clone each counted the next ID from their
own checkout, so two of them took the same number, and nothing showed one agent what
another had started.
**Decision.** Shared state lives in the git common dir. ID reservations go there
(`pmdocs/ids.json`, updated under an `O_EXCL` lock): shared by every worktree, not
committed, no service. Claims are not stored there; they are read from the worktrees' own
files, so they can't go stale or disagree with the backlog.
**Why.** The common dir is the one place every worktree of a clone can write without a
commit or a running process. A reservation must survive until the ID is committed
somewhere, which only a file outside the working trees does. A claim already has a home,
the item's `Owner:`, and a second copy would drift from it.
**Consequences.** Reservations are never released, so an ID taken and not used is a gap.
Agents in another clone are covered only by the merge-time duplicate check. A corrupt
`ids.json` is an error naming the file, not a reset that could hand out reserved IDs again.

## D15. Merges are checked but not fixed

**Context.** The hook used to return early during a merge, so a merge commit could
introduce a duplicate ID, a dangling reference or conflict markers unchecked, with
whatever generated files the merge left.
**Decision.** During a merge, validation and the site rebuild run, but the automatic
fixes (archive moves, frontmatter) do not; they wait for the next ordinary commit. A
conflicted merge is checked by pre-commit; an automatic merge by `pre-merge-commit`, which
only checks; `post-merge` and `post-rewrite` rebuild and stage the site. Rebase,
cherry-pick and revert still skip the hook.
**Why.** An ERROR on a merge has one right answer, but rewriting the merge result under
the user is surprising. Files staged by `pre-merge-commit` do not reach an automatic
merge commit (git 2.30), so the rebuild belongs after the merge.
**Consequences.** After an automatic merge the rebuilt site is staged for the next
commit, not part of the merge commit; the tool says so.

## D16. The board is local and never committed

**Context.** B13 wants a board kept open while several agents work. The site is built
from the index on each commit, so a committed board shows only committed state, and a
claim an agent hasn't committed would be invisible.
**Decision.** The board is written to `docs/site/board.html` in every worktree of the
clone whose own `pmdocs.toml` has the board on (a worktree on an older pmdocs would
delete the file as a stale page and then fail to stage it), ignored through a generated
`docs/site/.gitignore` and the clone's `info/exclude`,
and rebuilt by the hooks that already run (post-edit, pre-commit, post-merge,
post-rewrite and a new post-checkout) plus the `board` command. It is never committed.
**Why.** It must show uncommitted claims in every worktree, which only a page written
outside the commit can. One copy per worktree keeps the site's relative "Board" link
working from `file://` in any checkout.
**Consequences.** The sidebar link is dead on a code host. Every worktree holds a copy,
rewritten on each rebuild. A human editing the backlog outside Claude isn't seen until
the next hook or `board` run. Turning the board off removes it on the next `build`.

## D17. Themes and releases keep no archive; specs take their theme from their items

**Context.** B18 adds two planning levels above the backlog. The backlog and gates each
have an archive file, and the B18 draft gave specs a `theme:` of their own.
**Decision.** `docs/themes.md` and `docs/releases.md` keep closed records in the file,
like `decisions.md`. A spec's themes and releases are those of the items in its
`backlog:` list, and a plan follows its spec.
**Why.** There are only ever a handful of themes and releases, and the closed ones are
the history these levels exist to show. A spec's own `theme:` would be a second place to
keep in sync with its items' fields, and would need a mismatch rule.
**Consequences.** A spec with no items, or whose items have no theme, is listed under
"Unthemed specs". Items are the only thing scheduled.

## D18. The changelog is generated, release notes are pages, and pmdocs never tags

**Context.** B22 adds shipping a release. A changelog can be written at ship time or
generated; notes can live in the release record or on their own page; shipping could tag.
**Decision.** `build` generates `docs/changelog.md` from shipped releases and their done
items, like the roadmap. Notes are one page per release under `docs/releases/`. `ship`
writes the records and stops; tagging and publishing stay with each project's own
release tooling.
**Why.** One source of truth: the changelog comes from the items, history included, and
editing an old item corrects its old entry. Curated prose stays out of the ledger file,
so `releases.md` keeps merging record by record. Projects tag and publish in their own
ways (this one squashes to a public branch), so a tag from pmdocs would be wrong for many.
**Consequences.** A hand-written `docs/changelog.md` is an ERROR until it is moved. Items
carry an optional `Change:`. A project ships, commits, then tags.
