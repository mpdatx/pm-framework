---
title: Shipping a release — implementation plan
status: shipped
created: 2026-10-11
spec: superpowers/specs/2026-10-11-ship-release-design.md
---

# Shipping a release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give pmdocs a generated changelog, release-notes pages, a version-file check and a `ship Rnn` command, so a project ships a release through the tool.

**Architecture:** Everything lives in the single vendored file `tool/pmdocs.py`. Config gains a `[releases]` table; `build` writes `docs/changelog.md` beside `docs/roadmap.md`; release notes are ordinary pages under `docs/releases/` recognised by folder; `ship` is a staged command in the workspace section next to `claim`. Docs and the skill teach the workflow.

**Tech Stack:** Python 3.11+ (tomllib), markdown-it-py, pyyaml, pytest, uv.

**Spec:** `docs/superpowers/specs/2026-10-11-ship-release-design.md`

## Global Constraints

- `tool/pmdocs.py` stays one file; dependencies only `markdown-it-py` and `pyyaml`.
- Edit `tool/`, then run `uv run scripts/sync_assets.py`; a test fails if the copies differ.
- A project without `docs/releases.md` builds and checks exactly as before (no `docs/changelog.md`).
- `Change:` values: `added`, `changed`, `fixed`, `removed`; without it an item counts as Added.
- Notes pages: `docs/releases/<version>.md`, frontmatter `title`, `release: Rnn`, `status: draft|approved`.
- `ship` writes files but never commits, and never tags in git.
- `ship` stops with exit 1 and a message saying what comes next; exit 0 only when it shipped.
- Update mapped pages (`docs/architecture.md` for `tool/**`, `docs/product.md` for the skill) in the same commit as the code they describe.
- Run `uv run scripts/pmdocs.py check` before each commit; the hook blocks on ERROR.
- Do not bump `VERSION` (that happens when 0.10.0 ships, after merge).

## Review Focus

1. A project that already has a hand-written `docs/changelog.md` and adds `docs/releases.md`: `build` must not overwrite it; `check` must say why (Task 2 test `test_build_never_overwrites_a_hand_written_changelog`).
2. An item with an unknown `Change:` value: an ERROR, but the item must not vanish from the changelog (Task 2 test `test_unknown_change_kind_is_an_error_but_still_listed`).
3. The pre-commit hook validates an export of the index (only `docs/`); a `version_file` outside `docs/` must still be found (Task 1 test `test_version_file_outside_docs_is_found_from_an_index_export`).
4. Running `ship` again after it drafted the notes must not add a second notes link to the release record (Task 4 test `test_ship_waits_for_approved_notes_then_the_version_then_ships`).
5. A release renamed after its notes were written (0.10.0 → 1.0.0): the notes file name no longer matches; a WARN, not a lost page (Task 3 test `test_notes_pages_are_checked`).

---

### Task 1: `[releases]` config, reading the version file, the version check

**Files:**
- Modify: `tool/pmdocs.py` (core section: `Config`, new `ReleasesConfig`, `parse_releases`, `load_config`; model section: `read_version`, `version_key`, `shipped_releases`; `validate`; roadmap `_roadmap_planned` uses `shipped_releases`)
- Create: `tests/test_ship.py`
- Modify: `docs/architecture.md` (one paragraph; full subsection lands in Task 5)

**Interfaces:**
- Produces: `ReleasesConfig(version_file: str | None, version_pattern: str | None)`; `Config.releases`, `Config.releases_errors`; `read_version(cfg) -> str | None` (raises `PmdocsError`); `version_key(v: str) -> tuple | None`; `shipped_releases(model) -> list` (newest first, same day: later record first).

- [ ] **Step 1: Write the failing tests** — create `tests/test_ship.py`:

```python
"""Shipping a release (B22): changelog, release notes, version checks, the ship command."""
import json

import pmdocs
from helpers import REPO, git, has, run_cli, write
from test_model import backlog_text, model
from test_planning import RELEASES, it, release

ARCHIVE = "---\ntitle: Backlog archive\n---\n\n# Backlog archive\n\n"
DECISIONS = "---\ntitle: Decisions\n---\n\n# Decisions\n\n## D03. Keep it simple\n\nBecause.\n"
GATES_ARCHIVE = "---\ntitle: Gates archive\n---\n\n# Gates archive\n\n"
PATTERN_CFG = '''[releases]
version_file = "tool/x.py"
version_pattern = 'VERSION = "(.+)"'
'''


def config(repo, extra):
    write(repo, "docs/pmdocs.toml", '[site]\ntitle = "demo"\n' + extra)


def archive_text(*items):
    return ARCHIVE + "\n\n".join(items) + "\n"


def notes(version, rid, status="approved", body="## Highlights\n\nGood things.\n"):
    return f"---\ntitle: demo {version}\nrelease: {rid}\nstatus: {status}\n---\n\n# demo {version}\n\n{body}"


def validate(repo):
    return pmdocs.validate(model(repo))


# --- Task 1: the version file ---

def test_version_from_a_pattern(repo):
    config(repo, PATTERN_CFG)
    write(repo, "tool/x.py", 'VERSION = "1.2.3"\n')
    assert pmdocs.read_version(pmdocs.load_config(repo)) == "1.2.3"


def test_version_from_pyproject_and_package_json(repo):
    config(repo, '[releases]\nversion_file = "pyproject.toml"\n')
    write(repo, "pyproject.toml", '[project]\nname = "x"\nversion = "0.4.0"\n')
    assert pmdocs.read_version(pmdocs.load_config(repo)) == "0.4.0"
    write(repo, "pyproject.toml", '[tool.poetry]\nversion = "0.5.0"\n')
    assert pmdocs.read_version(pmdocs.load_config(repo)) == "0.5.0"
    config(repo, '[releases]\nversion_file = "web/package.json"\n')
    write(repo, "web/package.json", json.dumps({"name": "x", "version": "2.0.0"}))
    assert pmdocs.read_version(pmdocs.load_config(repo)) == "2.0.0"


def test_no_version_file_means_no_version(repo):
    assert pmdocs.read_version(pmdocs.load_config(repo)) is None


def test_unreadable_or_unmatched_version_file_is_an_error(repo):
    config(repo, '[releases]\nversion_file = "VERSION.txt"\n')
    write(repo, "VERSION.txt", "1.0.0\n")
    assert has(validate(repo), "ERROR", "set version_pattern")
    config(repo, PATTERN_CFG)
    write(repo, "tool/x.py", "nothing here\n")
    assert has(validate(repo), "ERROR", "does not match")
    (repo / "tool/x.py").unlink()
    assert has(validate(repo), "ERROR", "cannot be read")


def test_bad_releases_table_is_an_error(repo):
    config(repo, '[releases]\nversion_fil = "x"\n')
    assert has(validate(repo), "ERROR", "[releases] has no setting 'version_fil'")
    config(repo, '[releases]\nversion_file = "x.py"\nversion_pattern = "no group"\n')
    assert has(validate(repo), "ERROR", "one group")
    config(repo, '[releases]\nversion_file = "../x.py"\n')
    assert has(validate(repo), "ERROR", "leaves the doc root")


def test_version_file_must_name_a_live_release_not_older_than_the_last_shipped(repo):
    config(repo, PATTERN_CFG)
    shipped = release(1, "0.9.0", "shipped", " · Shipped: 2026-10-01")
    write(repo, "docs/releases.md", RELEASES + shipped + release(2, "0.10.0"))
    for v in ("0.9.0", "0.10.0"):
        write(repo, "tool/x.py", f'VERSION = "{v}"\n')
        assert not has(validate(repo), "WARN", "version file")
    write(repo, "tool/x.py", 'VERSION = "0.11.0"\n')
    assert has(validate(repo), "WARN", "the version file says 0.11.0, which is not a shipped or planned release")
    write(repo, "docs/releases.md", RELEASES + shipped + release(2, "0.8.0"))
    write(repo, "tool/x.py", 'VERSION = "0.8.0"\n')
    assert has(validate(repo), "WARN", "older than the latest shipped release 0.9.0")


def test_version_file_outside_docs_is_found_from_an_index_export(repo, tmp_path):
    config(repo, PATTERN_CFG)
    write(repo, "tool/x.py", 'VERSION = "1.0.0"\n')
    export = tmp_path / "export"
    write(export, "docs/pmdocs.toml", (repo / "docs/pmdocs.toml").read_text(encoding="utf-8"))
    assert pmdocs.read_version(pmdocs.load_config(export, outside_root=repo)) == "1.0.0"
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_ship.py -q`
Expected: FAIL — `AttributeError: module 'pmdocs' has no attribute 'read_version'` (and the config/validate tests fail on missing findings).

