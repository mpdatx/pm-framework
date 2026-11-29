"""renumber: give a record a new ID and rewrite its structured references (B14)."""
import pytest

import pmdocs
from helpers import run_cli, write

BACKLOG = ("---\ntitle: Backlog\n---\n\n# Backlog\n\n"
           "## B1. One\nStatus: open · Added: 2026-10-09\n\n"
           "## B2. Two\nStatus: blocked · Gate: G1 · Added: 2026-10-09\n\nSee B1 for context.\n")
GATES = ("---\ntitle: Waiting on you\n---\n\n# Waiting on you\n\n"
         "## G1. Q?\nStatus: waiting · Asked: 2026-10-09 · For: B2\n")
SPEC = ("---\ntitle: S\nstatus: draft\nbacklog:\n  - B2\ngates: [G1]\n---\n\n# S\n\n"
        "Covers [B2](../../backlog.md#b2-two).\n")


@pytest.fixture
def docs(repo):
    write(repo, "docs/backlog.md", BACKLOG)
    write(repo, "docs/gates.md", GATES)
    write(repo, "docs/superpowers/specs/s.md", SPEC)
    return repo


def test_renumber_an_item_rewrites_heading_and_references(docs):
    new, changed, mentions = pmdocs.renumber(pmdocs.load_config(docs), "B2")
    assert new == "B03"
    backlog = (docs / "docs/backlog.md").read_text(encoding="utf-8")
    assert "## B03. Two" in backlog and "## B2." not in backlog
    assert "For: B03" in (docs / "docs/gates.md").read_text(encoding="utf-8")
    spec = (docs / "docs/superpowers/specs/s.md").read_text(encoding="utf-8")
    assert "  - B03" in spec and "#b03-two" in spec
    assert set(changed) == {"docs/backlog.md", "docs/gates.md", "docs/superpowers/specs/s.md"}
    assert mentions == ["docs/superpowers/specs/s.md:11"]   # the prose "[B2]" link text


def test_renumber_a_gate_rewrites_gate_fields_and_frontmatter(docs):
    new, _, _ = pmdocs.renumber(pmdocs.load_config(docs), "G1", "G7")
    assert new == "G7"
    assert "Gate: G7" in (docs / "docs/backlog.md").read_text(encoding="utf-8")
    assert "gates: [G7]" in (docs / "docs/superpowers/specs/s.md").read_text(encoding="utf-8")


def test_renumber_leaves_other_ids_alone(docs):
    pmdocs.renumber(pmdocs.load_config(docs), "B1", "B9")
    backlog = (docs / "docs/backlog.md").read_text(encoding="utf-8")
    assert "## B9. One" in backlog and "See B1 for context." in backlog   # prose is listed, not rewritten


def test_renumber_refuses_ambiguous_missing_and_taken(docs):
    cfg = pmdocs.load_config(docs)
    with pytest.raises(pmdocs.PmdocsError, match="does not exist"):
        pmdocs.renumber(cfg, "B42")
    with pytest.raises(pmdocs.PmdocsError, match="already exists"):
        pmdocs.renumber(cfg, "B1", "B2")
    write(docs, "docs/backlog.md", BACKLOG + "\n## B2. Deux\nStatus: open · Added: 2026-10-09\n")
    # no merge in progress (a rebase or a finished merge brought it in): no abort to suggest
    with pytest.raises(pmdocs.PmdocsError, match="added on two branches") as e:
        pmdocs.renumber(pmdocs.load_config(docs), "B2")
    assert "git reset --hard ORIG_HEAD" in str(e.value) and "merge --abort" not in str(e.value)
    (docs / ".git" / "MERGE_HEAD").write_text("0" * 40, encoding="utf-8")
    with pytest.raises(pmdocs.PmdocsError, match="git merge --abort"):
        pmdocs.renumber(pmdocs.load_config(docs), "B2")


def test_renumber_cli(docs):
    r = run_cli(docs, "renumber", "B2", "--to", "B5")
    assert r.returncode == 0, r.stderr
    assert "B2 -> B5" in r.stdout and "check by hand" in r.stdout
    assert run_cli(docs, "check").returncode == 0


def test_renumber_lists_mentions_in_free_text_fields(docs):
    write(docs, "docs/backlog.md", BACKLOG.replace(
        "Status: open · Added: 2026-10-09\n\n## B2",
        "Status: open · Source: see B2 and B20 · Added: 2026-10-09\n\n## B2"))
    _, _, mentions = pmdocs.renumber(pmdocs.load_config(docs), "B2")
    text = (docs / "docs/backlog.md").read_text(encoding="utf-8")
    assert "Source: see B2 and B20" in text
    assert "docs/backlog.md:8" in mentions


def test_renumber_a_decision(docs):
    write(docs, "docs/decisions.md", "---\ntitle: Decisions\n---\n\n# Decisions\n\n"
          "## D1. Old way\nStatus: superseded by D2 · Date: 2026-10-09\n\n"
          "## D2. New way\nStatus: accepted · Date: 2026-10-09\n")
    new, _, _ = pmdocs.renumber(pmdocs.load_config(docs), "D2", "D5")
    text = (docs / "docs/decisions.md").read_text(encoding="utf-8")
    assert new == "D5" and "## D5. New way" in text and "superseded by D5" in text


def test_renumber_leaves_similar_ids_alone(docs):
    write(docs, "docs/backlog.md", BACKLOG +
          "\n## B12. Twelve\nStatus: blocked · Gate: G2 · Added: 2026-10-09\n")
    write(docs, "docs/gates.md", GATES + "\n## G2. Other?\nStatus: waiting · Asked: 2026-10-09 · For: B12, B20\n")
    write(docs, "docs/superpowers/specs/s.md", SPEC.replace("  - B2\n", "  - B2\n  - B12\n  - B20\n")
          .replace("gates: [G1]", "gates: [G1, G2]"))
    pmdocs.renumber(pmdocs.load_config(docs), "B2", "B30")
    gates = (docs / "docs/gates.md").read_text(encoding="utf-8")
    spec = (docs / "docs/superpowers/specs/s.md").read_text(encoding="utf-8")
    assert "For: B12, B20" in gates and "For: B30" in gates
    assert "  - B12\n  - B20\n" in spec and "  - B30" in spec and "gates: [G1, G2]" in spec
    assert "Gate: G2" in (docs / "docs/backlog.md").read_text(encoding="utf-8")
