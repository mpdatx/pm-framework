---
title: Themes and releases — planning levels above the backlog
status: shipped
created: 2026-10-11
backlog: [B18]
---

# Themes and releases: planning levels above the backlog

This is spec 1 of B18. It covers both levels: their records and fields, `check` rules,
the roadmap, filters and versioning guidance. Spec 2 will cover the release workflow:
generating a changelog, drafting release notes, and shipping.

## Problem

Work comes in arcs, and it ships in versions, but the convention has neither level.

- The roadmap is a flat table with one row per spec, followed by the backlog split by
  status.
- Nothing says which items belong together, or how far along an arc is.
- Nothing says what goes into the next release.

pm-framework's own 0.6–0.8 releases are recorded only in commits and tags. The user
wants B18 "so we can use it to plan the rest of the work in this tool".

Success means that soon after this ships, pm-framework's own backlog is organised by
theme (Board, Doc roots, Planning, …) and scheduled into releases (0.9.0, 0.10.0, …). Its
roadmap then answers two questions: what is in 0.9.0 and how far along it is, and how far
along the board work is. Projects that use neither level see no change.

## Decisions settled in brainstorming (2026-10-11)

- **Two specs.** This one is the core: both levels, scheduling, check rules, roadmap,
  filters and versioning guidance. Spec 2 is shipping: the release workflow, the
  changelog, release notes and version-file checks.
- **A release has an ID, and its version is the title.** The record is
  `## R03. 0.9.0` and an item says `Release: R03`. Every view shows the version next to
  the ID.
- **The roadmap leads with releases, then themes.** Each planned release lists its
  items grouped by theme. The Themes section shows each theme's progress across
  releases. Unscheduled work comes last.
- **Closed releases and themes take one line each.** Shipped releases and done themes
  each get one linked line. Dropped ones are left out.
- **Specs and plans take their theme and release from their items.** A spec belongs to
  the themes and releases of the items in its `backlog:` list, and a plan follows its
  spec. Specs carry no `theme:` frontmatter.
- From B18 itself:
  - an item has at most one theme;
  - membership is explicit, with no inheriting from the spec;
  - themes carry no dates, owners or nesting.

## Design

### Records

`docs/themes.md`:

    ## T02. Board
    Status: active · Added: 2026-10-11

    The live board: work and gates in one local page. Done when the open board items
    are closed.

`docs/releases.md`:

    ## R03. 0.9.0
    Status: planned · Added: 2026-10-11 · Target: 2026-10-20

    Themes and releases, so the rest of the tool's work can be planned with them.

- Theme statuses: `active`, `done`, `dropped`.
- Release statuses: `planned`, `shipped`, `dropped`. A shipped release carries
  `Shipped: YYYY-MM-DD`. `Target:` is optional, and is the only date either level has.
- **No archive files.** Closed themes and releases stay in their file, like decisions.
  These levels are the history, and there are only ever a handful.
- The text below the field line says what the theme or release is for, and what "done"
  means.
- The `releases.md` preamble records the project's versioning scheme and where its
  version lives (see "Versioning guidance").

### Item fields

- A backlog item gains two optional fields: `Theme: Tnn` and `Release: Rnn`, at most one
  of each. Unthemed and unscheduled items are allowed.
- Moving work to another release is an edit to `Release:`.
- Archived items keep their fields, so a shipped release still counts its items.

### Shared plumbing

- **IDs.** `next-id T` and `next-id R` are new ID kinds, allocated like the others: the
  workspace-wide maximum plus one, recorded in the common dir's `ids.json`.
- **Merging.** The per-record merge driver covers both files, so two worktrees that
  edit different themes or releases merge cleanly. A duplicate ID stops a merge, as it
  does for the other ledgers.
- **Renumbering.** `renumber Tnn` and `renumber Rnn` also rewrite `Theme:` and
  `Release:` fields.
- **Merge driver set-up.** The two files are added to the managed lines in
  `assets/gitattributes`. `update` already adds lines that are missing.
- `new-item "Title" --theme T02 --release R03` sets both fields when an item is created.
  A new theme or release comes from `next-id` plus a hand-written record, the same as
  decisions.

### Opting in

