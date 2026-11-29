import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import pmdocs
from conftest import INDEX
from helpers import HOOK, HOOKS_DIR, TOOL, commit_all, git, run_cli, vendor_hooks, write
from test_check import CLOSED
from test_drift import mapped
from test_model import SPEC


def staged(repo):
    return set(git(repo, "diff", "--cached", "--name-only").split())


def test_pre_commit_builds_and_stages_site(repo):
    # unborn branch: this is the init workflow's first commit
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert {"docs/site/index.html", "docs/roadmap.md", "docs/site/roadmap.html"} <= staged(repo)


def test_pre_commit_builds_from_index_not_worktree(repo):
    write(repo, "docs/index.md", INDEX.replace("Hello.", "Alpha."))
    git(repo, "add", "-A")
    write(repo, "docs/index.md", INDEX.replace("Hello.", "Beta."))
    assert pmdocs.hook_pre_commit(repo) == 0
    html = git(repo, "show", ":docs/site/index.html")
    assert "Alpha." in html and "Beta." not in html


def test_pre_commit_renders_extra_files_from_the_index(repo):
    write(repo, "docs/pmdocs.toml", '[site]\ntitle = "demo"\nextra = ["skill/*.md"]\n')
    write(repo, "skill/SKILL.md", "# Skill\n\nStaged text.\n")
    git(repo, "add", "-A")
    write(repo, "skill/SKILL.md", "# Skill\n\nUnstaged text.\n")
    assert pmdocs.hook_pre_commit(repo) == 0
    html = git(repo, "show", ":docs/site/extra/skill/SKILL.html")
    assert "Staged text." in html and "Unstaged text." not in html


def test_pre_commit_exports_named_extra_groups(repo):
    write(repo, "docs/pmdocs.toml",
          '[site]\ntitle = "demo"\n\n[[site.extra]]\ngroup = "G"\npaths = ["skill/*.md"]\n')
    write(repo, "skill/SKILL.md", "# Skill\n\nStaged.\n")
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "Staged." in git(repo, "show", ":docs/site/extra/skill/SKILL.html")


def test_pre_commit_blocks_on_error(repo, capsys):
    write(repo, "docs/architecture.md", "# no frontmatter\n")
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_commit(repo) == pmdocs.BLOCK_EXIT
    err = capsys.readouterr().err
    assert "missing frontmatter" in err and "PMDOCS_SKIP=1" in err
    assert "docs/site/index.html" not in staged(repo)


def test_pre_commit_error_only_in_worktree_does_not_block(repo):
    git(repo, "add", "-A")
    write(repo, "docs/architecture.md", "# no frontmatter\n")  # untracked, not part of the commit
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "docs/architecture.md" not in staged(repo)


def test_pre_commit_keeps_untracked_files_in_site(repo):
    write(repo, "docs/site/scratch.txt", "mine\n")
    git(repo, "add", "docs")
    git(repo, "rm", "-q", "--cached", "docs/site/scratch.txt")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert (repo / "docs/site/scratch.txt").read_text(encoding="utf-8") == "mine\n"
    assert "docs/site/scratch.txt" not in staged(repo)


ROOT_PAGE_MAP = ('[site]\ntitle = "demo"\n\n[[map]]\npaths = ["corpus/**"]\n'
                 'pages = ["CORPUS-LICENSES.md"]\n')


def test_pre_commit_accepts_a_map_page_outside_docs(repo, capsys):
    # the hook validates an export of docs/ only; a [[map]] page at the repo root must
    # still resolve (it did in `check`, which sees the whole repo)
    write(repo, "docs/pmdocs.toml", ROOT_PAGE_MAP)
    write(repo, "CORPUS-LICENSES.md", "# Licenses\n")
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_commit(repo) == 0, capsys.readouterr().err


def error_lines(text):
    return sorted(line for line in text.splitlines() if line.startswith("ERROR "))


