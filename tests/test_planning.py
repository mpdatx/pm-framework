"""Themes and releases (B18): planning levels above the backlog."""
import pmdocs
from helpers import REPO, commit_all, has, write
from test_model import backlog_text, model

THEMES = "---\ntitle: Themes\n---\n\n# Themes\n"
RELEASES = "---\ntitle: Releases\n---\n\n# Releases\n"


def theme(n, title, status="active", body="What it is for."):
    return f"\n## T{n:02d}. {title}\nStatus: {status} · Added: 2026-10-11\n\n{body}\n"


def release(n, version, status="planned", extra="", body="What it is for."):
    return f"\n## R{n:02d}. {version}\nStatus: {status} · Added: 2026-10-11{extra}\n\n{body}\n"


def it(n, title, status="open", extra=""):
    return f"## B{n:02d}. {title}\nStatus: {status} · Added: 2026-10-01{extra}"


def test_themes_and_releases_are_read_into_the_model(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board") + theme(2, "Doc roots", "done"))
    write(repo, "docs/releases.md", RELEASES + release(3, "0.9.0", extra=" · Target: 2026-10-20"))
    m = model(repo)
    assert [(t.id, t.title, t.status) for t in m.themes] == [("T01", "Board", "active"), ("T02", "Doc roots", "done")]
    r = m.release("R3")
    assert (r.title, r.status, r.fields["Target"]) == ("0.9.0", "planned", "2026-10-20")
    assert m.theme("T1").title == "Board" and m.records("R") == m.releases and m.records("T") == m.themes


def test_next_id_hands_out_theme_and_release_ids(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board") + theme(4, "Later"))
    write(repo, "docs/releases.md", RELEASES)
    commit_all(repo)
    assert pmdocs.next_ids(repo, "T") == ["T05"]
    assert pmdocs.next_ids(repo, "R", 2) == ["R01", "R02"]


def test_renumbering_a_theme_or_release_rewrites_the_items_that_cite_it(repo):
    write(repo, "docs/themes.md", THEMES + theme(2, "Board"))
    write(repo, "docs/releases.md", RELEASES + release(3, "0.9.0"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Theme: T02 · Release: R03"),
                                                it(2, "Two", extra=" · Theme: T2")))
    commit_all(repo)
    new, changed, _ = pmdocs.renumber(pmdocs.load_config(repo), "T02", "T07")
    assert new == "T07" and set(changed) == {"docs/themes.md", "docs/backlog.md"}
    text = (repo / "docs/backlog.md").read_text(encoding="utf-8")
    assert "Theme: T07 · Release: R03" in text and "Theme: T07\n" in text
    pmdocs.renumber(pmdocs.load_config(repo), "R03", "R04")
    assert "Release: R04" in (repo / "docs/backlog.md").read_text(encoding="utf-8")
    assert "## R04. 0.9.0" in (repo / "docs/releases.md").read_text(encoding="utf-8")


def test_two_worktrees_editing_different_records_merge_per_record():
    base = THEMES + theme(1, "Board")
    text, conflicted, _ = pmdocs.merge_ledger(base, base + theme(2, "Doc roots"), base + theme(3, "Planning"),
                                              "docs/themes.md")
    assert not conflicted and "## T02. Doc roots" in text and "## T03. Planning" in text
    base = RELEASES + release(1, "0.9.0")
    text, conflicted, _ = pmdocs.merge_ledger(base, base + release(2, "0.10.0"),
                                              RELEASES + release(1, "0.9.0", "shipped", " · Shipped: 2026-10-12"),
                                              "docs/releases.md")
    assert not conflicted and "## R02. 0.10.0" in text and "Shipped: 2026-10-12" in text


def test_the_two_pages_sit_after_the_roadmap_in_the_sidebar(repo):
    write(repo, "docs/themes.md", THEMES)
    write(repo, "docs/releases.md", RELEASES)
    pmdocs.build(pmdocs.load_config(repo))
    m = model(repo)
    rels = [rel for rel, _, _ in pmdocs.nav_groups(m)[0][1]]
    at = rels.index(pmdocs.ROADMAP_REL)
    assert rels[at + 1:at + 3] == ["docs/themes.md", "docs/releases.md"]
    assert not has(pmdocs.validate(m), "WARN", "no parent")


def test_new_item_sets_theme_and_release(repo):
    write(repo, "docs/backlog.md", backlog_text(it(1, "One")))
    write(repo, "docs/themes.md", THEMES + theme(2, "Board"))
    write(repo, "docs/releases.md", RELEASES + release(3, "0.9.0"))
    commit_all(repo)
    cfg = pmdocs.load_config(repo)
    ident = pmdocs.new_item(cfg, "Two", today="2026-10-11", theme="T2", release="R03")
    assert f"## {ident}. Two\nStatus: open · Added: 2026-10-11 · Theme: T02 · Release: R03\n" in (
        repo / "docs/backlog.md").read_text(encoding="utf-8")
    import pytest
    with pytest.raises(pmdocs.PmdocsError, match="T09 is not in docs/themes.md"):
        pmdocs.new_item(cfg, "Three", theme="T09")


def findings(repo, today="2026-10-25"):
    return pmdocs.validate(model(repo), today=today)


def test_a_field_needs_its_file_and_a_known_id(repo):
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Theme: T01 · Release: R01")))
    f = findings(repo)
    assert has(f, "ERROR", "B01 has Theme: T01, but docs/themes.md does not exist")
    assert has(f, "ERROR", "B01 has Release: R01, but docs/releases.md does not exist")
    write(repo, "docs/themes.md", THEMES + theme(2, "Board"))
    write(repo, "docs/releases.md", RELEASES + release(2, "0.9.0"))
    f = findings(repo)
    assert has(f, "ERROR", "B01 theme T01 does not exist") and has(f, "ERROR", "B01 release R01 does not exist")
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Theme: T2 · Release: R2")))  # no zero
    f = findings(repo)
    assert not [x for x in f if x.level == "ERROR"]


def test_statuses_dates_and_duplicates_are_checked(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board", "paused") + theme(1, "Again"))
    write(repo, "docs/releases.md", RELEASES + release(1, "0.9.0", "released") + release(2, "0.8.0", "shipped"))
    f = findings(repo)
    assert has(f, "ERROR", "T01 status 'paused' is not one of active, done, dropped")
    assert has(f, "ERROR", "T01 duplicates")
    assert has(f, "ERROR", "R01 status 'released' is not one of planned, shipped, dropped")
    assert has(f, "ERROR", "R02 is shipped and needs 'Shipped: YYYY-MM-DD'")


def test_closed_levels_with_unfinished_items_are_warned(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board", "done") + theme(2, "Empty"))
    write(repo, "docs/releases.md", RELEASES + release(1, "0.8.0", "shipped", " · Shipped: 2026-10-11")
          + release(2, "0.9.0", "dropped") + release(3, "0.10.0", extra=" · Target: 2026-10-20"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Theme: T01 · Release: R01"),
                                                it(2, "Two", extra=" · Release: R02")))
    write(repo, "docs/backlog-archive.md", backlog_text(
        it(3, "Three", "done", " · Theme: T01 · Release: R01 · Closed: 2026-10-10"), title="Backlog archive"))
    f = findings(repo)
    assert has(f, "WARN", "T01 is done but still has unfinished items: B01")
    assert has(f, "WARN", "R01 (0.8.0) is shipped but still has unfinished items: B01")
    assert has(f, "WARN", "B02 is scheduled for R02 (0.9.0), which was dropped")
    assert has(f, "INFO", "T02 has no items")
    assert has(f, "INFO", "R03 (0.10.0) is past its target 2026-10-20")
    assert not has(findings(repo, today="2026-10-19"), "INFO", "past its target")


SPEC_X = "docs/superpowers/specs/2026-09-01-x-design.md"
SPEC_Y = "docs/superpowers/specs/2026-09-05-y-design.md"


def planned(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board", body="The live board.") + theme(2, "Doc roots")
          + theme(3, "Old", "done"))
    write(repo, "docs/releases.md", RELEASES + release(1, "0.8.0", "shipped", " · Shipped: 2026-10-11")
          + release(2, "0.9.0", extra=" · Target: 2026-10-20") + release(3, "0.10.0"))
    write(repo, "docs/backlog.md", backlog_text(
        it(1, "One", extra=" · Theme: T01 · Release: R02"),
        it(2, "Two", "in-progress", " · Owner: a · Theme: T01 · Release: R02"),
        it(3, "Three", extra=" · Release: R02"),
        it(4, "Four", extra=" · Theme: T02"),
        it(5, "Five", "dropped", " · Theme: T01 · Release: R02")))
    write(repo, "docs/backlog-archive.md", backlog_text(
        it(6, "Six", "done", " · Theme: T01 · Release: R02 · Closed: 2026-10-10"),
        it(7, "Seven", "done", " · Release: R01 · Closed: 2026-10-09"), title="Backlog archive"))
    write(repo, "docs/gates.md", "---\ntitle: Waiting on you\n---\n\n# Waiting on you\n\n"
          "## G01. Ship it?\nStatus: waiting · Asked: 2026-10-10 · For: B01\n")
    write(repo, SPEC_X, "---\ntitle: X\nstatus: approved\ncreated: 2026-09-01\nbacklog: [B01]\n---\n\n# X\n")
    write(repo, SPEC_Y, "---\ntitle: Y\nstatus: draft\ncreated: 2026-09-05\n---\n\n# Y\n")
    return pmdocs.render_roadmap(model(repo))


def test_the_roadmap_leads_with_releases_grouped_by_theme(repo):
    text = planned(repo)
    block = text[text.index("### [0.9.0 (R02)]"):text.index("### [0.10.0 (R03)]")]
    assert block.startswith("### [0.9.0 (R02)](releases.md#r02-090) — target 2026-10-20 — 1 of 4 done")
    assert block.index("[Board (T01)](themes.md#t01-board):") < block.index("**B01**") < block.index("Unthemed:")
    assert block.index("Unthemed:") < block.index("**B03**")
    assert "- **B02** [Two](backlog.md#b02-two) — in-progress, owner: a" in block
    assert "- **B06** [Six](backlog-archive.md#b06-six) — done" in block
    assert "**B05**" not in block                                    # dropped
    assert "Waiting on you:\n\n- **G01** [Ship it?](gates.md#g01-ship-it)" in block
    assert "### [0.10.0 (R03)](releases.md#r03-0100) — no target — 0 of 0 done\n\nNothing scheduled yet." in text
    unscheduled = text[text.index("### Unscheduled"):text.index("### Shipped")]
    assert "[Doc roots (T02)](themes.md#t02-doc-roots):" in unscheduled and "**B04**" in unscheduled
    assert "- [0.8.0 (R01)](releases.md#r01-080) — shipped 2026-10-11 — 1 item" in text
    assert "## Initiatives" not in text and "### In progress" not in text
    assert "Closed items: 2 in [the archive](backlog-archive.md)." in text


def test_the_themes_section_shows_progress_open_items_and_specs(repo):
    text = planned(repo)
    themes = text[text.index("## Themes"):text.index("Closed items:")]
    assert "### [Board (T01)](themes.md#t01-board) — 1 of 3 done\n\nThe live board." in themes
    assert "- **B01** [One](backlog.md#b01-one) — open · spec approved · 0.9.0" in themes   # stage: B20
    assert "- [X](superpowers/specs/2026-09-01-x-design.md) — approved" in themes
    assert "- **B04** [Four](backlog.md#b04-four) — open · unscheduled" in themes
    unthemed = themes[themes.index("### Unthemed specs"):]
    assert "[Y](superpowers/specs/2026-09-05-y-design.md) — draft" in unthemed and "[X]" not in unthemed
    assert "- [Old (T03)](themes.md#t03-old) — 0 items" in themes
    assert text.index("## Releases") < text.index("## Themes")


def test_releases_only_keeps_the_specs_table(repo):
    write(repo, "docs/releases.md", RELEASES + release(1, "0.9.0"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Release: R01"), it(2, "Two")))
    text = pmdocs.render_roadmap(model(repo))
    assert "- **B01** [One](backlog.md#b01-one) — open" in text and "Unthemed:" not in text
    assert "### Unscheduled\n\n- **B02**" in text
    assert "## Initiatives" in text and "## Themes" not in text


def test_themes_only_lists_the_loose_open_work(repo):
    write(repo, "docs/themes.md", THEMES + theme(1, "Board"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Theme: T01"), it(2, "Two")))
    text = pmdocs.render_roadmap(model(repo))
    assert "### Open work\n\n- **B02** [Two](backlog.md#b02-two) — open" in text
    assert "## Releases" not in text and "- **B01** [One](backlog.md#b01-one) — open\n" in text


def test_empty_files_leave_the_roadmap_byte_for_byte_unchanged(repo):
    write(repo, "docs/backlog.md", backlog_text(it(1, "One"), it(2, "Two", "in-progress")))
    before = pmdocs.render_roadmap(model(repo))
    write(repo, "docs/themes.md", THEMES)
    write(repo, "docs/releases.md", RELEASES)
    assert pmdocs.render_roadmap(model(repo)) == before


def test_open_work_in_a_closed_release_is_still_on_the_roadmap(repo):
    # final review: an open item scheduled for a shipped or dropped release appeared nowhere
    write(repo, "docs/releases.md", RELEASES + release(1, "0.8.0", "shipped", " · Shipped: 2026-10-11")
          + release(2, "0.9.0", "dropped") + release(3, "0.10.0"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Release: R01"),
                                                it(2, "Two", extra=" · Release: R02"),
                                                it(3, "Three", extra=" · Release: R03")))
    text = pmdocs.render_roadmap(model(repo))
    unscheduled = text[text.index("### Unscheduled"):text.index("### Shipped")]
    assert "**B01**" in unscheduled and "**B02**" in unscheduled and "**B03**" not in unscheduled


def test_open_work_and_specs_in_closed_themes_are_still_on_the_roadmap(repo):
    # final review: items and specs of a done or dropped theme appeared nowhere
    write(repo, "docs/themes.md", THEMES + theme(1, "Board") + theme(2, "Old", "done") + theme(3, "Gone", "dropped"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Theme: T02"), it(2, "Two", extra=" · Theme: T03"),
                                                it(3, "Three", "done", " · Theme: T03")))
    write(repo, SPEC_X, "---\ntitle: X\nstatus: shipped\ncreated: 2026-09-01\nbacklog: [B01]\n---\n\n# X\n")
    write(repo, SPEC_Y, "---\ntitle: Y\nstatus: shipped\ncreated: 2026-09-05\nbacklog: [B03]\n---\n\n# Y\n")
    text = pmdocs.render_roadmap(model(repo))
    open_work = text[text.index("### Open work"):]
    assert "**B01**" in open_work and "**B02**" in open_work
    assert "- [Old (T02)](themes.md#t02-old) — 1 item; specs: [X](superpowers/specs/2026-09-01-x-design.md)" in text
    assert "[Y](superpowers/specs/2026-09-05-y-design.md)" in text[text.index("### Unthemed specs"):]


def test_the_releases_template_adds_no_warning():
    # final review: a fill marker made every updated project warn about a level it may never use
    assert "pmdocs:fill" not in (REPO / "skill/project-docs/assets/templates/releases.md").read_text(encoding="utf-8")


def test_releases_shipped_on_the_same_day_list_the_later_one_first(repo):
    # seen on pm-framework's own roadmap: 0.6.0 and 0.7.0 both shipped 2026-10-10
    write(repo, "docs/releases.md", RELEASES + release(1, "0.6.0", "shipped", " · Shipped: 2026-10-10")
          + release(2, "0.7.0", "shipped", " · Shipped: 2026-10-10"))
    text = pmdocs.render_roadmap(model(repo))
    assert text.index("[0.7.0 (R02)]") < text.index("[0.6.0 (R01)]")


def test_only_active_items_show_their_owner(repo):
    # seen on pm-framework's own roadmap: "B17 — done, owner: master"
    write(repo, "docs/releases.md", RELEASES + release(1, "0.9.0"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", "done", " · Owner: a · Release: R01"),
                                                it(2, "Two", "in-progress", " · Owner: b · Release: R01")))
    text = pmdocs.render_roadmap(model(repo))
    assert "- **B01** [One](backlog.md#b01-one) — done\n" in text
    assert "- **B02** [Two](backlog.md#b02-two) — in-progress, owner: b" in text


def test_the_merge_driver_covers_both_files():
    for path in (REPO / "skill/project-docs/assets/gitattributes", REPO / ".gitattributes"):
        attrs = path.read_text(encoding="utf-8")
        assert "docs/themes.md merge=pmdocs-ledger" in attrs and "docs/releases.md merge=pmdocs-ledger" in attrs


def test_planned_item_lines_show_the_design_stage(repo):
    write(repo, "docs/releases.md", RELEASES + release(1, "0.9.0"))
    write(repo, "docs/backlog.md", backlog_text(it(1, "One", extra=" · Release: R01"),
                                                it(2, "Two", "done", " · Release: R01")))
    write(repo, SPEC_X, "---\ntitle: X\nstatus: draft\ncreated: 2026-09-01\nbacklog: [B01, B02]\n---\n\n# X\n")
    text = pmdocs.render_roadmap(model(repo))
    assert "- **B01** [One](backlog.md#b01-one) — open · spec draft" in text
    assert "- **B02** [Two](backlog.md#b02-two) — done\n" in text            # no stage once closed
