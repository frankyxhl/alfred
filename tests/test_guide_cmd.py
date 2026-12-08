import os
import sys


import pytest


from pathlib import Path
import json

from click.testing import CliRunner
from fx_alfred.cli import cli


pytestmark = [pytest.mark.cli, pytest.mark.docs, pytest.mark.integration]


def test_guide_outputs_content(sample_project, monkeypatch):
    """Guide command outputs routing content from PKG layer."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "Workflow Routing" in result.output


def test_guide_outputs_pkg_routing(sample_project, monkeypatch):
    """PKG routing doc (COR-1103) content appears in output."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "COR-1103" in result.output
    assert "Intent-Based Router" in result.output


def test_guide_outputs_usr_routing(sample_project, monkeypatch):
    """USR routing doc content appears when present."""
    user_alfred = Path.home() / ".alfred"
    user_alfred.mkdir(parents=True, exist_ok=True)
    routing_doc = user_alfred / "ALF-2207-SOP-Workflow-Routing-USR.md"
    routing_doc.write_text(
        """# SOP-2207: Workflow Routing USR

**Applies to:** All
**Status:** Active

---

USR routing test content here
"""
    )
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "ALF-2207" in result.output
    assert "USR routing test content here" in result.output


def test_guide_outputs_prj_routing(sample_project, monkeypatch):
    """PRJ routing doc content appears when present."""
    routing_doc = sample_project / "rules" / "FXA-2125-SOP-Workflow-Routing-PRJ.md"
    routing_doc.write_text(
        """# SOP-2125: Workflow Routing PRJ

**Applies to:** FXA
**Status:** Active

---

PRJ routing test content here
"""
    )
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "FXA-2125" in result.output
    assert "PRJ routing test content here" in result.output


def test_guide_skips_deprecated_routing(sample_project, monkeypatch):
    """Deprecated routing doc is not shown."""
    routing_doc = sample_project / "rules" / "FXA-2125-SOP-Workflow-Routing-PRJ.md"
    routing_doc.write_text(
        """# SOP-2125: Workflow Routing PRJ

**Applies to:** FXA
**Status:** Deprecated

---

This should not appear
"""
    )
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "This should not appear" not in result.output


def test_guide_missing_layer_shows_note(sample_project, monkeypatch):
    """Missing USR/PRJ routing doc shows note."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "no active routing document found" in result.output


def test_guide_shows_layer_separators(sample_project, monkeypatch):
    """Output contains layer separator headers."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "PKG:" in result.output


def test_guide_text_output_shows_display_labels(sample_project, monkeypatch):
    """guide text output shows display labels (PKG/USR/PRJ), not raw values.

    Guard: text mode uses SOURCE_LABELS (uppercase) for human readability.
    The JSON fix (#297) must not affect text output — the ``label`` variable
    on line 26 of guide_cmd.py is independent of the JSON ``source`` field.
    """
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    # Text output uses display labels in separator headers: "PKG:", "USR:", "PRJ:"
    assert "PKG:" in result.output

    # The raw lowercase "pkg:" must NOT appear as a section header
    # (guide_cmd.py:26 builds label from source.upper() for text output)
    for line in result.output.split("\n"):
        if line.strip().startswith("pkg:"):
            assert False, (
                f"Raw source leaked into text section header: {line.strip()!r}"
            )


def test_guide_malformed_routing_continues(sample_project, monkeypatch):
    """Malformed doc shows error, continues to next layer."""
    routing_doc = sample_project / "rules" / "FXA-2125-SOP-Workflow-Routing-PRJ.md"
    routing_doc.write_text("This is not a valid document at all")
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "malformed" in result.output.lower()


def test_guide_multi_active_warns(sample_project, monkeypatch):
    """Warning when multiple Active routing docs in same layer."""
    doc1 = sample_project / "rules" / "FXA-2125-SOP-Workflow-Routing-PRJ.md"
    doc1.write_text(
        """# SOP-2125: Workflow Routing PRJ

**Applies to:** FXA
**Status:** Active

---

First routing doc
"""
    )
    doc2 = sample_project / "rules" / "FXA-2126-SOP-Workflow-Routing-PRJ2.md"
    doc2.write_text(
        """# SOP-2126: Workflow Routing PRJ2

**Applies to:** FXA
**Status:** Active

---

Second routing doc
"""
    )
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "warning" in result.output.lower() or "Warning" in result.output