def test_check_and_hook_report_the_same_errors(repo, capsys):
    # parity across the two roots validate() runs against: the whole repo (check) and
    # the index export (hook). Mixes a root-level map page, a broken map page and a
    # broken page, so any root-sensitive check shows up as a difference.
    write(repo, "docs/pmdocs.toml", ROOT_PAGE_MAP.replace('["CORPUS-LICENSES.md"]',
                                                          '["CORPUS-LICENSES.md", "MISSING.md"]'))
    write(repo, "CORPUS-LICENSES.md", "# Licenses\n")
    write(repo, "docs/architecture.md", "# no frontmatter\n")
    git(repo, "add", "-A")
    check = run_cli(repo, "check")
    assert pmdocs.hook_pre_commit(repo) == pmdocs.BLOCK_EXIT
    hook = capsys.readouterr().err
    assert error_lines(check.stdout) == error_lines(hook)
    assert any("MISSING.md" in line for line in error_lines(hook))
    assert not any("CORPUS-LICENSES.md" in line for line in error_lines(hook))


def test_pre_commit_warns_but_passes(repo, capsys):
    mapped(repo)
    commit_all(repo)
    write(repo, "src/a.py", "1\n")
    git(repo, "add", "src/a.py")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "WARN src/a.py: changed, but none of its docs did" in capsys.readouterr().err


def test_pre_commit_skip_env(repo, monkeypatch):
    monkeypatch.setenv("PMDOCS_SKIP", "1")
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "docs/site/index.html" not in staged(repo)


def test_pre_commit_builds_during_a_merge(repo):
    git(repo, "add", "-A")
    (repo / ".git" / "MERGE_HEAD").write_text("0" * 40, encoding="utf-8")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "docs/site/index.html" in staged(repo)


def test_pre_commit_makes_no_fixes_during_a_merge(repo):
    write(repo, "docs/backlog.md", "---\ntitle: Backlog\n---\n\n# Backlog\n\n"
                                   "## B1. Old\nStatus: done · Added: 2026-10-01\n")
    git(repo, "add", "-A")
    (repo / ".git" / "MERGE_HEAD").write_text("0" * 40, encoding="utf-8")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "## B1. Old" in (repo / "docs/backlog.md").read_text(encoding="utf-8")  # not archived
    assert "docs/backlog-archive.md" not in staged(repo)


def test_pre_commit_blocks_a_merge_with_a_duplicate_and_says_how(repo, capsys):
    write(repo, "docs/backlog.md", "---\ntitle: Backlog\n---\n\n# Backlog\n\n"
                                   "## B2. One\nStatus: open · Added: 2026-10-09\n\n"
                                   "## B2. Two\nStatus: open · Added: 2026-10-09\n")
    git(repo, "add", "-A")
    (repo / ".git" / "MERGE_HEAD").write_text("0" * 40, encoding="utf-8")
    assert pmdocs.hook_pre_commit(repo) == pmdocs.BLOCK_EXIT
    assert "git merge --abort" in capsys.readouterr().err


@pytest.mark.parametrize("marker", ["CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge"])
def test_pre_commit_skips_while_replaying(repo, marker):
    git(repo, "add", "-A")
    target = repo / ".git" / marker
    if marker == "rebase-merge":
        target.mkdir()
    else:
        target.write_text("0" * 40, encoding="utf-8")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "docs/site/index.html" not in staged(repo)


def test_pre_commit_without_committed_config_is_a_no_op(repo, capsys):
    git(repo, "add", "docs/index.md")  # pmdocs.toml not staged yet
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "not in the index" in capsys.readouterr().err


def test_pre_commit_fixes_clean_backlog(repo):
    write(repo, "docs/backlog.md", CLOSED)
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_commit(repo, today="2026-09-30") == 0
    assert "docs/backlog-archive.md" in staged(repo)
    assert "B01" not in git(repo, "show", ":docs/backlog.md")