- [ ] **Step 3: Implement.** In the core section, after `parse_board`:

```python
@dataclass
class ReleasesConfig:
    version_file: str | None = None     # doc-root-relative path holding the project's version (B22)
    version_pattern: str | None = None  # regex whose first group is the version


def parse_releases(raw) -> tuple:
    """[releases] -> (ReleasesConfig, errors). A bad table turns the version check off;
    `check` reports the errors."""
    if not isinstance(raw, dict):
        return ReleasesConfig(), ["[releases] must be a table"]
    errors = [f"[releases] has no setting {k!r} (version_file, version_pattern)" for k in raw
              if k not in ("version_file", "version_pattern")]
    vf, vp = raw.get("version_file"), raw.get("version_pattern")
    if vf is not None and (not isinstance(vf, str) or not vf.strip()):
        errors.append("[releases] version_file must be a path")
    elif vf is not None and leaves_root(vf):
        errors.append(f"[releases] version_file {vf} leaves the doc root")
    if vp is not None:
        try:
            if not isinstance(vp, str) or re.compile(vp).groups < 1:
                errors.append("[releases] version_pattern must be a regex with one group (the version)")
        except re.error as e:
            errors.append(f"[releases] version_pattern is not a valid regex: {e}")
    return (ReleasesConfig(), errors) if errors else (ReleasesConfig(norm(vf) if vf else None, vp), [])
```

`leaves_root` is defined below `load_config`; it is only called at run time, so the order is fine.

Add to `Config` (after `board_errors`):

```python
    releases: ReleasesConfig = field(default_factory=ReleasesConfig)
    releases_errors: list = field(default_factory=list)  # reported by validate
```

In `load_config`, read it beside `[board]` and pass both:

```python
    releases, releases_errors = parse_releases(data.get("releases", {}))
    ...
        releases=releases,
        releases_errors=releases_errors,
```

In the model section, after `as_list`:

```python
def version_key(v: str):
    """'0.10.0' -> (0, 10, 0); None when it isn't dotted numbers."""
    return tuple(int(x) for x in v.split(".")) if re.fullmatch(r"\d+(?:\.\d+)*", v) else None


def read_version(cfg: Config):
    """B22: the project's version from [releases] version_file, or None when none is set.
    Found beside the doc root or, in the hook's index export, under outside_root."""
    rel = cfg.releases.version_file
    if not rel:
        return None
    path = cfg.root / rel if (cfg.root / rel).is_file() else cfg.outside_root / rel
    try:
        text = read_text(path)
    except (OSError, UnicodeDecodeError) as e:
        raise PmdocsError(f"[releases] version_file {rel} cannot be read: {e}") from e
    if cfg.releases.version_pattern:
        m = re.search(cfg.releases.version_pattern, text, re.M)
        if not m:
            raise PmdocsError(f"[releases] version_pattern does not match anything in {rel}")
        return m.group(1).strip()
    name = posixpath.basename(rel)
    try:
        if name == "pyproject.toml":
            data = tomllib.loads(text)
            v = data.get("project", {}).get("version") or data.get("tool", {}).get("poetry", {}).get("version")
        elif name == "package.json":
            data = json.loads(text)
            v = data.get("version") if isinstance(data, dict) else None
        else:
            raise PmdocsError(f"[releases] version_file {rel}: set version_pattern to say where the version is")
    except (tomllib.TOMLDecodeError, ValueError) as e:
        raise PmdocsError(f"[releases] version_file {rel} cannot be parsed: {e}") from e
    if not v:
        raise PmdocsError(f"[releases] no version found in {rel}")
    return str(v)


def shipped_releases(model) -> list:
    """Shipped releases, newest first; on the same day the later record first."""
    return sorted((r for r in model.releases if r.status == "shipped"),
                  key=lambda r: (r.fields.get("Shipped", ""), r.start), reverse=True)
```

(`PmdocsError` is a plain `Exception`; a `PmdocsError` raised inside the `try` is not caught by `except (TOMLDecodeError, ValueError)`.)

In `_roadmap_planned`, replace the inline `shipped = sorted(...)` with `shipped = shipped_releases(model)`.

In `validate`, after `for msg in cfg.board_errors: err(CONFIG_REL, msg)`:

```python
    for msg in cfg.releases_errors:
        err(CONFIG_REL, msg)
    if cfg.releases.version_file:
        try:
            v = read_version(cfg)
        except PmdocsError as e:
            err(CONFIG_REL, str(e))
            v = None
        if v is not None and model.releases:
            if not any(r.title == v for r in model.releases if r.status in ("shipped", "planned")):
                warn(CONFIG_REL, f"the version file says {v}, which is not a shipped or planned release")
            latest = shipped_releases(model)[:1]
            if latest and version_key(v) and version_key(latest[0].title) and version_key(v) < version_key(latest[0].title):
                warn(CONFIG_REL, f"the version file says {v}, older than the latest shipped release {latest[0].title}")
```