def test_guide_selects_lowest_acid(sample_project, monkeypatch):
    """When multiple Active, uses lowest ACID doc."""
    doc1 = sample_project / "rules" / "FXA-2125-SOP-Workflow-Routing-PRJ.md"
    doc1.write_text(
        """# SOP-2125: Workflow Routing PRJ

**Applies to:** FXA
**Status:** Active

---

Lowest ACID content
"""
    )
    doc2 = sample_project / "rules" / "FXA-2126-SOP-Workflow-Routing-PRJ2.md"
    doc2.write_text(
        """# SOP-2126: Workflow Routing PRJ2

**Applies to:** FXA
**Status:** Active

---

Higher ACID content
"""
    )
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "Lowest ACID content" in result.output
    assert "FXA-2125" in result.output


def test_guide_detects_routing_by_metadata_role(sample_project, monkeypatch):
    """Doc with 'Document role: routing' metadata is treated as routing doc even without filename pattern."""
    routing_doc = sample_project / "rules" / "FXA-9999-SOP-Custom-Name.md"
    routing_doc.write_text(
        """# SOP-9999: Custom Named Routing Doc

**Applies to:** FXA
**Last updated:** 2026-01-01
**Last reviewed:** 2026-01-01
**Status:** Active
**Document role:** routing

---

Metadata role routing content here
"""
    )
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "Metadata role routing content here" in result.output


