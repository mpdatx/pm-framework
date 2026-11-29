"""The per-record merge driver for backlog, gates and decisions (B14, spec rule 4)."""
import pytest

import pmdocs
from helpers import run_cli, write

HEAD = "---\ntitle: Backlog\n---\n\n# Backlog\n"


def item(n, title, body="Body."):
    return f"## B{n}. {title}\nStatus: open · Added: 2026-10-09\n\n{body}"


def doc(*items, head=HEAD):
    return head + "".join("\n" + i + "\n" for i in items)


def merge(base, ours, theirs, rel="docs/backlog.md"):
    return pmdocs.merge_ledger(base, ours, theirs, rel)


def ids(text):
    return [it.id for it in pmdocs.parse_items(text, "x")]


def test_items_added_on_both_sides_are_both_kept():
    base = doc(item(1, "One"))
    text, conflicted, _ = merge(base, doc(item(1, "One"), item(2, "Two")), doc(item(1, "One"), item(3, "Three")))
    assert not conflicted and ids(text) == ["B1", "B2", "B3"]
    assert text.startswith(HEAD) and text.endswith("Body.\n") and "<<<<<<<" not in text


def test_a_change_on_one_side_wins():
    base = doc(item(1, "One"), item(2, "Two"))
    theirs = doc(item(1, "One", "Changed."), item(2, "Two"))
    text, conflicted, _ = merge(base, base, theirs)
    assert not conflicted and "Changed." in text


def test_the_same_change_on_both_sides_is_kept_once():
    base = doc(item(1, "One"))
    both = doc(item(1, "One", "Same."))
    text, conflicted, _ = merge(base, both, both)
    assert not conflicted and text.count("Same.") == 1


def test_different_changes_to_one_record_conflict_on_that_record_only():
    base = doc(item(1, "One"), item(2, "Two"))
    ours = doc(item(1, "One", "Mine."), item(2, "Two", "Kept."))
    theirs = doc(item(1, "One", "Yours."), item(2, "Two"))
    text, conflicted, _ = merge(base, ours, theirs)
    assert conflicted
    assert pmdocs.conflict_marker_lines(text)            # markers are present...
    block = text.split("<<<<<<< ours\n", 1)[1].split(">>>>>>> theirs", 1)[0]
    assert "Mine." in block and "Yours." in block and "Kept." not in block   # ...around B1 only
    assert "Kept." in text


def test_the_same_new_id_on_both_sides_keeps_both_for_check_to_report():
    base = doc(item(1, "One"))
    text, conflicted, _ = merge(base, doc(item(1, "One"), item(2, "Two")), doc(item(1, "One"), item(2, "Deux")))
    assert not conflicted and ids(text) == ["B1", "B2", "B2"]
    assert text.index("Two") < text.index("Deux")


def test_an_archived_record_leaves_and_a_changed_deleted_one_conflicts():
    base = doc(item(1, "One"), item(2, "Two"))
    moved = doc(item(2, "Two"))                                 # B1 archived on one side
    text, conflicted, _ = merge(base, moved, base)
    assert not conflicted and ids(text) == ["B2"]
    text, conflicted, _ = merge(base, moved, doc(item(1, "One", "Edited."), item(2, "Two")))
    assert conflicted and "Edited." in text


def test_a_reorder_on_one_side_wins_and_both_reorders_keep_ours():
    base = doc(item(1, "One"), item(2, "Two"), item(3, "Three"))
    theirs = doc(item(3, "Three"), item(1, "One"), item(2, "Two"))
    text, _, notes = merge(base, base, theirs)
    assert ids(text) == ["B3", "B1", "B2"] and not notes
    ours = doc(item(2, "Two"), item(1, "One"), item(3, "Three"))
    text, _, notes = merge(base, ours, theirs)
    assert ids(text) == ["B2", "B1", "B3"] and notes


def test_a_new_record_at_the_top_stays_at_the_top():
    base = doc(item(1, "One"))
    text, _, _ = merge(base, base, doc(item(5, "Urgent"), item(1, "One")))
    assert ids(text) == ["B5", "B1"]


def test_preamble_changes_merge_as_text():
    base = doc(item(1, "One"))
    ours = doc(item(1, "One"), head=HEAD + "\nIntro edited.\n")
    text, conflicted, _ = merge(base, ours, doc(item(1, "One"), item(2, "Two")))
    assert not conflicted and "Intro edited." in text and ids(text) == ["B1", "B2"]


def test_a_file_added_on_both_sides_merges_from_an_empty_base():
    text, conflicted, _ = merge("", doc(item(1, "One")), doc(item(2, "Two")))
    # B2 has no predecessor in theirs, so it goes first (the "top stays top" rule)
    assert not conflicted and ids(text) == ["B2", "B1"]


def test_gate_verdict_subsections_travel_with_their_gate():
    head = "---\ntitle: Waiting on you\n---\n\n# Waiting on you\n"
    gate = "## G1. Q?\nStatus: waiting · Asked: 2026-10-09\n\n### Verdicts\n\n- 2026-10-09 — \"yes\" — pass."
    other = "## G2. R?\nStatus: waiting · Asked: 2026-10-09"
    text, conflicted, _ = merge(doc(head=head), doc(gate, head=head), doc(other, head=head), "docs/gates.md")
    blocks = dict(pmdocs._split_records(text, pmdocs.GATE_HEAD)[1])
    assert not conflicted and "### Verdicts" in blocks["G1"] and "### Verdicts" not in blocks["G2"]


def test_cli_merges_crlf_files_and_writes_lf(tmp_path):
    base = doc(item(1, "One")).replace("\n", "\r\n")
    ours = doc(item(1, "One"), item(2, "Two")).replace("\n", "\r\n")
    theirs = doc(item(1, "One"), item(3, "Three")).replace("\n", "\r\n")
    paths = []
    for name, text in (("base", base), ("ours", ours), ("theirs", theirs)):
        p = tmp_path / name
        p.write_bytes(text.encode("utf-8"))
        paths.append(str(p))
    r = run_cli(tmp_path, "merge-ledger", *paths, "docs/backlog.md")
    assert r.returncode == 0, r.stderr
    out = (tmp_path / "ours").read_bytes()
    assert b"\r" not in out and ids(out.decode("utf-8")) == ["B1", "B2", "B3"]


def test_cli_exits_1_on_conflict_and_2_on_a_non_ledger_path(tmp_path):
    for name, body in (("base", "A."), ("ours", "B."), ("theirs", "C.")):
        write(tmp_path, name, doc(item(1, "One", body)))
    paths = [str(tmp_path / n) for n in ("base", "ours", "theirs")]
    assert run_cli(tmp_path, "merge-ledger", *paths, "docs/backlog.md").returncode == 1
    assert run_cli(tmp_path, "merge-ledger", *paths, "docs/index.md").returncode == 2


def test_text_outside_any_record_is_never_dropped():
    # a non-record H2 after the last record would fall outside every block; refuse rather than lose it
    stray = doc(item(1, "One")) + "\n## Notes\n\nKeep me.\n"
    base = doc(item(1, "One"))
    with pytest.raises(pmdocs.PmdocsError):   # the driver then falls back to git's line merge
        merge(base, stray, base)