Add one sentence to `docs/architecture.md` where the config tables are described: "`[releases]` (B22) names the project's `version_file` and optional `version_pattern`; `read_version` reads it, falling back to `outside_root` in the hook's index export."

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/test_ship.py tests/test_planning.py tests/test_roadmap.py -q`
Expected: PASS

- [ ] **Step 5: Sync, check, commit**

```bash
uv run scripts/sync_assets.py
uv run scripts/pmdocs.py check
git add tool scripts skill tests docs
git commit -m "feat(releases): [releases] version_file and the version check (B22)"
```

---

### Task 2: `Change:` and the generated changelog

**Files:**
- Modify: `tool/pmdocs.py` (model constants `CHANGELOG_REL`, `GENERATED`, `TOP_ORDER`, `CHANGE_KINDS`; `validate`; roadmap section: `change_kind`, `item_decisions`, `item_gates`, `_changelog_line`, `render_changelog`; site section: `_generated`, `_write_changelog`, `build`; hooks: `_stage_build`)
- Modify: `.gitattributes`, `skill/project-docs/assets/gitattributes`
- Modify: `tests/test_ship.py`
- Modify: `docs/architecture.md` (a sentence on the changelog; full subsection in Task 5)

**Interfaces:**
- Consumes: `shipped_releases(model)` from Task 1.
- Produces: `CHANGELOG_REL = "docs/changelog.md"`; `CHANGE_KINDS`; `change_kind(it) -> str`; `item_gates(model, it) -> list`; `render_changelog(model) -> str`; `_generated(path) -> bool`. Task 3 adds the notes link inside `render_changelog`.

- [ ] **Step 1: Write the failing tests** — append to `tests/test_ship.py`:

```python
# --- Task 2: Change: and the changelog ---

def shipped_setup(repo):
    write(repo, "docs/releases.md", RELEASES + release(1, "0.9.0", "shipped", " · Shipped: 2026-10-01")
          + release(2, "0.10.0", "shipped", " · Shipped: 2026-10-05") + release(3, "0.11.0"))
    write(repo, "docs/decisions.md", DECISIONS)
    write(repo, "docs/gates-archive.md", GATES_ARCHIVE + "## G02. Looks right?\n"
          "Status: answered · Asked: 2026-10-01 · For: B05\n\n- 2026-10-02 — \"yes\" — pass\n")
    write(repo, "docs/backlog-archive.md", archive_text(
        it(4, "Old thing", "done", " · Release: R01"),
        it(5, "New command", "done", " · Release: R02") + "\n\nSettled in D03.",
        it(6, "Fix a crash", "done", " · Change: fixed · Release: R02"),
        it(7, "Abandoned", "dropped", " · Release: R02"),
        it(8, "Remove a flag", "done", " · Change: Removed · Release: R02")))
    write(repo, "docs/backlog.md", backlog_text(it(9, "Next", "open", " · Release: R03")))


def test_changelog_lists_shipped_releases_newest_first_by_kind(repo):
    shipped_setup(repo)
    text = pmdocs.render_changelog(model(repo))
    assert text.index("## 0.10.0 — 2026-10-05 (R02)") < text.index("## 0.9.0 — 2026-10-01 (R01)")
    assert "0.11.0" not in text and "Abandoned" not in text and "B09" not in text
    section = text[text.index("## 0.10.0"):text.index("## 0.9.0")]
    assert section.index("### Added") < section.index("### Fixed") < section.index("### Removed")
    assert "### Changed" not in section
    assert ("- [B05. New command](backlog-archive.md#b05-new-command) — "
            "[D03](decisions.md#d03-keep-it-simple) · [G02](gates-archive.md#g02-looks-right)") in section
    assert "- [B08. Remove a flag](backlog-archive.md#b08-remove-a-flag)" in section


def test_unknown_change_kind_is_an_error_but_still_listed(repo):
    shipped_setup(repo)
    write(repo, "docs/backlog-archive.md", archive_text(it(5, "Odd", "done", " · Change: feature · Release: R02")))
    m = model(repo)
    assert has(pmdocs.validate(m), "ERROR", "B05 Change: 'feature' is not one of added, changed, fixed, removed")
    assert "B05. Odd" in pmdocs.render_changelog(m)


def test_a_shipped_release_with_nothing_done_says_so(repo):
    write(repo, "docs/releases.md", RELEASES + release(1, "0.1.0", "shipped", " · Shipped: 2026-10-01"))
    assert "No recorded changes." in pmdocs.render_changelog(model(repo))


def test_build_writes_the_changelog_only_with_releases(repo):
    cfg = pmdocs.load_config(repo)
    pmdocs.build(cfg)
    assert not (repo / "docs/changelog.md").exists()
    shipped_setup(repo)
    pmdocs.build(cfg)
    assert pmdocs.GENERATED_BANNER in (repo / "docs/changelog.md").read_text(encoding="utf-8")
    assert (repo / "docs/site/changelog.html").is_file()
    rels = [rel for rel, _, _ in pmdocs.nav_groups(model(repo))[0][1]]
    assert rels[rels.index("docs/releases.md") + 1] == "docs/changelog.md"
    assert pmdocs.build(cfg, check=True) == []
    (repo / "docs/releases.md").unlink()
    pmdocs.build(cfg)
    assert not (repo / "docs/changelog.md").exists()


def test_build_never_overwrites_a_hand_written_changelog(repo):
    shipped_setup(repo)
    write(repo, "docs/changelog.md", "---\ntitle: Changelog\n---\n\n# Changelog\n\nMine.\n")
    pmdocs.build(pmdocs.load_config(repo))
    assert "Mine." in (repo / "docs/changelog.md").read_text(encoding="utf-8")
    assert has(validate(repo), "ERROR", "hand-written")


def test_the_commit_hook_builds_and_stages_the_changelog(repo):
    shipped_setup(repo)
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_commit(repo, today="2026-10-11") == 0
    assert "docs/changelog.md" in git(repo, "diff", "--cached", "--name-only")


def test_gitattributes_treat_the_changelog_as_generated():
    for path in (REPO / "skill/project-docs/assets/gitattributes", REPO / ".gitattributes"):
        text = path.read_text(encoding="utf-8")
        assert "docs/changelog.md text eol=lf" in text and "docs/changelog.md merge=pmdocs-generated" in text
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_ship.py -q -k "changelog or change_kind or nothing_done"`
Expected: FAIL — `AttributeError: module 'pmdocs' has no attribute 'render_changelog'`, and the gitattributes test fails.

- [ ] **Step 3: Implement.** Model constants:

```python
ROADMAP_REL = "docs/roadmap.md"
CHANGELOG_REL = "docs/changelog.md"           # every shipped release's changes, generated (B22)
GENERATED = (ROADMAP_REL, CHANGELOG_REL)
```

`TOP_ORDER`: insert `CHANGELOG_REL` right after `RELEASES_REL`. Near `BACKLOG_STATUSES`:

```python
CHANGE_KINDS = ("added", "changed", "fixed", "removed")   # an item's optional Change: (B22)
```

In `validate`'s first backlog loop (after the `Spec` check):

```python
        ch = it.fields.get("Change")
        if ch is not None and ch.lower() not in CHANGE_KINDS:
            err(where, f"{it.id} Change: {ch!r} is not one of {', '.join(CHANGE_KINDS)}")
