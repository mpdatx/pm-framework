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


# --- Final review fixes ---

def test_the_commit_hook_never_overwrites_an_untracked_hand_written_changelog(repo):
    shipped_setup(repo)
    git(repo, "add", "-A")
    write(repo, "docs/changelog.md", "---\ntitle: Changelog\n---\n\n# Changelog\n\nMine.\n")
    pmdocs.hook_pre_commit(repo, today="2026-10-11")
    assert "Mine." in (repo / "docs/changelog.md").read_text(encoding="utf-8")
    assert "docs/changelog.md" not in git(repo, "diff", "--cached", "--name-only")


def test_ship_never_overwrites_a_notes_file_naming_another_release(repo):
    cfg = ship_setup(repo)
    write(repo, "docs/releases/0.10.0.md", notes("0.10.0", "0.10.0", status="draft", body="My prose.\n"))
    shipped, lines = pmdocs.ship(cfg, "R02", move_to="R03")
    assert not shipped and "docs/releases/0.10.0.md" in lines[-1] and "release: R02" in lines[-1]
    assert "My prose." in (repo / "docs/releases/0.10.0.md").read_text(encoding="utf-8")


def test_move_to_edits_each_item_in_its_own_file(repo):
    cfg = ship_setup(repo)
    write(repo, "docs/backlog-archive.md", archive_text(
        it(5, "New command", "done", " · Release: R02"),
        it(10, "Stray", "open", " · Release: R02")))
    before = (repo / "docs/backlog.md").read_text(encoding="utf-8").split("\n")
    pmdocs.ship(cfg, "R02", move_to="R03")
    after = (repo / "docs/backlog.md").read_text(encoding="utf-8").split("\n")
    changed = [b for b, a in zip(before, after) if b != a]
    assert changed == ["Status: in-progress · Added: 2026-10-01 · Owner: feat · Release: R02"]
    assert "## B10. Stray\nStatus: open · Added: 2026-10-01 · Release: R03" in (
        repo / "docs/backlog-archive.md").read_text(encoding="utf-8")
