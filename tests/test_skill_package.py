import importlib.util
import shutil
import tomllib

import pmdocs
from helpers import REPO, git, has, write

SKILL = REPO / "skill" / "project-docs"
TEMPLATES = SKILL / "assets" / "templates"


def load_sync():
    spec = importlib.util.spec_from_file_location("sync_assets", REPO / "scripts" / "sync_assets.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_assets_in_sync():
    assert load_sync().sync(check=True) == []


def test_vendored_files_are_lf():
    for rel in ("assets/pmdocs.py", *(f"assets/hooks/{n}" for n in pmdocs.GIT_HOOK_FILES)):
        assert b"\r" not in (SKILL / rel).read_bytes(), rel


def test_skill_frontmatter():
    meta, body, err = pmdocs.split_frontmatter(pmdocs.read_text(SKILL / "SKILL.md"))
    assert err is None
    assert meta["name"] == "project-docs"
    assert meta["description"].startswith("Use when") and len(meta["description"]) <= 1024
    for heading in ("## init", "## adopt", "## triage", "## update", "## Everyday duties"):
        assert heading in body


def test_adopt_creates_config_and_doc_map_before_installing_hooks():
    # install-hooks, build and check all need docs/pmdocs.toml; adopt must create it (init
    # step 4) and write the doc-map (init step 6) before running init step 8.
    body = pmdocs.read_text(SKILL / "SKILL.md")
    adopt = body.split("## adopt", 1)[1].split("\n## ", 1)[0]
    assert "Run init steps 2, 3, 4, 6, 7 and 8" in adopt


def test_init_and_adopt_surface_markdown_outside_docs():
    body = pmdocs.read_text(SKILL / "SKILL.md")
    for workflow in ("## init", "## adopt"):
        section = body.split(workflow, 1)[1].split("\n## ", 1)[0]
        assert "outside `docs/`" in section and "[[site.extra]]" in section, workflow


def test_skill_teaches_gates():
    body = pmdocs.read_text(SKILL / "SKILL.md")
    duties = body.split("## Everyday duties", 1)[1]
    assert "docs/gates.md" in duties and "verbatim" in duties
    adopt = body.split("## adopt", 1)[1].split("\n## ", 1)[0]
    assert "gate" in adopt.lower()
    snippet = (SKILL / "assets" / "claude-md-snippet.md").read_text(encoding="utf-8")
    assert "docs/gates.md" in snippet


def test_templates_pass_check(tmp_path):
    repo = tmp_path / "newproj"
    (repo / "docs").mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    for name in ("index.md", "product.md", "architecture.md", "decisions.md", "backlog.md", "backlog-archive.md",
                 "gates.md", "gates-archive.md", "themes.md", "releases.md"):
        shutil.copyfile(TEMPLATES / name, repo / "docs" / name)
    shutil.copyfile(TEMPLATES / "TODO.md", repo / "TODO.md")
    write(repo, "docs/pmdocs.toml", (TEMPLATES / "pmdocs.toml").read_text(encoding="utf-8").replace("PROJECT", "newproj"))
    write(repo, "src/a.py", "x = 1\n")
    model = pmdocs.load_model(pmdocs.load_config(repo))
    findings = pmdocs.doc_findings(model)
    assert [f for f in findings if f.level == "ERROR"] == []
    assert has(findings, "WARN", "pmdocs:fill")
    assert model.inbox == 0
    assert pmdocs.build(pmdocs.load_config(repo))  # renders without error


def test_snippet_and_gitattributes_exist():
    snippet = (SKILL / "assets" / "claude-md-snippet.md").read_text(encoding="utf-8")
    assert "TODO.md" in snippet and "same commit" in snippet
    attrs = (SKILL / "assets" / "gitattributes").read_text(encoding="utf-8")
    for line in ("docs/site/**/*.html text eol=lf", "docs/roadmap.md text eol=lf",
                 "scripts/pmdocs.py text eol=lf", "scripts/hooks/* text eol=lf",
                 "docs/site/** merge=pmdocs-generated", "docs/backlog.md merge=pmdocs-ledger",
                 "/TODO.md merge=union"):  # anchored: only the doc root's own inbox
        assert line in attrs.splitlines()


def test_skill_teaches_several_agents():
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    snippet = (SKILL / "assets" / "claude-md-snippet.md").read_text(encoding="utf-8")
    for text in (skill, snippet):
        assert "next-id" in text and "claim" in text
    assert "## Several agents" in convention and "Owner:" in convention
    assert "coordinate agents" in skill and "new-item" in skill and "pmdocs.py status" in skill


def test_skill_teaches_the_board():
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    assert "## Board" in convention and "[board]" in convention and "board --open" in convention
    assert "|status|board>" in skill and "board --open" in skill
    assert "Gates tab" in convention and "Partly checked" in convention and "Not ready" in convention
    assert "Gates tab" in skill


def test_skill_teaches_how_to_record_progress():
    # B17: progress on a multi-part item as one bullet per part, each state dated
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    template = (TEMPLATES / "backlog.md").read_text(encoding="utf-8")
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    snippet = (SKILL / "assets" / "claude-md-snippet.md").read_text(encoding="utf-8")
    assert "### Recording progress" in convention
    assert "one bullet per part" in convention and "keep every part and every dated state" in convention
    assert "**Progress:**" in convention and "**Progress:**" in template
    for text in (skill, snippet):
        assert "one bullet per part" in text and "dated" in text


def test_skill_teaches_themes_and_releases():
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    snippet = (SKILL / "assets" / "claude-md-snippet.md").read_text(encoding="utf-8")
    releases = (TEMPLATES / "releases.md").read_text(encoding="utf-8")
    assert "## Themes" in convention and "## Releases" in convention and "### Versioning" in convention
    assert "`themes.md`, `releases.md`" in skill and "next-id T" in skill and "Release:" in skill
    assert "Theme:" in snippet and "Release:" in snippet
    assert "Versioning scheme:" in releases and "semver" in releases
    assert "docs/themes.md merge=pmdocs-ledger" in (SKILL / "assets" / "gitattributes").read_text(encoding="utf-8")


def test_version_is_0_12():
    assert pmdocs.VERSION == "0.12.0"


def test_skill_teaches_releasing_a_claim():
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    snippet = (SKILL / "assets" / "claude-md-snippet.md").read_text(encoding="utf-8")
    for text in (convention, skill, snippet):
        assert "claim Bnn --release" in text or "claim B07 --release" in text
    assert "Released:" in convention


def test_skill_teaches_claiming_when_design_starts():
    for path in (SKILL / "SKILL.md", SKILL / "references" / "convention.md", SKILL / "assets" / "claude-md-snippet.md"):
        assert "when design starts" in path.read_text(encoding="utf-8")


def test_skill_teaches_shipping_a_release():
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    snippet = (SKILL / "assets" / "claude-md-snippet.md").read_text(encoding="utf-8")
    assert "## Shipping a release" in convention and "ship Rnn" in convention and "version_file" in convention
    assert "ship the record, then tag" in convention
    assert "**ship a release**" in skill and "## ship a release" in skill
    # a planned release has no changelog section yet: the notes come from the skeleton
    assert "to see the release's section" not in skill
    for text in (skill, snippet):
        assert "Change:" in text and "docs/changelog.md" in text
    assert "Change:" in (TEMPLATES / "backlog.md").read_text(encoding="utf-8")
    assert "[releases]" in (TEMPLATES / "pmdocs.toml").read_text(encoding="utf-8")


def test_skill_teaches_the_status_line():
    convention = (SKILL / "references" / "convention.md").read_text(encoding="utf-8")
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    template = (TEMPLATES / "pmdocs.toml").read_text(encoding="utf-8")
    assert "## Status line" in convention and "[status]" in convention and "ready for release" in convention
    assert "|now|" in skill and "[status] line" in skill
    # B27: the template carries the setting, off, so turning it on is one word
    assert tomllib.loads(template)["status"] == {"line": False}
    assert "update" in skill and "[status]` table" in skill