```

and after the Themes/Releases block:

```python
    if (RELEASES_REL in model.pages and CHANGELOG_REL in model.pages
            and GENERATED_BANNER not in model.pages[CHANGELOG_REL].text):
        err(CHANGELOG_REL, f"is hand-written, but pmdocs generates it from {RELEASES_REL}; move it "
                           "(e.g. to docs/history.md) so build can write the changelog")
```

(`GENERATED_BANNER` is defined in the roadmap section, below `validate`; it is read at run time, so this is fine.)

In the roadmap section, after `_record_link`:

```python
def change_kind(it) -> str:
    """An item's Change: (B22); Added when absent — and when unknown, which check reports."""
    k = (it.fields.get("Change") or "added").lower()
    return k if k in CHANGE_KINDS else "added"


def item_decisions(model: Model, it) -> list:
    """Decisions the item's text mentions, in order of first mention."""
    text = "\n".join(model.pages[it.file].text.split("\n")[it.start + 1:it.end])
    found = []
    for ref in dict.fromkeys(id_key(d) for d in re.findall(r"\bD\d+\b", text)):
        d = next((x for x in model.decisions if x.key == ref), None)
        if d is not None:
            found.append(d)
    return found


def item_gates(model: Model, it) -> list:
    """Gates, open or archived, whose For: names the item."""
    return [g for g in model.gates + model.gates_archive
            if any(id_key(ref) == it.key for ref in re.findall(r"\bB\d+\b", g.fields.get("For", "")))]


def _changelog_line(model: Model, it) -> str:
    line = f"- {_link(it.file, f'{it.id}. {it.title}', slugify(f'{it.id}. {it.title}'))}"
    refs = [_link(r.file, r.id, slugify(f"{r.id}. {r.title}"))
            for r in item_decisions(model, it) + item_gates(model, it)]
    return line + (" — " + " · ".join(refs) if refs else "")


def render_changelog(model: Model) -> str:
    """B22: every shipped release, newest first, its done items under Added/Changed/Fixed/Removed."""
    out = ["---", "title: Changelog", "summary: Every change in each shipped release, generated from the backlog.",
           "order: 8", "---", "", GENERATED_BANNER, "", "# Changelog", ""]
    shipped = shipped_releases(model)
    if not shipped:
        out += ["Nothing shipped yet.", ""]
    for r in shipped:
        out += [f"## {_md_text(r.title)} — {r.fields.get('Shipped', '?')} ({r.id})", ""]
        done = [it for it in model.archive + model.backlog
                if id_key(it.fields.get("Release", "")) == r.key and it.status == "done"]
        if not done:
            out += ["No recorded changes.", ""]
        for kind in CHANGE_KINDS:
            its = [it for it in done if change_kind(it) == kind]
            if its:
                out += [f"### {kind.capitalize()}", ""] + [_changelog_line(model, it) for it in its] + [""]
    return "\n".join(out)
```

In the site section, before `build`:

```python
def _generated(path: Path) -> bool:
    """A file pmdocs wrote (it carries the banner); anything else is the project's own."""
    try:
        return GENERATED_BANNER in read_text(path)
    except (OSError, UnicodeDecodeError):
        return False


def _write_changelog(cfg: Config, model: Model, check: bool) -> list:
    """B22: docs/changelog.md while docs/releases.md exists, removed with it; never written
    over a hand-written file (validate reports that). Updates model.pages for the site."""
    path = cfg.root / CHANGELOG_REL
    if RELEASES_REL not in model.pages:
        if path.is_file() and _generated(path):
            model.pages.pop(CHANGELOG_REL, None)
            if not check:
                path.unlink()
            return [CHANGELOG_REL]
        return []
    if path.is_file() and not _generated(path):
        return []
    text = render_changelog(model)
    model.pages[CHANGELOG_REL] = make_page(CHANGELOG_REL, text)
    if path.is_file() and read_text(path) == text:
        return []
    if not check:
        write_text(path, text)
    return [CHANGELOG_REL]
```

In `build`, right after `model.pages[ROADMAP_REL] = make_page(ROADMAP_REL, roadmap)`:

```python
    changed += _write_changelog(cfg, model, check)
```

In `_stage_build`, replace the roadmap copy and `git add` with:

```python
    shutil.copyfile(icfg.root / ROADMAP_REL, root / ROADMAP_REL)
    paths = [ROADMAP_REL]
    src, dst = icfg.root / CHANGELOG_REL, root / CHANGELOG_REL
    if src.is_file() and _generated(src):
        shutil.copyfile(src, dst)
        paths.append(CHANGELOG_REL)
    elif not src.is_file() and dst.is_file() and _generated(dst):
        dst.unlink()
        if git(root, "ls-files", "--", CHANGELOG_REL).strip():
            paths.append(CHANGELOG_REL)   # stage the deletion of a tracked changelog
    git(root, "add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul",
        input="\0".join([*paths, *site_paths]))
```

In `hook_rebuild`, widen the "rebuilt the site" check to `git(root, "diff", "--cached", "--name-only", "--", ROADMAP_REL, CHANGELOG_REL, SITE_DIR)`.

Both gitattributes files: add `docs/changelog.md text eol=lf` under the `docs/roadmap.md text eol=lf` line, and `docs/changelog.md merge=pmdocs-generated` under `docs/roadmap.md merge=pmdocs-generated`.

`docs/architecture.md`: a sentence where the roadmap generation is described: "`build` also writes `docs/changelog.md` (B22) while `docs/releases.md` exists — `render_changelog`, one section per shipped release, items by `Change:` — and never over a file without the generated banner."

- [ ] **Step 4: Run the tests**

Run: `uv run pytest -q`
Expected: PASS (whole suite: builds with `docs/releases.md` now also write the changelog; fix any test that lists exact outputs by adding `docs/changelog.md`, and ledger that as a ruling).

- [ ] **Step 5: Sync, build, check, commit**

```bash
uv run scripts/sync_assets.py
uv run scripts/pmdocs.py build
uv run scripts/pmdocs.py check
git add -A
git commit -m "feat(releases): Change: on items and a generated changelog (B22)"
```

This repo's own `docs/changelog.md` appears in this commit, with 0.5.0–0.9.0.

---

### Task 3: Release notes pages

**Files:**
- Modify: `tool/pmdocs.py` (model: `NOTES_DIR`, `NOTES_STATUSES`, `is_notes`, `notes_for`; `validate`; `render_changelog` and `_roadmap_planned` links; `nav_groups`)
- Modify: `tests/test_ship.py`

**Interfaces:**
- Consumes: `render_changelog`, `shipped_releases`.
- Produces: `NOTES_DIR = "docs/releases/"`; `is_notes(rel) -> bool`; `notes_for(model, rec) -> str | None` (the notes page rel for a release record).

- [ ] **Step 1: Write the failing tests** — append to `tests/test_ship.py`:

```python
# --- Task 3: release notes pages ---