def test_help_contains_quickstart():
    """af --help output contains quick-start content."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "PREFIX-ACID" in result.output or "Document Naming" in result.output
    assert "PKG" in result.output or "Layer" in result.output


def test_guide_writes_no_usage_record_by_default(sample_project, monkeypatch):
    """Usage telemetry is opt-in: `af guide` leaves ~/.alfred/logs untouched."""
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["guide"], catch_exceptions=False)

    assert result.exit_code == 0
    assert not (Path.home() / ".alfred" / "logs").exists()


def test_guide_appends_usage_record_to_user_log(
    sample_project, monkeypatch, telemetry_opt_in
):
    """Opted in, af guide records routing-doc usage in the user ledger."""
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["guide"], catch_exceptions=False)

    assert result.exit_code == 0
    files = sorted((Path.home() / ".alfred" / "logs").glob("*.jsonl"))
    assert len(files) == 1
    payload = json.loads(files[0].read_text(encoding="utf-8").strip())
    assert payload["command"] == "guide"
    assert payload["usage_kind"] == "routing_docs"
    assert payload["agent_name"] == "af"
    assert payload["refs"]
    assert payload["result_count"] == len(payload["refs"])


def test_guide_has_no_hardcoded_ceremony_footer(sample_project, monkeypatch):
    """`af guide` no longer tells agents to open replies with a COR-1402 line.

    The footer used to hard-code one project's declaration ritual; routing
    documents decide process, so the command stays neutral.
    """
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    # Pin the command's own footer, not routing-document content: a routing
    # document may legitimately mention any SOP it routes to.
    assert "Open every reply with" not in result.output
    assert "active-process line" not in result.output
    # The neutral next-step pointer is kept.
    assert "Run this at session start for routing context." in result.output
    assert "af plan" in result.output


def test_guide_logging_failure_does_not_break_command(sample_project, monkeypatch):
    """Usage telemetry is fail-open for the user-facing command."""
    monkeypatch.chdir(sample_project)

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("fx_alfred.commands.guide_cmd.append_usage_event", boom)

    result = CliRunner().invoke(cli, ["guide"], catch_exceptions=False)

    assert result.exit_code == 0
    assert "Workflow Routing" in result.output


def test_guide_unreadable_routing_doc_warns_and_continues(sample_project, monkeypatch):
    """Guide with a chmod-000 routing doc warns and continues to next layer.

    doc.resolve_resource().read_text() on a file with mode 0000 raises
    PermissionError (OSError subclass). Currently the except clause only
    catches MalformedDocumentError, so the PermissionError propagates raw.

    After fix (except widened to OSError): warns naming the file, continues
    to show PKG routing content. Skip on Windows (no Unix permissions) and
    when running as root (root bypasses permission bits).
    """
    if sys.platform == "win32":
        pytest.skip("Unix permissions not available on Windows")
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root can read 000-mode files")

    routing_doc = sample_project / "rules" / "FXA-2125-SOP-Workflow-Routing-PRJ.md"
    routing_doc.write_text(
        "# SOP-2125: Workflow Routing PRJ\n\n"
        "**Applies to:** FXA\n"
        "**Status:** Active\n\n"
        "---\n\n"
        "PRJ routing content\n"
    )
    routing_doc.chmod(0o000)

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["guide"], catch_exceptions=False)

    # Currently RED: PermissionError traceback, non-zero exit.
    # After fix: exits 0, warns about the unreadable file, PKG content intact.
    assert result.exit_code == 0
    output_lower = result.output.lower()
    assert "FXA-2125" in result.output  # file named in the warning
    assert "permission" in output_lower or "error" in output_lower
    # PKG layer routing doc still shown
    assert "COR-1103" in result.output


# ── FXA-2314: USR sub-project layer via projects.json mapping ─────────────────


def _setup_mapped_guide_context(tmp_path):
    """Build the full fixture for a mapped-root guide test.

    Layout:
        ~/.alfred/ALF-2207-SOP-Workflow-Routing-USR.md   (sole USR routing doc)
        ~/.alfred/NRV/NRV-2500-SOP-Workflow-Routing-PRJ.md  (subproject)
        ~/.alfred/projects.json  → { <ext_repo>: "NRV" }
        <ext_repo>/  (no rules/)
    """
    alfred = Path.home() / ".alfred"
    alfred.mkdir(parents=True, exist_ok=True)

    # Sole USR routing doc
    (alfred / "ALF-2207-SOP-Workflow-Routing-USR.md").write_text(
        "# SOP-2207: Workflow Routing USR\n\n"
        "**Applies to:** All\n"
        "**Status:** Active\n\n"
        "---\n\n"
        "USR routing content.\n",
        encoding="utf-8",
    )

    # Subproject routing doc
    nrv_dir = alfred / "NRV"
    nrv_dir.mkdir(exist_ok=True)
    (nrv_dir / "NRV-2500-SOP-Workflow-Routing-PRJ.md").write_text(
        "# SOP-2500: Workflow Routing PRJ\n\n"
        "**Applies to:** NRV\n"
        "**Status:** Active\n\n"
        "---\n\n"
        "NRV subproject routing content.\n",
        encoding="utf-8",
    )

    ext_repo = tmp_path / "ext_repo"
    ext_repo.mkdir(exist_ok=True)

    (alfred / "projects.json").write_text(
        json.dumps({"projects": {str(ext_repo.resolve()): "NRV"}}),
        encoding="utf-8",
    )
    return ext_repo


def test_guide_mapped_root_no_usr_layer_warning(tmp_path):
    """Mapped root: guide must NOT warn about multiple active routing docs in USR."""
    ext_repo = _setup_mapped_guide_context(tmp_path)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["guide", "--root", str(ext_repo)], catch_exceptions=False
    )
    assert result.exit_code == 0
    assert "2 active routing docs in USR layer" not in result.output, (
        "With NRV mapped as PRJ, ALF-2207 should be the sole USR routing doc "
        "— no 'multiple active' warning should appear"
    )


def test_guide_mapped_root_shows_subproject_routing_doc_under_prj(tmp_path):
    """Mapped root: guide shows the subproject routing doc in the PRJ section."""
    ext_repo = _setup_mapped_guide_context(tmp_path)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["guide", "--root", str(ext_repo)], catch_exceptions=False
    )
    assert result.exit_code == 0
    # The PRJ section header must reference NRV-2500
    assert "PRJ: NRV-2500" in result.output, (
        "Guide output must show NRV-2500 as the PRJ routing doc in a mapped context"
    )
    # The "no active routing document found" placeholder must NOT appear for PRJ
    assert "PRJ: (no active routing document found)" not in result.output


# ------------------------------------------------- FXA-2330 registry trigger


def test_guide_does_not_change_registered_project_registry(sample_project, monkeypatch):
    """Explicit registration is the only guide operation that updates the registry."""
    from fx_alfred.core.registry import load_registry

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    assert runner.invoke(cli, ["register"], catch_exceptions=False).exit_code == 0
    registry_path = Path.home() / ".alfred" / "USR-9000-REF-Project-SOP-Registry.md"
    before = registry_path.read_text(encoding="utf-8")

    result = runner.invoke(cli, ["guide"], catch_exceptions=False)
    assert result.exit_code == 0
    entries = load_registry(registry_path)
    assert [(e.prefix, e.doc_count) for e in entries] == [("ALF", 3)]
    assert entries[0].root == str(sample_project.resolve())
    assert registry_path.read_text(encoding="utf-8") == before


# ── af guide --brief and --json --content ───────────────────────────────────
#
# `af guide` prints every routing document in full. `--brief` keeps only the
# blocks that route to a document; `--json --content` adds the full text to an
# otherwise ID-only payload. Both are additive: the default output is unchanged.


_PRJ_ROUTING = """\
# SOP-2125: Workflow Routing PRJ

**Applies to:** FXA
**Status:** Active

---

## What Is It?

Project narrative that mentions no document at all.

---

## Decision Tree

```
What do you need to do?

1. Release?
   └── FXA-2102 (Release To PyPI)
```

| Intent | SOP |
|--------|-----|
| Do a thing | COR-1000 |