def test_pre_commit_leaves_dirty_backlog_alone(repo, capsys):
    write(repo, "docs/backlog.md", CLOSED)
    git(repo, "add", "-A")
    write(repo, "docs/backlog.md", CLOSED + "\nunstaged note\n")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert "docs/backlog-archive.md" not in staged(repo)
    assert "unstaged note" not in git(repo, "show", ":docs/backlog.md")
    assert "check --fix moves it" in capsys.readouterr().err


def test_pre_commit_fixes_new_spec_frontmatter(repo):
    write(repo, SPEC, "# New thing\n")
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_commit(repo) == 0
    assert git(repo, "show", f":{SPEC}").startswith("---\ntitle: New thing\nstatus: draft\n---")


# --- the real sh hook, driven through `git commit` ---------------------------

SH = shutil.which("sh")
PY = Path(sys.executable).as_posix()
needs_sh = pytest.mark.skipif(SH is None, reason="needs a POSIX sh (Git for Windows provides one)")


def vendor(repo):
    write(repo, "scripts/pmdocs.py", TOOL.read_text(encoding="utf-8"))
    vendor_hooks(repo)
    git(repo, "config", "core.hooksPath", "scripts/hooks")


def fake_uv(tmp_path, body):
    """A `uv` on PATH that runs `uv run --quiet X args` as `python X args` (or does `body`)."""
    d = tmp_path / "bin"
    d.mkdir(exist_ok=True)
    p = d / "uv"
    p.write_bytes(f"#!/bin/sh\n{body}\n".encode())
    p.chmod(0o755)
    return {**os.environ, "PATH": str(d) + os.pathsep + os.environ["PATH"]}


def commit(repo, env):
    return subprocess.run(["git", "commit", "-q", "-m", "x"], cwd=repo, capture_output=True,
                          text=True, encoding="utf-8", env=env)


def test_hook_script_is_lf_and_executable_sh():
    data = HOOK.read_bytes()
    assert data.startswith(b"#!/bin/sh\n") and b"\r" not in data


@needs_sh
def test_git_hook_blocks_on_doc_error(repo, tmp_path):
    vendor(repo)
    env = fake_uv(tmp_path, f'shift; shift; exec "{PY}" "$@"')
    write(repo, "docs/architecture.md", "# no frontmatter\n")
    git(repo, "add", "-A")
    r = commit(repo, env)
    assert r.returncode != 0 and "missing frontmatter" in r.stderr


@needs_sh
def test_git_hook_passes_and_commits_site(repo, tmp_path):
    vendor(repo)
    env = fake_uv(tmp_path, f'shift; shift; exec "{PY}" "$@"')
    git(repo, "add", "-A")
    r = commit(repo, env)
    assert r.returncode == 0, r.stderr
    assert "docs/site/index.html" in git(repo, "show", "--name-only", "--format=", "HEAD")