def test_notes_pages_are_checked(repo):
    write(repo, "docs/releases.md", RELEASES + release(1, "0.9.0") + release(2, "0.10.0"))
    write(repo, "docs/releases/0.9.0.md", notes("0.9.0", "R01"))
    assert not [f for f in validate(repo) if f.where.startswith("docs/releases/")]
    write(repo, "docs/releases/0.10.0.md", notes("0.10.0", "R07"))
    assert has(validate(repo), "ERROR", "release R07 does not exist")
    write(repo, "docs/releases/0.10.0.md", "---\ntitle: x\nstatus: draft\n---\n\n# x\n")
    assert has(validate(repo), "ERROR", "need `release: Rnn`")
    write(repo, "docs/releases/0.10.0.md", notes("0.10.0", "R01"))   # renamed release, or a copy
    findings = validate(repo)
    assert has(findings, "ERROR", "R01 already has release notes")
    assert has(findings, "WARN", "should be named docs/releases/0.9.0.md")
    write(repo, "docs/releases/0.10.0.md", notes("0.10.0", "R02", status="final"))
    assert has(validate(repo), "WARN", "status 'final' is not one of draft, approved")


def test_notes_nest_under_releases_newest_first_without_a_parent(repo):
    write(repo, "docs/releases.md", RELEASES + release(1, "0.9.0") + release(2, "0.10.0"))
    write(repo, "docs/releases/0.9.0.md", notes("0.9.0", "R01"))
    write(repo, "docs/releases/0.10.0.md", notes("0.10.0", "R02"))
    m = model(repo)
    groups = pmdocs.nav_groups(m)
    kids = next(k for rel, _, k in groups[0][1] if rel == "docs/releases.md")
    assert [rel for rel, _ in kids] == ["docs/releases/0.10.0.md", "docs/releases/0.9.0.md"]
    assert not has(pmdocs.validate(m), "WARN", "no parent")
    assert all(name != "Other" for name, _, _ in groups)


def test_changelog_and_roadmap_link_the_notes(repo):
    write(repo, "docs/releases.md", RELEASES + release(1, "0.9.0", "shipped", " · Shipped: 2026-10-01"))
    write(repo, "docs/releases/0.9.0.md", notes("0.9.0", "R01"))
    m = model(repo)
    assert "Release notes: [0.9.0](releases/0.9.0.md)" in pmdocs.render_changelog(m)
    assert "[release notes](releases/0.9.0.md)" in pmdocs.render_roadmap(m)
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_ship.py -q -k notes`
Expected: FAIL — no notes findings, notes listed under Other with a "no parent" WARN, no links.

- [ ] **Step 3: Implement.** Model section, after `RELEASES_REL`:

```python
NOTES_DIR = "docs/releases/"                  # one release-notes page per release (B22)
NOTES_STATUSES = ("draft", "approved")
```

After `is_extra`:

```python
def is_notes(rel: str) -> bool:
    return rel.startswith(NOTES_DIR) and rel.endswith(".md")


def notes_for(model, rec):
    """The notes page whose `release:` names release record rec, or None."""
    return next((rel for rel, p in sorted(model.pages.items())
                 if is_notes(rel) and p.meta and model.release(str(p.meta.get("release", ""))) is not None
                 and model.release(str(p.meta["release"])).key == rec.key), None)
```

In `validate`, after the hand-written changelog check from Task 2:

```python
    nseen = {}
    for rel, page in sorted(model.pages.items()):
        if not is_notes(rel) or page.meta is None:
            continue
        ref = page.meta.get("release")
        rec = model.release(str(ref)) if ref else None
        if rec is None:
            err(rel, f"release {ref} does not exist" if ref else
                     f"release notes need `release: Rnn` naming a release in {RELEASES_REL}")
            continue
        if rec.key in nseen:
            err(rel, f"{rec.id} already has release notes: {nseen[rec.key]}")
        nseen.setdefault(rec.key, rel)
        if posixpath.basename(rel) != f"{rec.title}.md":
            warn(rel, f"release notes for {rec.id} should be named {NOTES_DIR}{rec.title}.md")
        if page.meta.get("status") not in NOTES_STATUSES:
            warn(rel, f"status {page.meta.get('status')!r} is not one of {', '.join(NOTES_STATUSES)}")
```

In the `parent:` loop at the end of `validate`, add `or is_notes(rel)` to the skip condition.

`render_changelog`: after the `## {title} — …` heading lines, add:

```python
        rel = notes_for(model, r)
        if rel:
            out += [f"Release notes: {_link(rel, r.title)}", ""]
```

`_roadmap_planned`, the shipped line: build it as

```python
                rel = notes_for(model, r)
                out.append(f"- {_record_link(RELEASES_REL, r)} — shipped {r.fields.get('Shipped', '?')}"
                           f" — {n} item{'s' if n != 1 else ''}"
                           + (f" — {_link(rel, 'release notes')}" if rel else ""))
```

`nav_groups`: add `or is_notes(rel)` to the skip in the children loop and to the `other` exclusion; build the tree with notes as Releases' children:

```python
    order = {r.key: i for i, r in enumerate(model.releases)}

    def notes_key(item):
        rec = model.release(str((item[1].meta or {}).get("release", "")))
        return (-order[rec.key] if rec else 1, item[0])

    notes = sorted(((rel, p) for rel, p in pages.items() if is_notes(rel)), key=notes_key)
    tree = [(rel, pages[rel], notes if rel == RELEASES_REL else
             sorted(children.get(by_page.get(rel), []), key=_page_key))
            for rel in TOP_ORDER if rel in pages]
```

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/test_ship.py tests/test_site.py tests/test_planning.py tests/test_roadmap.py -q`
Expected: PASS

- [ ] **Step 5: Sync, check, commit**

```bash
uv run scripts/sync_assets.py
uv run scripts/pmdocs.py check
git add -A
git commit -m "feat(releases): release notes pages under docs/releases/ (B22)"
```

---

### Task 4: The `ship` command

**Files:**
- Modify: `tool/pmdocs.py` (workspace section after `cmd_claim`: `notes_skeleton`, `_link_notes`, `_move_items`, `_mark_shipped`, `ship`, `cmd_ship`; `build_parser`)
- Modify: `tests/test_ship.py`

**Interfaces:**
- Consumes: `read_version`, `notes_for`, `NOTES_DIR`, `change_kind`, `_set_fields`, `claim_text`, `has_fill_marker`, `build`.
- Produces: `ship(cfg, ident, move_to=None, today=None) -> tuple[bool, list[str]]`; `cmd_ship(args) -> int` (0 shipped, 1 stopped).

- [ ] **Step 1: Write the failing tests** — append to `tests/test_ship.py`:

```python
# --- Task 4: the ship command ---

GATES = ("---\ntitle: Gates\n---\n\n# Gates\n\n## G04. Does the board read well?\n"
         "Status: waiting · Asked: 2026-10-03 · For: B06\n")