- **A file switches its level on.** Without `docs/themes.md`, the theme level is off,
  and a `Theme:` field is an ERROR ("Theme: needs docs/themes.md"). The same goes for
  `docs/releases.md` and `Release:`.
- **The roadmap changes only when there are records.** It switches to the new layout
  when either file has at least one record. Otherwise it is byte-for-byte what 0.8
  produces. Without either file, so is the rest of the site.
- `init` copies both templates. `update` copies them only if they're absent. An empty
  file leaves the roadmap unchanged until a record is added, but it is a docs page, so
  the site gains that page and its sidebar entry.

### `check`

| Finding | Level |
|---|---|
| `Theme:` or `Release:` names an ID that isn't in the file | ERROR |
| A theme or release status outside its vocabulary | ERROR |
| `Theme:` or `Release:` without its file | ERROR |
| A shipped release without a valid `Shipped:` date | ERROR |
| A done theme with open, in-progress or blocked items | WARN |
| A shipped release with items that aren't done or dropped ("move them to a later release or unschedule them") | WARN |
| An item scheduled for a dropped release | WARN |
| An active theme with no items | INFO |
| A planned release past its `Target:` | INFO |

These rules count items in both the backlog and the archive.

### The roadmap

When either level has records, the roadmap reads:

1. **Waiting on you:** unchanged.
2. **Releases:**
   - One block per **planned** release, in `releases.md` order. The heading is
     `0.9.0 (R03) — target 2026-10-20 — 2 of 5 done` ("no target" when unset). The
     block lists the release's items grouped by theme in `themes.md` order, then
     "Unthemed". Each item shows its status, and its owner when active. The gates
     still waiting on those items come last (their `For:` is one of the items).
   - **Unscheduled:** the open, in-progress and blocked items that aren't in a planned
     release, grouped the same way. That covers items with no `Release:`, and items
     scheduled for a shipped or dropped release (both of which `check` warns about), so
     no unfinished work drops off the roadmap. It is shown only when the releases level
     is on.
   - **Shipped:** one line per shipped release, newest `Shipped:` first:
     `0.8.0 (R02) — shipped 2026-10-11 — 4 items`. Each links to its record.
3. **Themes:**
   - One block per **active** theme: its goal (the first paragraph of its text) and
     `N of M done`, counting all its items. Then its open items, each with its
     release. Then its specs, taken from its items, each with status and plans.
   - **Unthemed specs:** specs none of whose items has a theme. That includes specs
     with no `backlog:` at all, so no spec is lost from the roadmap.
   - **Done themes:** one line each, with their item count and their specs. A dropped
     theme's specs go under Unthemed specs.
4. **Inbox**, **Drift** and **What this cannot tell you:** unchanged.

If only one level is on, only its section appears:
- **Releases only:** items are listed under each release without theme grouping. The
  Initiatives table stays after the Releases section, because only the Themes section
  lists specs.
- **Themes only:** the Themes section ends with a plain "Open work" list of the open
  items that aren't in an active theme.

The flat Initiatives table and the status-split Backlog section are left out in the new
layout, because every item and spec appears in the sections above. "Closed items: N in
the archive" stays.

"N of M done" counts `done` items. `dropped` items are left out of both N and M.

### `status` and the board

- `status --theme T02` and `status --release R03` filter the listing. They can be
  combined.
- **Work cards** show their theme and release as tags (`Board`, `0.9.0`), taken from the
  winning copy. They read the `themes.md` and `releases.md` of the default branch's
  place, else the first place that has the file.
- **Filters.** The board's header gains Theme and Release drop-downs (All, each record,
  None). They hide work cards that don't match, and gate cards whose `For:` items are all
  hidden.
  - The choice is kept in `sessionStorage` with the tab, open cards and scroll position.
  - Without the script, the drop-downs are hidden and every card shows.
  - The drop-downs appear only when their level is on.
- **Card data.** Each card carries `data-theme` and `data-release` attributes for the
  filter.
- No swimlanes.

### Site

`themes.md` and `releases.md` are fixed sidebar pages, placed right after Roadmap (and
Board) when their files exist. Each record has an anchor, as backlog items do, and links
from the roadmap and board go to it.

### Versioning guidance

This is guidance in the convention, the `releases.md` template and SKILL.md, not
enforcement:

- Pick a scheme (semver suits most projects) and write it in the `releases.md`
  preamble, with where the version lives (`pyproject.toml`, `package.json`, a `VERSION`
  constant).
- What bumps what:
  - a breaking change is a major bump;
  - a new capability is a minor bump;
  - a fix is a patch;
  - before 1.0, a breaking change is a minor bump.
- Bump once per release, not per change. Tag as `v<version>`.
- A release's title is its version. If the version changes before shipping (0.9.0
  becomes 1.0.0), edit the title. The ID and every `Release:` field stay the same.
- Shipping in spec 1 is by hand: set `Status: shipped · Shipped: <date>`. Spec 2 adds
  the workflow, the changelog, release notes and version-file checks.

## Code structure

All of this goes in `tool/pmdocs.py`, with no new dependencies.

- Constants: `THEMES_REL`, `RELEASES_REL`, `THEME_HEAD` and `RELEASE_HEAD`, and the status
  vocabularies `THEME_STATUSES` and `RELEASE_STATUSES`.
- `Model` gains `themes` and `releases` (parsed records), plus `has_themes` and
  `has_releases` (whether each file exists).
- `LEDGER_HEADS`, `LEDGER_KINDS`, `LEDGER_RELS`, `REF_FIELDS` and `REF_KEYS` gain `T` and
  `R`. `Theme` and `Release` are added as reference fields of items.
- `validate`: the check rules above.
- `render_roadmap` is split: the 0.8 body becomes `_roadmap_flat`, and the new layout is
  `_roadmap_planned`. `render_roadmap` chooses between them.
- `nav_groups` gains the two pages. `cmd_new_item` gains `--theme` and `--release`, and
  `cmd_status` gains its filters.
- Board: `Card` gains `theme` and `release`; `render_board` adds tags, `data-*`
  attributes and the drop-downs; `BOARD_JS` filters and saves the filter state.
- Templates `assets/templates/themes.md` and `releases.md`. The `gitattributes` asset
  gains the two lines. `VERSION = "0.9.0"`.

## Guidance and docs

- **convention.md:** new "Themes" and "Releases" sections (records, fields, check rules,
  versioning guidance). "Backlog items" lists the two fields.
- **SKILL.md:**
  - **init** copies the two templates.
  - **update** gets a 0.9 step: copy the templates if absent, and add the
    `.gitattributes` lines.
  - **Everyday duties:**
    - set `Theme:` and `Release:` when adding work;
    - offer a new theme when an item fits none;
    - keep release status truthful;
    - move unfinished items before marking a release shipped.
- **claude-md-snippet.md:** the same duties, in brief. The capture-work rule offers a
  theme.
- **architecture.md and product.md** describe the change. **D17** records why there
  are no archive files and why specs take their theme from their items.

## Testing

- **Records and IDs:**
  - parsing themes and releases;
  - `next-id T` and `next-id R` across worktrees;
  - `new-item --theme --release`;
  - `renumber T` and `renumber R` rewriting item fields.
- **Merging:** two worktrees edit different themes, and different releases, and merge
  cleanly. A duplicate `T` ID stops the merge.
- **Check:**
  - every rule in the table;
  - archived items counted;
  - a field without its file.
- **Roadmap:**
  - release blocks with theme grouping, counts and waiting gates;
  - unscheduled work;
  - shipped lines, newest first;
  - theme blocks with their specs taken from items;
  - unthemed specs, including those with no `backlog:`;
  - done-theme lines;
  - only-releases and only-themes layouts;
  - dropped items left out of counts.
- **Unchanged:** a project with neither file gets a byte-for-byte 0.8 roadmap and site.
  With empty files, the roadmap is still byte-for-byte unchanged.
- **Status and board:**
  - `status` filters;
  - card tags and `data-*` attributes;
  - the drop-downs appear only for levels that are on;
  - gate cards hidden with their items;
  - filter state kept in the script;
  - no hidden cards without the script.
- **Skill package:**
  - the convention, SKILL.md and the snippet teach both levels;
  - the templates exist;
  - `update` adds the gitattributes lines.

## After it ships

This is data, not code. pm-framework sets up its own themes and releases, and schedules
B10–B19 into 0.9.0, 0.10.0 and later, as the first real use. Spec 2 (shipping) is then
planned against it.