- Follow COR-1103 first
"""


def _write_prj_routing(sample_project, content: str) -> None:
    (sample_project / "rules" / "FXA-2125-SOP-Workflow-Routing-PRJ.md").write_text(
        content, encoding="utf-8"
    )


def test_guide_brief_prints_only_routing_blocks(sample_project, monkeypatch):
    """--brief keeps the routing rows of each layer and drops the narrative."""
    _write_prj_routing(sample_project, _PRJ_ROUTING)
    monkeypatch.chdir(sample_project)
    runner = CliRunner()

    full = runner.invoke(cli, ["guide"], catch_exceptions=False)
    brief = runner.invoke(cli, ["guide", "--brief"], catch_exceptions=False)

    assert brief.exit_code == 0
    assert "═══ PRJ: FXA-2125 Workflow Routing PRJ ═══" in brief.output
    assert "| Do a thing | COR-1000 |" in brief.output
    assert "└── FXA-2102 (Release To PyPI)" in brief.output
    assert "mentions no document at all" not in brief.output
    assert len(brief.output) < len(full.output)
    # The brief is about routing only: no next-step footer ceremony.
    assert "af setup" not in brief.output


def test_guide_brief_still_reports_empty_and_malformed_layers(
    sample_project, monkeypatch
):
    """Layer notes are mode-independent: an empty layer still says so."""
    (sample_project / "rules" / "FXA-2125-SOP-Workflow-Routing-PRJ.md").write_text(
        "not a document", encoding="utf-8"
    )
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["guide", "--brief"], catch_exceptions=False)

    assert result.exit_code == 0
    assert "USR: (no active routing document found)" in result.output
    assert "malformed" in result.output.lower()


def test_guide_brief_falls_back_to_summary_when_nothing_routes(
    sample_project, monkeypatch
):
    _write_prj_routing(
        sample_project,
        "# SOP-2125: Workflow Routing PRJ\n\n**Status:** Active\n\n---\n\n"
        "## What Is It?\n\nOnly a summary, no references.\n",
    )
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["guide", "--brief"], catch_exceptions=False)

    assert result.exit_code == 0
    assert "Only a summary, no references." in result.output


def test_guide_brief_json_adds_brief_lines(sample_project, monkeypatch):
    """--brief --json carries the same routing lines as a per-document list."""
    _write_prj_routing(sample_project, _PRJ_ROUTING)
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli, ["guide", "--brief", "--json"], catch_exceptions=False
    )

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["schema_version"] == "1"
    prj = next(d for d in data["routing_docs"] if d["doc_id"] == "FXA-2125")
    assert "| Do a thing | COR-1000 |" in prj["brief"]
    assert "- Follow COR-1103 first" in prj["brief"]
    assert not any("mentions no document" in line for line in prj["brief"])
    # Full text is only included on request.
    assert "content" not in prj


def test_guide_json_default_payload_is_unchanged(sample_project, monkeypatch):
    """Plain --json keeps the ID-only envelope (no content, no brief)."""
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["guide", "--json"], catch_exceptions=False)

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert set(data) == {"schema_version", "routing_docs"}
    assert set(data["routing_docs"][0]) == {
        "doc_id",
        "title",
        "source",
        "status",
        "role",
    }


def test_guide_json_content_adds_full_text(sample_project, monkeypatch):
    """--json --content returns each routing document verbatim."""
    _write_prj_routing(sample_project, _PRJ_ROUTING)
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli, ["guide", "--json", "--content"], catch_exceptions=False
    )

    assert result.exit_code == 0
    entries = {d["doc_id"]: d for d in json.loads(result.output)["routing_docs"]}
    assert entries["FXA-2125"]["content"] == _PRJ_ROUTING
    bundled = (
        Path(__file__).parent.parent
        / "src"
        / "fx_alfred"
        / "rules"
        / "COR-1103-SOP-Workflow-Routing.md"
    ).read_text(encoding="utf-8")
    assert entries["COR-1103"]["content"] == bundled
    assert "brief" not in entries["COR-1103"]


def test_guide_content_requires_json(sample_project, monkeypatch):
    """--content only means something for --json (text already prints content)."""
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["guide", "--content"])

    assert result.exit_code == 2
    assert "--content requires --json" in result.output


def test_guide_brief_of_the_real_bundle_is_a_fraction_of_the_full_text(
    sample_project, monkeypatch
):
    """On the bundled router alone, --brief is far smaller than the full text."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()

    full = runner.invoke(cli, ["guide"], catch_exceptions=False)
    brief = runner.invoke(cli, ["guide", "--brief"], catch_exceptions=False)

    assert brief.exit_code == 0
    assert "## Intent-Based Router" in brief.output
    assert len(brief.output) < len(full.output) / 2