def ship_setup(repo):
    write(repo, "docs/releases.md", RELEASES + release(1, "0.9.0", "shipped", " · Shipped: 2026-10-01")
          + release(2, "0.10.0", extra=" · Target: 2026-10-20") + release(3, "0.11.0"))
    write(repo, "docs/gates.md", GATES)
    write(repo, "docs/backlog-archive.md", archive_text(
        it(5, "New command", "done", " · Release: R02"),
        it(6, "Board fix", "done", " · Change: fixed · Release: R02"),
        it(7, "Flag gone", "done", " · Change: removed · Release: R02")))
    write(repo, "docs/backlog.md", backlog_text(it(8, "Unfinished", "in-progress", " · Owner: feat · Release: R02"),
                                                it(9, "Later", "open", " · Release: R03")))
    return pmdocs.load_config(repo)


def test_ship_refuses_an_unknown_or_closed_release(repo):
    cfg = ship_setup(repo)
    assert pmdocs.ship(cfg, "R09") == (False, ["R09 is not in docs/releases.md"])
    shipped, lines = pmdocs.ship(cfg, "R01")
    assert not shipped and lines == ["R01 (0.9.0) is shipped; only a planned release can ship"]


def test_ship_stops_on_unfinished_items(repo):
    cfg = ship_setup(repo)
    shipped, lines = pmdocs.ship(cfg, "R02")
    assert not shipped and any("B08" in line and "feat" in line for line in lines)
    assert "--move-to" in lines[-1]
    assert not (repo / "docs/releases/0.10.0.md").exists()


def test_move_to_must_be_another_planned_release(repo):
    cfg = ship_setup(repo)
    for target in ("R01", "R02", "R09"):
        shipped, lines = pmdocs.ship(cfg, "R02", move_to=target)
        assert not shipped and "not a planned release other than R02" in lines[-1]
    assert "Owner: feat · Release: R02" in (repo / "docs/backlog.md").read_text(encoding="utf-8")


def test_ship_moves_leftovers_and_drafts_the_notes(repo):
    cfg = ship_setup(repo)
    shipped, lines = pmdocs.ship(cfg, "R02", move_to="R03")
    assert not shipped
    assert "Owner: feat · Release: R03" in (repo / "docs/backlog.md").read_text(encoding="utf-8")
    assert "moved B08 to R03 (0.11.0)" in lines
    assert "counted as Added (no Change:): B05" in lines
    assert "drafted docs/releases/0.10.0.md" in lines[-1]
    text = (repo / "docs/releases/0.10.0.md").read_text(encoding="utf-8")
    assert "release: R02" in text and "status: draft" in text and "pmdocs:fill" in text
    assert "- B05. New command" in text and "- B06. Board fix" in text
    assert "- B07. Flag gone (removed): what must users do?" in text
    assert "- G04. Does the board read well? (waiting on the user)" in text
    assert "- B08. Unfinished moved to 0.11.0" in text
    assert "Release notes: [0.10.0](releases/0.10.0.md)" in (repo / "docs/releases.md").read_text(encoding="utf-8")
    assert not [f for f in validate(repo) if f.level == "ERROR"]


def test_approved_notes_with_a_fill_marker_still_wait(repo):
    cfg = ship_setup(repo)
    pmdocs.ship(cfg, "R02", move_to="R03")
    p = repo / "docs/releases/0.10.0.md"
    write(repo, "docs/releases/0.10.0.md", p.read_text(encoding="utf-8").replace("status: draft", "status: approved"))
    shipped, lines = pmdocs.ship(cfg, "R02")
    assert not shipped and "await approval" in lines[-1]


def test_ship_waits_for_approved_notes_then_the_version_then_ships(repo):
    cfg = ship_setup(repo)
    pmdocs.ship(cfg, "R02", move_to="R03")
    shipped, lines = pmdocs.ship(cfg, "R02")
    assert not shipped and "await approval" in lines[-1]
    write(repo, "docs/releases/0.10.0.md", notes("0.10.0", "R02"))
    config(repo, PATTERN_CFG)
    cfg = pmdocs.load_config(repo)
    write(repo, "tool/x.py", 'VERSION = "0.9.0"\n')
    shipped, lines = pmdocs.ship(cfg, "R02")
    assert not shipped and "says 0.9.0; bump it to 0.10.0" in lines[-1]
    write(repo, "tool/x.py", 'VERSION = "0.10.0"\n')
    shipped, lines = pmdocs.ship(cfg, "R02", today="2026-10-12")
    assert shipped and "commit, then tag" in lines[-1]
    text = (repo / "docs/releases.md").read_text(encoding="utf-8")
    assert "## R02. 0.10.0\nStatus: shipped · Shipped: 2026-10-12 · Added: 2026-10-11 · Target: 2026-10-20" in text
    assert text.count("Release notes: [0.10.0]") == 1
    assert "## 0.10.0 — 2026-10-12 (R02)" in (repo / "docs/changelog.md").read_text(encoding="utf-8")


def test_a_release_with_no_items_ships_with_no_recorded_changes(repo):
    write(repo, "docs/releases.md", RELEASES + release(1, "0.1.0"))
    cfg = pmdocs.load_config(repo)
    pmdocs.ship(cfg, "R01")
    text = (repo / "docs/releases/0.1.0.md").read_text(encoding="utf-8")
    assert "No upgrade steps." in text and "None known." in text
    write(repo, "docs/releases/0.1.0.md", notes("0.1.0", "R01"))
    shipped, _ = pmdocs.ship(cfg, "R01", today="2026-10-12")
    assert shipped and "No recorded changes." in (repo / "docs/changelog.md").read_text(encoding="utf-8")


def test_ship_cli_exit_codes(repo):
    ship_setup(repo)
    r = run_cli(repo, "ship", "R02")
    assert r.returncode == 1 and "B08" in r.stdout
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_ship.py -q -k ship`
Expected: FAIL — `AttributeError: module 'pmdocs' has no attribute 'ship'`.

- [ ] **Step 3: Implement.** After `cmd_claim`:

```python
# B22: shipping a release. Each run goes as far as it safely can; never commits or tags.

def _release_items(model: Model, rec) -> list:
    return [it for it in model.archive + model.backlog if id_key(it.fields.get("Release", "")) == rec.key]


def notes_skeleton(model: Model, rec, moved: list, moved_to: str) -> str:
    """The draft notes page: candidate highlights, upgrade prompts, known issues."""
    gone = {it.key for it in moved}
    items = [it for it in _release_items(model, rec) if it.key not in gone]
    done = [it for it in items if it.status == "done"]
    keys = {it.key for it in items}
    waiting = [g for g in model.gates if g.status == "waiting"
               and any(id_key(ref) in keys for ref in re.findall(r"\bB\d+\b", g.fields.get("For", "")))]
    title = f"{model.cfg.title} {rec.title}"
    out = ["---", f"title: {json.dumps(title)}", f"release: {rec.id}", "status: draft", "---", "",
           f"# {title}", "", "## Highlights", "",
           "<!-- pmdocs:fill — rewrite these as the release's highlights: what changed for the people "
           "using it, and why it matters. Remove this marker when the notes are written. -->", ""]
    out += [f"- {it.id}. {it.title}" for it in done] or ["- (no done items)"]
    out += ["", "## Upgrading", ""]
    out += [f"- {it.id}. {it.title} ({change_kind(it)}): what must users do?"
            for it in done if change_kind(it) in ("changed", "removed")] or ["No upgrade steps."]
    out += ["", "## Known issues", ""]
    out += ([f"- {g.id}. {g.title} (waiting on the user)" for g in waiting]
            + [f"- {it.id}. {it.title} moved to {moved_to}" for it in moved]) or ["None known."]
    return "\n".join(out) + "\n"


