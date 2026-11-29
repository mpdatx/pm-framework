# /// script
# requires-python = ">=3.11"
# dependencies = ["markdown-it-py>=3.0", "pyyaml>=6.0"]
# ///
# SPDX-License-Identifier: MIT — Copyright (c) 2026 Matthew Daniels — https://github.com/mpdatx/pm-framework
"""pmdocs — vendored from pm-framework; do not edit, re-run the project-docs skill to update.

Keeps a project's docs and work status current: renders docs/ to docs/site/, generates
docs/roadmap.md, validates frontmatter/backlog/links, detects drift and staleness, and
provides the git and Claude Code hook entry points. Run as `uv run scripts/pmdocs.py`.
"""
from __future__ import annotations

import argparse
import functools
import html
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import traceback
import webbrowser
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from string import Template
from urllib.parse import quote, unquote

import yaml
from markdown_it import MarkdownIt

VERSION = "0.12.0"


class PmdocsError(Exception):
    """A problem the user must fix (bad config, not a repo). The CLI exits 2."""


# === core ===

CONFIG_REL = "docs/pmdocs.toml"
BOARD_REL = "docs/board.md"  # the sidebar's Board entry (site/board.html); never written (D16)


def norm(path: str) -> str:
    """Repo-relative POSIX form: forward slashes, no leading './'."""
    p = str(path).replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p


