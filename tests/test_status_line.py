"""B27: the status line — the claimed or next item and the current release's state."""
import json

import pytest

import pmdocs
from helpers import commit_all, has, run_cli, write
from test_drift import ARCH, MAPPED

CONFIG = '[site]\ntitle = "demo"\n'


def configure(repo, table):
    write(repo, "docs/pmdocs.toml", CONFIG + table)
    return pmdocs.load_config(repo)


def test_the_status_line_is_off_by_default(repo):
    cfg = pmdocs.load_config(repo)
    assert cfg.status == pmdocs.StatusConfig(False) and cfg.status_errors == []


def test_the_status_line_setting_is_read(repo):
    assert configure(repo, "\n[status]\nline = true\n").status.line is True


@pytest.mark.parametrize("text, msg", [
    (CONFIG + "\n[status]\nline = 'yes'\n", "[status] line must be true or false"),
    (CONFIG + "\n[status]\nline = true\ncolour = 1\n", "[status] has no setting 'colour'"),
    ("status = true\n" + CONFIG, "[status] must be a table"),  # top level, before [site]
])
def test_bad_status_settings_are_errors_and_leave_the_line_off(repo, text, msg):
    write(repo, "docs/pmdocs.toml", text)
    cfg = pmdocs.load_config(repo)
    assert cfg.status.line is False
    assert has(pmdocs.validate(pmdocs.load_model(cfg)), "ERROR", msg)


BACKLOG = "---\ntitle: Backlog\n---\n\n# Backlog\n\n"
ARCHIVE = "---\ntitle: Backlog archive\n---\n\n# Backlog archive\n\n"
RELEASES = "---\ntitle: Releases\n---\n\n# Releases\n\n"


def item(n, title, fields):
    return f"## B{n:02d}. {title}\nStatus: {fields} · Added: 2026-11-27\n\n"


def release(n, version, status):
    return f"## R{n:02d}. {version}\nStatus: {status} · Added: 2026-11-27\n\n"


def line(repo, backlog=None, archive=None, releases=None, commit=True):
    if backlog is not None:
        write(repo, "docs/backlog.md", BACKLOG + backlog)
    if archive is not None:
        write(repo, "docs/backlog-archive.md", ARCHIVE + archive)
    if releases is not None:
        write(repo, "docs/releases.md", RELEASES + releases)
    if commit:
        commit_all(repo)  # the branch, main, is this worktree's owner
    return pmdocs.status_line(repo)


def test_our_claim_is_now(repo):
    assert line(repo, item(1, "Old", "open") + item(2, "Mine", "in-progress · Owner: main")) \
        == "now B02 Mine (in progress)"


def test_our_blocked_claim_names_its_gate(repo):
    assert line(repo, item(2, "Mine", "blocked · Owner: main · Gate: G03")) == "now B02 Mine (blocked on G03)"


def test_our_blocked_claim_without_a_gate(repo):
    assert line(repo, item(2, "Mine", "blocked · Owner: main")) == "now B02 Mine (blocked)"


def test_two_claims_show_the_first_and_a_count(repo):
    assert line(repo, item(1, "A", "in-progress · Owner: main") + item(2, "B", "blocked · Owner: main")) \
        == "now B01 A (in progress) +1 more"


def test_next_comes_from_the_current_release_first(repo):
    # the current release is the first planned one, past a shipped one
    backlog = item(1, "Unscheduled", "open") + item(2, "Scheduled", "open · Release: R02")
    releases = release(1, "0.1.0", "shipped") + release(2, "0.2.0", "planned") + release(3, "0.3.0", "planned")
    assert line(repo, backlog, releases=releases) == "next B02 Scheduled · R02 0.2.0: 0 of 1 done"


def test_next_falls_back_to_the_backlog_when_the_release_has_nothing_open(repo):
    backlog = item(1, "A", "open") + item(2, "B", "done · Release: R01")
    assert line(repo, backlog, releases=release(1, "0.1.0", "planned")) \
        == "next B01 A · R01 0.1.0: ready for release, 1 done (ship R01)"


def test_another_owners_item_is_never_next(repo):
    assert line(repo, item(1, "Theirs", "in-progress · Owner: elsewhere") + item(2, "Free", "open")) \
        == "next B02 Free"


def test_an_ownerless_item_in_progress_is_neither_now_nor_next(repo):
    assert line(repo, item(1, "Old style", "in-progress") + item(2, "Free", "open")) == "next B02 Free"


def test_backlog_clear(repo):
    assert line(repo, item(1, "A", "done")) == "backlog clear"


def test_release_counts_include_archived_and_dropped_items(repo):
    archive = item(1, "Shipped", "done · Release: R01") + item(2, "Gone", "dropped · Release: R01")
    out = line(repo, item(3, "Left", "open · Release: R01"), archive, release(1, "0.1.0", "planned"))
    assert out == "next B03 Left · R01 0.1.0: 1 of 3 done"


def test_ready_for_release_counts_what_is_done(repo):
    archive = "".join(item(n, f"I{n}", "done · Release: R01") for n in range(1, 6))
    assert line(repo, "", archive, release(1, "0.1.0", "planned")) \
        == "backlog clear · R01 0.1.0: ready for release, 5 done (ship R01)"


