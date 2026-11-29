---
title: Product
summary: What project-docs gives a project, and what it deliberately does not do.
order: 10
---

# Product

## Purpose

Agent-built projects drift: docs fall behind the code, and the status of planned work is
scattered across TODO files, spec status lines and plan checkboxes that nothing
reconciles. project-docs gives any project one place for each kind of fact and checks them
mechanically, so drift is caught while the agent is still editing and again at commit.

## Capabilities

- **Convention**: `docs/` with product, architecture, decisions, backlog (+ archive),
  generated roadmap and HTML site; YAML frontmatter status on specs and plans; `TODO.md`
  as the user's free-form inbox. Every project gets the same fixed sidebar — Overview,
  Roadmap, Backlog, Product, Architecture, Decisions — so work status is always one click
  away; a project keeps its own pages, attached under a category with `parent:`.
  `[site] extra` renders Markdown that must live elsewhere (a skill's own files,
  a README) into the same site, in named groups that say what they are and where each
  file lives. The root README is included by convention; init and adopt ask about the
  rest.
- **Skill workflows**: init (new project), adopt (migrate existing docs, with an approved
  mapping), triage (inbox → backlog with the user), update (re-vendor the tool and
  refresh the project's CLAUDE.md duties), coordinate agents (split work among
  subagents or worktrees).
- **Gates — work waiting on the user**: every question only the user can answer (a
  look, a listen, an approval, a decision) is one record in `docs/gates.md`, with its
  setup, pass condition and dated, verbatim verdicts. Everything else refers to it by ID.
  The roadmap leads with "Waiting on you", the sidebar and the board link the gates page
  as "Gates", each Claude session starts knowing what is open, and drift checks catch a
  spec shipped while its gate still waits.
- **Capturing discovered work**: when a question, feedback or a finding reveals work
  outside the current task, the agent offers to note it in `TODO.md` or draft a backlog
  item, rather than letting it scroll away.
- **Readable progress**: an item that ships in parts keeps a `**Progress:**` list, one
  bullet per part with its dated states and decision and gate IDs, instead of a growing
  paragraph. A tidy on closing keeps every part and date.
- **Design stage**: the roadmap and board show how far an unfinished item's design has
  got (spec draft, spec approved, plan approved, executing), taken from its specs and
  plans, so no extra status needs keeping. Items are claimed when design starts.
- **Themes and releases** (optional): group backlog items into long-lived themes and
  schedule them into releases. The roadmap then leads with what each release holds and
  how far along it is, and shows each theme's progress across releases, with versioning
  guidance for naming them.
- **Shipping a release**: `ship Rnn` checks the release's items, drafts its release
  notes for the agent and user to write, waits for their approval (a gate) and a
  matching version file, then marks it shipped; `build` keeps a changelog of every
  shipped release, by Added/Changed/Fixed/Removed.
- **Tool** (`scripts/pmdocs.py`): build the site and roadmap, check frontmatter, links,
  drift and staleness, apply mechanical fixes, install hooks.
- **Enforcement**: pre-commit blocks only on doc errors and builds the site from the
  index; Claude Code hooks name the pages covering each edited file, list stale pages at
  the end of a turn, and brief each new session on open gates and in-flight work.
- **Status line** (optional, `[status] line = true`): every round ends with the item
  you've claimed, or the next one, and the current release's state, through to "ready
  for release" with its counts; `pmdocs.py now` prints the same line. New and updated
  projects get the setting in `docs/pmdocs.toml`, off, so turning it on is one word.
- **Monorepos**: a project can live in a subfolder, and one repository can hold several
  (siblings or nested): each folder with `docs/pmdocs.toml` is its own doc root, with
  its own docs, backlog, gates and site, and one git hook checks them all.
- **Parallel branches**: branches that both changed docs merge without hand-resolving
  the generated site or appended backlog items, and never lose either side; merges are
  checked, and a rebase that lands a problem reports it with how to undo; `renumber`
  fixes an ID added on both sides.
- **Several agents at once**: IDs allocated across worktrees (`next-id`, `new-item`),
  claims visible to every worktree (`claim`, `status`, the session-start note) and given
  back with a dated trace (`claim --release`), and guidance for coordinating agents.
- **Live board** (optional): a kanban page of the whole workspace — planned, in progress
  with owners, recently completed — and a Gates tab of what waits on the user (not
  ready, ready to check, partly checked, answered). It rebuilds as agents work and
  reloads itself; local to the clone, linked from the site.
- **Cross-platform**: Linux, macOS and Windows; POSIX `sh` hook; Python via `uv`.

## Non-goals

- CI integration, cross-project dashboards, a Node runtime.
- Judging whether prose is accurate — the tool only knows whether a page changed
  alongside the code it covers.
- Reading plan checkboxes as progress.
- Editing the user's `TODO.md` other than through approved triage.