@functools.lru_cache(maxsize=None)
def _glob_regex(pattern: str) -> re.Pattern:
    pat, i, out = norm(pattern), 0, []
    while i < len(pat):
        if pat.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pat.startswith("**", i):
            out.append(".*")
            i += 2
        elif pat[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pat[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pat[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def glob_match(path: str, pattern: str) -> bool:
    """`*` stays within a directory, `**` crosses directories, `**/` may match nothing."""
    return _glob_regex(pattern).match(norm(path)) is not None


def any_match(path: str, patterns) -> bool:
    return any(glob_match(path, p) for p in patterns)


def read_text(path: Path) -> str:
    """UTF-8 with any BOM stripped and CRLF normalized, so Windows checkouts read the same."""
    return Path(path).read_text(encoding="utf-8").lstrip("\ufeff").replace("\r\n", "\n")


def write_text(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def find_root(start: Path) -> Path:
    start = Path(start).resolve()
    for p in (start, *start.parents):
        if (p / CONFIG_REL).is_file():
            return p
    raise PmdocsError(f"no {CONFIG_REL} found in {start} or any parent")


def own_root():
    """The doc root this copy is vendored into (`<root>/scripts/pmdocs.py`), or None.
    Hooks run from the repo top (git) or wherever Claude was launched, so a vendored copy
    must not depend on the current directory to know which project it serves."""
    here = Path(__file__).resolve()
    if here.parent.name == "scripts" and (here.parent.parent / CONFIG_REL).is_file():
        return here.parent.parent
    return None


def default_root() -> Path:
    return own_root() or find_root(Path.cwd())


@dataclass
class BoardConfig:
    enabled: bool = False
    refresh: int = 10   # seconds between reloads
    recent: int = 10    # completed cards shown


def parse_board(raw) -> tuple:
    """[board] -> (BoardConfig, errors). A bad table leaves the board off, rather than
    failing every command; `check` reports the errors."""
    if not isinstance(raw, dict):
        return BoardConfig(), ["[board] must be a table"]
    errors = [f"[board] has no setting {k!r} (enabled, refresh, recent)" for k in raw
              if k not in ("enabled", "refresh", "recent")]
    enabled, refresh, recent = raw.get("enabled", False), raw.get("refresh", 10), raw.get("recent", 10)
    if not isinstance(enabled, bool):
        errors.append("[board] enabled must be true or false")
    if type(refresh) is not int or refresh < 2:
        errors.append("[board] refresh must be a whole number of seconds, at least 2")
    if type(recent) is not int or recent < 1:
        errors.append("[board] recent must be a whole number, at least 1")
    return (BoardConfig(), errors) if errors else (BoardConfig(enabled, refresh, recent), [])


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


@dataclass
class StatusConfig:
    line: bool = False  # B27: the Stop hook's status line


def parse_status(raw) -> tuple:
    """[status] -> (StatusConfig, errors). A bad table leaves the line off; `check` reports
    the errors."""
    if not isinstance(raw, dict):
        return StatusConfig(), ["[status] must be a table"]
    errors = [f"[status] has no setting {k!r} (line)" for k in raw if k != "line"]
    line = raw.get("line", False)
    if not isinstance(line, bool):
        errors.append("[status] line must be true or false")
    return (StatusConfig(), errors) if errors else (StatusConfig(line), [])


@dataclass
class MapEntry:
    paths: list
    pages: list


@dataclass
class Config:
    root: Path
    title: str
    specs: str
    plans: str
    exclude: list
    maps: list
    coverage_include: list
    coverage_exclude: list
    # [site] nav: page paths and group names in sidebar order (optional, may be partial).
    nav: list
    # [site] extra: Markdown outside docs/ to render too, as ExtraGroups.
    extra: list
    # Where links that leave docs/ are resolved. Differs from root only when building
    # from an export of the index (the pre-commit hook).
    outside_root: Path
    # Doc roots nested inside this one, as doc-root-relative directories. Their trees are
    # outside this doc root's territory: its pages, coverage and staleness skip them.
    nested: list = field(default_factory=list)
    board: BoardConfig = field(default_factory=BoardConfig)
    board_errors: list = field(default_factory=list)  # reported by validate
    releases: ReleasesConfig = field(default_factory=ReleasesConfig)
    releases_errors: list = field(default_factory=list)  # reported by validate
    status: StatusConfig = field(default_factory=StatusConfig)
    status_errors: list = field(default_factory=list)  # reported by validate


@dataclass
class ExtraGroup:
    group: str   # sidebar heading
    about: str   # shown on each page of the group ("" for none)
    paths: list  # repo-relative globs


def parse_extra(raw) -> list:
    """[site] extra is a list of globs (one "Reference" group) or [[site.extra]] tables
    with group / about / paths. Plain globs and tables may be mixed."""
    groups, plain = [], []
    for item in raw:
        if isinstance(item, str):
            plain.append(norm(item))
        elif isinstance(item, dict):
            groups.append(ExtraGroup(str(item.get("group") or "Reference"), str(item.get("about") or ""),
                                     [norm(p) for p in item.get("paths", [])]))
        else:
            raise PmdocsError(f"[site] extra entries must be globs or tables, not {item!r}")
    if plain:
        groups.insert(0, ExtraGroup("Reference", "", plain))
    return groups


README_GROUP = ExtraGroup("Repository", "The repository's README — its front page on the code host.",
                          ["README.md"])


def with_readme(groups: list, enabled) -> list:
    """Convention: the root README joins the site unless `[site] readme = false` or a
    [[site.extra]] group already lists it (that group's name and text then win)."""
    if enabled is False or any(glob_match("README.md", p) for g in groups for p in g.paths):
        return groups
    return [*groups, README_GROUP]


def load_config(root: Path, outside_root: Path | None = None) -> Config:
    root = Path(root)
    try:
        data = tomllib.loads(read_text(root / CONFIG_REL))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise PmdocsError(f"cannot read {CONFIG_REL}: {e}") from e
    site, paths, cov = data.get("site", {}), data.get("paths", {}), data.get("coverage", {})
    board, board_errors = parse_board(data.get("board", {}))
    releases, releases_errors = parse_releases(data.get("releases", {}))
    status, status_errors = parse_status(data.get("status", {}))
    return Config(
        root=root,
        title=site.get("title", root.name),
        specs=norm(paths.get("specs", "docs/superpowers/specs")).rstrip("/"),
        plans=norm(paths.get("plans", "docs/superpowers/plans")).rstrip("/"),
        exclude=[norm(p) for p in paths.get("exclude", [])],
        maps=[MapEntry([norm(p) for p in m.get("paths", [])], [norm(p) for p in m.get("pages", [])])
              for m in data.get("map", [])],
        coverage_include=[norm(p) for p in cov.get("include", [])],
        coverage_exclude=[norm(p) for p in cov.get("exclude", [])],
        nav=[norm(p) for p in site.get("nav", [])],
        extra=with_readme(parse_extra(site.get("extra", [])), site.get("readme", True)),
        outside_root=Path(outside_root) if outside_root else root,
        # an index export (outside_root given) is not a work tree; the hook copies `nested`
        # over from the real doc root's config
        nested=[] if outside_root else nested_doc_roots(root),
        board=board,
        board_errors=board_errors,
        releases=releases,
        releases_errors=releases_errors,
        status=status,
        status_errors=status_errors,
    )


def nested_doc_roots(root: Path) -> list:
    """Doc roots inside this one (tracked or not yet added), doc-root-relative, sorted."""
    if not in_work_tree(root):
        return []
    files = zsplit(git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"))
    suffix = "/" + CONFIG_REL
    return sorted({f[:-len(suffix)] for f in files if f.endswith(suffix)})


def in_territory(rel: str, nested) -> bool:
    """True unless rel lies inside a nested doc root."""
    return not any(rel == n or rel.startswith(n + "/") for n in nested)


def leaves_root(path: str) -> bool:
    """A configured path that points outside the doc root (`..`, `../…` or absolute)."""
    p = norm(path)
    return p == ".." or p.startswith("../") or p.startswith("/") or bool(re.match(r"[A-Za-z]:", p))


FM_RE = re.compile(r"\A---\n(.*?)\n?---[ \t]*(?:\n|\Z)", re.S)  # `\n?`: an empty block is still a block


def split_frontmatter(text: str):
    """Return (meta, body, error). meta is None when there is no (valid) frontmatter block."""
    m = FM_RE.match(text)
    if not m:
        return None, text, None
    try:
        meta = yaml.safe_load(m.group(1))
    except yaml.YAMLError as e:
        return None, text[m.end():], f"invalid YAML frontmatter: {e}".replace("\n", " ")
    if meta is None:
        meta = {}
    if not isinstance(meta, dict):
        return None, text[m.end():], "frontmatter is not a mapping"
    meta = {k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in meta.items()}
    return meta, text[m.end():], None

# === parsing ===

BACKLOG_STATUSES = ("open", "in-progress", "blocked", "done", "dropped")
CLOSED_STATUSES = ("done", "dropped")
OPEN_STATUSES = ("open", "in-progress", "blocked")
CHANGE_KINDS = ("added", "changed", "fixed", "removed")   # an item's optional Change: (B22)
SPEC_STATUSES = ("draft", "approved", "in-progress", "shipped", "superseded", "abandoned")
PLAN_STATUSES = ("draft", "approved", "in-progress", "shipped", "abandoned")

ITEM_HEAD = re.compile(r"^## (B)(\d+)\. (.+?)\s*$")
DECISION_HEAD = re.compile(r"^## (D)(\d+)\. (.+?)\s*$")
GATE_HEAD = re.compile(r"^## (G)(\d+)\. (.+?)\s*$")
GATE_STATUSES = ("waiting", "answered", "dropped")
THEME_HEAD = re.compile(r"^## (T)(\d+)\. (.+?)\s*$")
RELEASE_HEAD = re.compile(r"^## (R)(\d+)\. (.+?)\s*$")
THEME_STATUSES = ("active", "done", "dropped")
RELEASE_STATUSES = ("planned", "shipped", "dropped")
VERDICT_LINE = re.compile(r"^- \d{4}-\d{2}-\d{2}\b", re.M)
META_LINE = re.compile(r"^[A-Z][A-Za-z-]*: ")
META_SPLIT = re.compile(r"\s+[·|]\s+")


def id_key(ident: str) -> str:
    """'B07' and 'B7' name the same item."""
    m = re.fullmatch(r"([BDGTR])0*(\d+)", ident.strip())
    return f"{m.group(1)}{int(m.group(2))}" if m else ident.strip()


@dataclass
class Item:
    id: str                 # as written, e.g. "B07"
    key: str                # normalized, e.g. "B7"
    num: int
    title: str
    fields: dict
    file: str               # repo-relative path
    start: int              # 0-based index of the heading line
    end: int                # 0-based index one past the block
    meta_line: int | None   # 0-based index of the metadata line

    @property
    def status(self) -> str | None:
        s = self.fields.get("Status")
        return s.lower() if s else None


def parse_meta_line(line: str) -> dict:
    fields = {}
    for part in META_SPLIT.split(line.strip()):
        if ":" in part:
            k, v = part.split(":", 1)
            fields[k.strip()] = v.strip()
    return fields


def parse_items(text: str, file: str, head: re.Pattern = ITEM_HEAD) -> list:
    """Items are H2 headings matching `head`; a block runs to the next H1/H2."""
    lines = text.split("\n")
    heads = [(i, m) for i, line in enumerate(lines) if (m := head.match(line))]
    items = []
    for n, (i, m) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        for j in range(i + 1, end):
            if lines[j].startswith("# ") or lines[j].startswith("## "):
                end = j
                break
        j = i + 1
        while j < end and not lines[j].strip():
            j += 1
        meta_line = j if j < end and META_LINE.match(lines[j]) else None
        fields = parse_meta_line(lines[meta_line]) if meta_line is not None else {}
        ident = m.group(1) + m.group(2)
        items.append(Item(ident, id_key(ident), int(m.group(2)), m.group(3), fields, file, i, end, meta_line))
    return items


def next_id(items, prefix: str = "B") -> str:
    nums = [it.num for it in items if it.key.startswith(prefix)]
    return f"{prefix}{(max(nums) + 1) if nums else 1:02d}"


def count_inbox(text: str) -> int:
    """Items in a free-form inbox, read the way Markdown reads it (so code blocks, comments,
    rules and setext underlines are never items).

    Top-level list items if there are any. Otherwise top-level paragraphs after the first
    *section* heading — the first heading after an `# H1` title, or the first heading if
    it isn't an H1. Anything before that is intro: text above the title, a description
    under it, `---` rules. A file with headings but no section yields 0; a file with no
    headings at all counts all its paragraphs (a prose-only inbox)."""
    tokens = markdown().parse(text.replace("\r\n", "\n"))
    items = sum(1 for t in tokens if t.type == "list_item_open" and t.level == 1)
    if items:
        return items
    heads = [i for i, t in enumerate(tokens) if t.type == "heading_open"]
    if heads:
        sections = heads[1:] if tokens[heads[0]].tag == "h1" else heads
        if not sections:
            return 0
        tokens = tokens[sections[0]:]
    return sum(1 for t in tokens if t.type == "paragraph_open" and t.level == 0)

# === model ===

ROADMAP_REL = "docs/roadmap.md"
CHANGELOG_REL = "docs/changelog.md"           # every shipped release's changes, generated (B22)
GENERATED = (ROADMAP_REL, CHANGELOG_REL)
BACKLOG_REL = "docs/backlog.md"
ARCHIVE_REL = "docs/backlog-archive.md"
DECISIONS_REL = "docs/decisions.md"
GATES_REL = "docs/gates.md"                  # questions only the user can answer (D10)
GATES_ARCHIVE_REL = "docs/gates-archive.md"
THEMES_REL = "docs/themes.md"                # long-lived groupings of items (B18)
RELEASES_REL = "docs/releases.md"            # the versions items are scheduled for (B18)
NOTES_DIR = "docs/releases/"                  # one release-notes page per release (B22)
NOTES_STATUSES = ("draft", "approved")
INBOX_REL = "TODO.md"

# The fixed sidebar (D09). A project's own pages attach under a category with `parent:`.
PARENTS = ("overview", "product", "architecture", "decisions")
CATEGORY_PAGES = {"overview": "docs/index.md", "product": "docs/product.md",
                  "architecture": "docs/architecture.md", "decisions": DECISIONS_REL}
TOP_ORDER = ["docs/index.md", GATES_REL, ROADMAP_REL, THEMES_REL, RELEASES_REL, CHANGELOG_REL, BACKLOG_REL,
             "docs/product.md", "docs/architecture.md", DECISIONS_REL]
NAV_LABELS = {GATES_REL: "Gates"}  # B26: the sidebar's name for a page, whatever its title
ARCHIVES = [ARCHIVE_REL, GATES_ARCHIVE_REL]  # listed last, below a divider
FIXED_PAGES = set(TOP_ORDER) | set(ARCHIVES)
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
FILL_MARKER = re.compile(r"<!--\s*pmdocs:fill")  # the template comment, not prose that mentions it
CONFLICT_MARKER = re.compile(r"^(?:<{7}|>{7})(?: |$)")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def conflict_marker_lines(text: str) -> list:
    """1-based lines holding a git conflict marker (<<<<<<< or >>>>>>> at the start of a
    line), outside fenced code blocks — a page that documents merges may show them."""
    out, fence = [], None
    for n, line in enumerate(text.split("\n"), 1):
        m = FENCE.match(line)
        if fence is None and m:
            fence = (m.group(1)[0], len(m.group(1)))
        elif fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not line[m.end():].strip():
                fence = None
        elif CONFLICT_MARKER.match(line):
            out.append(n)
    return out


@dataclass
class Finding:
    level: str  # ERROR | WARN | FIXED | INFO
    where: str
    msg: str

    def __str__(self) -> str:
        return f"{self.level} {self.where}: {self.msg}"


@dataclass
class Page:
    rel: str
    text: str
    meta: dict | None
    body: str
    fm_error: str | None


@dataclass
class Model:
    cfg: Config
    pages: dict
    specs: dict
    plans: dict
    backlog: list
    archive: list
    decisions: list
    inbox: int
    gates: list          # open gates (docs/gates.md)
    gates_archive: list  # answered / dropped gates
    themes: list = field(default_factory=list)     # docs/themes.md records (B18)
    releases: list = field(default_factory=list)   # docs/releases.md records (B18)

    def records(self, kind: str) -> list:
        """Every record of one ID kind, closed ones included."""
        return {"B": self.backlog + self.archive, "G": self.gates + self.gates_archive,
                "D": self.decisions, "T": self.themes, "R": self.releases}[kind]

    def theme(self, key: str):
        k = id_key(str(key))
        return next((t for t in self.themes if t.key == k), None)

    def release(self, key: str):
        k = id_key(str(key))
        return next((r for r in self.releases if r.key == k), None)

    def item(self, key: str):
        k = id_key(str(key))
        for it in self.backlog + self.archive:
            if it.key == k:
                return it
        return None

    def gate(self, key: str):
        k = id_key(str(key))
        return next((g for g in self.gates + self.gates_archive if g.key == k), None)

    def verdicts(self, gate) -> list:
        """The dated verdict lines (`- YYYY-MM-DD …`) inside a gate's block."""
        lines = self.pages[gate.file].text.split("\n")[gate.start:gate.end]
        return VERDICT_LINE.findall("\n".join(lines))


def doc_files(cfg: Config) -> list:
    """Every docs/**/*.md except the generated site and excluded globs, in stable order."""
    docs = cfg.root / "docs"
    out = []
    for p in sorted(docs.rglob("*.md"), key=lambda p: p.as_posix()):
        rel = p.relative_to(cfg.root).as_posix()
        if rel.startswith("docs/site/") or any_match(rel, cfg.exclude) or not in_territory(rel, cfg.nested):
            continue  # a doc root nested under docs/ owns its own pages
        out.append(rel)
    return out


def _glob_base(pattern: str) -> str:
    """The directory part of a glob before its first wildcard: where to start walking."""
    head = re.split(r"[*?]", pattern, maxsplit=1)[0]
    return head.rsplit("/", 1)[0] if "/" in head else ""


def extra_patterns(cfg: Config) -> list:
    return [p for g in cfg.extra for p in g.paths]


def extra_group(cfg: Config, rel: str):
    """The first ExtraGroup whose globs match rel, or None."""
    return next((g for g in cfg.extra if any_match(rel, g.paths)), None)


def extra_files(cfg: Config) -> list:
    """Markdown outside docs/ that [site] extra asks to render, in stable order."""
    found = set()
    for pattern in extra_patterns(cfg):
        base = cfg.root / _glob_base(pattern)
        if not base.is_dir():
            continue
        for p in base.rglob("*.md"):
            rel = p.relative_to(cfg.root).as_posix()
            if glob_match(rel, pattern) and not rel.startswith("docs/") and in_territory(rel, cfg.nested):
                found.add(rel)
    return sorted(found)


def is_extra(rel: str) -> bool:
    return not rel.startswith("docs/")


def is_notes(rel: str) -> bool:
    return rel.startswith(NOTES_DIR) and rel.endswith(".md")


def notes_for(model, rec):
    """The notes page whose `release:` names release record rec, or None."""
    for rel, p in sorted(model.pages.items()):
        if is_notes(rel) and p.meta:
            r = model.release(str(p.meta.get("release", "")))
            if r is not None and r.key == rec.key:
                return rel
    return None


def make_page(rel: str, text: str) -> Page:
    meta, body, err = split_frontmatter(text)
    return Page(rel, text, meta, body, err)


def inbox_count(root: Path) -> int:
    """Items in the root TODO.md inbox (0 if there is none). Cheap: the Stop hook calls it."""
    path = Path(root) / INBOX_REL
    return count_inbox(read_text(path)) if path.is_file() else 0


def load_model(cfg: Config) -> Model:
    pages = {rel: make_page(rel, read_text(cfg.root / rel)) for rel in doc_files(cfg) + extra_files(cfg)}
    specs = {r: p for r, p in pages.items() if r.startswith(cfg.specs + "/")}
    plans = {r: p for r, p in pages.items() if r.startswith(cfg.plans + "/")}

    def items(rel, head=ITEM_HEAD):
        return parse_items(pages[rel].text, rel, head) if rel in pages else []

    inbox = inbox_count(cfg.root)
    return Model(cfg, pages, specs, plans, items(BACKLOG_REL), items(ARCHIVE_REL),
                 items(DECISIONS_REL, DECISION_HEAD), inbox,
                 items(GATES_REL, GATE_HEAD), items(GATES_ARCHIVE_REL, GATE_HEAD),
                 themes=items(THEMES_REL, THEME_HEAD), releases=items(RELEASES_REL, RELEASE_HEAD))


def docs_ref(ref: str) -> str:
    """Refs in frontmatter and backlog lines are relative to docs/."""
    ref = norm(str(ref)).split("#", 1)[0]
    return ref if ref.startswith("docs/") else "docs/" + ref


def as_list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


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


def _dup_msg(ident: str, first: str) -> str:
    return (f"{ident} duplicates {first}; give one a new ID with `uv run scripts/pmdocs.py "
            f"renumber {ident}` on the branch that added it")


def validate(model: Model, today: str | None = None) -> list:
    out, cfg = [], model.cfg

    def err(where, msg):
        out.append(Finding("ERROR", where, msg))

    def warn(where, msg):
        out.append(Finding("WARN", where, msg))

    def info(where, msg):
        out.append(Finding("INFO", where, msg))

    conflicted = set()  # a conflict block repeats its record's heading: no duplicate-ID findings there
    for rel, page in model.pages.items():
        if rel in GENERATED:
            continue
        for n in conflict_marker_lines(page.text):
            err(f"{rel}:{n}", "unresolved merge conflict marker")
            conflicted.add(rel)
        if is_extra(rel):
            continue  # extra files are rendered, not held to the docs convention
        if page.fm_error:
            err(rel, page.fm_error)
        elif page.meta is None:
            fixable = rel in model.specs or rel in model.plans
            err(rel, "missing frontmatter" + (" (check --fix adds it)" if fixable else ""))
        elif not page.meta.get("title"):
            err(rel, "frontmatter has no title")
        if has_fill_marker(page.body):
            warn(rel, "still has pmdocs:fill template markers")

    for rel, page in model.specs.items():
        if page.meta is None:
            continue
        status = page.meta.get("status")
        if status not in SPEC_STATUSES:
            err(rel, f"status {status!r} is not one of {', '.join(SPEC_STATUSES)}")
        for ref in as_list(page.meta.get("backlog")):
            if model.item(str(ref)) is None:
                err(rel, f"backlog item {ref} does not exist")
        for ref in as_list(page.meta.get("gates")):
            if model.gate(str(ref)) is None:
                err(rel, f"gate {ref} does not exist")
        sup = page.meta.get("superseded_by")
        if sup and docs_ref(sup) not in model.pages:
            err(rel, f"superseded_by {sup} does not exist")

    for rel, page in model.plans.items():
        if page.meta is None:
            continue
        status = page.meta.get("status")
        if status not in PLAN_STATUSES:
            err(rel, f"status {status!r} is not one of {', '.join(PLAN_STATUSES)}")
        spec = page.meta.get("spec")
        if spec and docs_ref(spec) not in model.specs:
            err(rel, f"spec {spec} does not exist")

    def check_dup(rec, seen) -> str:
        """Report rec if an earlier record has its ID; returns rec's location."""
        where = f"{rec.file}:{rec.start + 1}"
        first = seen.setdefault(rec.key, (where, rec.file))
        if first[0] != where and not {rec.file, first[1]} & conflicted:
            err(where, _dup_msg(rec.id, first[0]))
        return where

    seen = {}
    for it in model.backlog + model.archive:
        where = check_dup(it, seen)
        if it.status not in BACKLOG_STATUSES:
            err(where, f"{it.id} status {it.fields.get('Status')!r} is not one of {', '.join(BACKLOG_STATUSES)}")
        if not ISO_DATE.match(it.fields.get("Added", "")):
            err(where, f"{it.id} needs 'Added: YYYY-MM-DD'")
        if it.fields.get("Spec") and docs_ref(it.fields["Spec"]) not in model.pages:
            err(where, f"{it.id} spec {it.fields['Spec']} does not exist")
        ch = it.fields.get("Change")
        if ch is not None and ch.lower() not in CHANGE_KINDS:
            err(where, f"{it.id} Change: {ch!r} is not one of {', '.join(CHANGE_KINDS)}")
    for it in model.backlog:
        if it.status in CLOSED_STATUSES:
            warn(f"{it.file}:{it.start + 1}", f"{it.id} is {it.status}; check --fix moves it to {ARCHIVE_REL}")
    for it in model.archive:
        if it.status in ("open", "in-progress", "blocked"):
            err(f"{it.file}:{it.start + 1}", f"{it.id} is {it.status} but archived; move it back to {BACKLOG_REL}")
    for it in model.backlog + model.archive:
        if it.fields.get("Gate") and model.gate(it.fields["Gate"]) is None:
            err(f"{it.file}:{it.start + 1}", f"{it.id} gate {it.fields['Gate']} does not exist")

    gseen = {}
    for g in model.gates + model.gates_archive:
        where = check_dup(g, gseen)
        if g.status not in GATE_STATUSES:
            err(where, f"{g.id} status {g.fields.get('Status')!r} is not one of {', '.join(GATE_STATUSES)}")
        if not ISO_DATE.match(g.fields.get("Asked", "")):
            err(where, f"{g.id} needs 'Asked: YYYY-MM-DD'")
        for ref in re.findall(r"[BG]\d+", g.fields.get("For", "")):
            if (model.item(ref) if ref.startswith("B") else model.gate(ref)) is None:
                err(where, f"{g.id} is for {ref}, which does not exist")
        if g.status == "answered" and not model.verdicts(g):
            warn(where, f"{g.id} is answered but has no dated verdict (`- YYYY-MM-DD — \"…\"`)")
    for g in model.gates:
        if g.status in ("answered", "dropped"):
            warn(f"{g.file}:{g.start + 1}", f"{g.id} is {g.status}; check --fix moves it to {GATES_ARCHIVE_REL}")
    for g in model.gates_archive:
        if g.status == "waiting":
            err(f"{g.file}:{g.start + 1}", f"{g.id} is waiting but archived; move it back to {GATES_REL}")

    dseen, dkeys = {}, {d.key for d in model.decisions}
    for d in model.decisions:
        where = check_dup(d, dseen)
        m = re.search(r"superseded by (D\d+)", d.fields.get("Status", ""), re.I)
        if m and id_key(m.group(1)) not in dkeys:
            err(where, f"{d.id} is superseded by {m.group(1)}, which does not exist")

    # Themes and releases (B18)
    today = today or date.today().isoformat()
    items = model.backlog + model.archive
    for recs, statuses, seen in ((model.themes, THEME_STATUSES, {}), (model.releases, RELEASE_STATUSES, {})):
        for r in recs:
            where = check_dup(r, seen)
            if r.status not in statuses:
                err(where, f"{r.id} status {r.fields.get('Status')!r} is not one of {', '.join(statuses)}")
    for r in model.releases:
        if r.status == "shipped" and not ISO_DATE.match(r.fields.get("Shipped", "")):
            err(f"{r.file}:{r.start + 1}", f"{r.id} is shipped and needs 'Shipped: YYYY-MM-DD'")
    for i in items:
        where = f"{i.file}:{i.start + 1}"
        for name, rel, find, noun in (("Theme", THEMES_REL, model.theme, "theme"),
                                      ("Release", RELEASES_REL, model.release, "release")):
            ref = i.fields.get(name)
            if not ref:
                continue
            if rel not in model.pages:
                err(where, f"{i.id} has {name}: {ref}, but {rel} does not exist")
            elif find(ref) is None:
                err(where, f"{i.id} {noun} {ref} does not exist")
        r = model.release(i.fields.get("Release", ""))
        if r is not None and r.status == "dropped" and i.status != "dropped":
            warn(where, f"{i.id} is scheduled for {r.id} ({r.title}), which was dropped; "
                        "move it to another release or unschedule it")
    for t in model.themes:
        members = [i for i in items if id_key(i.fields.get("Theme", "")) == t.key]
        left = [i.id for i in members if i.status in OPEN_STATUSES]
        if t.status == "done" and left:
            warn(f"{t.file}:{t.start + 1}", f"{t.id} is done but still has unfinished items: {', '.join(left)}")
        if t.status == "active" and not members:
            info(f"{t.file}:{t.start + 1}", f"{t.id} has no items")
    for r in model.releases:
        left = [i.id for i in items if id_key(i.fields.get("Release", "")) == r.key and i.status in OPEN_STATUSES]
        if r.status == "shipped" and left:
            warn(f"{r.file}:{r.start + 1}", f"{r.id} ({r.title}) is shipped but still has unfinished items: "
                                            f"{', '.join(left)}; move them to a later release or unschedule them")
        target = r.fields.get("Target", "")
        if r.status == "planned" and ISO_DATE.match(target) and target < today:
            info(f"{r.file}:{r.start + 1}", f"{r.id} ({r.title}) is past its target {target}")
    if (RELEASES_REL in model.pages and CHANGELOG_REL in model.pages
            and GENERATED_BANNER not in model.pages[CHANGELOG_REL].text):
        err(CHANGELOG_REL, f"is hand-written, but pmdocs generates it from {RELEASES_REL}; move it "
                           "(e.g. to docs/history.md) so build can write the changelog")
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

    # Every configured path stays inside the doc root: shared code is documented by the
    # doc root that contains it (B09).
    for entry in cfg.maps:
        for p in entry.paths:
            if leaves_root(p):
                err(CONFIG_REL, f"[[map]] path {p} leaves the doc root")
    for p in cfg.coverage_include + cfg.coverage_exclude:
        if leaves_root(p):
            err(CONFIG_REL, f"[coverage] path {p} leaves the doc root")
    for g in cfg.extra:
        for p in g.paths:
            if leaves_root(p):
                err(CONFIG_REL, f"[[site.extra]] path {p} leaves the doc root")
    for entry in cfg.maps:
        for pg in entry.pages:
            if leaves_root(pg):
                err(CONFIG_REL, f"[[map]] page {pg} leaves the doc root")
                continue
            # validate() also runs against the hook's export of docs/ only, so a page
            # outside docs/ (a LICENSE, a provenance table) is found via outside_root.
            if not ((cfg.root / pg).is_file() or (cfg.outside_root / pg).is_file()):
                err(CONFIG_REL, f"[[map]] page {pg} does not exist (paths are relative to the doc root)")

    if cfg.nav:
        err(CONFIG_REL, "[site] nav was removed in pmdocs 0.2.0: the sidebar order is fixed. Attach "
                        f"a page with `parent:` frontmatter ({', '.join(PARENTS)}) and delete `nav`.")
    for msg in cfg.board_errors:
        err(CONFIG_REL, msg)
    for msg in cfg.releases_errors:
        err(CONFIG_REL, msg)
    for msg in cfg.status_errors:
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
    if cfg.board.enabled and BOARD_REL in model.pages:
        err(BOARD_REL, "the board is written to docs/site/board.html, where this page would go; "
                       "rename the page or turn the board off")

    for rel, page in model.pages.items():
        if (page.meta is None or is_extra(rel) or rel in FIXED_PAGES or rel in GENERATED
                or rel in model.specs or rel in model.plans or is_notes(rel)):
            continue
        parent = page.meta.get("parent")
        if parent is None:
            warn(rel, f"no parent: set `parent:` to one of {', '.join(PARENTS)} "
                      "(until then it is listed under Other)")
        elif parent not in PARENTS:
            err(rel, f"parent {parent!r} is not one of {', '.join(PARENTS)}")
        elif CATEGORY_PAGES[parent] not in model.pages:
            warn(rel, f"parent {parent!r}, but {CATEGORY_PAGES[parent]} does not exist "
                      "(listed under Other)")
    return out


_MD = None


def markdown() -> MarkdownIt:
    global _MD
    if _MD is None:
        _MD = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])
    return _MD


# B25: elements whose content a browser reads as raw text up to their closing tag; one left
# open in prose (a quoted "<style>") swallows the rest of the page, the board's script too
RAW_TEXT_TAG = re.compile(r"</?(script|style|textarea|title|xmp|iframe|noembed|noframes|noscript|plaintext)(?=[\s/>]|$)",
                          re.IGNORECASE)


def has_fill_marker(body: str) -> bool:
    """A real template marker is raw HTML in the page; quoted in code, it is just an example."""
    for t in markdown().parse(body):
        if t.type == "html_block" and FILL_MARKER.search(t.content):
            return True
        if any(c.type == "html_inline" and FILL_MARKER.search(c.content) for c in t.children or []):
            return True
    return False


def slugify(text: str) -> str:
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def headings(tokens) -> list:
    """[(level, raw text, slug)], de-duplicated GitHub-style (-1, -2, ...)."""
    out, seen = [], {}
    for i, t in enumerate(tokens):
        if t.type == "heading_open":
            text = tokens[i + 1].content
            base = slugify(text)
            n = seen.get(base, 0)
            seen[base] = n + 1
            out.append((int(t.tag[1]), text, base if n == 0 else f"{base}-{n}"))
    return out


def iter_links(tokens):
    for t in tokens:
        for child in t.children or []:
            if child.type == "link_open":
                yield child.attrGet("href"), child
            elif child.type == "image":
                yield child.attrGet("src"), child


LINK_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)


def resolve_href(src_rel: str, href: str):
    """(repo-relative target, anchor) for a relative href in page src_rel."""
    path, _, anchor = href.partition("#")
    if not path:
        return src_rel, anchor
    return posixpath.normpath(posixpath.join(posixpath.dirname(src_rel), unquote(path))), anchor


def check_links(model: Model) -> list:
    out, slug_cache = [], {}

    def slugs(rel):
        if rel not in slug_cache:
            slug_cache[rel] = {s for _, _, s in headings(markdown().parse(model.pages[rel].body))}
        return slug_cache[rel]

    for rel, page in sorted(model.pages.items()):
        if rel in GENERATED:
            continue
        for href, _ in iter_links(markdown().parse(page.body)):
            if not href or LINK_SCHEME.match(href) or href.startswith("//"):
                continue
            target, anchor = resolve_href(rel, href)
            if target in GENERATED:
                continue
            if target in model.pages:
                if anchor and anchor not in slugs(target):
                    out.append(Finding("ERROR", rel, f"broken anchor {href}"))
            elif target == ".." or target.startswith("../"):
                continue  # outside the repository; not ours to check
            elif not ((model.cfg.root / target).exists() or (model.cfg.outside_root / target).exists()):
                out.append(Finding("ERROR", rel, f"broken link {href}"))
    return out

# === git, drift, staleness ===

def git(root: Path, *args, check: bool = True, input: str | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                       encoding="utf-8", input=input)
    if check and r.returncode != 0:
        raise PmdocsError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def zsplit(out: str) -> list:
    """NUL-separated git output (-z: no quoting of odd names) → normalized paths."""
    return [norm(f) for f in out.split("\0") if f]


def has_head(root: Path) -> bool:
    return git(root, "rev-parse", "--verify", "-q", "HEAD", check=False).strip() != ""


def in_work_tree(root: Path) -> bool:
    return git(root, "rev-parse", "--is-inside-work-tree", check=False).strip() == "true"


def changed_files(root: Path, staged: bool, nested=()) -> set:
    """Changed files in this doc root's territory, as doc-root-relative paths.

    staged: index vs HEAD. Otherwise: working tree vs HEAD plus untracked files.
    `diff --relative` makes paths doc-root-relative and drops changes outside the doc root
    (plain `diff` reports repo-top paths, which never match a subfolder's doc-map);
    `ls-files` is cwd-relative already. Files in nested doc roots are dropped too."""
    if staged:
        files = set(zsplit(git(root, "diff", "--cached", "--name-only", "-z", "--no-renames", "--relative")))
    else:
        files = set(zsplit(git(root, "ls-files", "--others", "--exclude-standard", "-z")))
        if has_head(root):
            files |= set(zsplit(git(root, "diff", "HEAD", "--name-only", "-z", "--no-renames", "--relative")))
        else:
            files |= set(zsplit(git(root, "ls-files", "-z")))
    return {f for f in files if in_territory(f, nested)}


def pages_for(cfg: Config, path: str) -> list:
    pages = []
    for entry in cfg.maps:
        if any_match(path, entry.paths):
            pages += [p for p in entry.pages if p not in pages]
    return pages


# This tool's own vendored files. They change on every `update` and are documented by
# pm-framework, not by the project, so no doc-map or coverage rule applies to them.
GIT_HOOK_FILES = ("pre-commit", "pre-merge-commit", "post-merge", "post-rewrite", "post-checkout", "merge-ledger")
VENDORED = ("scripts/pmdocs.py", *(f"scripts/hooks/{name}" for name in GIT_HOOK_FILES))


def staleness(cfg: Config, changed: set) -> list:
    out = []
    for f in sorted(changed - set(VENDORED)):
        for entry in cfg.maps:
            if any_match(f, entry.paths) and not any(p in changed for p in entry.pages):
                out.append(Finding("WARN", f, f"changed, but none of its docs did: {', '.join(entry.pages)}"))
    return out


def coverage(cfg: Config) -> list:
    if not cfg.coverage_include:
        return []
    out = []
    for f in sorted(zsplit(git(cfg.root, "ls-files", "-z"))):
        if f in VENDORED or not in_territory(f, cfg.nested):
            continue
        if (any_match(f, cfg.coverage_include) and not any_match(f, cfg.coverage_exclude)
                and not any(any_match(f, e.paths) for e in cfg.maps)):
            out.append(Finding("WARN", f, f"not covered by any [[map]] in {CONFIG_REL}"))
    return out


def drift_static(model: Model) -> list:
    """Status disagreements visible from the files alone (deterministic; used by the roadmap)."""
    out = []
    for rel, plan in sorted(model.plans.items()):
        meta = plan.meta or {}
        spec_rel = docs_ref(meta["spec"]) if meta.get("spec") else None
        spec = model.specs.get(spec_rel) if spec_rel else None
        if spec is None or spec.meta is None:
            continue
        sstatus, pstatus = spec.meta.get("status"), meta.get("status")
        if pstatus not in (None, "draft") and sstatus == "draft":
            out.append(Finding("WARN", spec_rel, f"still draft, but plan {rel} is {pstatus}"))
        if pstatus == "shipped" and sstatus not in ("shipped", "superseded"):
            out.append(Finding("WARN", rel, f"shipped, but its spec {spec_rel} is {sstatus}"))
    for rel, spec in sorted(model.specs.items()):
        meta = spec.meta or {}
        if meta.get("status") != "shipped":
            continue
        for ref in as_list(meta.get("backlog")):
            it = model.item(str(ref))
            if it and it.status in ("open", "in-progress"):
                out.append(Finding("WARN", rel, f"shipped, but {it.id} is still {it.status}"))
        for ref in as_list(meta.get("gates")):
            g = model.gate(str(ref))
            if g and g.status == "waiting":
                out.append(Finding("WARN", rel, f"shipped, but gate {g.id} is still waiting on the user"))
    for it in model.backlog:
        g = model.gate(it.fields["Gate"]) if it.fields.get("Gate") else None
        if g and it.status == "blocked" and g.status in ("answered", "dropped"):
            out.append(Finding("WARN", f"{it.file}:{it.start + 1}",
                               f"{it.id} is blocked on {g.id}, which is {g.status}; unblock it"))
    return out


STALE_DAYS = 30


def _log_time(root: Path, paths: list):
    r = subprocess.run(["git", "log", "-1", "--format=%ct", "--", *paths], cwd=root,
                       capture_output=True, text=True)
    return int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def _blame_time(root: Path, file: str, start: int, end: int):
    r = subprocess.run(["git", "blame", "--porcelain", "-L", f"{start + 1},{end}", "--", file],
                       cwd=root, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        return None
    times = [int(line.split()[1]) for line in r.stdout.splitlines() if line.startswith("committer-time ")]
    return max(times) if times else None


def drift_stale_progress(model: Model, now: float) -> list:
    """in-progress items with no commit touching their entry, spec or plans for STALE_DAYS."""
    root = model.cfg.root
    if not in_work_tree(root):
        return []
    out = []
    for it in model.backlog:
        if it.status != "in-progress":
            continue
        n_lines = len(model.pages[it.file].text.rstrip("\n").split("\n"))
        times = [_blame_time(root, it.file, it.start, min(it.end, n_lines))]
        if it.fields.get("Spec"):
            spec_rel = docs_ref(it.fields["Spec"])
            plans = [r for r, p in model.plans.items()
                     if p.meta and p.meta.get("spec") and docs_ref(p.meta["spec"]) == spec_rel]
            times.append(_log_time(root, [spec_rel, *plans]))
        latest = max((t for t in times if t), default=None)
        if latest and now - latest > STALE_DAYS * 86400:
            days = int((now - latest) // 86400)
            out.append(Finding("WARN", f"{it.file}:{it.start + 1}", f"{it.id} is in-progress but untouched for {days} days"))
    return out

# === fixes and check ===

ARCHIVE_TEMPLATE = ("---\ntitle: Backlog archive\nsummary: Closed backlog items, oldest first.\norder: 91\n---\n\n"
                    "# Backlog archive\n")
H1_LINE = re.compile(r"^# (.+?)\s*$", re.M)
SPEC_LINE = re.compile(r"^\*\*Spec:\*\*\s*`?([^`\s]+)`?", re.M)


GATES_ARCHIVE_TEMPLATE = ("---\ntitle: Gates archive\nsummary: Answered and dropped gates, with their "
                          "verdicts, oldest first.\n---\n\n# Gates archive\n")


def _archive_items(cfg: Config, model: Model, items: list, src_rel: str, dst_rel: str,
                   template: str, today: str | None) -> list:
    """Move closed items (blocks) from src to the end of dst; stamp `Closed:` if today is given."""
    if not items:
        return []
    lines = model.pages[src_rel].text.split("\n")
    blocks = []
    for it in items:
        block = lines[it.start:it.end]
        if today and it.meta_line is not None and "Closed" not in it.fields:
            block[it.meta_line - it.start] += f" · Closed: {today}"
        while block and not block[-1].strip():
            block.pop()
        blocks.append("\n".join(block))
    for it in sorted(items, key=lambda i: i.start, reverse=True):
        del lines[it.start:it.end]
    write_text(cfg.root / src_rel, "\n".join(lines).rstrip("\n") + "\n")
    archive = model.pages[dst_rel].text if dst_rel in model.pages else template
    write_text(cfg.root / dst_rel, archive.rstrip("\n") + "\n\n" + "\n\n".join(blocks) + "\n")
    return [Finding("FIXED", src_rel, f"moved {', '.join(i.id for i in items)} to {dst_rel}")]


def fix_closed_items(cfg: Config, model: Model, today: str) -> list:
    """Move done/dropped items from the backlog to the end of the archive."""
    closed = [it for it in model.backlog if it.status in CLOSED_STATUSES]
    return _archive_items(cfg, model, closed, BACKLOG_REL, ARCHIVE_REL, ARCHIVE_TEMPLATE, today)


def fix_closed_gates(cfg: Config, model: Model) -> list:
    """Move answered/dropped gates to the gates archive (their verdicts are already dated)."""
    closed = [g for g in model.gates if g.status in ("answered", "dropped")]
    return _archive_items(cfg, model, closed, GATES_REL, GATES_ARCHIVE_REL, GATES_ARCHIVE_TEMPLATE, None)


def fix_missing_frontmatter(cfg: Config, model: Model, blocked: frozenset) -> list:
    """Specs and plans written without frontmatter (e.g. by other skills) get a draft header."""
    out = []
    for rel in sorted({**model.specs, **model.plans}):
        page = model.pages[rel]
        if page.meta is not None or page.fm_error or rel in blocked:
            continue
        m = H1_LINE.search(page.text)
        meta = {"title": m.group(1) if m else posixpath.basename(rel)[:-3], "status": "draft"}
        if rel in model.plans:
            s = SPEC_LINE.search(page.text)
            if s:
                ref = norm(s.group(1))
                ref = ref[len("docs/"):] if ref.startswith("docs/") else ref
                if docs_ref(ref) in model.specs:
                    meta["spec"] = ref
        header = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True)
        write_text(cfg.root / rel, f"---\n{header}---\n\n{page.text}")
        out.append(Finding("FIXED", rel, "added frontmatter (status: draft); correct it if needed"))
    return out


def apply_fixes(cfg: Config, model: Model, today: str, blocked: frozenset = frozenset()):
    """Apply every mechanical fix whose files aren't blocked. Returns (findings, touched files)."""
    findings, touched = [], []
    if not ({BACKLOG_REL, ARCHIVE_REL} & blocked):
        moved = fix_closed_items(cfg, model, today)
        if moved:
            findings += moved
            touched += [BACKLOG_REL, ARCHIVE_REL]
    if not ({GATES_REL, GATES_ARCHIVE_REL} & blocked):
        moved = fix_closed_gates(cfg, model)
        if moved:
            findings += moved
            touched += [GATES_REL, GATES_ARCHIVE_REL]
    for f in fix_missing_frontmatter(cfg, model, blocked):
        findings.append(f)
        touched.append(f.where)
    return findings, touched


def doc_findings(model: Model) -> list:
    return validate(model) + check_links(model) + drift_static(model)


def repo_findings(cfg: Config, model: Model, staged: bool, now: float) -> list:
    if not in_work_tree(cfg.root):
        return [Finding("INFO", ".", "not a git work tree; staleness and coverage skipped")]
    changed = changed_files(cfg.root, staged, cfg.nested)
    return staleness(cfg, changed) + coverage(cfg) + drift_stale_progress(model, now) + claim_findings(cfg, model)


def inbox_findings(model: Model) -> list:
    if not model.inbox:
        return []
    return [Finding("INFO", INBOX_REL, f"{model.inbox} inbox item(s) awaiting triage")]


_LEVEL_ORDER = {"ERROR": 0, "WARN": 1, "FIXED": 2, "INFO": 3}


def report(findings, stream=None) -> None:
    stream = stream or sys.stdout
    for f in sorted(findings, key=lambda f: _LEVEL_ORDER[f.level]):
        print(f, file=stream)


def cmd_check(args) -> int:
    cfg = load_config(default_root())
    findings = []
    model = load_model(cfg)
    if args.fix:
        fixed, _ = apply_fixes(cfg, model, date.today().isoformat())
        findings += fixed
        model = load_model(cfg)
    findings += doc_findings(model) + repo_findings(cfg, model, args.staged, time.time()) + inbox_findings(model)
    report(findings)
    if not any(f.level in ("ERROR", "WARN") for f in findings):
        print("pmdocs: no errors or warnings")
    return 1 if any(f.level == "ERROR" for f in findings) else 0

# === roadmap ===

GENERATED_BANNER = "<!-- GENERATED by scripts/pmdocs.py — do not edit by hand -->"


def _md_text(s) -> str:
    """Safe inside a table cell and inside link text."""
    return re.sub(r"([|\[\]*_`])", r"\\\1", str(s)).replace("\n", " ")


def _link(to_rel: str, text, anchor: str = "") -> str:
    href = posixpath.relpath(to_rel, posixpath.dirname(ROADMAP_REL))
    return f"[{_md_text(text)}]({href}{'#' + anchor if anchor else ''})"


def _plans_by_spec(model: Model) -> dict:
    out = {}
    for rel, p in sorted(model.plans.items()):
        if p.meta and p.meta.get("spec"):
            out.setdefault(docs_ref(p.meta["spec"]), []).append((rel, p))
    return out


def _initiatives(model: Model, plans_by_spec: dict) -> list:
    out = ["## Initiatives", ""]
    if model.specs:
        out += ["| Spec | Status | Plans | Backlog |", "|---|---|---|---|"]
        for rel, s in sorted(model.specs.items(), reverse=True):
            meta = s.meta or {}
            plans = ", ".join(f"{_link(r, (p.meta or {}).get('title', r))} ({(p.meta or {}).get('status', '?')})"
                              for r, p in plans_by_spec.get(rel, [])) or "—"
            backlog = ", ".join(str(b) for b in as_list(meta.get("backlog"))) or "—"
            out.append(f"| {_link(rel, meta.get('title', rel))} | {meta.get('status', '?')} | {plans} | {backlog} |")
    else:
        out.append("No specs yet.")
    return out + [""]


def _backlog_by_status(model: Model) -> list:
    out = ["## Backlog", ""]
    any_open = False
    for heading, status in (("In progress", "in-progress"), ("Blocked", "blocked"), ("Open", "open")):
        items = [it for it in model.backlog if it.status == status]
        if not items:
            continue
        any_open = True
        out += [f"### {heading}", ""]
        for it in items:
            parts = [_link(docs_ref(it.fields["Spec"]), "spec")] if it.fields.get("Spec") else []
            stage = item_stage(model, it)
            if stage:
                parts.append(stage)
            tail = f" — {' · '.join(parts)}" if parts else ""
            out.append(f"- **{it.id}** {_link(BACKLOG_REL, it.title, slugify(f'{it.id}. {it.title}'))}{tail}")
        out.append("")
    if not any_open:
        out += ["Nothing open.", ""]
    return out


def design_stage(spec_statuses: list, plan_statuses: list):
    """B20: where an item's design stands, from its specs' and plans' statuses (the most
    advanced wins); None when there is no live spec."""
    if "in-progress" in plan_statuses or "in-progress" in spec_statuses:
        return "executing"
    if "approved" in plan_statuses:
        return "plan approved"
    if "approved" in spec_statuses:
        return "spec approved"
    if "draft" in spec_statuses:
        return "spec draft"
    return None


def item_stage(model: Model, it):
    """design_stage for an open, in-progress or blocked item: its Spec: plus the specs whose
    backlog: lists it, and those specs' plans (as the board's attach_specs finds them)."""
    if it.status not in OPEN_STATUSES:
        return None
    rels = ([docs_ref(it.fields["Spec"])] if it.fields.get("Spec") else []) + [
        rel for rel, s in model.specs.items()
        if any(id_key(str(b)) == it.key for b in as_list((s.meta or {}).get("backlog")))]
    rels = [r for r in dict.fromkeys(rels) if r in model.specs]
    specs = [str((model.specs[r].meta or {}).get("status")) for r in rels]
    plans = [str((p.meta or {}).get("status")) for p in model.plans.values()
             if (p.meta or {}).get("spec") and docs_ref(p.meta["spec"]) in rels]
    return design_stage(specs, plans)


def _record_link(rel: str, rec) -> str:
    return _link(rel, f"{rec.title} ({rec.id})", slugify(f"{rec.id}. {rec.title}"))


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
        rel = notes_for(model, r)
        if rel:
            out += [f"Release notes: {_link(rel, r.title)}", ""]
        done = [it for it in model.archive + model.backlog
                if id_key(it.fields.get("Release", "")) == r.key and it.status == "done"]
        if not done:
            out += ["No recorded changes.", ""]
        for kind in CHANGE_KINDS:
            its = [it for it in done if change_kind(it) == kind]
            if its:
                out += [f"### {kind.capitalize()}", ""] + [_changelog_line(model, it) for it in its] + [""]
    return "\n".join(out)


def _members(model: Model, name: str, key: str) -> list:
    """The items (backlog and archive) whose `name` field cites `key`, dropped ones left out."""
    return [it for it in model.backlog + model.archive
            if id_key(it.fields.get(name, "")) == key and it.status != "dropped"]


def _progress(items: list) -> str:
    return f"{sum(it.status == 'done' for it in items)} of {len(items)} done"


def _item_line(model: Model, it, with_release: bool = False) -> str:
    rel = ARCHIVE_REL if it.file == ARCHIVE_REL else BACKLOG_REL
    state = claim_text(it) if it.status in ACTIVE_STATUSES else it.status  # owners only while active
    stage = item_stage(model, it)
    line = f"- **{it.id}** {_link(rel, it.title, slugify(f'{it.id}. {it.title}'))} — {state}"
    line += f" · {stage}" if stage else ""
    if with_release and model.releases:
        r = model.release(it.fields.get("Release", ""))
        line += f" · {_md_text(r.title)}" if r else " · unscheduled"
    return line


def _by_theme(model: Model, items: list) -> list:
    """Item lines grouped by theme (themes.md order, then Unthemed); flat without themes."""
    if not model.themes:
        return [_item_line(model, it) for it in items] + [""]
    out = []
    groups = [(t, [it for it in items if id_key(it.fields.get("Theme", "")) == t.key]) for t in model.themes]
    groups.append((None, [it for it in items if model.theme(it.fields.get("Theme", "")) is None]))
    for t, its in groups:
        if its:
            out += [f"{_record_link(THEMES_REL, t) if t else 'Unthemed'}:", ""]
            out += [_item_line(model, it) for it in its] + [""]
    return out


def _goal(model: Model, rec) -> str:
    """The first paragraph below a record's field line."""
    lines = model.pages[rec.file].text.split("\n")
    para = []
    for line in lines[(rec.meta_line if rec.meta_line is not None else rec.start) + 1:rec.end]:
        if line.strip():
            para.append(line.strip())
        elif para:
            break
    return " ".join(para)


def _spec_line(model: Model, rel: str, plans_by_spec: dict) -> str:
    meta = model.specs[rel].meta or {}
    plans = ", ".join(f"{_link(r, (p.meta or {}).get('title', r))} ({(p.meta or {}).get('status', '?')})"
                      for r, p in plans_by_spec.get(rel, []))
    return f"- {_link(rel, meta.get('title', rel))} — {meta.get('status', '?')}" + (f"; plans: {plans}" if plans else "")


def _roadmap_planned(model: Model, plans_by_spec: dict) -> list:
    """Spec "The roadmap": releases (by theme), then themes; replaces Initiatives/Backlog."""
    out = []
    if model.releases:
        out += ["## Releases", ""]
        for r in model.releases:
            if r.status != "planned":
                continue
            items = _members(model, "Release", r.key)
            target = r.fields.get("Target")
            out += [f"### {_record_link(RELEASES_REL, r)} — {'target ' + target if target else 'no target'}"
                    f" — {_progress(items)}", ""]
            out += _by_theme(model, items) if items else ["Nothing scheduled yet.", ""]
            keys = {it.key for it in items}
            waiting = [g for g in model.gates if g.status == "waiting"
                       and any(id_key(ref) in keys for ref in re.findall(r"B\d+", g.fields.get("For", "")))]
            if waiting:
                out += ["Waiting on you:", ""]
                out += [f"- **{g.id}** {_link(GATES_REL, g.title, slugify(f'{g.id}. {g.title}'))}" for g in waiting]
                out.append("")
        def planned(it):
            r = model.release(it.fields.get("Release", ""))
            return r is not None and r.status == "planned"

        # unfinished work outside a planned release (none, unknown, shipped or dropped) shows here
        loose = [it for it in model.backlog if it.status in OPEN_STATUSES and not planned(it)]
        if loose:
            out += ["### Unscheduled", ""] + _by_theme(model, loose)
        shipped = shipped_releases(model)
        if shipped:
            out += ["### Shipped", ""]
            for r in shipped:
                n = len(_members(model, "Release", r.key))
                rel = notes_for(model, r)
                out.append(f"- {_record_link(RELEASES_REL, r)} — shipped {r.fields.get('Shipped', '?')}"
                           f" — {n} item{'s' if n != 1 else ''}"
                           + (f" — {_link(rel, 'release notes')}" if rel else ""))
            out.append("")
    if not model.themes:
        return out + _initiatives(model, plans_by_spec)
    out += ["## Themes", ""]
    themed, specs_of = set(), {}
    for t in model.themes:
        items = _members(model, "Theme", t.key)
        keys = {it.key for it in items}
        specs = [rel for rel, s in sorted(model.specs.items(), reverse=True)
                 if any(id_key(str(b)) in keys for b in as_list((s.meta or {}).get("backlog")))]
        specs_of[t.key] = specs
        if t.status != "dropped":  # active themes list their specs, done ones on their line
            themed.update(specs)
        if t.status != "active":
            continue
        out += [f"### {_record_link(THEMES_REL, t)} — {_progress(items)}", ""]
        goal = _goal(model, t)
        if goal:
            out += [goal, ""]
        open_items = [it for it in items if it.status in OPEN_STATUSES]
        if open_items:
            out += [_item_line(model, it, with_release=True) for it in open_items] + [""]
        if specs:
            out += ["Specs:", ""] + [_spec_line(model, rel, plans_by_spec) for rel in specs] + [""]
    rest = [rel for rel in sorted(model.specs, reverse=True) if rel not in themed]
    if rest:
        out += ["### Unthemed specs", ""] + [_spec_line(model, rel, plans_by_spec) for rel in rest] + [""]
    if not model.releases:
        def active(it):
            t = model.theme(it.fields.get("Theme", ""))
            return t is not None and t.status == "active"

        loose = [it for it in model.backlog if it.status in OPEN_STATUSES and not active(it)]
        if loose:
            out += ["### Open work", ""] + [_item_line(model, it) for it in loose] + [""]
    done = [t for t in model.themes if t.status == "done"]
    if done:
        out += ["### Done themes", ""]
        for t in done:
            n = len(_members(model, "Theme", t.key))
            specs = ", ".join(_link(rel, (model.specs[rel].meta or {}).get("title", rel)) for rel in specs_of[t.key])
            out.append(f"- {_record_link(THEMES_REL, t)} — {n} item{'s' if n != 1 else ''}"
                       + (f"; specs: {specs}" if specs else ""))
        out.append("")
    return out


def render_roadmap(model: Model) -> str:
    out = ["---", "title: Roadmap", "summary: Generated from gates, specs, plans, the backlog and the inbox.",
           "order: 5", "---", "", GENERATED_BANNER, "", "# Roadmap", "", "## Waiting on you", ""]
    waiting = [g for g in model.gates if g.status == "waiting"]
    for g in waiting:
        details = [f"{k.lower()}: {g.fields[k]}" for k in ("Needs", "For") if g.fields.get(k)]
        details.append(f"asked {g.fields.get('Asked', '?')}")
        out.append(f"- **{g.id}** {_link(GATES_REL, g.title, slugify(f'{g.id}. {g.title}'))} — "
                   + " · ".join(details))
    out += [""] if waiting else ["Nothing is waiting on you.", ""]
    plans_by_spec = _plans_by_spec(model)
    if model.themes or model.releases:   # B18: only once either level has records
        out += _roadmap_planned(model, plans_by_spec)
    else:
        out += _initiatives(model, plans_by_spec) + _backlog_by_status(model)
    if model.archive:
        out += [f"Closed items: {len(model.archive)} in {_link(ARCHIVE_REL, 'the archive')}.", ""]
    else:
        out += ["Closed items: none yet.", ""]
    out += ["## Inbox", "",
            f"{model.inbox} item(s) in `TODO.md` awaiting triage." if model.inbox else "Empty.", ""]
    out += ["## Drift", ""]
    out += [f"- `{f.where}`: {f.msg}" for f in drift_static(model)] or ["No drift detected."]
    out += ["", "## What this cannot tell you", "",
            "- Whether a `shipped` spec delivered everything it claims.",
            "- Work that was never written down in a spec, the backlog or `TODO.md`.",
            "- Whether a page is accurate — only whether it changed alongside the code it covers.", ""]
    return "\n".join(out)

# === site ===

SITE_DIR = "docs/site"
ASSET_EXT = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".pdf"}

CSS = """
:root{--bg:#fbfbf9;--fg:#1d1d1b;--muted:#6b6b66;--line:#e2e1dc;--accent:#2f5d8a;--code:#f1f0ec;--side:#f4f3ef}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--fg:#e8e6e1;--muted:#9a978f;--line:#2e2d2a;--accent:#8ab4e0;--code:#22211f;--side:#1c1b1a}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
a{color:var(--accent)}
.layout{display:grid;grid-template-columns:16rem minmax(0,1fr);min-height:100vh}
nav.side{background:var(--side);border-right:1px solid var(--line);padding:1.25rem 1rem;font-size:.9rem;position:sticky;top:0;height:100vh;overflow:auto}
nav.side .site{display:block;font-weight:700;color:var(--fg);text-decoration:none;margin-bottom:1rem}
nav.side h2{font-size:.7rem;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin:1.25rem 0 .35rem;border:0;padding:0}
nav.side ul{list-style:none;margin:0;padding:0}
nav.side ul.continued{border-top:1px solid var(--line);margin-top:.75rem;padding-top:.5rem}
nav.side ul.children{margin:.1rem 0 .3rem .75rem;padding-left:.5rem;border-left:1px solid var(--line);font-size:.85rem}
nav.side li a{display:block;padding:.15rem .4rem;border-radius:4px;color:var(--fg);text-decoration:none}
nav.side li a[aria-current]{background:var(--line);font-weight:600}
main{max-width:52rem;padding:2rem 2.5rem 4rem}
h1{margin-top:0;line-height:1.2}
h2{margin-top:2.2rem;padding-bottom:.25rem;border-bottom:1px solid var(--line)}
.summary{color:var(--muted);font-size:1.05rem;margin-top:-.5rem}
.meta{font-size:.85rem;color:var(--muted)}
.about{font-size:.9rem;border-left:3px solid var(--accent);padding:.1rem .75rem;margin:.5rem 0}
.badge{display:inline-block;padding:0 .5rem;border-radius:999px;border:1px solid var(--line);font-weight:600}
.s-shipped,.s-done{background:#d9f0dc;color:#1d4d24}
.s-in-progress,.s-approved{background:#dbe8f7;color:#1d3a5c}
.s-draft,.s-open,.s-blocked{background:#f3ecd6;color:#5a4712}
.s-superseded,.s-abandoned,.s-dropped{background:#eeeeec;color:#555;text-decoration:line-through}
details.toc{font-size:.85rem;border-left:2px solid var(--line);padding-left:.75rem;margin:.5rem 0 1.5rem}
details.toc summary{cursor:pointer;color:var(--muted)}
details.toc ul{list-style:none;margin:.25rem 0 0;padding:0}
details.toc .l3{padding-left:1rem}
code,pre{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:.9em;background:var(--code);border-radius:4px}
code{padding:.1em .3em}
pre{padding:.8rem 1rem;overflow:auto}
pre code{padding:0;background:none}
table{border-collapse:collapse;display:block;overflow:auto;margin:1rem 0}
th,td{border:1px solid var(--line);padding:.35rem .6rem;text-align:left;vertical-align:top}
blockquote{margin:1rem 0;padding:.1rem 1rem;border-left:3px solid var(--line);color:var(--muted)}
img,svg{max-width:100%}
@media (max-width:48rem){.layout{grid-template-columns:1fr}nav.side{position:static;height:auto;border-right:0;border-bottom:1px solid var(--line)}main{padding:1.25rem 1rem 3rem}}
""".strip()

PAGE = Template("""<!doctype html>
$banner
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>$title — $site</title>
<style>$css</style>
</head>
<body>
<div class="layout">
<nav class="side"><a class="site" href="$home">$site</a>
$nav
</nav>
<main>
<h1>$title</h1>
$summary$meta$toc
$content
</main>
</div>
</body>
</html>
""")


def is_generated_file(name: str) -> bool:
    """What build writes into docs/site/: pages and copied assets. Anything else is left alone."""
    suffix = posixpath.splitext(name)[1].lower()
    return suffix == ".html" or suffix in ASSET_EXT


def site_path(rel: str) -> str:
    """docs/a/b.md -> docs/site/a/b.html; an extra file x/y.md -> docs/site/extra/x/y.html"""
    if is_extra(rel):
        return f"{SITE_DIR}/extra/{rel[:-len('.md')]}.html"
    return f"{SITE_DIR}/{rel[len('docs/'):-len('.md')]}.html"


def _title(page: Page) -> str:
    """frontmatter title, then name (skills), then the first H1, then the file name."""
    meta = page.meta or {}
    if meta.get("title") or meta.get("name"):
        return str(meta.get("title") or meta.get("name"))
    m = H1_LINE.search(page.body)
    return m.group(1) if m else posixpath.basename(page.rel)[:-3]


def _page_key(item):
    rel, p = item
    order = (p.meta or {}).get("order", 50)
    return (order if isinstance(order, (int, float)) else 50, _title(p).lower(), rel)


def _extra_key(cfg: Config, rel: str):
    """Extra pages keep the order their globs are listed in (then by path)."""
    patterns = extra_patterns(cfg)
    return (next((i for i, p in enumerate(patterns) if glob_match(rel, p)), len(patterns)), rel)


def placed_parent(model: Model, rel: str):
    """The category a project page hangs under, or None if it goes under "Other"."""
    parent = ((model.pages[rel].meta or {}).get("parent"))
    return parent if parent in PARENTS and CATEGORY_PAGES[parent] in model.pages else None


def nav_groups(model: Model) -> list:
    """The fixed sidebar, as [(heading, [(rel, page, [(rel, page)] children)], kind)].

    Overview, Roadmap, Backlog, Product, Architecture, Decisions (a project's own pages
    nested under the category their `parent:` names); then Specs, Plans, the extra groups,
    "Other" (pages without a usable parent) and, last, the backlog archive. Projects can't
    reorder it — the work status is always in the same, prominent place (D09)."""
    pages, cfg = model.pages, model.cfg
    # release notes (B22) nest under Releases, newest release first; without
    # docs/releases.md they have nowhere to go and are listed under Other
    nested_notes = RELEASES_REL in pages
    children = {c: [] for c in PARENTS}
    for rel in pages:
        if (is_extra(rel) or rel in FIXED_PAGES or rel in model.specs or rel in model.plans
                or (nested_notes and is_notes(rel))):
            continue
        parent = placed_parent(model, rel)
        if parent:
            children[parent].append((rel, pages[rel]))
    by_page = {page: cat for cat, page in CATEGORY_PAGES.items()}
    order = {r.key: i for i, r in enumerate(model.releases)}

    def notes_key(item):
        rec = model.release(str((item[1].meta or {}).get("release", "")))
        return (-order[rec.key] if rec else 1, item[0])

    notes = sorted(((rel, p) for rel, p in pages.items() if nested_notes and is_notes(rel)), key=notes_key)
    tree = [(rel, pages[rel], notes if rel == RELEASES_REL else
             sorted(children.get(by_page.get(rel), []), key=_page_key))
            for rel in TOP_ORDER if rel in pages]
    if cfg.board.enabled:  # the live board (D16): a link, not a page of the site
        at = next((i + 1 for i, (rel, _, _) in enumerate(tree) if rel == ROADMAP_REL), len(tree))
        tree.insert(at, (BOARD_REL, make_page(BOARD_REL, "---\ntitle: Board\n---\n"), []))
    sections = [("", tree, "tree")] if tree else []

    for heading, group in (("Specs", model.specs), ("Plans", model.plans)):
        if group:
            sections.append((heading, [(r, p, []) for r, p in sorted(group.items(), reverse=True)], "group"))

    extra_sections = {}
    for rel, p in pages.items():
        if is_extra(rel):
            g = extra_group(cfg, rel)
            extra_sections.setdefault(g.group if g else "Reference", []).append((rel, p))
    for name in dict.fromkeys(g.group for g in cfg.extra):
        if name in extra_sections:
            items = sorted(extra_sections[name], key=lambda x: _extra_key(cfg, x[0]))
            sections.append((name, [(r, p, []) for r, p in items], "group"))

    other = [(rel, p) for rel, p in pages.items()
             if not (is_extra(rel) or rel in FIXED_PAGES or rel in model.specs or rel in model.plans
                     or (nested_notes and is_notes(rel)))
             and not placed_parent(model, rel)]
    if other:
        sections.append(("Other", [(r, p, []) for r, p in sorted(other, key=_page_key)], "group"))
    archives = [(rel, pages[rel], []) for rel in ARCHIVES if rel in pages]
    if archives:
        sections.append(("", archives, "continued"))
    return sections


def rewrite_href(href: str, src_rel: str, model: Model) -> str:
    """Point a Markdown link at the right file from the page's place in docs/site/."""
    if not href or LINK_SCHEME.match(href) or href.startswith(("#", "//")):
        return href
    target, anchor = resolve_href(src_rel, href)
    if target in model.pages or target in GENERATED:
        dest = site_path(target)
    elif (target.startswith("docs/") and not target.startswith(SITE_DIR + "/")
          and posixpath.splitext(target)[1].lower() in ASSET_EXT):
        dest = SITE_DIR + target[len("docs"):]
    else:
        dest = target  # a repository file outside the rendered site
    rel = posixpath.relpath(dest, posixpath.dirname(site_path(src_rel)))
    return quote(rel, safe="/") + (f"#{anchor}" if anchor else "")


def render_body(page: Page, model: Model):
    md = markdown()
    tokens = md.parse(page.body)
    heads = headings(tokens)
    ids = iter(heads)
    for t in tokens:
        if t.type == "heading_open":
            t.attrSet("id", next(ids)[2])
        elif t.type == "html_block" and RAW_TEXT_TAG.search(t.content):
            t.type = "code_block"  # shown as source, escaped
        for child in t.children or []:
            if child.type == "html_inline" and RAW_TEXT_TAG.match(child.content):
                child.type = "text"
            elif child.type == "link_open":
                child.attrSet("href", rewrite_href(child.attrGet("href"), page.rel, model))
            elif child.type == "image":
                child.attrSet("src", rewrite_href(child.attrGet("src"), page.rel, model))
    if len(tokens) >= 3 and tokens[0].type == "heading_open" and tokens[0].tag == "h1":
        tokens = tokens[3:]  # the template renders the title as the page's only H1
    return md.renderer.render(tokens, md.options, {}), [h for h in heads if h[0] in (2, 3)]


def render_meta(page: Page, model: Model) -> str:
    meta = page.meta or {}
    bits = []
    if meta.get("status"):
        s = str(meta["status"])
        known = set(SPEC_STATUSES) | set(PLAN_STATUSES) | set(BACKLOG_STATUSES)
        bits.append(f'<span class="badge s-{s if s in known else "other"}">{html.escape(s)}</span>')
    if meta.get("created"):
        bits.append(f"created {html.escape(str(meta['created']))}")
    if meta.get("spec"):
        target = docs_ref(meta["spec"])
        href = posixpath.relpath(site_path(target), posixpath.dirname(site_path(page.rel)))
        label = _title(model.pages[target]) if target in model.pages else str(meta["spec"])
        bits.append(f'spec: <a href="{html.escape(quote(href, safe="/"))}">{html.escape(label)}</a>')
    if meta.get("backlog"):
        bits.append("backlog: " + html.escape(", ".join(str(b) for b in as_list(meta["backlog"]))))
    return " · ".join(bits)


def render_page(page: Page, model: Model, nav) -> str:
    body, toc_heads = render_body(page, model)
    here = posixpath.dirname(site_path(page.rel))
    nav_html = []
    def link(rel, p):
        href = quote(posixpath.relpath(site_path(rel), here), safe="/")
        current = ' aria-current="page"' if rel == page.rel else ""
        return f'<a href="{html.escape(href)}"{current}>{html.escape(NAV_LABELS.get(rel) or _title(p))}</a>'

    for heading, items, kind in nav:
        if kind == "continued":
            nav_html.append('<ul class="continued">')  # a divider: not part of the group above
        else:
            nav_html.append((f"<h2>{html.escape(heading)}</h2>" if heading else "") + "<ul>")
        for rel, p, kids in items:
            sub = "".join(f"<li>{link(r, q)}</li>" for r, q in kids)
            nav_html.append(f"<li>{link(rel, p)}" + (f'<ul class="children">{sub}</ul>' if sub else "") + "</li>")
        nav_html.append("</ul>")
    toc = ""
    if len(toc_heads) >= 2:
        entries = "".join(f'<li class="l{lvl}"><a href="#{slug}">{html.escape(re.sub(r"[*_`]", "", text))}</a></li>'
                          for lvl, text, slug in toc_heads)
        # <details> collapses with no script; closed by default so it costs one line.
        toc = f'<details class="toc"><summary>On this page</summary><ul>{entries}</ul></details>\n'
    meta = render_meta(page, model)
    summary = (page.meta or {}).get("summary") or (page.meta or {}).get("description")
    provenance = ""
    if is_extra(page.rel):
        # Say where an extra page lives and why it is here, so it isn't mistaken for docs.
        group = extra_group(model.cfg, page.rel)
        href = quote(posixpath.relpath(page.rel, here), safe="/")
        if group and group.about:
            provenance += f'<p class="about">{html.escape(group.about)}</p>\n'
        provenance += (f'<p class="meta source">Source: <a href="{html.escape(href)}">'
                       f"<code>{html.escape(page.rel)}</code></a> — outside <code>docs/</code>, "
                       "rendered here for reading.</p>\n")
    return PAGE.substitute(
        banner=f"<!-- GENERATED by scripts/pmdocs.py from {page.rel} — do not edit by hand -->",
        title=html.escape(_title(page)),
        site=html.escape(model.cfg.title),
        css=CSS,
        home=html.escape(posixpath.relpath(f"{SITE_DIR}/index.html", here)),
        nav="\n".join(nav_html),
        summary=(f'<p class="summary">{html.escape(str(summary))}</p>\n' if summary else "") + provenance,
        meta=f'<p class="meta">{meta}</p>\n' if meta else "",
        toc=toc,
        content=body,
    )


def site_outputs(model: Model) -> dict:
    """{repo-relative path: str | bytes} — everything that belongs under docs/site/."""
    nav = nav_groups(model)
    out = {site_path(rel): render_page(p, model, nav) for rel, p in model.pages.items()}
    docs = model.cfg.root / "docs"
    for p in sorted(docs.rglob("*"), key=lambda p: p.as_posix()):
        rel = p.relative_to(model.cfg.root).as_posix()
        if (p.is_file() and p.suffix.lower() in ASSET_EXT and not rel.startswith(SITE_DIR + "/")
                and not any_match(rel, model.cfg.exclude) and in_territory(rel, model.cfg.nested)):
            out[SITE_DIR + rel[len("docs"):]] = p.read_bytes()
    if model.cfg.board.enabled:
        out[f"{SITE_DIR}/.gitignore"] = BOARD_IGNORE
    return out


def _generated_ignore(path: Path) -> bool:
    """docs/site/.gitignore exactly as the board generates it (anyone else's is left alone)."""
    try:
        return path.name == ".gitignore" and path.read_text(encoding="utf-8") == BOARD_IGNORE
    except (OSError, UnicodeDecodeError):
        return False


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


def build(cfg: Config, check: bool = False) -> list:
    """Regenerate docs/roadmap.md and docs/site/. Returns the paths that changed (or would)."""
    model = load_model(cfg)
    changed = []
    roadmap = render_roadmap(model)
    rp = cfg.root / ROADMAP_REL
    if not rp.is_file() or read_text(rp) != roadmap:
        changed.append(ROADMAP_REL)
        if not check:
            write_text(rp, roadmap)
    model.pages[ROADMAP_REL] = make_page(ROADMAP_REL, roadmap)
    changed += _write_changelog(cfg, model, check)
    outputs = site_outputs(model)
    site = cfg.root / SITE_DIR
    existing = set()
    if site.is_dir():
        for p in site.rglob("*"):
            rel = p.relative_to(cfg.root).as_posix()
            if p.is_file() and (is_generated_file(p.name) or _generated_ignore(p)):
                existing.add(rel)
        if cfg.board.enabled:
            existing.discard(f"{SITE_DIR}/{BOARD_FILE}")  # the live board is written by write_board
    for rel, content in sorted(outputs.items()):
        path = cfg.root / rel
        data = content.encode("utf-8") if isinstance(content, str) else content
        current = path.read_bytes() if path.is_file() else None
        if current is not None and isinstance(content, str):
            current = current.replace(b"\r\n", b"\n")  # a CRLF checkout is not a stale page
        if current != data:
            changed.append(rel)
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
    for rel in sorted(existing - set(outputs)):
        changed.append(rel)
        if not check:
            (cfg.root / rel).unlink()
    if not check and site.is_dir():
        for d in sorted((p for p in site.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            if not any(d.iterdir()):
                d.rmdir()
    return changed


def cmd_build(args) -> int:
    cfg = load_config(default_root())
    changed = build(cfg, check=args.check)
    if args.check:
        for rel in changed:
            print(f"stale: {rel}")
        return 1 if changed else 0
    print(f"pmdocs: {len(changed)} file(s) updated" if changed else "pmdocs: site up to date")
    return 0

# === ledger merge ===

LEDGER_HEADS = {BACKLOG_REL: ITEM_HEAD, ARCHIVE_REL: ITEM_HEAD, GATES_REL: GATE_HEAD,
                GATES_ARCHIVE_REL: GATE_HEAD, DECISIONS_REL: DECISION_HEAD,
                THEMES_REL: THEME_HEAD, RELEASES_REL: RELEASE_HEAD}


def _split_records(text: str, head: re.Pattern):
    """(preamble, [(key, block)]): blocks without trailing blank lines. A key repeated
    within one version gets a '#n' suffix, so a duplicate is never merged away."""
    lines = text.split("\n")
    items = parse_items(text, "", head)
    preamble = "\n".join(lines[:items[0].start]) if items else text
    # Text between or after records that no record owns (a stray H1/H2 section) would be
    # dropped by a per-record merge; refuse, and the caller falls back to a line merge.
    for a, b in zip(items, items[1:] + [None]):
        gap = lines[a.end:b.start if b else len(lines)]
        if any(g.strip() for g in gap):
            raise PmdocsError("text outside any record; cannot merge per record")
    records, seen = [], {}
    for it in items:
        seen[it.key] = seen.get(it.key, 0) + 1
        key = it.key if seen[it.key] == 1 else f"{it.key}#{seen[it.key]}"
        records.append((key, "\n".join(lines[it.start:it.end]).rstrip()))
    return preamble, records


def _merge_text(base: str, ours: str, theirs: str):
    """`git merge-file` on three strings: (merged text, conflicted)."""
    with tempfile.TemporaryDirectory(prefix="pmdocs-") as d:
        paths = []
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            p = Path(d) / name
            p.write_text(text, encoding="utf-8", newline="\n")
            paths.append(str(p))
        r = subprocess.run(["git", "merge-file", "-p", "-L", "ours", "-L", "base", "-L", "theirs", *paths],
                           capture_output=True, text=True, encoding="utf-8")
        # 0 = clean, 1..127 = that many conflicts; anything else is an error, not a merge
        if r.returncode < 0 or r.returncode > 127:
            raise PmdocsError(f"git merge-file failed ({r.returncode}): {r.stderr.strip()}")
        return r.stdout, r.returncode != 0


def _conflict_block(ours, theirs) -> str:
    return f"<<<<<<< ours\n{ours or ''}\n=======\n{theirs or ''}\n>>>>>>> theirs"


def _order(primary: list, secondary: list, keep: set) -> list:
    """primary's order; then each of secondary's other keys right after its nearest
    already-placed predecessor in secondary, or at the start if it has none. It goes after
    any primary-only records that directly follow that predecessor, so two sides that
    both append (or insert at the same spot) end up primary's first, then secondary's."""
    out = [k for k in primary if k in keep]
    placed = set(out)
    in_secondary = set(secondary)
    for i, k in enumerate(secondary):
        if k in placed or k not in keep:
            continue
        pos = 0
        for prev in reversed(secondary[:i]):
            if prev in placed:
                pos = out.index(prev) + 1
                while pos < len(out) and out[pos] not in in_secondary:
                    pos += 1
                break
        out.insert(pos, k)
        placed.add(k)
    return out


def merge_ledger(base: str, ours: str, theirs: str, rel: str):
    """Three-way merge of a ledger file, record by record (spec rule 4).
    Returns (text, conflicted, notes)."""
    head = LEDGER_HEADS[rel]
    bp, b = _split_records(base, head)
    op, o = _split_records(ours, head)
    tp, t = _split_records(theirs, head)
    preamble, conflicted = _merge_text(bp + "\n", op + "\n", tp + "\n")
    B, O, T = dict(b), dict(o), dict(t)
    result, notes = {}, []
    for k in dict.fromkeys([*O, *T]):
        bv, ov, tv = B.get(k), O.get(k), T.get(k)
        if ov is not None and tv is not None:
            if ov == tv or tv == bv:
                result[k] = ov
            elif ov == bv:
                result[k] = tv
            elif bv is None:  # the same new ID on both sides: keep both; check reports it
                result[k] = ov + "\n\n" + tv
            else:
                result[k], conflicted = _conflict_block(ov, tv), True
        elif ov is not None:  # absent in theirs
            if bv is None:
                result[k] = ov
            elif ov != bv:  # theirs deleted it (or archived it), ours changed it
                result[k], conflicted = _conflict_block(ov, None), True
        else:  # absent in ours
            if bv is None:
                result[k] = tv
            elif tv != bv:
                result[k], conflicted = _conflict_block(None, tv), True

    def shared(records):
        return [k for k, _ in records if k in B and k in result]

    if shared(o) == shared(b) and shared(t) != shared(b):
        order = _order([k for k, _ in t], [k for k, _ in o], set(result))
    else:
        if shared(t) not in (shared(b), shared(o)) and shared(o) != shared(b):
            notes.append(f"{rel}: both sides reordered records; kept ours")
        order = _order([k for k, _ in o], [k for k, _ in t], set(result))
    parts = [p for p in [preamble.strip("\n")] if p] + [result[k] for k in order]
    return "\n\n".join(parts) + "\n", conflicted, notes


def cmd_merge_ledger(args) -> int:
    """git merge driver: merge-ledger %O %A %B <doc-root-relative path>; the result goes to %A."""
    if args.path not in LEDGER_HEADS:
        raise PmdocsError(f"{args.path} is not a ledger file ({', '.join(LEDGER_HEADS)})")
    text, conflicted, notes = merge_ledger(read_text(Path(args.base)), read_text(Path(args.ours)),
                                           read_text(Path(args.theirs)), args.path)
    write_text(Path(args.ours), text)
    for note in notes:
        print(f"pmdocs: {note}", file=sys.stderr)
    return 1 if conflicted else 0


# === workspace ===

LEDGER_KINDS = {"B": ((BACKLOG_REL, ARCHIVE_REL), ITEM_HEAD), "G": ((GATES_REL, GATES_ARCHIVE_REL), GATE_HEAD),
                "D": ((DECISIONS_REL,), DECISION_HEAD), "T": ((THEMES_REL,), THEME_HEAD),
                "R": ((RELEASES_REL,), RELEASE_HEAD)}
LEDGER_RELS = (BACKLOG_REL, ARCHIVE_REL, GATES_REL, GATES_ARCHIVE_REL, DECISIONS_REL, THEMES_REL, RELEASES_REL)


@dataclass
class Worktree:
    path: Path            # the worktree's top
    branch: str | None    # short branch name; None when detached
    current: bool         # the worktree this command runs in


def worktrees(root: Path) -> list:
    """Every worktree of the repository whose directory still exists, this one first.
    Bare entries and deleted-but-unpruned worktrees are skipped."""
    here = repo_top(root).resolve()
    out, cur = [], {}
    for line in git(root, "worktree", "list", "--porcelain").split("\n") + [""]:
        if line.startswith("worktree "):
            cur = {"path": Path(line[len("worktree "):])}
        elif line.startswith("branch "):
            cur["branch"] = line[len("branch "):].removeprefix("refs/heads/")
        elif line == "bare":
            cur["bare"] = True
        elif not line and cur:
            p = cur["path"]
            if not cur.get("bare") and p.is_dir():
                out.append(Worktree(p, cur.get("branch"), p.resolve() == here))
            cur = {}
    return sorted(out, key=lambda w: not w.current)


def local_branches(root: Path) -> list:
    return [b for b in git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads").split("\n") if b]


def read_blobs(root: Path, specs: list) -> dict:
    """`<rev>:<path>` → text (UTF-8, BOM stripped, LF), or None when absent; one
    `git cat-file --batch` for all of them."""
    if not specs:
        return {}
    r = subprocess.run(["git", "cat-file", "--batch"], cwd=root, capture_output=True,
                       input=("\n".join(specs) + "\n").encode("utf-8"))
    if r.returncode != 0:
        raise PmdocsError(f"git cat-file failed: {r.stderr.decode('utf-8', 'replace').strip()}")
    out, data, pos = {}, r.stdout, 0
    for spec in specs:
        nl = data.index(b"\n", pos)
        header = data[pos:nl].decode("utf-8", "replace").split()
        pos = nl + 1
        if header[-1] in ("missing", "ambiguous"):
            out[spec] = None
            continue
        size = int(header[2])
        body = data[pos:pos + size]
        pos += size + 1
        out[spec] = (body.decode("utf-8", "replace").lstrip("﻿").replace("\r\n", "\n")
                     if header[1] == "blob" else None)
    return out


@dataclass
class Snapshot:
    """This doc root's ledger files as one worktree or one branch tip has them."""
    where: str              # worktree: its path from this worktree's top; branch: "branch <name>"
    branch: str | None
    current: bool
    texts: dict             # doc-root-relative ledger path -> text (absent files left out)
    is_worktree: bool = True
    path: Path | None = None   # the worktree's top (worktrees only)
    unreadable: list = field(default_factory=list)  # ledger files that aren't UTF-8 (strict=False)

    @property
    def label(self) -> str:
        if not self.is_worktree:
            return f"{self.where} (no worktree)"
        return f"{self.where} ({self.branch or 'detached'})"

    def items(self, rel: str, head: re.Pattern) -> list:
        return parse_items(self.texts[rel], rel, head) if rel in self.texts else []


def _relative(path: Path, start: Path) -> str:
    try:
        return norm(os.path.relpath(path.resolve(), start.resolve()))
    except ValueError:  # another drive on Windows
        return path.resolve().as_posix()


def snapshots(root: Path, branches: bool = True, strict: bool = True) -> list:
    """The ledger files of this doc root in every worktree (working-tree files, uncommitted
    edits included), then, with `branches`, at every local branch tip that no worktree has
    checked out. This worktree comes first. With `strict=False`, a worktree's ledger file
    that isn't UTF-8 is listed in `unreadable` instead of raising (the board leaves that
    place out)."""
    prefix = repo_prefix(root)
    trees = worktrees(root)
    here = next((w.path for w in trees if w.current), repo_top(root))
    out = []
    for w in trees:
        base = w.path / prefix
        texts, unreadable = {}, []
        for rel in LEDGER_RELS:
            if (base / rel).is_file():
                try:
                    texts[rel] = read_text(base / rel)
                except UnicodeDecodeError:
                    if strict:
                        raise
                    unreadable.append(rel)
        out.append(Snapshot(_relative(w.path, here), w.branch, w.current, texts,
                            path=w.path, unreadable=unreadable))
    if branches:
        busy = {w.branch for w in trees}
        names = [b for b in local_branches(root) if b not in busy]
        blobs = read_blobs(root, [f"{b}:{prefix}{rel}" for b in names for rel in LEDGER_RELS])
        for b in names:
            texts = {rel: t for rel in LEDGER_RELS if (t := blobs[f"{b}:{prefix}{rel}"]) is not None}
            out.append(Snapshot(f"branch {b}", b, False, texts, is_worktree=False))
    return out


IDS_REL = "pmdocs/ids.json"   # in the git common dir: shared by every worktree, never committed (D14)
LOCK_WAIT = 5.0               # seconds to wait for the lock
LOCK_STALE = 30.0             # a lock older than this was left by a crash


def need_git(root: Path, what: str) -> None:
    if not in_work_tree(root):
        raise PmdocsError(f"{what} needs a git work tree; {root} is not in one")


def common_dir(root: Path) -> Path:
    d = Path(git(root, "rev-parse", "--git-common-dir").strip())
    return d if d.is_absolute() else Path(root) / d


@contextmanager
def _locked(path: Path):
    """Hold `<path>.lock`, created with O_CREAT|O_EXCL so one process at a time gets it."""
    lock = path.with_name(path.name + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + LOCK_WAIT
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError) as e:  # Windows: PermissionError while it is being deleted
            try:
                age = time.time() - lock.stat().st_mtime
            except FileNotFoundError:
                age = None  # just released, or it can't be created at all
            if age is not None and age > LOCK_STALE:
                try:
                    lock.unlink()
                except FileNotFoundError:
                    pass
                continue
            if time.time() > deadline:
                if age is None:
                    raise PmdocsError(f"cannot create the lock {lock}: {e}") from None
                raise PmdocsError(f"{lock} is held by another pmdocs, busy allocating IDs; try again "
                                  f"(a lock left by a crash is removed after {LOCK_STALE:.0f} s)")
            time.sleep(0.05)
    try:
        yield
    finally:
        try:
            lock.unlink()
        except FileNotFoundError:
            pass


def next_ids(root: Path, kind: str, count: int = 1) -> list:
    """Rule 5: `count` new IDs of kind B, D, G, T or R, one more than the highest in any
    worktree, any local branch, or any earlier reservation; reserved before they are returned."""
    if kind not in LEDGER_KINDS:
        raise PmdocsError(f"{kind} is not one of {', '.join(LEDGER_KINDS)}")
    if count < 1:
        raise PmdocsError("--count must be at least 1")
    need_git(root, "next-id")
    path = common_dir(root) / IDS_REL
    prefix = repo_prefix(root)
    rels, head = LEDGER_KINDS[kind]
    # read outside the lock (git is slow): any ID next-id handed out meanwhile is in the reservations
    seen = {it.num for s in snapshots(root) for rel in rels for it in s.items(rel, head)}
    bad = PmdocsError(f"{path} is not valid: it must be JSON like {{\"\": {{\"B\": 12}}}}, the highest "
                      "reserved ID per doc root and kind. Fix it by hand rather than deleting it.")
    with _locked(path):
        try:
            data = json.loads(read_text(path)) if path.is_file() else {}
        except ValueError:
            raise bad from None
        mine = data.setdefault(prefix, {}) if isinstance(data, dict) else None
        if not isinstance(mine, dict) or not all(type(v) is int for v in mine.values()):
            raise bad
        top = max(seen | {mine.get(kind, 0)})
        mine[kind] = top + count
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    return [f"{kind}{n:02d}" for n in range(top + 1, top + count + 1)]


def allocate_ids(cfg: Config, kind: str, count: int = 1) -> list:
    """next_ids across the workspace; outside a git work tree, one more than this checkout's highest."""
    if in_work_tree(cfg.root):
        return next_ids(cfg.root, kind, count)
    model = load_model(cfg)
    records = model.records(kind)
    first = int(next_id(records, kind)[1:])
    return [f"{kind}{n:02d}" for n in range(first, first + count)]


def cmd_next_id(args) -> int:
    for ident in next_ids(default_root(), args.kind, args.count):
        print(ident)
    return 0


def new_item(cfg: Config, title: str, today: str | None = None, theme: str | None = None,
             release: str | None = None) -> str:
    """Settled in G01: allocate the next B-ID (next_ids) and append the item skeleton to the
    end of docs/backlog.md in one step; `theme` and `release` set its Theme:/Release: (B18).
    Returns the ID."""
    title = " ".join(title.split())
    if not title:
        raise PmdocsError("the item needs a title")
    path = cfg.root / BACKLOG_REL
    if not path.is_file():
        raise PmdocsError(f"{BACKLOG_REL} does not exist")
    extra = ""
    if theme or release:
        model = load_model(cfg)
        for name, ref, rel, find in (("Theme", theme, THEMES_REL, model.theme),
                                     ("Release", release, RELEASES_REL, model.release)):
            if ref:
                rec = find(ref)
                if rec is None:
                    raise PmdocsError(f"{ref} is not in {rel}")
                extra += f" · {name}: {rec.id}"
    ident = allocate_ids(cfg, "B")[0]
    text = read_text(path).rstrip("\n")
    write_text(path, f"{text}\n\n## {ident}. {title}\nStatus: open · Added: {today or date.today().isoformat()}{extra}\n")
    return ident


def cmd_new_item(args) -> int:
    print(new_item(load_config(default_root()), args.title, theme=args.theme, release=args.release))
    return 0


ACTIVE_STATUSES = ("in-progress", "blocked")


def _set_fields(line: str, updates: dict) -> str:
    """Set fields on an item's field line, keeping its other fields and separators. A new
    field goes right after Status."""
    parts = re.split(r"(\s+[·|]\s+)", line)
    names = [p.split(":", 1)[0].strip() if i % 2 == 0 and ":" in p else None for i, p in enumerate(parts)]
    for key, value in updates.items():
        if key in names:
            parts[names.index(key)] = f"{key}: {value}"
        else:
            at = names.index("Status") + 1 if "Status" in names else len(parts)
            parts[at:at] = [" · ", f"{key}: {value}"]
            names[at:at] = [None, key]
    return "".join(parts)


def default_owner(root: Path) -> str:
    """The worktree's branch, or its directory name when HEAD is detached."""
    branch = git(root, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip()
    return branch if branch and branch != "HEAD" else repo_top(root).name


def claim(cfg: Config, ident: str, owner: str | None = None, force: bool = False):
    """Rule 6: set `Status: in-progress · Owner:` on item `ident` in this worktree's backlog.
    Refused when another worktree or branch has the item in progress or blocked under a
    different Owner, unless `force`. Never commits. Returns (owner, owner taken over or None)."""
    root = cfg.root
    need_git(root, "claim")
    owner = " ".join((owner or default_owner(root)).split())
    if not owner or re.search(r"[·|:]", owner):
        raise PmdocsError(f"Owner {owner!r} must be non-empty, without ·, | or :")
    key = id_key(ident)
    path = root / BACKLOG_REL
    text = read_text(path) if path.is_file() else ""
    mine = next((it for it in parse_items(text, BACKLOG_REL) if it.key == key), None)
    if mine is None:
        raise PmdocsError(f"{ident} is not in {BACKLOG_REL} here")
    if mine.status in CLOSED_STATUSES:
        raise PmdocsError(f"{mine.id} is {mine.status}; reopen it before claiming it")
    rivals = []
    if mine.status in ACTIVE_STATUSES and mine.fields.get("Owner") not in (None, "", owner):
        rivals.append((mine.fields["Owner"], "this worktree"))
    for snap in snapshots(root):
        if snap.current:
            continue
        for it in snap.items(BACKLOG_REL, ITEM_HEAD):
            if it.key == key and it.status in ACTIVE_STATUSES and it.fields.get("Owner") not in (None, "", owner):
                rivals.append((it.fields["Owner"], snap.label))
    if rivals and not force:
        who = "; ".join(f"{o} in {where}" for o, where in rivals)
        raise PmdocsError(f"{mine.id} is already claimed: {who}. Pick another item, or take it over "
                          "with --force if that work is abandoned.")
    lines = text.split("\n")
    if mine.meta_line is None:
        lines.insert(mine.start + 1, f"Status: in-progress · Owner: {owner}")
    else:
        lines[mine.meta_line] = _set_fields(lines[mine.meta_line], {"Status": "in-progress", "Owner": owner})
    write_text(path, "\n".join(lines))
    return owner, (rivals[0][0] if rivals else None)


def _drop_field(line: str, key: str) -> str:
    """Remove one field (and its separator) from an item's field line."""
    parts = re.split(r"(\s+[·|]\s+)", line)
    for i in range(0, len(parts), 2):
        if ":" in parts[i] and parts[i].split(":", 1)[0].strip() == key:
            start = i if i == 0 else i - 1   # the field and the separator next to it
            del parts[start:start + 2]
            break
    return "".join(parts)


def release_claim(cfg: Config, ident: str, owner: str | None = None, force: bool = False,
                  today: str | None = None) -> str:
    """B21: give a claim back. Item `ident` in this worktree's backlog goes from in-progress
    or blocked to open, loses its Owner: and gets `Released: <date> (<owner>)` (a blocked
    item keeps its Gate:). Refused for an item nobody holds, or one another owner holds
    unless `force`. Never commits. Returns the owner who let it go."""
    root = cfg.root
    need_git(root, "claim")
    who = " ".join((owner or default_owner(root)).split())
    key = id_key(ident)
    path = root / BACKLOG_REL
    text = read_text(path) if path.is_file() else ""
    mine = next((it for it in parse_items(text, BACKLOG_REL) if it.key == key), None)
    if mine is None:
        raise PmdocsError(f"{ident} is not in {BACKLOG_REL} here")
    if mine.status not in ACTIVE_STATUSES or mine.meta_line is None:
        raise PmdocsError(f"{mine.id} is {mine.status or 'without a status'}; there is no claim to release")
    holder = mine.fields.get("Owner") or who
    if holder != who and not force:
        raise PmdocsError(f"{mine.id} is claimed by {holder}, not {who}; release it with --force "
                          "if that work is abandoned")
    lines = text.split("\n")
    line = _set_fields(lines[mine.meta_line],
                       {"Status": "open", "Released": f"{today or date.today().isoformat()} ({holder})"})
    lines[mine.meta_line] = _drop_field(line, "Owner")
    write_text(path, "\n".join(lines))
    return holder


def claim_findings(cfg: Config, model: Model) -> list:
    """Rule 6: with several worktrees, an in-progress item should say whose it is."""
    try:
        if len(worktrees(cfg.root)) < 2:
            return []
    except PmdocsError:
        return []
    return [Finding("WARN", f"{it.file}:{it.start + 1}",
                    f"{it.id} is in-progress with no Owner: while other worktrees exist; "
                    f"claim it (uv run scripts/pmdocs.py claim {it.id})")
            for it in model.backlog if it.status == "in-progress" and not it.fields.get("Owner")]


def cmd_claim(args) -> int:
    if args.release:
        who = release_claim(load_config(default_root()), args.id, args.owner, args.force)
        print(f"pmdocs: {args.id} released by {who}; back to open; written to {BACKLOG_REL}, not committed")
        return 0
    owner, previous = claim(load_config(default_root()), args.id, args.owner, args.force)
    taken = f", taken over from {previous}" if previous else ""
    print(f"pmdocs: {args.id} is in progress, owner {owner}{taken}; written to {BACKLOG_REL}, not committed")
    return 0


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
    """Set Release: to target on each item, in the file it lives in."""
    for rel in dict.fromkeys(it.file for it in items):
        path = cfg.root / rel
        lines = read_text(path).split("\n")
        for it in items:
            if it.file == rel:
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
        if (cfg.root / rel).exists():
            named = ((model.pages.get(rel) and model.pages[rel].meta) or {}).get("release")
            return False, lines + [f"{rel} exists but names {f'release: {named}' if named else 'no release'}; "
                                   f"if it is these notes, set `release: {rec.id}`, otherwise move it aside, "
                                   "and run ship again"]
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


def default_branch(root: Path):
    """origin's HEAD branch if it exists locally, else main, else master; None if none does."""
    ref = git(root, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD", check=False).strip()
    names = ([ref.split("/", 1)[1]] if "/" in ref else []) + ["main", "master"]
    return next((n for n in names if git(root, "rev-parse", "--verify", "-q", f"refs/heads/{n}",
                                         check=False).strip()), None)


@dataclass
class Place:
    snap: Snapshot
    active: list   # backlog items in-progress or blocked
    new: list      # items (backlog or archive) the default branch doesn't have yet
    gates: list    # gates waiting on the user


@dataclass
class Workspace:
    places: list
    conflicts: list


def claim_text(it) -> str:
    state = f"blocked on {it.fields['Gate']}" if it.status == "blocked" and it.fields.get("Gate") else it.status
    return state + (f", owner: {it.fields['Owner']}" if it.fields.get("Owner") else "")


def _num(key: str) -> tuple:
    return key[0], int(key[1:])


def _conflicts(places: list) -> list:
    out, titles, owners = [], {}, {}
    for p in places:
        for it in p.new:
            titles.setdefault(it.key, {}).setdefault(it.title, []).append(p.snap.label)
        for it in p.active:
            if it.fields.get("Owner"):  # an ownerless copy (an idle snapshot worktree) is no claim
                owners.setdefault(it.key, {}).setdefault(it.fields["Owner"], []).append(p.snap.label)
    for key in sorted(titles, key=_num):
        if len(titles[key]) > 1:
            out.append(f"{key} is used for different items: "
                       + "; ".join(f'"{t}" in {", ".join(w)}' for t, w in sorted(titles[key].items())))
    for key in sorted(owners, key=_num):
        if len(owners[key]) > 1:
            out.append(f"{key} is claimed by different owners: "
                       + "; ".join(f"{o} in {', '.join(w)}" for o, w in owners[key].items()))
    return out


def workspace_state(root: Path, branches: bool = True) -> Workspace:
    """Per worktree (and, with `branches`, per branch without one): its claims, its items
    the default branch doesn't have, and its waiting gates; plus the conflicts between
    them. SessionStart (branches=False), `status` and B13's board read this."""
    need_git(root, "status")
    snaps = snapshots(root, branches)
    base, base_keys = (default_branch(root) if branches else None), None
    if base:
        prefix = repo_prefix(root)
        blobs = read_blobs(root, [f"{base}:{prefix}{rel}" for rel in (BACKLOG_REL, ARCHIVE_REL)])
        base_keys = {it.key for t in blobs.values() if t for it in parse_items(t, "", ITEM_HEAD)}
    places = []
    for s in snaps:
        backlog = s.items(BACKLOG_REL, ITEM_HEAD)
        new = ([] if base_keys is None or s.branch == base
               else [it for it in backlog + s.items(ARCHIVE_REL, ITEM_HEAD) if it.key not in base_keys])
        places.append(Place(s, [it for it in backlog if it.status in ACTIVE_STATUSES], new,
                            [g for g in s.items(GATES_REL, GATE_HEAD) if g.status == "waiting"]))
    return Workspace(places, _conflicts(places))


def _matches(it, theme, release) -> bool:
    return ((theme is None or id_key(it.fields.get("Theme", "")) == id_key(theme))
            and (release is None or id_key(it.fields.get("Release", "")) == id_key(release)))


def format_status(ws: Workspace, theme: str | None = None, release: str | None = None) -> str:
    filtering = theme is not None or release is not None
    lines = []
    if filtering:
        lines.append("Filtered: " + ", ".join(f"{n} {v}" for n, v in (("theme", theme), ("release", release)) if v))
    for p in ws.places:
        active = [it for it in p.active if _matches(it, theme, release)]
        new = [it for it in p.new if _matches(it, theme, release)]
        gates = p.gates
        if filtering:  # a gate stays when one of the items it is for matches
            keys = {it.key for rel in (BACKLOG_REL, ARCHIVE_REL) for it in p.snap.items(rel, ITEM_HEAD)
                    if _matches(it, theme, release)}
            gates = [g for g in p.gates if any(id_key(r) in keys for r in re.findall(r"B\d+", g.fields.get("For", "")))]
        lines.append(p.snap.label + (" — this worktree" if p.snap.current else ""))
        lines += [f"  {it.id} {it.title} ({claim_text(it)})" for it in active]
        lines += [f"  new: {it.id} {it.title}" for it in new]
        lines += [f"  waiting: {g.id} {g.title}" for g in gates]
        if not (active or new or gates):
            lines.append("  nothing in flight")
    if ws.conflicts:
        lines.append("Conflicts:")
        lines += [f"  - {c}" for c in ws.conflicts]
    return "\n".join(lines)


def cmd_status(args) -> int:
    print(format_status(workspace_state(default_root()), args.theme, args.release))
    return 0


def other_worktrees_note(root: Path) -> list:
    """SessionStart lines (rule 6 and 9): claims and waiting gates in the other worktrees,
    leaving out what this worktree's own files already say. [] with one worktree. Reads
    working-tree files only, never branch tips."""
    ws = workspace_state(root, branches=False)
    here = next((p for p in ws.places if p.snap.current), None)
    if here is None or len(ws.places) < 2:
        return []
    mine = {it.key: it.fields.get("Owner", "") for it in here.active}
    # what this worktree has settled is later than an idle snapshot (such as .release/) of it
    closed = {it.key for rel in (BACKLOG_REL, ARCHIVE_REL) for it in here.snap.items(rel, ITEM_HEAD)
              if it.status in CLOSED_STATUSES}
    my_gates = {g.key for rel in (GATES_REL, GATES_ARCHIVE_REL) for g in here.snap.items(rel, GATE_HEAD)}
    claims, gates = [], []
    for p in ws.places:
        if p.snap.current:
            continue
        # this worktree's own claim, as an idle snapshot repeats it (same Owner, or none)
        claims += [f"- {it.id} {it.title} ({claim_text(it)}) — {p.snap.where}" for it in p.active
                   if it.key not in closed
                   and not (it.key in mine and it.fields.get("Owner", "") in ("", mine[it.key]))]
        gates += [f"- {g.id} {g.title} — {p.snap.where}" for g in p.gates if g.key not in my_gates]
    out = []
    if claims:
        out += ["In other worktrees (claimed there; don't start these):", *claims]
    if gates:
        out += ["Waiting gates elsewhere:", *gates]
    return out


# === board ===

RANK = {"open": 0, "in-progress": 1, "blocked": 1, "done": 2, "dropped": 2}
COLUMN_OF = {0: "planned", 1: "in-progress", 2: "completed"}
BOARD_FILE = "board.html"                    # in docs/site/ of every worktree; never committed (D16)
BOARD_IGNORE = "board.html\n.board-*.tmp\n"  # docs/site/.gitignore while the board is on
GATE_COLUMNS = (("not-ready", "Not ready"), ("ready", "Ready to check"),
                ("partly", "Partly checked"), ("answered", "Answered"))
GATE_REF = re.compile(r"\bG\d+\b")
VERDICT_WORDS = ("pass", "fail", "unclear")
VERDICT_HEAD = re.compile(r"^- (\d{4}-\d{2}-\d{2})\b(.*)$")
QUOTE_WORD = re.compile(r"[\"”]\s*[—–-]\s*(pass|fail|unclear)\b", re.I)
VERDICT_WORD = re.compile(r"\b(pass|fail|unclear)\b", re.I)
QUOTED = re.compile(r"[\"“][^\"“”]*[\"”]")


def _verdict_word(text: str) -> str:
    """Spec "Verdicts": the word straight after the quoted words (`" — pass`), else the
    first one after the first quoted span (the user's words), else '?'."""
    m = QUOTE_WORD.search(text)
    if not m:
        q = QUOTED.search(text)
        m = VERDICT_WORD.search(text[q.end() if q else 0:])
    return m.group(1).lower() if m else "?"


def verdict_lines(block: list) -> list:
    """[(date, word)] for each dated verdict line (`- YYYY-MM-DD …`) of a gate's block; a
    verdict continues, like a Markdown list item, on the following non-blank lines that
    don't start another item, a heading or a field."""
    found, cur = [], None
    for line in block:
        m = VERDICT_HEAD.match(line)
        if m:
            cur = [m.group(1), m.group(2)]
            found.append(cur)
        elif cur and line.strip() and not line.startswith(("- ", "#")) and not META_LINE.match(line):
            cur[1] += " " + line.strip()
        else:
            cur = None
    return [(d, _verdict_word(text)) for d, text in found]


@dataclass
class Card:
    """One backlog item on the board, from its most advanced copy in the workspace."""
    id: str
    key: str
    title: str
    status: str            # one of RANK's keys
    column: str            # planned | in-progress | completed
    owners: list           # distinct non-empty Owner: of the active copies
    where: str | None      # the winning copy's place, unless it is place 0
    new: bool              # the default branch doesn't have this ID
    conflict: bool         # the ID is used for different items
    closed: str | None
    archived: bool         # the winning copy is in the archive
    gate: str | None       # blocked on this gate
    gate_title: str | None
    prose: str             # Markdown below the field line
    spec: str | None       # the winning copy's Spec: field
    place: int             # index of the winning copy's place
    specs: list = field(default_factory=list)   # [SpecLink], filled by attach_specs
    sort: tuple = ()       # backlog order of the winning copy's place
    theme: str | None = None    # the winning copy's Theme: (B18)
    release: str | None = None  # the winning copy's Release: (B18)
    gate_archived: bool = False # its gate is in gates-archive.md (B19)


@dataclass
class GateCard:
    """One gate on the board's Gates tab (B15), from its most advanced copy."""
    id: str
    key: str
    title: str
    status: str            # waiting | answered | dropped (an unknown status counts as waiting)
    column: str            # a GATE_COLUMNS key
    verdict: str | None    # the last verdict's word: pass | fail | unclear | ?
    needs: str | None      # the Needs: field as written
    needs_gates: list      # the still-waiting gates Needs: names (set by gate_columns)
    for_: str | None       # the For: field
    asked: str | None
    last_date: str | None  # the last verdict's date, else a valid Asked:
    where: str | None      # the winning copy's place, unless it is place 0
    new: bool              # the default branch doesn't have this ID
    conflict: bool         # the ID is used for different gates
    archived: bool
    prose: str             # Markdown below the field line
    place: int
    blocking: list = field(default_factory=list)   # IDs of items blocked on this gate
    sort: tuple = ()


@dataclass
class Board:
    columns: dict          # column -> [Card]
    more_completed: int    # completed cards not shown
    conflicts: list        # one line each
    read: list             # labels of the places read, in order
    skipped: list          # "label: reason" for places left out
    gates: dict = field(default_factory=dict)      # gate column -> [GateCard] (B15)
    more_answered: int = 0                         # answered gates not shown
    themes: dict = field(default_factory=dict)     # theme key -> title (B18)
    releases: dict = field(default_factory=dict)   # release key -> version (B18)


@dataclass
class _Copy:
    order: int             # the place's index
    label: str
    item: Item
    lines: list            # the file's lines
    archived: bool


def _board_places(root: Path) -> tuple:
    """The snapshots the board reads, in tie-break order, with labels relative to the main
    worktree so every worktree's copy of the board reads the same. Order: the default
    branch's place, the main worktree, the other worktrees by label, branches by name.
    Returns (places as [(Snapshot, label)], whether places[0] is the default branch, skipped)."""
    base = default_branch(root)
    main = common_dir(root).resolve().parent

    def label(s):
        return f"{_relative(s.path, main)} ({s.branch or 'detached'})" if s.is_worktree else f"branch {s.branch}"

    def order(s):
        return (not (base and s.branch == base), not s.is_worktree,
                not (s.is_worktree and s.path.resolve() == main), label(s))

    places, skipped = [], []
    for s in sorted(snapshots(root, strict=False), key=order):
        bad = [f"{rel} is not UTF-8" for rel in s.unreadable] + [
            f"{rel} has conflict markers" for rel in (BACKLOG_REL, ARCHIVE_REL, GATES_REL, GATES_ARCHIVE_REL)
            if rel in s.texts and conflict_marker_lines(s.texts[rel])]
        if bad:
            skipped.append(f"{label(s)}: {', '.join(bad)}")
        else:
            places.append((s, label(s)))
    has_base = bool(places) and bool(base) and places[0][0].branch == base
    return places, has_base, skipped


def _split_titles(group: list, new: bool, conflicts: list, noun: str) -> list:
    """Spec "One ID, two items": an ID the default branch lacks, used for different titles
    elsewhere, becomes one group per title (flagged as a conflict); otherwise one group."""
    titles = {}
    for c in group:
        titles.setdefault(c.item.title, []).append(c)
    if not (new and len(titles) > 1):
        return [group]
    conflicts.append(f"{group[0].item.id} is used for different {noun}: " + "; ".join(
        f'"{t}" in {", ".join(dict.fromkeys(c.label for c in cs))}' for t, cs in sorted(titles.items())))
    return list(titles.values())


def _gate_card(group: list, new: bool, conflict: bool) -> GateCard:
    def rank(c):
        if c.item.status in ("answered", "dropped"):
            return 2
        return 1 if verdict_lines(c.lines[c.item.start:c.item.end]) else 0

    win = max(group, key=lambda c: (rank(c), -c.order))
    it = win.item
    verdicts = verdict_lines(win.lines[it.start:it.end])
    status = it.status if it.status in GATE_STATUSES else "waiting"
    column = "answered" if status != "waiting" else ("partly" if verdicts else "ready")
    asked = it.fields.get("Asked")
    last = verdicts[-1][0] if verdicts else (asked if asked and ISO_DATE.match(asked) else None)
    first = (it.meta_line if it.meta_line is not None else it.start) + 1
    prose = "\n".join(win.lines[first:it.end]).strip("\n")
    return GateCard(it.id, it.key, it.title, status, column, verdicts[-1][1] if verdicts else None,
                    it.fields.get("Needs"), [], it.fields.get("For"), asked, last,
                    win.label if win.order else None, new, conflict, win.archived, prose, win.order,
                    sort=(win.order, win.archived, it.start))


def gate_columns(gcopies: dict, base_keys: set, has_base: bool, cards: list,
                 conflicts: list, recent: int) -> tuple:
    """Spec "Gathering the gates" and "Columns": one card per gate in its most advanced
    state anywhere. Returns (column -> [GateCard], answered gates not shown)."""
    gcards = []
    for key, group in gcopies.items():
        new = has_base and key not in base_keys
        groups = _split_titles(group, new, conflicts, "gates")
        gcards += [_gate_card(g, new, len(groups) > 1) for g in groups]
    waiting = {g.key for g in gcards if g.status == "waiting"}
    blocked = {}
    for c in cards:
        if c.status == "blocked" and c.gate:
            blocked.setdefault(id_key(c.gate), []).append(c.id)
    for g in gcards:
        g.needs_gates = list(dict.fromkeys(
            m.group(0) for m in GATE_REF.finditer(g.needs or "")
            if id_key(m.group(0)) in waiting and id_key(m.group(0)) != g.key))
        if g.needs_gates and g.column in ("ready", "partly"):
            g.column = "not-ready"
        g.blocking = blocked.get(g.key, [])
    columns = {k: [] for k, _ in GATE_COLUMNS}
    for g in sorted(gcards, key=lambda g: g.sort):
        columns[g.column].append(g)
    answered = sorted((g for g in columns["answered"] if g.last_date), key=lambda g: g.last_date, reverse=True)
    shown = answered[:recent]
    more = len(columns["answered"]) - len(shown)
    columns["answered"] = shown
    return columns, more


def _card(group: list, new: bool, conflict: bool, gates: dict) -> Card:
    win = max(group, key=lambda c: (RANK.get(c.item.status, 0), -c.order))
    it = win.item
    status = it.status if it.status in RANK else "open"
    owners = list(dict.fromkeys(c.item.fields["Owner"] for c in group
                                if RANK.get(c.item.status) == 1 and c.item.fields.get("Owner")))
    first = (it.meta_line if it.meta_line is not None else it.start) + 1
    prose = "\n".join(win.lines[first:it.end]).strip("\n")
    gate = it.fields.get("Gate") if status == "blocked" else None
    g = gates.get(id_key(gate)) if gate else None
    return Card(it.id, it.key, it.title, status, COLUMN_OF[RANK[status]], owners,
                win.label if win.order else None, new, conflict, it.fields.get("Closed"),
                win.archived, g.id if g else gate, g.title if g else None, prose,
                it.fields.get("Spec"), win.order, sort=(win.order, win.archived, it.start),
                theme=it.fields.get("Theme"), release=it.fields.get("Release"),
                gate_archived=bool(g and g.file == GATES_ARCHIVE_REL))


def board_cards(root: Path, cfg: Config) -> Board:
    """Spec "Gathering the cards": one card per backlog item across every worktree and
    branch, in its most advanced state anywhere (RANK); ties go to the earlier place."""
    need_git(root, "board")
    places, has_base, skipped = _board_places(root)
    base_keys = ({it.key for rel in (BACKLOG_REL, ARCHIVE_REL) for it in places[0][0].items(rel, ITEM_HEAD)}
                 if has_base else set())
    base_gates = ({g.key for rel in (GATES_REL, GATES_ARCHIVE_REL) for g in places[0][0].items(rel, GATE_HEAD)}
                  if has_base else set())
    copies, gates, gcopies = {}, {}, {}
    for n, (s, label) in enumerate(places):
        for rel in (BACKLOG_REL, ARCHIVE_REL):
            lines = s.texts.get(rel, "").split("\n")
            for it in s.items(rel, ITEM_HEAD):
                copies.setdefault(it.key, []).append(_Copy(n, label, it, lines, rel == ARCHIVE_REL))
        for rel in (GATES_REL, GATES_ARCHIVE_REL):
            lines = s.texts.get(rel, "").split("\n")
            for g in s.items(rel, GATE_HEAD):
                gates.setdefault(g.key, g)
                gcopies.setdefault(g.key, []).append(_Copy(n, label, g, lines, rel == GATES_ARCHIVE_REL))
    cards, conflicts = [], []
    for key, group in copies.items():
        new = has_base and key not in base_keys
        groups = _split_titles(group, new, conflicts, "items")
        for g in groups:
            card = _card(g, new, len(groups) > 1, gates)
            if len(card.owners) > 1:
                conflicts.append(f"{card.id} is claimed by different owners: {', '.join(card.owners)}")
            cards.append(card)
    columns = {"planned": [], "in-progress": [], "completed": []}
    for c in sorted(cards, key=lambda c: c.sort):
        columns[c.column].append(c)
    done = sorted((c for c in columns["completed"] if c.closed and ISO_DATE.match(c.closed)),
                  key=lambda c: c.closed, reverse=True)
    shown = done[:cfg.board.recent]
    more = len(columns["completed"]) - len(shown)
    columns["completed"] = shown
    attach_specs(cards, places, cfg, repo_prefix(root))
    gate_cols, more_answered = gate_columns(gcopies, base_gates, has_base, cards, conflicts, cfg.board.recent)
    def titles(rel, head):  # the default branch's place first, else the first place with the file
        for s, _ in places:
            if rel in s.texts:
                return {r.key: r.title for r in s.items(rel, head)}
        return {}

    return Board(columns, more, conflicts, [label for _, label in places], skipped, gate_cols, more_answered,
                 titles(THEMES_REL, THEME_HEAD), titles(RELEASES_REL, RELEASE_HEAD))


@dataclass
class SpecLink:
    rel: str      # doc-root relative, e.g. docs/superpowers/specs/x.md
    title: str
    status: str   # its status:, "?" when unset, "missing" when no worktree has the file
    plans: list   # [(rel, title, status)]


def _meta_title(meta: dict, rel: str) -> str:
    return str(meta.get("title") or posixpath.basename(rel)[:-len(".md")])


def _frontmatters(base: Path, cfg: Config) -> dict:
    """{doc-root-relative path: frontmatter} for the spec and plan pages of one worktree's
    doc root (`base`); a page that can't be read or has no frontmatter maps to {}."""
    out = {}
    for d in (cfg.specs, cfg.plans):
        folder = base / d
        if folder.is_dir():
            for p in sorted(folder.rglob("*.md")):
                try:
                    meta = split_frontmatter(read_text(p))[0]
                except (OSError, UnicodeDecodeError):
                    meta = None
                out[f"{d}/{p.relative_to(folder).as_posix()}"] = meta if isinstance(meta, dict) else {}
    return out


def attach_specs(cards: list, places: list, cfg: Config, prefix: str) -> None:
    """Spec "A card": a card's specs are its Spec: field plus every spec whose backlog:
    lists it; a spec's plans are those whose spec: names it. Read from the worktrees'
    files (not branch tips); for one path, the card's own place wins, then place 0, then
    the first worktree that has it."""
    metas = {n: _frontmatters(s.path / prefix, cfg) for n, (s, _) in enumerate(places) if s.is_worktree}

    def lookup(rel, place):
        for n in (place, 0, *metas):
            if rel in metas.get(n, {}):
                return metas[n][rel]
        return None

    rels = sorted({r for m in metas.values() for r in m})
    specs = [r for r in rels if r.startswith(cfg.specs + "/")]
    plans = [r for r in rels if r.startswith(cfg.plans + "/")]
    for card in cards:
        wanted = [docs_ref(card.spec)] if card.spec else []
        wanted += [r for r in specs
                   if any(id_key(str(b)) == card.key for b in as_list((lookup(r, card.place) or {}).get("backlog")))]
        for rel in dict.fromkeys(wanted):
            meta = lookup(rel, card.place)
            if meta is None:
                card.specs.append(SpecLink(rel, _meta_title({}, rel), "missing", []))
                continue
            linked = []
            for p in plans:
                pm = lookup(p, card.place) or {}
                if pm.get("spec") and docs_ref(pm["spec"]) == rel:
                    linked.append((p, _meta_title(pm, p), str(pm.get("status", "?"))))
            card.specs.append(SpecLink(rel, _meta_title(meta, rel), str(meta.get("status", "?")), linked))


BOARD_CSS = """
main.board{max-width:none}
main.board button{font:inherit;padding:0 .6rem;border:1px solid var(--line);border-radius:4px;background:var(--bg);color:var(--fg);cursor:pointer}
main.board button.tab[aria-pressed="true"]{background:var(--line);font-weight:600}
.tabs{margin:.75rem 0 0}
.columns{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem;align-items:start}
.columns.gates{grid-template-columns:repeat(4,minmax(0,1fr))}
.col h2{margin-top:1rem;font-size:1.1rem}
.col .count,.tab .count{color:var(--muted);font-weight:400}
details.card{border:1px solid var(--line);border-radius:6px;padding:.4rem .6rem;margin:.5rem 0}
details.card summary{cursor:pointer}
details.card .body{font-size:.9rem;border-top:1px solid var(--line);margin-top:.4rem}
.card .tag{display:inline-block;font-size:.75rem;color:var(--muted);margin-left:.4rem}
.card .badge{font-size:.75rem;margin-left:.4rem}
.badge.v-pass{background:#d9f0dc;color:#1d4d24}
.badge.v-fail{background:#f6dcd6;color:#6b1f12}
.badge.v-unclear{background:#f3ecd6;color:#5a4712}
.board .warn{color:#a3361b}
details.card.dropped{opacity:.6}
details.card.dropped summary{text-decoration:line-through}
.filters{margin:.4rem 0 0;font-size:.9rem}
.filters label{margin-right:1rem}
.card .tag.theme,.card .tag.release{border:1px solid var(--line);border-radius:999px;padding:0 .4rem}
@media (max-width:48rem){.columns,.columns.gates{grid-template-columns:1fr}}
""".strip()

# Keeps the chosen tab, open cards, scroll position and the pause across reloads
# (sessionStorage works from file://), switches tabs on links to a card in the other view,
# shows the board's age, and reloads every data-refresh seconds.
BOARD_JS = """
(function(){
  var KEY="pmdocs-board", s={};
  try{s=JSON.parse(sessionStorage.getItem(KEY)||"{}")}catch(e){}
  var tab=s.tab||"work", paused=!!s.paused, btn=document.getElementById("pause");
  function show(t){
    if(!document.getElementById("view-"+t))t="work";
    tab=t;
    [].forEach.call(document.querySelectorAll("section.view"),function(v){v.hidden=v.id!=="view-"+t});
    [].forEach.call(document.querySelectorAll("button.tab"),function(b){b.setAttribute("aria-pressed",String(b.getAttribute("data-tab")===t))});
  }
  function save(){try{sessionStorage.setItem(KEY,JSON.stringify({
    open:[].map.call(document.querySelectorAll("details.card[open]"),function(d){return d.id}),
    y:window.scrollY,paused:paused,tab:tab,theme:ft?ft.value:"",release:fr?fr.value:""}))}catch(e){}}
  show(tab);
  (s.open||[]).forEach(function(id){var d=document.getElementById(id);if(d)d.open=true});
  if(s.y)window.scrollTo(0,s.y);
  var tb=document.getElementById("tabs");if(tb)tb.hidden=false;
  [].forEach.call(document.querySelectorAll("button.tab"),function(b){b.onclick=function(){show(b.getAttribute("data-tab"));save()}});
  document.addEventListener("click",function(e){
    if(e.ctrlKey||e.metaKey||e.shiftKey||e.button)return;
    var a=e.target.closest?e.target.closest("a[href^='#']"):null;if(!a)return;
    var d=document.getElementById(decodeURIComponent(a.getAttribute("href").slice(1)));
    var v=d&&d.closest("section.view");if(!v)return;
    e.preventDefault();show(v.id.slice(5));d.open=true;d.scrollIntoView();save()});
  var ft=document.getElementById("f-theme"), fr=document.getElementById("f-release"), fl=document.getElementById("filters");
  function filt(){
    var t=ft?ft.value:"", r=fr?fr.value:"", shown={};
    [].forEach.call(document.querySelectorAll("details.card[data-key]"),function(d){
      var ok=(!t||d.getAttribute("data-theme")===t)&&(!r||d.getAttribute("data-release")===r);
      d.hidden=!ok;if(ok)shown[d.getAttribute("data-key")]=1});
    [].forEach.call(document.querySelectorAll("details.gate[data-for]"),function(g){
      var f=g.getAttribute("data-for").split(" ").filter(Boolean);
      g.hidden=!!(t||r)&&f.length>0&&!f.some(function(k){return shown[k]})});
  }
  if(fl){fl.hidden=false;
    if(ft){ft.value=s.theme||"";ft.onchange=function(){filt();save()}}
    if(fr){fr.value=s.release||"";fr.onchange=function(){filt();save()}}
    filt()}
  function label(){btn.textContent=paused?"Resume":"Pause"}
  btn.onclick=function(){paused=!paused;label();save()};label();
  var built=Date.parse(document.body.getAttribute("data-built")), age=document.getElementById("age");
  function tick(){var m=Math.round((Date.now()-built)/60000);age.textContent=m<1?"just now":m+" min ago"}
  tick();setInterval(tick,5000);
  setInterval(function(){if(!paused){save();location.reload()}},Number(document.body.getAttribute("data-refresh"))*1000);
  window.addEventListener("pagehide",save);
})();
""".strip()

BOARD_PAGE = Template("""<!doctype html>
<!-- GENERATED by scripts/pmdocs.py — the board, local to this clone and never committed; do not edit by hand -->
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Board — $title</title>
<style>$css</style>
</head>
<body data-built="$built" data-refresh="$refresh">
<main class="board">
<h1>Board</h1>
<p class="meta"><a href="index.html">$title</a> · built <time datetime="$built">$time</time> (<span id="age">just now</span>) from $count place(s): $read · <button id="pause" type="button">Pause</button></p>
<p class="meta">This board is local to this clone and never committed; it reloads every $refresh s. It only reads: to move a card, edit docs/backlog.md or docs/gates.md. <a href="roadmap.html">Roadmap</a>$gates_link</p>
$skipped$conflicts
$tabs
$views
</main>
<script>$js</script>
</body>
</html>
""")


def _site_href(rel: str) -> str:
    """A doc-root-relative docs page -> its href from docs/site/board.html."""
    return quote(posixpath.relpath(site_path(rel), SITE_DIR), safe="/")


def _asked_ago(asked, built: datetime):
    """'asked 8 days ago' from an Asked: date, or None when it isn't one."""
    try:
        days = (built.date() - date.fromisoformat(asked)).days
    except (TypeError, ValueError):
        return None
    return "asked today" if days <= 0 else f"asked {days} day{'s' if days != 1 else ''} ago"


def render_board(board: Board, model: Model, built: datetime) -> str:
    """The board page (spec "A card", "The page"; B15's "A gate card", "The tabs"):
    self-contained, read-only."""
    esc, seen = html.escape, {}
    levels = bool(board.themes or board.releases)   # B18: tags and filters only when used

    def dom_id(prefix, ident, key):
        seen[(prefix, key)] = seen.get((prefix, key), 0) + 1
        n = seen[(prefix, key)]
        return f"{prefix}-{ident}" + (f"-{n}" if n > 1 else "")

    work_dom = {id(c): dom_id("card", c.id, c.key) for col in board.columns.values() for c in col}
    gate_dom = {id(g): dom_id("gate", g.id, g.key) for col in board.gates.values() for g in col}
    work_at, gate_at = {}, {}
    for col in board.columns.values():
        for c in col:
            work_at.setdefault(c.key, work_dom[id(c)])
    for col in board.gates.values():
        for g in col:
            gate_at.setdefault(g.key, gate_dom[id(g)])

    def badge(status):
        return f'<span class="badge s-{esc(status)}">{esc(status)}</span>'

    def item_ref(ref):
        target = work_at.get(id_key(ref))
        return f'<a href="#{esc(target)}">{esc(ref)}</a>' if target else esc(ref)

    def card_html(c):
        tags = []
        if c.owners:
            tags.append(f'<span class="tag">owner: {esc(", ".join(c.owners))}</span>')
        if len(c.owners) > 1:
            tags.append('<span class="tag warn">claimed twice</span>')
        if c.gate:
            question = f": {esc(c.gate_title)}" if c.gate_title else ""
            target = gate_at.get(id_key(c.gate))
            if target:
                href = f"#{target}"
            else:
                page_rel = GATES_ARCHIVE_REL if c.gate_archived else GATES_REL
                href = _site_href(page_rel) + (f"#{slugify(f'{c.gate}. {c.gate_title}')}" if c.gate_title else "")
            tags.append(f'<a class="tag" href="{esc(href)}">blocked on {esc(c.gate)}{question}</a>')
        elif c.status == "blocked":
            tags.append('<span class="tag">blocked</span>')
        if c.where:
            state = "new" if c.new and c.status == "open" else c.status
            tags.append(f'<span class="tag">{esc(state)} in {esc(c.where)}</span>')
        if c.conflict:
            tags.append('<span class="tag warn">ID used for different items</span>')
        stage = design_stage([sp.status for sp in c.specs], [st for sp in c.specs for _, _, st in sp.plans]) \
            if c.status in OPEN_STATUSES else None
        if stage:  # B20
            tags.append(f'<span class="tag stage">{esc(stage)}</span>')
        th, rl = id_key(c.theme or ""), id_key(c.release or "")
        if th in board.themes:
            tags.append(f'<span class="tag theme">{esc(board.themes[th])}</span>')
        if rl in board.releases:
            tags.append(f'<span class="tag release">{esc(board.releases[rl])}</span>')
        data = (f' data-key="{esc(c.key)}" data-theme="{esc(th if th in board.themes else "none")}"'
                f' data-release="{esc(rl if rl in board.releases else "none")}"') if levels else ""
        src = ARCHIVE_REL if c.archived else BACKLOG_REL
        prose = render_body(make_page(src, c.prose), model)[0] if c.prose.strip() else ""
        where_page = "archive" if c.archived else "backlog"
        item_link = (f'<p class="meta"><a href="{_site_href(src)}#{esc(slugify(f"{c.id}. {c.title}"))}">'
                     f"{esc(c.id)} on the {where_page} page</a></p>")
        specs = []
        for sp in c.specs:
            plans = "".join(f'<li>plan: <a href="{_site_href(p)}">{esc(t)}</a> {badge(st)}</li>'
                            for p, t, st in sp.plans)
            specs.append(f'<li>spec: <a href="{_site_href(sp.rel)}">{esc(sp.title)}</a> {badge(sp.status)}'
                         + (f"<ul>{plans}</ul>" if plans else "") + "</li>")
        spec_list = f'<ul class="specs">{"".join(specs)}</ul>' if specs else ""
        cls = "card dropped" if c.status == "dropped" else "card"
        return (f'<details class="{cls}" id="{esc(work_dom[id(c)])}"{data}><summary><b>{esc(c.id)}</b> {esc(c.title)}'
                f'{"".join(tags)}</summary><div class="body">{prose}{item_link}{spec_list}</div></details>')

    def gate_html(g):
        tags = []
        for m in re.finditer(r"\bB\d+\b", g.for_ or ""):
            target = work_at.get(id_key(m.group(0)))
            tags.append(f'<a class="tag" href="#{esc(target)}">for {esc(m.group(0))}</a>' if target
                        else f'<span class="tag">for {esc(m.group(0))}</span>')
        if g.for_ and not re.search(r"\bB\d+\b", g.for_):  # B19: "For: the release" still shows
            tags.append(f'<span class="tag">for {esc(g.for_)}</span>')
        ago = _asked_ago(g.asked, built)
        if ago:
            tags.append(f'<span class="tag">{ago}</span>')
        word = ("dropped" if g.status == "dropped" else g.verdict or "?") if g.column == "answered" else g.verdict
        if word:
            cls = "s-dropped" if word == "dropped" else (f"v-{word}" if word in VERDICT_WORDS else "")
            tags.append(f'<span class="badge {cls}">{esc(word)}</span>')
        tags += [f'<span class="tag">needs {esc(n)}</span>' for n in g.needs_gates]
        if g.where:
            state = ("new" if g.new and g.status == "waiting"
                     else {"partly": "partly checked", "answered": g.status}.get(g.column, "waiting"))
            tags.append(f'<span class="tag">{esc(state)} in {esc(g.where)}</span>')
        if g.conflict:
            tags.append('<span class="tag warn">ID used for different gates</span>')
        src = GATES_ARCHIVE_REL if g.archived else GATES_REL
        needs = f'<p class="meta">Needs: {esc(g.needs)}</p>' if g.needs else ""
        prose = render_body(make_page(src, g.prose), model)[0] if g.prose.strip() else ""
        blocks = (f'<p class="meta">Blocks: {", ".join(item_ref(b) for b in g.blocking)}</p>'
                  if g.blocking else "")
        page_name = "gates archive" if g.archived else "gates"
        link = (f'<p class="meta"><a href="{_site_href(src)}#{esc(slugify(f"{g.id}. {g.title}"))}">'
                f"{esc(g.id)} on the {page_name} page</a></p>")
        cls = "card gate dropped" if g.status == "dropped" else "card gate"
        fors = " ".join(dict.fromkeys(id_key(m) for m in re.findall(r"\bB\d+\b", g.for_ or "")))
        data = f' data-for="{esc(fors)}"' if levels else ""
        return (f'<details class="{cls}" id="{esc(gate_dom[id(g)])}"{data}><summary><b>{esc(g.id)}</b> {esc(g.title)}'
                f'{"".join(tags)}</summary><div class="body">{needs}{prose}{blocks}{link}</div></details>')

    def column(name, cards, render, more):
        body = "".join(render(c) for c in cards) or '<p class="meta">Nothing here.</p>'
        return f'<section class="col"><h2>{name} <span class="count">{len(cards)}</span></h2>{body}{more}</section>'

    work = []
    for key, name in (("planned", "Planned"), ("in-progress", "In progress"), ("completed", "Completed")):
        more = (f'<p class="meta"><a href="{_site_href(ARCHIVE_REL)}">{board.more_completed} more in the archive</a></p>'
                if key == "completed" and board.more_completed else "")
        work.append(column(name, board.columns[key], card_html, more))
    gates = []
    for key, name in GATE_COLUMNS:
        more = (f'<p class="meta"><a href="{_site_href(GATES_ARCHIVE_REL)}">{board.more_answered} more in the archive</a></p>'
                if key == "answered" and board.more_answered else "")
        gates.append(column(name, board.gates.get(key, []), gate_html, more))
    waiting = sum(len(board.gates.get(k, [])) for k in ("not-ready", "ready", "partly"))
    tabs = ('<p class="tabs" id="tabs" hidden><button type="button" class="tab" data-tab="work">Work</button> '
            f'<button type="button" class="tab" data-tab="gates">Gates <span class="count">{waiting}</span></button></p>')

    def select(name, label, records):
        opts = "".join(f'<option value="{esc(k)}">{esc(t)}</option>' for k, t in records.items())
        return (f'<label>{label} <select id="f-{name}"><option value="">All</option>'
                f'<option value="none">None</option>{opts}</select></label>')

    if levels:
        parts = ([select("theme", "Theme", board.themes)] if board.themes else []) + (
            [select("release", "Release", board.releases)] if board.releases else [])
        tabs += f'\n<p class="filters" id="filters" hidden>{" ".join(parts)}</p>'
    views = (f'<section class="view" id="view-work"><div class="columns">{"".join(work)}</div></section>\n'
             f'<section class="view" id="view-gates"><div class="columns gates">{"".join(gates)}</div></section>')
    skipped = f'<p class="warn">Left out: {esc("; ".join(board.skipped))}</p>\n' if board.skipped else ""
    conflicts = ('<p class="warn">Conflicts:</p><ul class="warn">'
                 + "".join(f"<li>{esc(x)}</li>" for x in board.conflicts) + "</ul>\n") if board.conflicts else ""
    iso = built.isoformat(timespec="seconds")
    return BOARD_PAGE.substitute(
        title=esc(model.cfg.title), css=CSS + "\n" + BOARD_CSS, built=esc(iso), time=built.strftime("%H:%M"),
        refresh=model.cfg.board.refresh, count=len(board.read), read=esc(", ".join(board.read)),
        skipped=skipped, conflicts=conflicts, tabs=tabs, views=views, js=BOARD_JS,
        gates_link=f' · <a href="{_site_href(GATES_REL)}">Gates</a>' if GATES_REL in model.pages else "")


def _exclude_locally(root: Path, prefix: str) -> None:
    """Ignore the board in every worktree through the clone's info/exclude, which also
    covers checkouts whose docs/site/.gitignore predates the board."""
    path = common_dir(root) / "info" / "exclude"
    lines = [f"/{prefix}{SITE_DIR}/{BOARD_FILE}", f"/{prefix}{SITE_DIR}/.board-*.tmp"]
    text = read_text(path) if path.is_file() else ""
    missing = [line for line in lines if line not in text.split("\n")]
    if missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(("" if not text or text.endswith("\n") else "\n") + "\n".join(missing) + "\n")


def _board_on(base: Path) -> bool:
    """Whether the doc root at `base` (in some worktree) has the board on in its own config.
    Its build keeps board.html only then; an older pmdocs there would delete it and then
    fail to stage the missing path."""
    try:
        raw = tomllib.loads(read_text(base / CONFIG_REL)).get("board", {})
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return False
    return parse_board(raw)[0].enabled


def write_board(root: Path) -> tuple:
    """Build the board once and write it into docs/site/ of every worktree whose site
    exists, each through a unique temp file and os.replace, so a reload never sees half a
    page. Returns (paths written, failures as 'path: error')."""
    cfg = load_config(root)
    if not cfg.board.enabled:
        raise PmdocsError(f"the board is off; set enabled = true under [board] in {CONFIG_REL}")
    need_git(root, "board")
    page = render_board(board_cards(root, cfg), load_model(cfg), datetime.now().astimezone())
    prefix = repo_prefix(root)
    _exclude_locally(root, prefix)
    written, failed = [], []
    for w in worktrees(root):
        site = w.path / prefix / SITE_DIR
        if not site.is_dir() or not _board_on(w.path / prefix):
            continue  # a worktree whose own tool or config doesn't know the board would delete it
        target = site / BOARD_FILE
        tmp = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=site,
                                             prefix=".board-", suffix=".tmp", delete=False) as f:
                tmp = f.name
                f.write(page)
            os.replace(tmp, target)
            written.append(target)
        except OSError as e:
            failed.append(f"{target}: {e}")
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    if not written and not failed:
        raise PmdocsError(f"no worktree has {prefix}{SITE_DIR}/ yet; run uv run scripts/pmdocs.py build first")
    return written, failed


def refresh_board(root: Path) -> None:
    """The hooks' entry point (spec "What rebuilds it"): rebuild the board if it is on.
    Never raises; a hook must not block or fail because of the board."""
    try:
        if load_config(root).board.enabled:
            write_board(root)
    except Exception:
        pass


def _board_source(cfg: Config, rel: str) -> bool:
    """An edit to this file can change the board."""
    return rel in (BACKLOG_REL, ARCHIVE_REL, GATES_REL, GATES_ARCHIVE_REL, THEMES_REL, RELEASES_REL) or (
        rel.endswith(".md") and rel.startswith((cfg.specs + "/", cfg.plans + "/")))


def cmd_board(args) -> int:
    root = default_root()
    written, failed = write_board(root)
    for p in written:
        print(f"pmdocs: board written to {p}")
    for msg in failed:
        print(f"pmdocs: board not written: {msg}", file=sys.stderr)
    here = root / SITE_DIR / BOARD_FILE
    if args.open:
        if here.is_file():
            webbrowser.open(here.resolve().as_uri())
        else:
            print(f"pmdocs: {here} was not written; run uv run scripts/pmdocs.py build here first", file=sys.stderr)
    return 0 if written else 2


# === renumber ===

REF_FIELDS = {"B": ("For",), "G": ("Gate", "For"), "D": ("Status",),     # field lines that cite an ID
              "T": ("Theme",), "R": ("Release",)}
REF_KEYS = {"B": ("backlog",), "G": ("gates",), "D": (), "T": (), "R": ()}  # frontmatter keys that do


def _sub_fields(line: str, fields, token: re.Pattern, new: str) -> str:
    parts = re.split(r"(\s+[·|]\s+)", line)
    for i, part in enumerate(parts):
        if ":" in part and part.split(":", 1)[0].strip() in fields:
            parts[i] = token.sub(new, part)
    return "".join(parts)


def renumber(cfg: Config, old: str, new: str | None = None):
    """Give record `old` a new ID; rewrite its heading, the field lines and frontmatter that
    cite it, and links to its anchor. Prose mentions are returned for review, not rewritten.
    Returns (new ID, changed files, mentions as 'file:line')."""
    model = load_model(cfg)
    key = id_key(old)
    kind = key[0]
    if kind not in REF_FIELDS:
        raise PmdocsError(f"{old} is not a B, D, G, T or R ID")
    records = model.records(kind)
    hits = [r for r in records if r.key == key]
    if not hits:
        raise PmdocsError(f"{old} does not exist")
    if len(hits) > 1:
        where = ", ".join(f"{h.file}:{h.start + 1}" for h in hits)
        try:
            merging = _merging(cfg.root)
        except (PmdocsError, OSError):  # not a git repository, or no git
            merging = False
        if merging:
            raise PmdocsError(f"{old} appears {len(hits)} times ({where}). A merge is in progress: abort "
                              f"it (git merge --abort) and renumber {old} on one branch before merging again.")
        raise PmdocsError(f"{old} appears {len(hits)} times ({where}): it was added on two branches. "
                          f"Renumber it on one of them before merging or rebasing again; if a merge or "
                          f"rebase just brought it in, undo that first with git reset --hard ORIG_HEAD.")
    new = new or allocate_ids(cfg, kind)[0]
    if any(r.key == id_key(new) for r in records):
        raise PmdocsError(f"{new} already exists")
    rec = hits[0]
    token = re.compile(rf"\b{kind}0*{rec.num}\b")
    old_anchor, new_anchor = slugify(f"{rec.id}. {rec.title}"), slugify(f"{new}. {rec.title}")
    meta_lines = {}
    for r in (rec for k in REF_FIELDS for rec in model.records(k)):
        if r.meta_line is not None:
            meta_lines.setdefault(r.file, set()).add(r.meta_line)
    changed, mentions, writes = [], [], []
    for rel, page in sorted(model.pages.items()):
        if rel in GENERATED:
            continue
        lines = page.text.split("\n")
        m = FM_RE.match(page.text)
        fm_last = page.text[:m.end()].rstrip("\n").count("\n") if m else 0
        done, fm_key = set(), None
        for i, line in enumerate(lines):
            new_line = line.replace("#" + old_anchor, "#" + new_anchor)
            if rel == rec.file and i == rec.start:
                new_line = new_line.replace(f"## {rec.id}.", f"## {new}.", 1)
                done.add(i)
            elif 0 < i < fm_last:
                km = re.match(r"^([A-Za-z_]+):", line)
                fm_key = km.group(1) if km else fm_key
                if fm_key in REF_KEYS[kind]:
                    new_line = token.sub(new, new_line)  # rewritten lines no longer hold the old token
            elif i in meta_lines.get(rel, ()):
                new_line = _sub_fields(new_line, REF_FIELDS[kind], token, new)  # leftovers are mentions
            if i not in done and token.search(new_line):
                mentions.append(f"{rel}:{i + 1}")
            lines[i] = new_line
        text = "\n".join(lines)
        if text != page.text:
            writes.append((rel, text))
            changed.append(rel)
    for rel, text in writes:  # every error is raised above: nothing is written until the plan is whole
        write_text(cfg.root / rel, text)
    return new, changed, mentions


def cmd_renumber(args) -> int:
    cfg = load_config(default_root())
    new, changed, mentions = renumber(cfg, args.id, args.to)
    print(f"pmdocs: {args.id} -> {new} in {', '.join(changed)}")
    if mentions:
        print(f"pmdocs: {args.id} is still mentioned in prose; check by hand:")
        for m in mentions:
            print(f"  {m}")
    return 0


# === hooks ===

BLOCK_EXIT = 10  # the git hook blocks only on this; 1 and 2 belong to uv/Python failures


def _git_dir(root: Path) -> Path:
    d = Path(git(root, "rev-parse", "--git-dir").strip())
    return d if d.is_absolute() else root / d


def _merging(root: Path) -> bool:
    return (_git_dir(root) / "MERGE_HEAD").exists()


def _replaying(root: Path) -> bool:
    """A rebase, cherry-pick or revert: many commits replayed; post-rewrite rebuilds after."""
    gd = _git_dir(root)
    return any((gd / m).exists() for m in ("CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"))


def repo_prefix(root: Path) -> str:
    """The doc root's path from the repository top, with a trailing slash ('' at the top)."""
    return git(root, "rev-parse", "--show-prefix").strip()


def export_index(root: Path, dest: Path, extra: list = (), nested=()) -> Path:
    """Write what the build reads — staged docs/ (minus the site), TODO.md and any
    [site] extra files, within this doc root's territory — exactly as they will be
    committed. Returns where the doc root landed: `checkout-index` writes every file at
    its repo-top path, so a doc root at apps/foo/ is exported to dest/apps/foo/."""
    files = [f for f in zsplit(git(root, "ls-files", "-z", "--", "docs", INBOX_REL))
             if not f.startswith(SITE_DIR + "/")]
    if extra:
        files += [f for f in zsplit(git(root, "ls-files", "-z"))
                  if not f.startswith("docs/") and any_match(f, extra)]
    files = [f for f in files if in_territory(f, nested)]
    if files:
        git(root, "checkout-index", f"--prefix={dest.as_posix()}/", "-z", "--stdin", input="\0".join(files))
    return dest / repo_prefix(root)


def _mirror(src: Path, dest: Path) -> list:
    """Make dest's generated files match src, leaving any other file alone.
    Returns the paths (relative to dest) that were written or deleted."""
    produced = {p.relative_to(src).as_posix(): p for p in src.rglob("*") if p.is_file()} if src.is_dir() else {}
    touched = []
    if dest.is_dir():
        for p in dest.rglob("*"):
            rel = p.relative_to(dest).as_posix()
            if (p.is_file() and rel not in produced and rel != BOARD_FILE
                    and (is_generated_file(p.name) or _generated_ignore(p))):
                p.unlink()
                touched.append(rel)
    for rel, p in sorted(produced.items()):
        target = dest / rel
        if not target.is_file() or target.read_bytes() != p.read_bytes():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, target)
        touched.append(rel)
    return touched


MERGE_DUPLICATE_HINT = (
    "pmdocs: an ID was added on both sides of this merge. Abort the merge (git merge --abort), "
    "run `uv run scripts/pmdocs.py renumber <ID>` on one branch, commit, and merge again.")
LANDED_DUPLICATE_HINT = (  # post-merge / post-rewrite: the merge or rebase is already done
    "pmdocs: an ID was added on both sides. Undo with `git reset --hard ORIG_HEAD`, run "
    "`uv run scripts/pmdocs.py renumber <ID>` on the branch that added it, commit, and merge "
    "or rebase again.")


def _export(root: Path, cfg: Config, tmpdir: str):
    """The index exported into tmpdir and loaded as a doc root, or None when the config
    isn't in the index yet."""
    tmp = export_index(root, Path(tmpdir), extra_patterns(cfg), cfg.nested)
    if not (tmp / CONFIG_REL).is_file():
        return None
    icfg = load_config(tmp, outside_root=root)
    icfg.nested = cfg.nested
    return icfg


def _stage_build(root: Path, icfg: Config) -> list:
    """Build icfg's site, mirror it and the roadmap into root, and stage exactly those
    paths (through stdin, so a large site cannot overflow the Windows command line)."""
    build(icfg)
    site_paths = [f"{SITE_DIR}/{rel}" for rel in _mirror(icfg.root / SITE_DIR, root / SITE_DIR)]
    shutil.copyfile(icfg.root / ROADMAP_REL, root / ROADMAP_REL)
    paths = [ROADMAP_REL]
    src, dst = icfg.root / CHANGELOG_REL, root / CHANGELOG_REL
    if src.is_file() and _generated(src):
        if dst.is_file() and not _generated(dst):   # hand-written and not yet staged: never ours
            print(f"pmdocs: {CHANGELOG_REL} is hand-written, but pmdocs generates it from {RELEASES_REL}; "
                  "move it (e.g. to docs/history.md) — left as it is", file=sys.stderr)
        else:
            shutil.copyfile(src, dst)
            paths.append(CHANGELOG_REL)
    elif not src.is_file() and dst.is_file() and _generated(dst):
        dst.unlink()
        if git(root, "ls-files", "--", CHANGELOG_REL).strip():
            paths.append(CHANGELOG_REL)   # stage the deletion of a tracked changelog
    git(root, "add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul",
        input="\0".join([*paths, *site_paths]))
    return site_paths


def _block(findings: list, merging: bool) -> bool:
    """Report; True (and say how to proceed) if anything blocks."""
    report(findings, sys.stderr)
    if not any(f.level == "ERROR" for f in findings):
        return False
    if merging and any(" duplicates " in f.msg for f in findings):
        print(MERGE_DUPLICATE_HINT, file=sys.stderr)
    print("pmdocs: commit blocked. Fix the errors above, or bypass once with "
          "PMDOCS_SKIP=1 (or git commit --no-verify).", file=sys.stderr)
    return True


def hook_pre_commit(root: Path, today: str | None = None) -> int:
    root = Path(root)
    if os.environ.get("PMDOCS_SKIP") == "1" or _replaying(root):
        return 0
    merging = _merging(root)
    cfg = load_config(root)
    findings = []
    if not merging:  # D15: a merge is checked and built, never fixed
        # Never stage a file the user hasn't fully staged: skip fixes on dirty or untracked files.
        blocked = frozenset(zsplit(git(root, "diff", "--name-only", "-z", "--relative"))) | frozenset(
            zsplit(git(root, "ls-files", "--others", "--exclude-standard", "-z")))
        findings, touched = apply_fixes(cfg, load_model(cfg), today or date.today().isoformat(), blocked)
        if touched:
            git(root, "add", "--", *sorted(set(touched)))
    with tempfile.TemporaryDirectory(prefix="pmdocs-") as tmpdir:
        icfg = _export(root, cfg, tmpdir)
        if icfg is None:
            print(f"pmdocs: {CONFIG_REL} is not in the index yet; skipping", file=sys.stderr)
            return 0
        model = load_model(icfg)
        findings += (doc_findings(model) + staleness(cfg, changed_files(root, True, cfg.nested))
                     + coverage(cfg) + inbox_findings(model))
        if _block(findings, merging):
            return BLOCK_EXIT
        _stage_build(root, icfg)
    refresh_board(root)
    return 0


def hook_pre_merge_commit(root: Path) -> int:
    """git's pre-merge-commit (an automatic merge): check the merged index, block on ERROR.
    Nothing is built: files staged here do not reach the merge commit (git 2.30), so
    post-merge rebuilds instead."""
    root = Path(root)
    if os.environ.get("PMDOCS_SKIP") == "1":
        return 0
    cfg = load_config(root)
    with tempfile.TemporaryDirectory(prefix="pmdocs-") as tmpdir:
        icfg = _export(root, cfg, tmpdir)
        if icfg is None:
            return 0
        errors = [f for f in doc_findings(load_model(icfg)) if f.level == "ERROR"]
        return BLOCK_EXIT if _block(errors, merging=True) else 0


def hook_rebuild(root: Path) -> int:
    """git's post-merge and post-rewrite: rebuild the site from the index and stage it, so
    the next commit carries it (spec rule 3). Never blocks; stages nothing else."""
    root = Path(root)
    if os.environ.get("PMDOCS_SKIP") == "1":
        return 0
    cfg = load_config(root)
    with tempfile.TemporaryDirectory(prefix="pmdocs-") as tmpdir:
        icfg = _export(root, cfg, tmpdir)
        if icfg is None:
            return 0
        # a rebase, a fast-forward or a --no-verify merge is never checked before it lands:
        # say what it brought in, worded for after the fact
        errors = [f for f in doc_findings(load_model(icfg)) if f.level == "ERROR"]
        _stage_build(root, icfg)
    refresh_board(root)
    label = _project_label(root, cfg)
    if git(root, "diff", "--cached", "--name-only", "--", ROADMAP_REL, CHANGELOG_REL, SITE_DIR).strip():
        print(f"pmdocs{label}: rebuilt the site after the merge; "
              "it goes into your next commit", file=sys.stderr)
    if errors:
        report(errors, sys.stderr)
        if any(" duplicates " in f.msg for f in errors):
            print(LANDED_DUPLICATE_HINT, file=sys.stderr)
        print(f"pmdocs{label}: the docs have errors (above); your next commit is blocked "
              "until they are fixed", file=sys.stderr)
    return 0


def hook_post_checkout(root: Path) -> int:
    """git's post-checkout (a branch switch, or `git worktree add`): what this worktree
    claims may have changed, so rebuild the board. Never blocks."""
    refresh_board(Path(root))
    return 0


GIT_HOOK_EVENTS = {"pre-commit": hook_pre_commit, "pre-merge-commit": hook_pre_merge_commit,
                   "post-merge": hook_rebuild, "post-rewrite": hook_rebuild,
                   "post-checkout": hook_post_checkout}


def cmd_hook(args) -> int:
    git_hook = GIT_HOOK_EVENTS.get(args.event)
    if git_hook:
        try:
            return git_hook(default_root())
        except Exception:
            traceback.print_exc()
            print("pmdocs: hook failed; commit allowed", file=sys.stderr)
            return 2
    handler = globals().get("hook_" + args.event.replace("-", "_"))
    out = handler(sys.stdin.read(), Path.cwd()) if handler else ""
    if out:
        print(out)
    return 0

def hook_post_edit(stdin_text: str, cwd: Path) -> str:
    """Claude Code PostToolUse: tell the agent which pages cover the file it just edited."""
    try:
        data = json.loads(stdin_text)
        file_path = (data.get("tool_input") or {}).get("file_path")
        if not file_path:
            return ""
        base = Path(data.get("cwd") or cwd)
        root = own_root() or find_root(base)
        p = Path(file_path)
        p = p if p.is_absolute() else base / p
        rel = norm(os.path.relpath(p.resolve(), root.resolve()))
        cfg = load_config(root)
        if rel.startswith("../") or not in_territory(rel, cfg.nested):
            return ""  # another doc root's file: its own hook entry speaks for it
        if cfg.board.enabled and _board_source(cfg, rel):
            refresh_board(root)
        pages = pages_for(cfg, rel)
        if not pages:
            return ""
        msg = (f"{rel} is documented in {', '.join(pages)}. "
               "If this edit changes behavior, update those pages in the same change.")
        return json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}})
    except Exception:
        return ""


def hook_stop(stdin_text: str, cwd: Path) -> str:
    """Claude Code Stop: the status line (when `[status] line` is on), stale pages, waiting
    gates and untriaged inbox items. Never blocks."""
    try:
        data = json.loads(stdin_text) if stdin_text.strip() else {}
        root = own_root() or find_root(Path(data.get("cwd") or cwd))
        cfg = load_config(root)
        label = _project_label(root, cfg)
        stale = [f"{f.where} -> {', '.join(pages_for(cfg, f.where))}"
                 for f in staleness(cfg, changed_files(root, False, cfg.nested))]
        stale_text = "docs may be stale: " + "; ".join(dict.fromkeys(stale)) if stale else ""
        n = inbox_count(root)
        waiting = len(waiting_gates(root))
        status = ""
        if cfg.status.line:
            try:
                status = status_line(root)
            except Exception:
                status = ""  # the line is extra: the hook's other parts still go out
        parts = [p for p in (status, stale_text,
                             f"{waiting} gate(s) waiting on you (docs/gates.md)" if waiting else "",
                             f"{n} inbox item(s) in TODO.md awaiting triage" if n else "") if p]
        if not parts:
            return ""
        # systemMessage is shown to the user. additionalContext re-invokes the agent, so it
        # carries only what the agent should act on (stale pages), and never on a turn that a
        # Stop hook already caused (stop_hook_active) — otherwise a persisting condition loops.
        out = {"systemMessage": f"pmdocs{label}: " + " | ".join(parts)}
        if stale_text and not data.get("stop_hook_active"):
            out["hookSpecificOutput"] = {"hookEventName": "Stop", "additionalContext": f"pmdocs{label}: " + stale_text}
        return json.dumps(out)
    except Exception:
        return ""


def _project_label(root: Path, cfg: Config) -> str:
    """' [title]' when the repository has several doc roots, so their notes can be told apart."""
    try:
        return f" [{cfg.title}]" if len(repo_doc_roots(root)) > 1 else ""
    except PmdocsError:
        return ""


def _items_in(root: Path, rel: str, head: re.Pattern) -> list:
    path = Path(root) / rel
    return parse_items(read_text(path), rel, head) if path.is_file() else []


def waiting_gates(root: Path) -> list:
    """Open gates still waiting on the user. Cheap (reads one file): hooks call it every turn."""
    return [g for g in _items_in(root, GATES_REL, GATE_HEAD) if g.status == "waiting"]


STATUS_TITLE_MAX = 50  # B27: a title in the status line is cut to this many characters


def _short(title: str) -> str:
    t = " ".join(title.split())
    return t if len(t) <= STATUS_TITLE_MAX else t[:STATUS_TITLE_MAX - 1].rstrip() + "…"


UNREADABLE = object()  # _ledger_or_none: the file exists but can't be read


def _ledger_or_none(root: Path, rel: str, head: re.Pattern):
    """A ledger's items; None when the file is missing, UNREADABLE when it can't be read.
    Either way, the parts of the status line built from it are left out."""
    try:
        return _items_in(root, rel, head) if (Path(root) / rel).is_file() else None
    except (OSError, ValueError):  # ValueError covers a file that isn't UTF-8
        return UNREADABLE


def status_line(root: Path) -> str:
    """B27: the claimed item (or the next one) and the current release's state, for the
    Stop hook and `now`. Reads three ledgers and asks git for the owner; "" when there is
    nothing to say."""
    backlog = _ledger_or_none(root, BACKLOG_REL, ITEM_HEAD)
    archive = _ledger_or_none(root, ARCHIVE_REL, ITEM_HEAD)
    releases = _ledger_or_none(root, RELEASES_REL, RELEASE_HEAD)
    current = None
    if UNREADABLE not in (backlog, archive) and releases not in (None, UNREADABLE):
        current = next((r for r in releases if r.status == "planned"), None)  # counts need both item ledgers
    if backlog is UNREADABLE:
        backlog = None
    archive = archive or []
    parts = []
    if backlog is not None:
        owner = default_owner(root)
        mine = [it for it in backlog if it.status in ACTIVE_STATUSES and it.fields.get("Owner") == owner]
        if mine:
            it = mine[0]
            state = "in progress" if it.status == "in-progress" else (
                f"blocked on {it.fields['Gate']}" if it.fields.get("Gate") else "blocked")
            more = f" +{len(mine) - 1} more" if len(mine) > 1 else ""
            parts.append(f"now {it.id} {_short(it.title)} ({state}){more}")
        else:
            free = [it for it in backlog if it.status == "open"]
            scheduled = [it for it in free if current and id_key(it.fields.get("Release", "")) == current.key]
            nxt = (scheduled or free or [None])[0]
            parts.append(f"next {nxt.id} {_short(nxt.title)}" if nxt else "backlog clear")
    if current is not None:
        items = [it for it in (backlog or []) + archive if id_key(it.fields.get("Release", "")) == current.key]
        done = sum(it.status == "done" for it in items)
        dropped = sum(it.status == "dropped" for it in items)
        name = f"{current.id} {current.title}"
        if not items:
            parts.append(f"{name}: nothing scheduled")
        elif all(it.status in CLOSED_STATUSES for it in items):
            counts = f"{done} done" + (f", {dropped} dropped" if dropped else "")
            parts.append(f"{name}: ready for release, {counts} (ship {current.id})")
        else:
            parts.append(f"{name}: {done} of {len(items)} done")
    return " · ".join(parts)


def hook_session_start(stdin_text: str, cwd: Path) -> str:
    """Claude Code SessionStart: tell the agent what is in flight — gates waiting on the user,
    backlog items in progress or blocked — so a new session starts current (D10)."""
    try:
        data = json.loads(stdin_text) if stdin_text.strip() else {}
        root = own_root() or find_root(Path(data.get("cwd") or cwd))
        lines = []
        gates = waiting_gates(root)
        if gates:
            lines.append("Waiting on the user (docs/gates.md):")
            for g in gates:
                needs = f"needs: {g.fields['Needs']}; " if g.fields.get("Needs") else ""
                lines.append(f"- {g.id} {g.title} ({needs}asked {g.fields.get('Asked', '?')})")
        active = [it for it in _items_in(root, BACKLOG_REL, ITEM_HEAD) if it.status in ("in-progress", "blocked")]
        if active:
            lines.append("In flight (docs/backlog.md):")
            for it in active:
                lines.append(f"- {it.id} {it.title} ({claim_text(it)})")
        try:
            lines += other_worktrees_note(root)
        except Exception:
            pass  # the workspace view is extra; the note must never fail because of it
        n = inbox_count(root)
        if n:
            lines.append(f"{n} inbox item(s) in TODO.md awaiting triage.")
        if not lines:
            return ""
        if gates:
            lines.append("When the user gives a verdict on a gate, record their words in that gate at "
                         "once (a dated `- YYYY-MM-DD — \"…\"` line) and reference the gate by ID elsewhere.")
        label = _project_label(root, load_config(root))
        msg = f"pmdocs{label} — project status at session start:\n" + "\n".join(lines)
        return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": msg}})
    except Exception:
        return ""


# === install-hooks ===

HOOKS_PATH = "scripts/hooks"
SETTINGS_REL = ".claude/settings.json"   # always the repository top's
# Claude Code event -> (matcher, `pmdocs hook` subcommand)
CLAUDE_HOOKS = {
    "PostToolUse": ("Edit|Write|MultiEdit", "post-edit"),
    "Stop": (None, "stop"),
    "SessionStart": (None, "session-start"),
}
OLD_TOOL_REF = '"$CLAUDE_PROJECT_DIR/scripts/pmdocs.py"'  # the command form before 0.4.0
DISPATCHER_MARKER = "this hook serves every doc root"     # text in the vendored pre-commit
MERGE_DRIVERS = {  # git config merge.<name>.{name,driver}; .gitattributes names them (D12, D13)
    "pmdocs-generated": ("pmdocs: keep ours; the site is rebuilt after the merge", "true"),
    # git runs this through `sh -c` after putting the temp files' paths in for %O %A %B and
    # the path's for %P. If the script is gone at merge time (another checkout, a removed doc
    # root), `sh <missing>` would exit 127 and git would keep ours alone: so the command falls
    # back to git's line merge itself.
    "pmdocs-ledger": ("pmdocs: merge backlog, gates and decisions per record",
                      'f={script}; if [ -f "$f" ]; then sh "$f" %O %A %B %P; '
                      'else echo "pmdocs: $f is missing; merging" %P "line by line" >&2; '
                      'git merge-file -L ours -L base -L theirs %A %O %B; fi'),
}


def ledger_script(hooks_path: str) -> str:
    """The merge-ledger script as the driver's shell names it: a relative hooks path is
    resolved from the repository top, as git resolves core.hooksPath; an absolute one is used as is."""
    safe = re.sub(r'([\\"$`])', r"\\\1", hooks_path).replace("%", "%%")  # sh "…" quoting; git's %%
    if PurePosixPath(hooks_path).is_absolute() or PureWindowsPath(hooks_path).is_absolute():
        return f'"{safe}/merge-ledger"'
    return f'"$(git rev-parse --show-toplevel)/{safe}/merge-ledger"'


def set_merge_drivers(root: Path, hooks_path: str) -> list:
    msgs = []
    top = repo_top(root)
    for name, (label, driver) in MERGE_DRIVERS.items():
        if name == "pmdocs-ledger" and not (top / hooks_path / "merge-ledger").is_file():
            # the driver would only ever take its line-merge fallback: leave git's own merge
            if git(root, "config", "--get", f"merge.{name}.driver", check=False).strip():
                git(root, "config", "--remove-section", f"merge.{name}", check=False)
            msgs.append(f"git merge driver {name} not configured: {hooks_path}/merge-ledger is missing, "
                        "so backlog, gates and decisions merge line by line until the doc root is updated")
            continue
        driver = driver.format(script=ledger_script(hooks_path))
        if git(root, "config", "--get", f"merge.{name}.driver", check=False).strip() != driver:
            git(root, "config", f"merge.{name}.driver", driver)
            git(root, "config", f"merge.{name}.name", label)
            msgs.append(f"git merge driver {name} configured")
    return msgs


def remove_merge_drivers(root: Path) -> list:
    msgs = []
    for name in MERGE_DRIVERS:
        if git(root, "config", "--get", f"merge.{name}.driver", check=False).strip():
            git(root, "config", "--remove-section", f"merge.{name}", check=False)
            msgs.append(f"git merge driver {name} removed")
    return msgs


def tool_ref(prefix: str) -> str:
    """How a Claude Code hook finds a doc root's tool: through git, so it works wherever
    Claude was launched in the repository (B09)."""
    return f'"$(git rev-parse --show-toplevel)/{prefix}scripts/pmdocs.py"'


def claude_command(prefix: str, sub: str) -> str:
    return f"uv run --quiet {tool_ref(prefix)} hook {sub}"


def _is_ours(command: str, prefix=None) -> bool:
    """A pmdocs hook entry — for this doc root's prefix if given, for any doc root if not."""
    if " hook " not in command:
        return False
    if prefix is None:
        return "scripts/pmdocs.py" in command
    return tool_ref(prefix) in command or (prefix == "" and OLD_TOOL_REF in command)


def repo_top(root: Path) -> Path:
    return Path(git(root, "rev-parse", "--show-toplevel").strip())


def repo_doc_roots(path: Path) -> list:
    """Every doc root in the repository, as repo-top-relative directories ('.' for the top)."""
    top = repo_top(path)
    files = zsplit(git(top, "ls-files", "-z", "--cached", "--others", "--exclude-standard"))
    roots = {"." if f == CONFIG_REL else f[:-len("/" + CONFIG_REL)]
             for f in files if f == CONFIG_REL or f.endswith("/" + CONFIG_REL)}
    return sorted(roots)


def _load_settings(root: Path) -> dict:
    path = root / SETTINGS_REL
    if not path.is_file():
        return {}
    text = read_text(path).strip()
    if not text:
        return {}  # an empty file (touch, a truncating editor) holds nothing to protect
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        # malformed JSON is a real settings file we must not overwrite
        raise PmdocsError(f"{SETTINGS_REL} is not valid JSON: {e}") from e


IGNORED_SETTINGS_WARNING = (
    f"WARNING: {SETTINGS_REL} is gitignored, so the Claude Code hooks are not shared with "
    f"other clones. To share it, ignore `.claude/*` (not `.claude/`) and add "
    f"`!{SETTINGS_REL}`: git cannot re-include a file whose parent directory is excluded.")


def settings_ignored(root: Path) -> bool:
    # Trust only the exit status of `check-ignore -q`. The -v output also prints a matching
    # *negation* pattern, so a re-included (tracked) path would look ignored.
    r = subprocess.run(["git", "check-ignore", "-q", "--", SETTINGS_REL], cwd=root,
                       capture_output=True, text=True)
    return r.returncode == 0


def _drop(hooks: dict, keep) -> bool:
    """Remove hook entries for which keep(command) is false; drop emptied groups/events."""
    changed = False
    for event in list(hooks):
        kept_groups = []
        for g in hooks[event]:
            kept = [h for h in g.get("hooks", []) if keep(h.get("command", ""))]
            changed |= len(kept) != len(g.get("hooks", []))
            if kept:
                kept_groups.append({**g, "hooks": kept})
        if kept_groups:
            hooks[event] = kept_groups
        else:
            del hooks[event]
    return changed


def merge_claude_settings(root: Path) -> bool:
    """Register this doc root's Claude Code hooks in the repository top's settings,
    replacing any older form of them (each doc root has its own set)."""
    top, prefix = repo_top(root), repo_prefix(root)
    data = _load_settings(top)
    hooks = data.setdefault("hooks", {})
    wanted = {claude_command(prefix, sub) for _, sub in CLAUDE_HOOKS.values()}
    changed = _drop(hooks, lambda c: not _is_ours(c, prefix) or c in wanted)
    for event, (matcher, sub) in CLAUDE_HOOKS.items():
        command = claude_command(prefix, sub)
        groups = hooks.setdefault(event, [])
        if any(h.get("command") == command for g in groups for h in g.get("hooks", [])):
            continue
        group = {"hooks": [{"type": "command", "command": command}]}
        if matcher:
            group = {"matcher": matcher, **group}
        groups.append(group)
        changed = True
    if changed:
        write_text(top / SETTINGS_REL, json.dumps(data, indent=2) + "\n")
    return changed


def remove_claude_settings(root: Path) -> bool:
    top, prefix = repo_top(root), repo_prefix(root)
    data = _load_settings(top)
    hooks = data.get("hooks", {})
    changed = _drop(hooks, lambda c: not _is_ours(c, prefix))
    if "hooks" in data and not hooks:
        del data["hooks"]
    if changed:
        write_text(top / SETTINGS_REL, json.dumps(data, indent=2) + "\n")
    return changed


def _is_dispatcher(path: Path) -> bool:
    try:
        return DISPATCHER_MARKER in path.read_text(encoding="utf-8")
    except OSError:
        return False


def _is_old_pmdocs_hook(path: Path) -> bool:
    """A vendored pmdocs hook from before the 0.4 dispatcher."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    return "vendored from pm-framework" in text and DISPATCHER_MARKER not in text


def install_hooks(root: Path) -> list:
    msgs = []
    hook = root / HOOKS_PATH / "pre-commit"
    if not hook.is_file():
        raise PmdocsError(f"{HOOKS_PATH}/pre-commit is missing; vendor it from the project-docs skill first")
    top = repo_top(root)
    # git resolves a relative core.hooksPath from the repository top, so point at this
    # doc root's hooks by their repo-top path (B09).
    target = repo_prefix(root) + HOOKS_PATH
    current = norm(git(root, "config", "--get", "core.hooksPath", check=False).strip()).rstrip("/")
    if not _is_dispatcher(hook):
        msgs.append(f"WARNING: {HOOKS_PATH}/pre-commit predates the pmdocs 0.4 dispatcher; re-vendor it "
                    "from the project-docs skill (the update workflow)")
    missing = [n for n in GIT_HOOK_FILES[1:] if not (root / HOOKS_PATH / n).is_file()]
    if missing:
        msgs.append(f"WARNING: {HOOKS_PATH}/ lacks {', '.join(missing)}; re-vendor the hooks from the "
                    "project-docs skill (the update workflow), or merges go unchecked")
    if current and current != target:
        current_hook = top / current / "pre-commit"
        if _is_dispatcher(current_hook):
            msgs.append(f"core.hooksPath stays {current}: that pmdocs hook dispatches to every doc root, "
                        "including this one")
            lacking = [n for n in GIT_HOOK_FILES[1:] if not (top / current / n).is_file()]
            if lacking:
                owner = current[:-len(HOOKS_PATH)].rstrip("/") or "."
                msgs.append(f"WARNING: {current} lacks {', '.join(lacking)}: update the doc root at "
                            f"{owner} to pmdocs 0.5 or later so merges are checked in this repository")
        elif _is_old_pmdocs_hook(current_hook):
            owner = current[:-len(HOOKS_PATH)].rstrip("/") or "."
            raise PmdocsError(
                f"core.hooksPath points at {current}, a pmdocs hook from before 0.4 that checks only its "
                f"own doc root. Update the doc root at {owner} to pmdocs 0.4 or later first (the skill's "
                "update workflow), then re-run install-hooks here.")
        else:
            raise PmdocsError(
                f"core.hooksPath is already {current!r}. Either call this doc root's "
                f"`uv run {target[:-len(HOOKS_PATH)]}scripts/pmdocs.py hook pre-commit` from that pre-commit hook "
                f"(exit 10 means block the commit), or move those hooks into {target}/, unset "
                "core.hooksPath and re-run.")
    if not current:
        hooks_dir = Path(git(root, "rev-parse", "--git-path", "hooks").strip())
        hooks_dir = hooks_dir if hooks_dir.is_absolute() else root / hooks_dir
        active = sorted(p.name for p in hooks_dir.glob("*")
                        if p.is_file() and not p.name.endswith(".sample")) if hooks_dir.is_dir() else []
        if active:
            raise PmdocsError(
                f"{hooks_dir} has active hooks ({', '.join(active)}) that core.hooksPath would disable. "
                f"Move them into {target}/ (chaining pmdocs from pre-commit), then re-run.")
        git(root, "config", "core.hooksPath", target)
        msgs.append(f"core.hooksPath -> {target}")
    present = [f"{HOOKS_PATH}/{n}" for n in GIT_HOOK_FILES if (root / HOOKS_PATH / n).is_file()]
    if os.name != "nt":
        for rel in present:
            (root / rel).chmod((root / rel).stat().st_mode | 0o111)
    git(root, "add", "--", *present)
    git(root, "update-index", "--chmod=+x", "--", *present)
    msgs.append(f"{', '.join(present)} staged as executable")
    msgs += set_merge_drivers(root, current or target)
    if merge_claude_settings(root):
        msgs.append(f"Claude Code hooks added to {SETTINGS_REL} (repository top)")
    if settings_ignored(top):
        msgs.append(IGNORED_SETTINGS_WARNING)
    return msgs


def hooks_status(root: Path) -> list:
    top, prefix = repo_top(root), repo_prefix(root)
    current = norm(git(root, "config", "--get", "core.hooksPath", check=False).strip()).rstrip("/")
    staged = git(root, "ls-files", "-s", "--", f"{HOOKS_PATH}/pre-commit").split(" ")[0]
    hook_state = {"100755": "executable in git", "100644": "NOT executable in git", "": "not in git"}.get(staged, staged)
    ours = any(_is_ours(h.get("command", ""), prefix)
               for groups in _load_settings(top).get("hooks", {}).values()
               for g in groups for h in g.get("hooks", []))
    drivers = all(git(root, "config", "--get", f"merge.{n}.driver", check=False).strip() for n in MERGE_DRIVERS)
    drivers = drivers and (top / (current or prefix + HOOKS_PATH) / "merge-ledger").is_file()
    lines = [f"core.hooksPath: {current or '(unset)'}",
             f"{HOOKS_PATH}/pre-commit: {hook_state}",
             f"Claude Code hooks: {'installed' if ours else 'missing'}",
             f"merge drivers: {'configured' if drivers else 'missing'}",
             "pre-commit covers doc roots: " + ", ".join(repo_doc_roots(root))]
    if current and not (top / current / "pre-commit").is_file():
        lines.append(f"WARNING: core.hooksPath {current} has no pre-commit hook, so no doc root is checked")
    if settings_ignored(top):
        lines.append(IGNORED_SETTINGS_WARNING)
    return lines


def uninstall_hooks(root: Path) -> list:
    msgs = []
    current = norm(git(root, "config", "--get", "core.hooksPath", check=False).strip()).rstrip("/")
    if current == repo_prefix(root) + HOOKS_PATH:
        if len(repo_doc_roots(root)) > 1:
            msgs.append(f"core.hooksPath left at {current}: other doc roots in this repository use it")
        else:
            git(root, "config", "--unset", "core.hooksPath")
            msgs.append("core.hooksPath unset")
            msgs += remove_merge_drivers(root)
    if remove_claude_settings(root):
        msgs.append(f"Claude Code hooks removed from {SETTINGS_REL}")
    return msgs


def cmd_install_hooks(args) -> int:
    root = default_root()
    if args.status:
        lines = hooks_status(root)
    elif args.uninstall:
        lines = uninstall_hooks(root) or ["nothing to uninstall"]
    else:
        lines = install_hooks(root)
    for line in lines:
        print(line)
    return 0

# === cli ===

def cmd_version(args) -> int:
    print(f"pmdocs {VERSION}")
    return 0


def cmd_now(args) -> int:
    print(status_line(default_root()) or "nothing to show")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pmdocs", description="Docs and work-status tooling (pm-framework).")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("version", help="print the vendored version")
    b = sub.add_parser("build", help="render docs/site/ and docs/roadmap.md")
    b.add_argument("--check", action="store_true", help="write nothing; exit 1 if anything is stale")
    c = sub.add_parser("check", help="validate docs, drift and staleness")
    c.add_argument("--staged", action="store_true", help="staleness against the index instead of the working tree")
    c.add_argument("--fix", action="store_true", help="apply mechanical fixes")
    h = sub.add_parser("hook", help="entry points for the git and Claude Code hooks")
    h.add_argument("event", choices=["pre-commit", "pre-merge-commit", "post-merge", "post-rewrite", "post-checkout",
                                     "post-edit", "stop", "session-start"])
    i = sub.add_parser("install-hooks", help="point git at scripts/hooks and register Claude Code hooks")
    g = i.add_mutually_exclusive_group()
    g.add_argument("--status", action="store_true")
    g.add_argument("--uninstall", action="store_true")
    m = sub.add_parser("merge-ledger", help="git merge driver for backlog, gates and decisions")
    for name in ("base", "ours", "theirs", "path"):
        m.add_argument(name)
    r = sub.add_parser("renumber", help="give a backlog item, gate or decision a new ID")
    r.add_argument("id")
    r.add_argument("--to", help="the new ID (default: the next free one across the workspace)")
    n = sub.add_parser("next-id", help="allocate and reserve the next free ID(s) across all worktrees")
    n.add_argument("kind", choices=["B", "D", "G", "T", "R"])
    n.add_argument("--count", type=int, default=1)
    ni = sub.add_parser("new-item", help="add a backlog item with the next free ID; prints the ID")
    ni.add_argument("title")
    ni.add_argument("--theme", help="set Theme: to this theme (B18)")
    ni.add_argument("--release", help="set Release: to this release (B18)")
    cl = sub.add_parser("claim", help="mark a backlog item in progress with an Owner (not committed)")
    cl.add_argument("id")
    cl.add_argument("--owner", help="who has it (default: this worktree's branch)")
    cl.add_argument("--force", action="store_true", help="take over (or, with --release, give back) another's claim")
    cl.add_argument("--release", action="store_true",
                    help="give the claim back: back to open, Owner: removed, Released: <date> (<owner>) recorded")
    sh = sub.add_parser("ship", help="ship a planned release: checks, notes skeleton, then marks it shipped (B22)")
    sh.add_argument("id")
    sh.add_argument("--move-to", help="move the release's unfinished items to this planned release")
    st = sub.add_parser("status", help="claims, new items and waiting gates in every worktree and branch")
    st.add_argument("--theme", help="only items with this Theme: (B18)")
    st.add_argument("--release", help="only items with this Release: (B18)")
    sub.add_parser("now", help="print the status line: the claimed or next item and the release's state (B27)")
    bo = sub.add_parser("board", help="rebuild the live board in every worktree's site (when [board] is on)")
    bo.add_argument("--open", action="store_true", help="open this worktree's board in the browser")
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
        except Exception:
            pass  # not a reconfigurable stream (e.g. under pytest capture)
    args = build_parser().parse_args(argv)
    handler = globals().get("cmd_" + args.cmd.replace("-", "_"))
    if handler is None:
        print(f"pmdocs: '{args.cmd}' is not implemented", file=sys.stderr)
        return 2
    try:
        return handler(args)
    except PmdocsError as e:
        print(f"pmdocs: {e}", file=sys.stderr)
        return 2
    except Exception:
        traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(main())