@needs_sh
def test_git_hook_commit_with_paths_commits_matching_site(repo, tmp_path):
    vendor(repo)
    env = fake_uv(tmp_path, f'shift; shift; exec "{PY}" "$@"')
    git(repo, "add", "-A")
    assert commit(repo, env).returncode == 0
    write(repo, "docs/index.md", INDEX.replace("Hello.", "Committed."))
    write(repo, "docs/other.md", "---\ntitle: Other\n---\n\nnot part of this commit\n")
    git(repo, "add", "docs/other.md")
    r = subprocess.run(["git", "commit", "-q", "-m", "paths", "docs/index.md"], cwd=repo,
                       capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr
    committed = git(repo, "show", "HEAD:docs/site/index.html")
    assert "Committed." in committed
    names = git(repo, "show", "--name-only", "--format=", "HEAD").split()
    assert "docs/other.md" not in names and "docs/site/other.html" not in names


@needs_sh
def test_git_hook_under_autocrlf_with_crlf_and_bom(repo, tmp_path):
    # Review Focus 1, end to end: a Windows-style checkout (autocrlf=true, CRLF + BOM in
    # the Markdown and the config) commits cleanly through the real hook, and afterwards
    # the working tree's site is not reported stale.
    git(repo, "config", "core.autocrlf", "true")
    vendor(repo)
    env = fake_uv(tmp_path, f'shift; shift; exec "{PY}" "$@"')

    def crlf_bom(rel, text):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8"))

    crlf_bom("docs/pmdocs.toml", '[site]\ntitle = "demo"\n')
    crlf_bom("docs/index.md", INDEX + "\n## Section\n\n[arch](architecture.md#data-flow)\n")
    crlf_bom("docs/architecture.md", "---\ntitle: Arch\n---\n\n# Arch\n\n## Data flow\n\ntext\n")
    git(repo, "add", "-A")
    r = commit(repo, env)
    assert r.returncode == 0, r.stderr
    assert "docs/site/architecture.html" in git(repo, "show", "--name-only", "--format=", "HEAD")
    assert run_cli(repo, "build", "--check").returncode == 0
    check = run_cli(repo, "check")
    assert check.returncode == 0, check.stdout


@needs_sh
def test_git_hook_tool_crash_allows_commit(repo, tmp_path):
    vendor(repo)
    env = fake_uv(tmp_path, "exit 3")
    write(repo, "docs/architecture.md", "# no frontmatter\n")
    git(repo, "add", "-A")
    r = commit(repo, env)
    assert r.returncode == 0 and "commit allowed" in r.stderr


def test_pre_merge_commit_blocks_on_errors_only(repo, capsys):
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_merge_commit(repo) == 0
    write(repo, "docs/architecture.md", "# no frontmatter\n")
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_merge_commit(repo) == pmdocs.BLOCK_EXIT
    assert "missing frontmatter" in capsys.readouterr().err
    assert "docs/site/index.html" not in staged(repo)  # it builds nothing


def test_rebuild_stages_the_site_and_says_so(repo, capsys):
    git(repo, "add", "-A")
    assert pmdocs.hook_rebuild(repo) == 0
    assert {"docs/site/index.html", "docs/roadmap.md"} <= staged(repo)
    assert "rebuilt the site" in capsys.readouterr().err


def test_rebuild_is_quiet_when_the_site_is_current(repo, capsys):
    git(repo, "add", "-A")
    assert pmdocs.hook_pre_commit(repo) == 0
    commit_all(repo)
    capsys.readouterr()
    assert pmdocs.hook_rebuild(repo) == 0
    assert "rebuilt" not in capsys.readouterr().err


def test_cli_accepts_the_new_git_hook_events(repo):
    git(repo, "add", "-A")
    for event in ("pre-merge-commit", "post-merge", "post-rewrite"):
        r = run_cli(repo, "hook", event)
        assert r.returncode == 0, (event, r.stderr)


def test_every_hook_script_is_lf_sh():
    for name in pmdocs.GIT_HOOK_FILES:
        data = (HOOKS_DIR / name).read_bytes()
        assert data.startswith(b"#!/bin/sh\n") and b"\r" not in data, name


def test_wrappers_hand_their_event_to_the_dispatcher():
    for event in ("pre-merge-commit", "post-merge", "post-rewrite"):
        text = (HOOKS_DIR / event).read_text(encoding="utf-8")
        assert f"PMDOCS_EVENT={event}" in text and '/pre-commit"' in text


@needs_sh
def test_dispatcher_skips_a_doc_root_whose_tool_predates_the_event(repo, tmp_path):
    vendor(repo)
    write(repo, "scripts/pmdocs.py", "raise SystemExit(99)\n")   # an "old" tool: knows no post-merge
    skip = {"PMDOCS_SKIP": "1"}
    commit_all(repo, env=skip)
    write(repo, "docs/index.md", INDEX.replace("Hello.", "Changed."))
    commit_all(repo, env=skip)
    git(repo, "update-ref", "ORIG_HEAD", "HEAD~1")   # as after a merge: the doc root changed
    env = {**fake_uv(tmp_path, f'shift; shift; exec "{PY}" "$@"'), "PMDOCS_EVENT": "post-merge"}
    r = subprocess.run(["sh", "scripts/hooks/pre-commit"], cwd=repo, capture_output=True,
                       text=True, encoding="utf-8", env=env)
    # without the version guard the old tool would run and print "tool failed (exit 99)"
    assert r.returncode == 0 and "tool failed" not in r.stderr


@needs_sh
def test_merge_ledger_wrapper_falls_back_when_exit_1_is_a_crash_not_a_conflict(repo, tmp_path):
    # Python (or uv) also exits 1 when it dies before main() runs; OURS then has no markers,
    # and trusting the 1 would silently lose theirs.
    vendor(repo)
    base, ours, theirs = (tmp_path / n for n in ("base", "ours", "theirs"))
    base.write_text("one\ntwo\nthree\n", encoding="utf-8", newline="\n")
    ours.write_text("one\nOURS\nthree\n", encoding="utf-8", newline="\n")
    theirs.write_text("one\nTHEIRS\nthree\n", encoding="utf-8", newline="\n")
    env = fake_uv(tmp_path, "exit 1")
    r = subprocess.run(["sh", "scripts/hooks/merge-ledger", str(base), str(ours), str(theirs),
                        "docs/backlog.md"], cwd=repo, capture_output=True, text=True,
                       encoding="utf-8", env=env)
    merged = ours.read_text(encoding="utf-8")
    assert r.returncode != 0
    assert "OURS" in merged and "THEIRS" in merged and "<<<<<<< ours" in merged
    assert "merging it line by line" in r.stderr


@needs_sh
def test_merge_ledger_wrapper_falls_back_when_ours_already_had_a_marker_line(repo, tmp_path):
    # OURS can legitimately hold a `<<<<<<< ` line (say, a fenced example in decisions.md).
    # A crash that exits 1 without writing must still not be trusted as a conflict.
    vendor(repo)
    base, ours, theirs = (tmp_path / n for n in ("base", "ours", "theirs"))
    base.write_text("<<<<<<< example\none\ntwo\nthree\n", encoding="utf-8", newline="\n")
    ours.write_text("<<<<<<< example\none\nOURS\nthree\n", encoding="utf-8", newline="\n")
    theirs.write_text("<<<<<<< example\none\ntwo\nthree\nTHEIRS\n", encoding="utf-8", newline="\n")
    env = fake_uv(tmp_path, "exit 1")
    r = subprocess.run(["sh", "scripts/hooks/merge-ledger", str(base), str(ours), str(theirs),
                        "docs/backlog.md"], cwd=repo, capture_output=True, text=True,
                       encoding="utf-8", env=env)
    merged = ours.read_text(encoding="utf-8")
    assert "OURS" in merged and "THEIRS" in merged
    assert "merging it line by line" in r.stderr
    assert not list(tmp_path.glob("ours.pmdocs-orig"))      # the copy is cleaned up


@needs_sh
def test_merge_ledger_wrapper_restores_ours_that_a_crash_wrote_partly(repo, tmp_path):
    vendor(repo)
    base, ours, theirs = (tmp_path / n for n in ("base", "ours", "theirs"))
    base.write_text("one\ntwo\nthree\n", encoding="utf-8", newline="\n")
    ours.write_text("one\nOURS\nthree\n", encoding="utf-8", newline="\n")
    theirs.write_text("one\ntwo\nthree\nTHEIRS\n", encoding="utf-8", newline="\n")
    # `uv run --quiet TOOL merge-ledger BASE OURS ...`: OURS is $6; truncate it, then die
    env = fake_uv(tmp_path, "printf 'partial\\n' > \"$6\"; exit 3")
    r = subprocess.run(["sh", "scripts/hooks/merge-ledger", str(base), str(ours), str(theirs),
                        "docs/backlog.md"], cwd=repo, capture_output=True, text=True,
                       encoding="utf-8", env=env)
    merged = ours.read_text(encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert merged == "one\nOURS\nthree\nTHEIRS\n"