def test_ready_for_release_counts_dropped_items_too(repo):
    archive = "".join(item(n, f"I{n}", "done · Release: R01") for n in range(1, 5))
    archive += item(5, "Gone", "dropped · Release: R01")
    assert line(repo, "", archive, release(1, "0.1.0", "planned")) \
        == "backlog clear · R01 0.1.0: ready for release, 4 done, 1 dropped (ship R01)"


def test_a_release_with_nothing_scheduled(repo):
    assert line(repo, item(1, "A", "open"), releases=release(1, "0.1.0", "planned")) \
        == "next B01 A · R01 0.1.0: nothing scheduled"


def test_no_planned_release_leaves_the_release_part_out(repo):
    assert line(repo, item(1, "A", "open · Release: R01"), releases=release(1, "0.1.0", "shipped")) == "next B01 A"


def test_no_releases_file_leaves_the_release_part_out(repo):
    assert line(repo, item(1, "A", "open")) == "next B01 A"


def test_nothing_at_all_is_empty(repo):
    assert line(repo) == ""


def test_a_long_title_is_cut_and_whitespace_collapsed(repo):
    assert line(repo, item(1, "a" * 60, "open")) == "next B01 " + "a" * 49 + "…"
    assert line(repo, item(1, "Two   spaces", "open")) == "next B01 Two spaces"


def test_release_ids_match_with_or_without_leading_zeros(repo):
    # Review Focus 2
    assert line(repo, item(1, "A", "done · Release: R8"), releases=release(8, "0.8.0", "planned")) \
        == "backlog clear · R08 0.8.0: ready for release, 1 done (ship R08)"


def test_an_unreadable_backlog_drops_the_item_and_release_parts(repo):
    # Review Focus 1: its open R01 item can't be counted, so the release part can't be trusted
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "backlog.md").write_bytes(
        (BACKLOG + item(1, "Café", "open · Release: R01")).encode("cp1252"))
    assert line(repo, archive=item(2, "B", "done · Release: R01"),
                releases=release(1, "0.1.0", "planned")) == ""


def test_an_unreadable_archive_drops_only_the_release_part(repo):
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "backlog-archive.md").write_bytes(
        (ARCHIVE + item(2, "Café", "done · Release: R01")).encode("cp1252"))
    assert line(repo, item(1, "A", "done · Release: R01"),
                releases=release(1, "0.1.0", "planned")) == "backlog clear"


def test_a_repository_without_commits_still_renders(repo):
    # Review Focus 3: an unborn branch; the owner falls back to the directory name
    assert line(repo, item(1, "A", "open"), commit=False) == "next B01 A"


def stop(repo, **payload):
    r = run_cli(repo, "hook", "stop", input=json.dumps({"cwd": str(repo), **payload}))
    assert r.returncode == 0
    return json.loads(r.stdout) if r.stdout else None


def test_the_stop_hook_shows_the_line_when_nothing_else_is_reported(repo):
    configure(repo, "\n[status]\nline = true\n")
    line(repo, item(1, "A", "open"))
    out = stop(repo)
    assert out["systemMessage"] == "pmdocs: next B01 A"
    assert "hookSpecificOutput" not in out  # never re-invokes the agent


def test_the_stop_hook_has_no_line_when_the_setting_is_off(repo):
    line(repo, item(1, "A", "open"))
    assert stop(repo) is None


def test_the_line_comes_first_and_never_reaches_the_agent(repo):
    write(repo, "docs/pmdocs.toml", MAPPED + "\n[status]\nline = true\n")
    write(repo, "docs/architecture.md", ARCH)
    line(repo, item(1, "A", "open"))
    write(repo, "src/a.py", "1\n")  # stale: the agent is told about it
    write(repo, "TODO.md", "- x\n")
    out = stop(repo)
    assert out["systemMessage"].startswith("pmdocs: next B01 A | docs may be stale: src/a.py")
    assert "1 inbox item(s)" in out["systemMessage"]
    assert "next B01" not in out["hookSpecificOutput"]["additionalContext"]


def test_a_failing_status_line_leaves_the_rest_of_the_stop_message(repo, monkeypatch):
    # Review Focus 4: in-process, so status_line can be made to fail
    configure(repo, "\n[status]\nline = true\n")
    line(repo, item(1, "A", "open"))
    write(repo, "TODO.md", "- x\n")

    def boom(root):
        raise RuntimeError("boom")

    monkeypatch.setattr(pmdocs, "status_line", boom)
    out = json.loads(pmdocs.hook_stop(json.dumps({"cwd": str(repo)}), repo))
    assert out["systemMessage"] == "pmdocs: 1 inbox item(s) in TODO.md awaiting triage"


def test_now_prints_the_line_whatever_the_setting(repo):
    line(repo, item(1, "A", "open"))
    r = run_cli(repo, "now")
    assert r.returncode == 0 and r.stdout == "next B01 A\n"


def test_now_with_nothing_to_show(repo):
    r = run_cli(repo, "now")
    assert r.returncode == 0 and r.stdout == "nothing to show\n"