def _edit_release(cfg: Config, key: str, edit) -> None:
    """Re-read docs/releases.md, apply edit(lines, record) to one record, write it back."""
    path = cfg.root / RELEASES_REL
    text = read_text(path)
    rec = next(r for r in parse_items(text, RELEASES_REL, RELEASE_HEAD) if r.key == key)
    lines = text.split("\n")
    edit(lines, rec)
    write_text(path, "\n".join(lines))


def _link_notes(cfg: Config, rec, rel: str) -> None:
    """End the release record with a link to its notes (once)."""
    link = f"Release notes: {_link(rel, rec.title)}"

    def edit(lines, r):
        if any(line.strip() == link for line in lines[r.start:r.end]):
            return
        last = max(i for i in range(r.start, r.end) if lines[i].strip())
        lines[last + 1:last + 1] = ["", link]
    _edit_release(cfg, rec.key, edit)


def _mark_shipped(cfg: Config, rec, today: str) -> None:
    def edit(lines, r):
        if r.meta_line is None:
            lines.insert(r.start + 1, f"Status: shipped · Shipped: {today}")
        else:
            lines[r.meta_line] = _set_fields(lines[r.meta_line], {"Status": "shipped", "Shipped": today})
    _edit_release(cfg, rec.key, edit)


def _move_items(cfg: Config, items: list, target) -> None:
    """Set Release: to target on each (open) item in docs/backlog.md."""
    path = cfg.root / BACKLOG_REL
    lines = read_text(path).split("\n")
    for it in items:
        lines[it.meta_line] = _set_fields(lines[it.meta_line], {"Release": target.id})
    write_text(path, "\n".join(lines))


def ship(cfg: Config, ident: str, move_to: str | None = None, today: str | None = None) -> tuple:
    """B22: ship release `ident`. Returns (shipped, lines to print). Stops at the first unmet
    step: a planned release; no unfinished items (or --move-to); a notes page (drafted
    here); approved notes; the version file. Then marks it shipped and rebuilds."""
    today = today or date.today().isoformat()
    model = load_model(cfg)
    rec = model.release(ident)
    if rec is None:
        return False, [f"{ident} is not in {RELEASES_REL}"]
    if rec.status != "planned":
        return False, [f"{rec.id} ({rec.title}) is {rec.status}; only a planned release can ship"]
    lines, moved, moved_to = [], [], ""
    items = _release_items(model, rec)
    left = [it for it in items if it.status in OPEN_STATUSES]
    if left:
        if move_to is None:
            return False, ([f"{rec.id} ({rec.title}) has unfinished items:"]
                           + [f"  {it.id} {it.title} — {claim_text(it)}" for it in left]
                           + ["finish them, or move them on with --move-to Rnn"])
        target = model.release(move_to)
        if target is None or target.status != "planned" or target.key == rec.key:
            return False, [f"--move-to {move_to}: not a planned release other than {rec.id}"]
        _move_items(cfg, left, target)
        moved, moved_to = left, target.title
        lines.append(f"moved {', '.join(it.id for it in left)} to {target.id} ({target.title})")
    plain = [it.id for it in items if it.status == "done" and not it.fields.get("Change")]
    if plain:
        lines.append(f"counted as Added (no Change:): {', '.join(plain)}")
    rel = notes_for(model, rec)
    if rel is None:
        rel = f"{NOTES_DIR}{rec.title}.md"
        write_text(cfg.root / rel, notes_skeleton(model, rec, moved, moved_to))
        _link_notes(cfg, rec, rel)
        return False, lines + [f"drafted {rel}: write the notes, then ask the user to approve them "
                               "(a gate); set `status: approved` and run ship again"]
    page = model.pages[rel]
    if (page.meta or {}).get("status") != "approved" or has_fill_marker(page.body):
        return False, lines + [f"the notes for {rec.title} ({rel}) await approval: finish them, "
                               "remove the pmdocs:fill marker, and set `status: approved` once the user approves"]
    version = read_version(cfg)
    if version is not None and version != rec.title:
        return False, lines + [f"the version file {cfg.releases.version_file} says {version}; "
                               f"bump it to {rec.title}"]
    _mark_shipped(cfg, rec, today)
    build(cfg)
    return True, lines + [f"{rec.id} ({rec.title}) shipped {today}; commit, then tag with your "
                          "project's release tooling"]


def cmd_ship(args) -> int:
    shipped, lines = ship(load_config(default_root()), args.id, args.move_to)
    for line in lines:
        print(f"pmdocs: {line}")
    return 0 if shipped else 1
```

`_link` is defined in the roadmap section and builds hrefs relative to `docs/` — right for `docs/releases.md` too.

In `build_parser`, after the `claim` parser:

```python
    sh = sub.add_parser("ship", help="ship a planned release: checks, notes skeleton, then marks it shipped (B22)")
    sh.add_argument("id")
    sh.add_argument("--move-to", help="move the release's unfinished items to this planned release")
```

Update the module docstring's command list if it names commands.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest -q`
Expected: PASS

- [ ] **Step 5: Sync, check, commit**

```bash
uv run scripts/sync_assets.py
uv run scripts/pmdocs.py check
git add -A
git commit -m "feat(releases): ship Rnn — staged shipping with a notes skeleton (B22)"
```

(`docs/architecture.md` must change in this commit too — Task 5's subsection may land here instead; either way the mapped page changes with the code.)

---

### Task 5: Guidance, docs and this repo's rollout

**Files:**
- Modify: `skill/project-docs/references/convention.md`, `skill/project-docs/SKILL.md`, `skill/project-docs/assets/claude-md-snippet.md`, `skill/project-docs/assets/templates/backlog.md`, `skill/project-docs/assets/templates/pmdocs.toml`
- Modify: `CLAUDE.md`, `docs/architecture.md`, `docs/product.md`, `docs/decisions.md`, `docs/pmdocs.toml`, `docs/backlog-archive.md` (B19), `docs/backlog.md` (B22 progress)
- Modify: `tests/test_skill_package.py`

- [ ] **Step 1: Write the failing test** — append to `tests/test_skill_package.py`:

```python
def test_skill_teaches_shipping_a_release():
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    snippet = (SKILL / "assets" / "claude-md-snippet.md").read_text(encoding="utf-8")
    assert "## Shipping a release" in convention and "ship Rnn" in convention and "version_file" in convention
    assert "ship the record, then tag" in convention
    assert "**ship a release**" in skill and "## ship a release" in skill
    for text in (skill, snippet):
        assert "Change:" in text and "docs/changelog.md" in text
    assert "Change:" in (TEMPLATES / "backlog.md").read_text(encoding="utf-8")
    assert "[releases]" in (TEMPLATES / "pmdocs.toml").read_text(encoding="utf-8")
```

- [ ] **Step 2: Run to verify it fails**

Run: `uv run pytest tests/test_skill_package.py -q -k shipping`
Expected: FAIL on the first assertion.

- [ ] **Step 3: Write the guidance.**

`convention.md`, Releases section: replace the bullet "Shipping is by hand for now: move or unschedule unfinished items, then set `Status: shipped · Shipped: <date>`." with "Ship a release with `ship Rnn` (see Shipping a release)." Add to Versioning: "- Ship the record, then tag: `ship Rnn` marks the release shipped; your own release tooling tags `v<version>` from that commit." Then a new section after Versioning:

```markdown
## Shipping a release

Two documents come out of a release:

- **The changelog**, `docs/changelog.md`: complete and mechanical, for maintainers and
  upgraders. `build` generates it while `docs/releases.md` exists — never hand-edit it.
  One section per shipped release, newest first; its done items under Added, Changed,
  Fixed and Removed, each with the decisions its text mentions and the gates whose
  `For:` names it.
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
3. its notes page exists (the first run drafts a skeleton);
4. the notes are `approved` and have no `pmdocs:fill` marker;
5. the version file, if configured, says the release's version.

Then it sets `Status: shipped · Shipped: <today>` and rebuilds, so the changelog gains
the release. It never commits or tags.
```

Also in `convention.md`'s Layout section (or wherever `docs/roadmap.md` is listed as generated), list `docs/changelog.md` and `docs/releases/` the same way.

`SKILL.md`:
- Workflow table: a row `| Shipping a planned release (docs/releases.md) | **ship a release** |` before the Everyday duties row.
- A section after **coordinate agents**:

```markdown
## ship a release

Read `SKILL_DIR/references/convention.md` "Shipping a release" first.

1. Run `uv run scripts/pmdocs.py ship Rnn`. For each unfinished item it lists, ask the
   user: finish it first, or move it to the next planned release (`--move-to Rmm`;
   offer to plan one with `next-id R` if none exists).
2. For each item it counts as Added for lack of `Change:`, propose a kind and set it
   with the user.
3. When it drafts `docs/releases/<version>.md`, write the notes from the skeleton and
   `docs/changelog.md` (run `build` to see the release's section): highlights and why
   they matter, upgrade steps, known issues. Remove the `pmdocs:fill` marker.
4. Open a gate, `Approve the release notes for <version>` with `For: Rnn`, and hand
   the notes to the user. Record the verdict verbatim in the gate; on a pass set the
   notes' `status: approved`, on a fail revise and ask again.
5. Bump the version file if `ship` asks, run `ship Rnn` again, and commit.
6. Tag with the project's own release tooling (pmdocs never tags).
```

- **update** step 4: append "Moving to 0.10.0 or later: add the new `.gitattributes` lines (init step 3), and offer `[releases] version_file` (see the convention's Shipping a release); `docs/changelog.md` is generated from then on — if the project has a hand-written one, move it first."
- Everyday duties: Backlog bullet gains "When closing an item, set `Change: added|changed|fixed|removed` (Added is the default)."; the Themes and releases bullet's last sentence becomes "Ship a release with the **ship a release** workflow (`ship Rnn`)."; "Never hand-edit `docs/site/` or `docs/roadmap.md`." becomes "Never hand-edit `docs/site/`, `docs/roadmap.md` or `docs/changelog.md`."
- The intro's `<build|check|…|board>` list gains `ship`.

`claude-md-snippet.md` and this repo's `CLAUDE.md` (keep the two duty sections identical):
- Themes bullet becomes: "Group work with `Theme: Tnn` and schedule it with `Release: Rnn` (`docs/themes.md`, `docs/releases.md`); offer a new theme when an item fits none. When closing an item, set `Change: added|changed|fixed|removed` (Added is the default). Ship a release with `uv run scripts/pmdocs.py ship Rnn`; its notes are approved through a gate."
- "Never hand-edit `docs/site/` or `docs/roadmap.md`" becomes "Never hand-edit `docs/site/`, `docs/roadmap.md` or `docs/changelog.md`".

Templates: `backlog.md` — after the Statuses sentence add "An optional `Change: added | changed | fixed | removed` says what kind of change the item is, for the changelog (Added when absent)." `pmdocs.toml` — before `[paths]` add:

```toml
# Optional: where the project's version lives, checked against docs/releases.md (B22).
# [releases]
# version_file = "pyproject.toml"          # pyproject.toml and package.json need no pattern
# version_pattern = 'VERSION = "(.+)"'     # for any other file: the first group is the version
```

`docs/architecture.md`: a "Shipping (B22)" subsection after "Design stage (B20)": `[releases]` and `read_version`; `render_changelog` and `_write_changelog` (banner guard, removed with `releases.md`, staged by `_stage_build`); notes pages (`is_notes`, `notes_for`, nested under Releases by `nav_groups`); `ship` and its five stops, never committing or tagging; the validate rules.

`docs/product.md`: a capability bullet after Themes and releases: "**Shipping a release**: `ship Rnn` checks the release's items, drafts its release notes for the agent and user to write, waits for their approval (a gate) and a matching version file, then marks it shipped; `build` keeps a changelog of every shipped release, by Added/Changed/Fixed/Removed."

`docs/decisions.md`: a new decision with its ID from `uv run scripts/pmdocs.py next-id D`:

```markdown
## Dnn. The changelog is generated, release notes are pages, and pmdocs never tags

**Context.** B22 adds shipping a release. A changelog can be written at ship time or
generated; notes can live in the release record or on their own page; shipping could tag.

**Decision.** `build` generates `docs/changelog.md` from shipped releases and their done
items, like the roadmap: one source of truth, history included for free; editing an old
item changes its old entry. Notes are one page per release under `docs/releases/`, so
curated prose stays out of the ledger file and merges stay per record. `ship` writes the
records and stops; tagging and publishing stay with each project's own release tooling.

**Consequences.** A hand-written `docs/changelog.md` blocks (an ERROR) until it is moved.
Items carry an optional `Change:`. A project ships, commits, then tags.
```

Rollout in this repo:
- `docs/pmdocs.toml`, after `[board]`:

```toml
[releases]
version_file = "tool/pmdocs.py"
version_pattern = 'VERSION = "(.+)"'
```

- `docs/backlog-archive.md`, B19's field line: add `Change: fixed` after `Status: done`.
- `docs/backlog.md`, B22: a `**Progress:**` list — "Spec and plan approved 2026-10-11; implemented on the `ship-release` branch; 0.10.0 ships through it after merge."

- [ ] **Step 4: Run everything**

Run: `uv run scripts/sync_assets.py`, then `uv run pytest -q`, then `uv run scripts/pmdocs.py build`, then `uv run scripts/pmdocs.py check`
Expected: all tests pass; `check` reports no errors or warnings (the version file says 0.9.0 = R05, shipped).

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "docs(releases): teach shipping a release; this repo configures its version file (B22)"
```
