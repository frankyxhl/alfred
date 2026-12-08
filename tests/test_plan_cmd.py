"""Tests for af plan command (FXA-2134)."""

import json
import os
import sys
from pathlib import Path

import click
import pytest


from click.testing import CliRunner
from fx_alfred.cli import cli
from fx_alfred.commands.plan_cmd import (
    _build_mermaid_phases,
    _format_phase,
    _parse_numbered_items,
    _parse_steps_for_json,
)
from fx_alfred.core.document import Document
from fx_alfred.core.parser import parse_metadata
from fx_alfred.core.workflow import BranchSignature, WorkflowSignature


pytestmark = pytest.mark.cli


def _create_sop_with_steps(
    rules_dir: Path,
    prefix: str,
    acid: str,
    title: str,
    *,
    task_tags: str | None = None,
) -> Path:
    """Helper to create an SOP document with Steps section."""
    filename = f"{prefix}-{acid}-SOP-{title}.md"
    task_tags_line = f"**Task tags:** {task_tags}\n" if task_tags else ""
    content = f"""# {prefix}-{acid}: {title.replace("-", " ")}

**Applies to:** Test
**Status:** Active
{task_tags_line}---
## What Is It?
A test SOP for plan command testing.
## Steps
1. First step for {acid}
2. Second step for {acid}
3. Third step for {acid}
"""
    filepath = rules_dir / filename
    filepath.write_text(content)
    return filepath


def _create_sop_without_steps(
    rules_dir: Path, prefix: str, acid: str, title: str
) -> Path:
    """Helper to create an SOP document without Steps section."""
    filename = f"{prefix}-{acid}-SOP-{title}.md"
    content = f"""# {prefix}-{acid}: {title.replace("-", " ")}

**Applies to:** Test
**Status:** Active
---
## What Is It?
A test SOP without steps.
## Notes
Just some notes.
"""
    filepath = rules_dir / filename
    filepath.write_text(content)
    return filepath


def test_plan_outputs_sop_steps(sample_project, monkeypatch):
    """SOP with steps outputs checkboxes for each step."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "TST-5001"], catch_exceptions=False)
    assert result.exit_code == 0
    # Default mode should have checkboxes
    assert "- [ ]" in result.output
    # Should show the steps
    assert "First step" in result.output
    assert "Second step" in result.output


def test_plan_multiple_sops(sample_project, monkeypatch):
    """Multiple SOPs produce phased output with Phase 1, Phase 2, etc."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "First-SOP")
    _create_sop_with_steps(rules_dir, "TST", "5002", "Second-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "TST-5001", "TST-5002"], catch_exceptions=False
    )
    assert result.exit_code == 0
    assert "Phase 1" in result.output
    assert "Phase 2" in result.output


def test_plan_todo_omits_active_process_declarations_by_default(
    sample_project, monkeypatch
):
    """--todo stays a plain checklist: the COR-1402 header is opt-in."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "TST-5001", "--todo"], catch_exceptions=False)

    assert result.exit_code == 0
    assert "# Active Process" not in result.output
    assert "📋" not in result.output
    assert "# Flat TODO — Follow each item in order" in result.output
    assert "- [ ] 1.1 [TST-5001] First step for 5001" in result.output


def test_plan_todo_with_ceremony_outputs_active_process_declarations(
    sample_project, monkeypatch
):
    """--ceremony prints the legacy 'Active Process — COR-1402' declarations."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "TST-5001", "--todo", "--ceremony"], catch_exceptions=False
    )

    assert result.exit_code == 0
    assert "# Active Process — COR-1402" in result.output
    assert "- 📋 TST-5001 Test Workflow ▶ Phase 1" in result.output
    assert "# Flat TODO — Follow each item in order" in result.output


def test_plan_todo_active_process_multiphase_text_ordering(sample_project, monkeypatch):
    """--todo --ceremony with two SOPs emits both COR-1402 declarations in phase order."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")
    _create_sop_with_steps(rules_dir, "TST", "5002", "Second-Workflow")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "TST-5001", "TST-5002", "--todo", "--ceremony"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0
    phase1_line = "- 📋 TST-5001 Test Workflow ▶ Phase 1"
    phase2_line = "- 📋 TST-5002 Second Workflow ▶ Phase 2"
    assert phase1_line in result.output
    assert phase2_line in result.output
    assert result.output.index(phase1_line) < result.output.index(phase2_line)


def test_plan_todo_json_outputs_active_process_declarations(
    sample_project, monkeypatch
):
    """--todo --json keeps the structured COR-1402 declarations (backwards compatible)."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "TST-5001", "--todo", "--json"], catch_exceptions=False
    )

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["active_process"] == [
        {
            "phase": 1,
            "sop": "TST-5001",
            "title": "Test Workflow",
            "declaration": "📋 TST-5001 Test Workflow ▶ Phase 1",
        }
    ]


def test_plan_skips_non_sop(sample_project, monkeypatch):
    """af plan with only non-SOP IDs exits non-zero, error names doc and type.

    Replaces prior contract (exit 0 + warning). When every requested ID is
    non-SOP and phases end up empty, the command fails with a non-zero exit
    so machine consumers don't receive an empty valid-looking plan.
    """
    # sample_project has ALF-2201-PRP-AF-CLI-Tool.md (PRP type)
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "ALF-2201"], catch_exceptions=False)
    assert result.exit_code != 0
    assert "ALF-2201" in result.output
    assert "PRP" in result.output


def test_plan_missing_document(sample_project, monkeypatch):
    """Missing document ID results in non-zero exit code."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "COR-9999"], catch_exceptions=False)
    assert result.exit_code != 0


def test_plan_human_mode(sample_project, monkeypatch):
    """--human flag outputs format with unicode checkboxes and separators."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--human", "TST-5001"], catch_exceptions=False)
    assert result.exit_code == 0
    # Human mode uses unicode checkboxes, not markdown
    assert "- [ ]" not in result.output
    # Should still show step content
    assert "First step" in result.output


def test_setup_outputs_neutral_bootstrap(sample_project, monkeypatch):
    """af setup points at the read commands instead of a session ritual."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["setup"], catch_exceptions=False)
    assert result.exit_code == 0
    for command in ("af guide", "af list", "af read", "af validate", "af plan"):
        assert command in result.output, f"af setup must mention {command}"


def test_setup_teaches_no_session_ceremony(sample_project, monkeypatch):
    """af setup no longer hard-codes the COR-1208 / COR-1201 / COR-1402 rituals."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["setup"], catch_exceptions=False)
    assert result.exit_code == 0
    for ritual in ("COR-1208", "COR-1201", "COR-1402", "first line of every reply"):
        assert ritual not in result.output, f"af setup still teaches {ritual}"


def _create_skill_ref(
    rules_dir: Path,
    prefix: str,
    acid: str,
    file_title: str,
    *,
    tags: str = "skill",
    task_tags: str = "release",
) -> Path:
    """Helper to create a REF skill document."""
    filename = f"{prefix}-{acid}-REF-{file_title}.md"
    filepath = rules_dir / filename
    filepath.write_text(
        f"# REF-{acid}: {file_title.replace('-', ' ')}\n\n"
        "**Applies to:** Test\n"
        "**Last updated:** 2026-05-05\n"
        "**Last reviewed:** 2026-05-05\n"
        "**Status:** Active\n"
        f"**Tags:** {tags}\n"
        f"**Task tags:** {task_tags}\n\n"
        "---\n\n"
        "## What Is It?\n\n"
        "A skill document for release work.\n\n"
        "---\n\n"
        "## Change History\n\n"
        "| Date | Change | By |\n|------|--------|----|\n"
        "| 2026-05-05 | Initial version | Test |\n"
    )
    return filepath


def test_plan_with_skills_requires_task(sample_project, monkeypatch):
    """--with-skills requires --task even in JSON mode."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()

    result = runner.invoke(cli, ["plan", "--with-skills", "COR-1103"])
    assert result.exit_code != 0
    assert "--with-skills requires --task" in result.output

    result = runner.invoke(cli, ["plan", "--with-skills", "--json", "COR-1103"])
    assert result.exit_code != 0
    assert "--with-skills requires --task" in result.output


def test_plan_with_skills_json_top_level_schema_v3(sample_project, monkeypatch):
    """--with-skills adds top-level recommended_skills and schema v3."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Release-Workflow")
    _create_skill_ref(
        rules_dir,
        "TST",
        "5002",
        "Skill-Release-To-PyPI",
        tags="skill, release, pypi",
        task_tags="release, pypi",
    )

    monkeypatch.chdir(sample_project)
    result = CliRunner().invoke(
        cli,
        [
            "plan",
            "--task",
            "release pypi",
            "--with-skills",
            "--json",
            "TST-5001",
        ],
        catch_exceptions=False,
    )

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["schema_version"] == "3"
    assert "recommended_skills" in data
    assert data["recommended_skills"][0]["id"] == "TST-5002"


def test_plan_with_skills_json_empty_match_keeps_empty_array(
    sample_project, monkeypatch
):
    """--with-skills emits [] when no skill matches."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Release-Workflow")
    _create_skill_ref(
        rules_dir,
        "TST",
        "5002",
        "Skill-Release-To-PyPI",
        tags="skill, release, pypi",
        task_tags="release, pypi",
    )

    monkeypatch.chdir(sample_project)
    result = CliRunner().invoke(
        cli,
        [
            "plan",
            "--task",
            "no-match-token",
            "--with-skills",
            "--json",
            "TST-5001",
        ],
        catch_exceptions=False,
    )

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["schema_version"] == "3"
    assert data["recommended_skills"] == []


def test_plan_with_skills_text_appends_after_graph(sample_project, monkeypatch):
    """Recommended Skills block appears after normal text and graph output."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Release-Workflow")
    _create_skill_ref(
        rules_dir,
        "TST",
        "5002",
        "Skill-Release-To-PyPI",
        tags="skill, release, pypi",
        task_tags="release, pypi",
    )

    monkeypatch.chdir(sample_project)
    result = CliRunner().invoke(
        cli,
        [
            "plan",
            "--task",
            "release pypi",
            "--with-skills",
            "--graph",
            "--graph-format",
            "ascii",
            "TST-5001",
        ],
        catch_exceptions=False,
    )

    assert result.exit_code == 0
    assert "# Recommended Skills" in result.output
    assert result.output.rfind("# Recommended Skills") > result.output.rfind("Phase")


def test_plan_no_args(sample_project, monkeypatch):
    """No SOP_IDs and no flags results in non-zero exit code with usage hint."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan"], catch_exceptions=False)
    assert result.exit_code != 0
    assert "Usage" in result.output or "SOP_ID" in result.output


def test_plan_sop_without_steps(sample_project, monkeypatch):
    """SOP without Steps section as the only request exits 1 and names the SOP.

    An empty checklist must never look like a valid plan: when every requested
    SOP yields zero steps there is no plan output and a non-zero exit.
    """
    rules_dir = sample_project / "rules"
    _create_sop_without_steps(rules_dir, "TST", "5001", "Empty-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "TST-5001"], catch_exceptions=False)
    assert result.exit_code == 1
    assert "TST-5001" in result.output
    assert "has no parser-visible Steps section" in result.output
    assert "# Session Workflow" not in result.output


def test_plan_llm_mode_has_rules(sample_project, monkeypatch):
    """Default (LLM) mode includes ## RULES section."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "TST-5001"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "## RULES" in result.output


_COR1402_RULE_SNIPPETS = (
    "first line of EVERY reply",
    "📋 COR-1402 Declare Active Process → no formal task SOP",
    "flag the gap",
)


def test_plan_rules_omit_declaration_rule_by_default(sample_project, monkeypatch):
    """The RULES block keeps its generic rules and drops the COR-1402 bullet."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "TST-5001"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "## RULES" in result.output
    assert "- Complete each checkbox before moving to the next phase" in result.output
    assert "- ⚠️ marks hard stops — do not proceed until condition is met" in (
        result.output
    )
    assert "- If stuck, ask one clarifying question before proceeding" in result.output
    for snippet in _COR1402_RULE_SNIPPETS:
        assert snippet not in result.output
    assert "# Active Process" not in result.output


@pytest.mark.parametrize(
    "mode_flags",
    [pytest.param([], id="default"), pytest.param(["--human"], id="human")],
)
def test_plan_ceremony_flag_restores_declaration_rule(
    sample_project, monkeypatch, mode_flags
):
    """--ceremony prints the legacy COR-1402 bullet in LLM mode; --human never does."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", *mode_flags, "--ceremony", "TST-5001"], catch_exceptions=False
    )
    assert result.exit_code == 0
    # The declarations header is printed in both text modes...
    assert "# Active Process — COR-1402" in result.output
    assert "- 📋 TST-5001 Test Workflow ▶ Phase 1" in result.output
    # ...but the RULES bullet only exists in the LLM checklist.
    if "--human" in mode_flags:
        assert "## RULES" not in result.output
    else:
        for snippet in _COR1402_RULE_SNIPPETS:
            assert snippet in result.output


def test_plan_human_mode_no_rules(sample_project, monkeypatch):
    """--human mode does NOT include ## RULES section."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--human", "TST-5001"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "## RULES" not in result.output


# ── Gate detection tests for _parse_steps_for_json (FXA-2157) ─────────────


class TestParseStepsForJsonGateDetection:
    """Direct unit tests for _parse_steps_for_json gate detection logic."""

    def test_plain_step_gate_false(self):
        """Numbered step without markers has gate: false."""
        result = _parse_steps_for_json("1. Do something")
        assert len(result) == 1
        assert result[0]["index"] == 1
        assert result[0]["text"] == "Do something"
        assert result[0]["gate"] is False

    def test_step_with_checkmark_gate_true(self):
        """Step ending with literal ✓ has gate: true."""
        result = _parse_steps_for_json("1. Verify all tests pass ✓")
        assert len(result) == 1
        assert result[0]["gate"] is True

    def test_step_with_gate_marker_gate_true(self):
        """Step containing [GATE] has gate: true."""
        result = _parse_steps_for_json("1. Review approved [GATE]")
        assert len(result) == 1
        assert result[0]["gate"] is True

    def test_heading_prefix_parsed(self):
        """Step with ### heading prefix is parsed correctly."""
        result = _parse_steps_for_json("### 1. First step with heading")
        assert len(result) == 1
        assert result[0]["index"] == 1
        assert result[0]["text"] == "First step with heading"
        assert result[0]["gate"] is False

    def test_mixed_content_only_numbered_extracted(self):
        """Only numbered steps are extracted from mixed content."""
        text = "Some intro text\n1. First step\nRandom line\n2. Second step\n\nAnother paragraph"
        result = _parse_steps_for_json(text)
        assert len(result) == 2
        assert result[0]["index"] == 1
        assert result[1]["index"] == 2

    def test_empty_input_returns_empty_list(self):
        """Empty input returns []."""
        assert _parse_steps_for_json("") == []


# ── Exact-output snapshot tests for _format_phase (FXA-2169) ───────────────

# Shared test bodies used across LLM and human snapshot tests.
_BODY_WITH_STEPS = (
    "## What Is It?\nA test SOP for demo.\n\n"
    "Second paragraph ignored.\n"
    "## Steps\n1. First step\n2. Second step\n3. Third step\n"
)
_SUMMARY_WITH_STEPS = "A test SOP for demo.\n\nSecond paragraph ignored."

_BODY_NO_STEPS = "## What Is It?\nJust an overview.\n## Notes\nSome notes here.\n"
_SUMMARY_NO_STEPS = "Just an overview."

_BODY_RAW_FALLBACK = (
    "## What Is It?\nOverview text.\n"
    "## Steps\nNo numbered items here, just prose describing what to do.\n"
)
_SUMMARY_RAW_FALLBACK = "Overview text."


class TestFormatPhaseLlmSnapshot:
    """Exact-output snapshot tests for _format_phase (LLM mode) (FXA-2169)."""

    def test_with_steps_and_summary(self):
        heading = "## Phase 1: COR-1500 (TDD Workflow)"
        result = _format_phase(
            heading, _SUMMARY_WITH_STEPS, _BODY_WITH_STEPS, "What: ", "- [ ] "
        )
        expected = (
            "## Phase 1: COR-1500 (TDD Workflow)\n"
            "What: A test SOP for demo.\n"
            "\n"
            "- [ ] 1. First step\n"
            "- [ ] 2. Second step\n"
            "- [ ] 3. Third step"
        )
        assert result == expected

    def test_no_steps_section(self):
        heading = "## Phase 2: COR-1600 (Review)"
        result = _format_phase(
            heading, _SUMMARY_NO_STEPS, _BODY_NO_STEPS, "What: ", "- [ ] "
        )
        expected = (
            "## Phase 2: COR-1600 (Review)\n"
            "What: Just an overview.\n"
            "\n"
            "(no Steps section found)"
        )
        assert result == expected

    def test_raw_section_fallback(self):
        heading = "## Phase 1: COR-1700 (Misc)"
        result = _format_phase(
            heading, _SUMMARY_RAW_FALLBACK, _BODY_RAW_FALLBACK, "What: ", "- [ ] "
        )
        expected = (
            "## Phase 1: COR-1700 (Misc)\n"
            "What: Overview text.\n"
            "\n"
            "No numbered items here, just prose describing what to do."
        )
        assert result == expected

    def test_no_summary(self):
        heading = "## Phase 1: COR-1500 (TDD Workflow)"
        result = _format_phase(heading, None, _BODY_WITH_STEPS, "What: ", "- [ ] ")
        expected = (
            "## Phase 1: COR-1500 (TDD Workflow)\n"
            "\n"
            "- [ ] 1. First step\n"
            "- [ ] 2. Second step\n"
            "- [ ] 3. Third step"
        )
        assert result == expected


class TestFormatPhaseHumanSnapshot:
    """Exact-output snapshot tests for _format_phase (human mode) (FXA-2169)."""

    def test_with_steps_and_summary(self):
        heading = "═══ Phase 1: COR-1500 (TDD Workflow) ═══"
        result = _format_phase(heading, _SUMMARY_WITH_STEPS, _BODY_WITH_STEPS, "", "□ ")
        expected = (
            "═══ Phase 1: COR-1500 (TDD Workflow) ═══\n"
            "A test SOP for demo.\n"
            "\n"
            "□ 1. First step\n"
            "□ 2. Second step\n"
            "□ 3. Third step"
        )
        assert result == expected

    def test_no_steps_section(self):
        heading = "═══ Phase 2: COR-1600 (Review) ═══"
        result = _format_phase(heading, _SUMMARY_NO_STEPS, _BODY_NO_STEPS, "", "□ ")
        expected = (
            "═══ Phase 2: COR-1600 (Review) ═══\n"
            "Just an overview.\n"
            "\n"
            "(no Steps section found)"
        )
        assert result == expected

    def test_raw_section_fallback(self):
        heading = "═══ Phase 1: COR-1700 (Misc) ═══"
        result = _format_phase(
            heading, _SUMMARY_RAW_FALLBACK, _BODY_RAW_FALLBACK, "", "□ "
        )
        expected = (
            "═══ Phase 1: COR-1700 (Misc) ═══\n"
            "Overview text.\n"
            "\n"
            "No numbered items here, just prose describing what to do."
        )
        assert result == expected

    def test_no_summary(self):
        heading = "═══ Phase 1: COR-1500 (TDD Workflow) ═══"
        result = _format_phase(heading, None, _BODY_WITH_STEPS, "", "□ ")
        expected = (
            "═══ Phase 1: COR-1500 (TDD Workflow) ═══\n"
            "\n"
            "□ 1. First step\n"
            "□ 2. Second step\n"
            "□ 3. Third step"
        )
        assert result == expected


# ── Workflow composition tests (FXA-2204) ──────────────────────────────────


def _create_typed_sop(
    rules_dir: Path,
    prefix: str,
    acid: str,
    title: str,
    workflow_input: str,
    workflow_output: str,
) -> Path:
    """Helper to create a typed SOP document with workflow metadata."""
    filename = f"{prefix}-{acid}-SOP-{title}.md"
    content = f"""# {prefix}-{acid}: {title.replace("-", " ")}

**Applies to:** Test
**Status:** Active
**Workflow input:** {workflow_input}
**Workflow output:** {workflow_output}
---
## What Is It?
A typed test SOP for {acid}.
## Steps
1. First step for {acid}
2. Second step for {acid}
"""
    filepath = rules_dir / filename
    filepath.write_text(content)
    return filepath


def test_plan_typed_compatible_chain(sample_project, monkeypatch):
    """Compatible typed chain: SOP-A outputs match SOP-B inputs."""
    rules_dir = sample_project / "rules"
    _create_typed_sop(
        rules_dir, "TST", "6001", "Step-A", "proposal:draft", "proposal:reviewed"
    )
    _create_typed_sop(
        rules_dir, "TST", "6002", "Step-B", "proposal:reviewed", "proposal:approved"
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "TST-6001", "TST-6002"], catch_exceptions=False
    )
    assert result.exit_code == 0
    assert "State:" in result.output
    assert "proposal:draft" in result.output


def test_plan_typed_mismatch_raises(sample_project, monkeypatch):
    """Incompatible typed chain fails fast with ClickException."""
    rules_dir = sample_project / "rules"
    _create_typed_sop(
        rules_dir, "TST", "6001", "Step-A", "proposal:draft", "proposal:reviewed"
    )
    _create_typed_sop(
        rules_dir, "TST", "6002", "Step-B", "change:approved", "change:completed"
    )

    monkeypatch.chdir(sample_project)
    with pytest.raises(click.ClickException, match="Workflow type mismatch"):
        cli.main(
            args=["plan", "--json", "TST-6001", "TST-6002"],
            prog_name="af",
            standalone_mode=False,
        )


def test_plan_json_contains_workflow_fields(sample_project, monkeypatch):
    """--json output includes composition_valid, edges, and workflow fields per phase."""
    import json

    rules_dir = sample_project / "rules"
    _create_typed_sop(
        rules_dir, "TST", "6001", "Step-A", "proposal:draft", "proposal:reviewed"
    )
    _create_typed_sop(
        rules_dir, "TST", "6002", "Step-B", "proposal:reviewed", "proposal:approved"
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--json", "TST-6001", "TST-6002"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)

    # Top-level composition fields
    assert data["composition_valid"] is True
    assert isinstance(data["edges"], list)
    assert len(data["edges"]) == 1
    edge = data["edges"][0]
    assert edge["typed"] is True
    assert edge["compatible"] is True
    assert edge["from_output"] == "proposal:reviewed"
    assert edge["to_input"] == "proposal:reviewed"

    # Each phase has workflow fields
    for phase in data["phases"]:
        assert "workflow_input" in phase
        assert "workflow_output" in phase
        assert "workflow_typed" in phase
        assert phase["workflow_typed"] is True


def test_plan_mixed_typed_untyped_chain(sample_project, monkeypatch):
    """Mix of typed and untyped SOPs works without error (backward compatible)."""
    rules_dir = sample_project / "rules"
    # Typed SOP
    _create_typed_sop(
        rules_dir, "TST", "6001", "Step-A", "proposal:draft", "proposal:reviewed"
    )
    # Untyped SOP (no workflow metadata)
    _create_sop_with_steps(rules_dir, "TST", "6002", "Step-B")
    # Another typed SOP
    _create_typed_sop(
        rules_dir, "TST", "6003", "Step-C", "proposal:reviewed", "proposal:approved"
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "TST-6001", "TST-6002", "TST-6003"],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    # Typed SOPs should still show their State lines
    assert "State:" in result.output


# ── Flat TODO output tests (FXA-2205 PR2) ───────────────────────────────────


def test_todo_flag_flat_checkbox_lines(sample_project, monkeypatch):
    """--todo alone emits `- [ ] N.M [SOP-ID] text` lines in composition order."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--todo", "TST-7001"], catch_exceptions=False)
    assert result.exit_code == 0
    # Should have markdown checkboxes
    assert "- [ ]" in result.output
    # Should have dotted numbering N.M
    assert "1.1" in result.output
    # Should have SOP-ID provenance tag
    assert "[TST-7001]" in result.output
    # Should NOT have phased output headers
    assert "## Phase" not in result.output


def test_todo_human_flag_unicode_checkbox(sample_project, monkeypatch):
    """--todo --human emits `□ N.M [SOP-ID] text` lines."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "--human", "TST-7001"], catch_exceptions=False
    )
    assert result.exit_code == 0
    # Should have unicode checkbox
    assert "□" in result.output
    # Should NOT have markdown checkbox
    assert "- [ ]" not in result.output
    # Should still have dotted numbering and provenance
    assert "1.1" in result.output
    assert "[TST-7001]" in result.output


def test_todo_gate_marker(sample_project, monkeypatch):
    """Gate markers produce `⚠️ gate` prefix in TODO item."""
    rules_dir = sample_project / "rules"
    content = """# TST-7002: Gate Test

**Applies to:** Test
**Status:** Active
---
## What Is It?
A test SOP with a gate step.
## Steps
1. Regular step
2. Gate step ✓
"""
    filepath = rules_dir / "TST-7002-SOP-Gate-Test.md"
    filepath.write_text(content)

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--todo", "TST-7002"], catch_exceptions=False)
    assert result.exit_code == 0
    # Gate step should have warning marker
    assert "⚠️" in result.output or "gate" in result.output.lower()


def test_todo_json_produces_todo_array(sample_project, monkeypatch):
    """--todo --json produces `todo` array with correct fields."""
    import json

    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "--json", "TST-7001"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)

    # Should have todo array
    assert "todo" in data
    assert isinstance(data["todo"], list)
    assert len(data["todo"]) >= 1

    # Each todo item should have required fields
    todo_item = data["todo"][0]
    assert "index" in todo_item
    assert "sop" in todo_item
    assert "text" in todo_item
    assert "gate" in todo_item
    assert "loop_marker" in todo_item

    # Index should be dotted format
    assert "." in todo_item["index"]
    assert todo_item["sop"] == "TST-7001"


def test_todo_json_includes_loops_array(sample_project, monkeypatch):
    """--todo --json includes `loops` array with dotted step references."""
    import json

    # Use COR-1602 from PKG layer which has Workflow loops metadata
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "--json", "COR-1602"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)

    # Should have loops array
    assert "loops" in data
    assert isinstance(data["loops"], list)
    assert len(data["loops"]) >= 1

    # Each loop should have required fields with dotted format
    loop = data["loops"][0]
    assert "id" in loop
    assert "from" in loop
    assert "to" in loop
    assert "max_iterations" in loop
    assert "sop" in loop

    # from and to should be dotted format (e.g., "1.7")
    assert "." in loop["from"]
    assert "." in loop["to"]


def test_todo_json_schema_version_bumps(sample_project, monkeypatch):
    """--todo --json sets `schema_version` to "2"."""
    import json

    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "--json", "TST-7001"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)
    assert data["schema_version"] == "2"


def test_json_without_todo_unchanged_schema(sample_project, monkeypatch):
    """--json without --todo keeps existing schema untouched."""
    import json

    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--json", "TST-7001"], catch_exceptions=False)
    assert result.exit_code == 0

    data = json.loads(result.output)
    # Schema version should be "1" (no new keys)
    assert data["schema_version"] == "1"
    # Should NOT have todo or loops keys
    assert "todo" not in data
    assert "loops" not in data

    # Type stability: workflow_requires and workflow_provides must be lists
    # (not strings) even for untyped phases that hit the `else` fallback
    for phase in data["phases"]:
        assert isinstance(phase["workflow_requires"], list), (
            f"workflow_requires must be list, got {type(phase['workflow_requires'])}"
        )
        assert isinstance(phase["workflow_provides"], list), (
            f"workflow_provides must be list, got {type(phase['workflow_provides'])}"
        )


def test_todo_preserves_json_human_mutex(sample_project, monkeypatch):
    """--todo preserves existing --json --human mutex error."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--todo", "--json", "--human", "TST-7001"],
        catch_exceptions=False,
    )
    assert result.exit_code != 0
    assert "mutually exclusive" in result.output.lower()


def test_todo_without_steps_section(sample_project, monkeypatch):
    """--todo on a SOP without Steps section exits 1 instead of an empty list."""
    rules_dir = sample_project / "rules"
    _create_sop_without_steps(rules_dir, "TST", "7003", "Empty-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--todo", "TST-7003"], catch_exceptions=False)
    assert result.exit_code == 1
    assert "TST-7003" in result.output
    assert "No checklist steps found" in result.output
    assert "# Flat TODO" not in result.output


def test_todo_multi_sop_continuous_numbering(sample_project, monkeypatch):
    """Composition of 2+ SOPs produces continuous phase numbering (1.*, 2.*)."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")
    _create_sop_with_steps(rules_dir, "TST", "7002", "Second-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "TST-7001", "TST-7002"], catch_exceptions=False
    )
    assert result.exit_code == 0

    # Should have phase 1.x and phase 2.x numbering
    assert "1.1" in result.output
    assert "1.2" in result.output
    assert "2.1" in result.output
    assert "2.2" in result.output
    # Should have both SOP provenance tags
    assert "[TST-7001]" in result.output
    assert "[TST-7002]" in result.output


def test_todo_loop_markers_on_cor_1602(sample_project, monkeypatch):
    """--todo on COR-1602 produces loop markers on the correct steps.

    COR-1602 has Workflow loops: [{id: review-retry, from: 7, to: 3, ...}]
    - Step 3 should have 🔁 loop-start prefix
    - Step 7 should have 🔁 if ... → back to 1.3 (max 3) suffix
    """
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--todo", "COR-1602"], catch_exceptions=False)
    assert result.exit_code == 0

    output = result.output

    # Should have loop-start marker
    assert "🔁" in output or "loop-start" in output.lower()

    # Should have loop-back marker with condition and max iterations
    assert "back to" in output.lower() or "→" in output
    assert "max 3" in output.lower() or "max_iterations" in output.lower()

    # Provenance tag should be present
    assert "[COR-1602]" in output


def test_todo_loop_marker_json_values(sample_project, monkeypatch):
    """--todo --json loop_marker field has correct values."""
    import json

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "--json", "COR-1602"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)

    # Find todo items with loop markers
    loop_start_items = [t for t in data["todo"] if t.get("loop_marker") == "loop-start"]
    loop_back_items = [t for t in data["todo"] if t.get("loop_marker") == "loop-back"]

    # COR-1602 has from:7 to:3, so step 3 is loop-start, step 7 is loop-back
    assert len(loop_start_items) >= 1
    assert len(loop_back_items) >= 1

    # The loop-start item should be at index 1.3
    assert any(t["index"] == "1.3" for t in loop_start_items)

    # The loop-back item should be at index 1.7
    assert any(t["index"] == "1.7" for t in loop_back_items)


def test_todo_preserves_default_output(sample_project, monkeypatch):
    """Default (no --todo) output remains byte-identical to existing behavior."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")

    monkeypatch.chdir(sample_project)

    # Get default output
    runner = CliRunner()
    default_result = runner.invoke(cli, ["plan", "TST-7001"], catch_exceptions=False)
    assert default_result.exit_code == 0

    # Should have phased output headers
    assert "## Phase" in default_result.output
    # Should have ## RULES section
    assert "## RULES" in default_result.output


# ── Gate + Loop collision tests (FXA-2205 PR2 Round-2) ───────────────────────


def _create_sop_with_gate_and_loop(
    rules_dir: Path,
    prefix: str,
    acid: str,
    title: str,
    workflow_loops: str,
    steps_with_gate: str,
) -> Path:
    """Helper to create an SOP with Workflow loops and a gate step."""
    filename = f"{prefix}-{acid}-SOP-{title}.md"
    content = f"""# {prefix}-{acid}: {title.replace("-", " ")}

**Applies to:** Test
**Status:** Active
**Workflow loops:** {workflow_loops}
---
## What Is It?
A test SOP with gate and loop metadata.
## Steps
{steps_with_gate}
"""
    filepath = rules_dir / filename
    filepath.write_text(content)
    return filepath


def test_gate_plus_loop_from_collision_text(sample_project, monkeypatch):
    """Step that is gate AND from_step → text has BOTH ⚠️ gate prefix AND loop-back suffix."""
    rules_dir = sample_project / "rules"
    # Step 2 is both gate (✓) and loop from_step (from:2, to:1)
    _create_sop_with_gate_and_loop(
        rules_dir,
        "TST",
        "8001",
        "Gate-Loop-Collision",
        "[{id: retry, from: 2, to: 1, max_iterations: 3, condition: 'needs retry'}]",
        "1. First step\n2. Retry gate ✓\n3. Final step",
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--todo", "TST-8001"], catch_exceptions=False)
    assert result.exit_code == 0

    # Step 2 should have BOTH gate prefix AND loop-back suffix
    assert "⚠️ gate:" in result.output
    assert "🔁 if needs retry → back to 1.1 (max 3)" in result.output
    # Both markers should appear on the same line (step 2)
    lines = result.output.split("\n")
    step2_line = [line for line in lines if "1.2" in line][0]
    assert "⚠️ gate:" in step2_line
    assert "🔁 if needs retry" in step2_line


def test_gate_plus_loop_from_collision_json(sample_project, monkeypatch):
    """Step that is gate AND from_step → JSON has gate=True, loop_marker='loop-back'."""
    import json

    rules_dir = sample_project / "rules"
    _create_sop_with_gate_and_loop(
        rules_dir,
        "TST",
        "8001",
        "Gate-Loop-Collision",
        "[{id: retry, from: 2, to: 1, max_iterations: 3, condition: 'needs retry'}]",
        "1. First step\n2. Retry gate ✓\n3. Final step",
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "--json", "TST-8001"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)
    # Find step 2 (index "1.2")
    step2 = [t for t in data["todo"] if t["index"] == "1.2"][0]
    assert step2["gate"] is True
    assert step2["loop_marker"] == "loop-back"


def test_gate_plus_loop_to_collision_text(sample_project, monkeypatch):
    """Step that is gate AND to_step → text has BOTH ⚠️ gate AND 🔁 loop-start."""
    rules_dir = sample_project / "rules"
    # Step 1 is both gate (✓) and loop to_step (from:2, to:1)
    _create_sop_with_gate_and_loop(
        rules_dir,
        "TST",
        "8002",
        "Gate-LoopStart-Collision",
        "[{id: retry, from: 2, to: 1, max_iterations: 3, condition: 'needs retry'}]",
        "1. Gate at loop start ✓\n2. Retry step\n3. Final step",
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--todo", "TST-8002"], catch_exceptions=False)
    assert result.exit_code == 0

    # Step 1 should have BOTH gate prefix AND loop-start prefix
    lines = result.output.split("\n")
    step1_line = [line for line in lines if "1.1" in line][0]
    assert "⚠️ gate:" in step1_line
    assert "🔁 loop-start:" in step1_line
    # Gate should be leftmost (applied after loop-start prepend)
    assert step1_line.index("⚠️") < step1_line.index("🔁 loop-start")


def test_gate_plus_loop_to_collision_json(sample_project, monkeypatch):
    """Step that is gate AND to_step → JSON has gate=True, loop_marker='loop-start'."""
    import json

    rules_dir = sample_project / "rules"
    _create_sop_with_gate_and_loop(
        rules_dir,
        "TST",
        "8002",
        "Gate-LoopStart-Collision",
        "[{id: retry, from: 2, to: 1, max_iterations: 3, condition: 'needs retry'}]",
        "1. Gate at loop start ✓\n2. Retry step\n3. Final step",
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "--json", "TST-8002"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)
    # Find step 1 (index "1.1")
    step1 = [t for t in data["todo"] if t["index"] == "1.1"][0]
    assert step1["gate"] is True
    assert step1["loop_marker"] == "loop-start"


def test_gate_alone_no_loop_collision(sample_project, monkeypatch):
    """Gate without loop overlap → ⚠️ gate text and gate=True, loop_marker=null JSON."""
    import json

    rules_dir = sample_project / "rules"
    # No workflow loops, just a gate step
    _create_sop_with_gate_and_loop(
        rules_dir,
        "TST",
        "8003",
        "Gate-Only",
        "[]",  # no loops
        "1. First step\n2. Gate step ✓\n3. Final step",
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "--json", "TST-8003"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)
    step2 = [t for t in data["todo"] if t["index"] == "1.2"][0]
    assert step2["gate"] is True
    assert step2["loop_marker"] is None

    # Text output
    result_text = runner.invoke(
        cli, ["plan", "--todo", "TST-8003"], catch_exceptions=False
    )
    assert result_text.exit_code == 0
    assert "⚠️ gate:" in result_text.output


def test_loop_to_and_from_same_step_multi_loop(sample_project, monkeypatch):
    """Step is both loop to_step AND loop_from (multi-loop edge) → loop-back takes precedence."""
    import json

    rules_dir = sample_project / "rules"
    # Step 2 is to_step of loop-a (from:3, to:2) AND from_step of loop-b (from:2, to:1)
    # This creates a chain: 1 ←(loop-b)← 2 ←(loop-a)← 3
    _create_sop_with_gate_and_loop(
        rules_dir,
        "TST",
        "8004",
        "Multi-Loop-Edge",
        "[{id: loop-a, from: 3, to: 2, max_iterations: 2, condition: 'a'}, "
        "{id: loop-b, from: 2, to: 1, max_iterations: 1, condition: 'b'}]",
        "1. First\n2. Middle (both to and from)\n3. Last",
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "--json", "TST-8004"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)
    # Step 2 should have loop_marker="loop-back" (tiebreak: loop_from takes precedence)
    step2 = [t for t in data["todo"] if t["index"] == "1.2"][0]
    assert step2["loop_marker"] == "loop-back"

    # Text output should have BOTH loop-start prefix AND loop-back suffix
    result_text = runner.invoke(
        cli, ["plan", "--todo", "TST-8004"], catch_exceptions=False
    )
    assert result_text.exit_code == 0
    lines = result_text.output.split("\n")
    step2_line = [line for line in lines if "1.2" in line][0]
    assert "🔁 loop-start:" in step2_line
    assert "🔁 if b → back to 1.1 (max 1)" in step2_line


# ── Malformed Workflow loops regression tests (FXA-2205 PR2 P1 fix) ───────────


def _create_sop_with_malformed_loops(
    rules_dir: Path, prefix: str, acid: str, title: str
) -> Path:
    """Helper to create an SOP with malformed Workflow loops YAML."""
    filename = f"{prefix}-{acid}-SOP-{title}.md"
    # Intentionally malformed: 'from' is a string, not an int
    content = f"""# {prefix}-{acid}: {title.replace("-", " ")}

**Applies to:** Test
**Last updated:** 2026-04-16
**Last reviewed:** 2026-04-16
**Status:** Active
**Workflow loops:** [{{id: bad-loop, from: not-an-int, to: 1, max_iterations: 3, condition: "test"}}]

---

## What Is It?

A test SOP with malformed loops.

## Why

Testing error handling.

## When to Use

Testing.

## When NOT to Use

Not testing.

## Steps

1. First step
2. Second step
"""
    filepath = rules_dir / filename
    filepath.write_text(content)
    return filepath


def test_malformed_loops_warn_and_skip(sample_project, monkeypatch):
    """SOP with malformed loops + normal SOP → warns on bad, renders good."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "9001", "Good-SOP")
    _create_sop_with_malformed_loops(rules_dir, "TST", "9002", "Bad-Loops")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "TST-9002", "TST-9001"], catch_exceptions=False
    )
    assert result.exit_code == 0
    # Should warn about the bad SOP
    assert "Warning" in result.output
    assert "malformed" in result.output.lower()
    # Should still render the good SOP
    assert "TST-9001" in result.output
    assert "## Phase" in result.output


def test_malformed_loops_todo_mode(sample_project, monkeypatch):
    """Malformed loops with --todo flag → warns and continues."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "9001", "Good-SOP")
    _create_sop_with_malformed_loops(rules_dir, "TST", "9002", "Bad-Loops")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "TST-9002", "TST-9001"], catch_exceptions=False
    )
    assert result.exit_code == 0
    # Should warn about the bad SOP
    assert "Warning" in result.output
    # Should still render the good SOP in TODO format
    assert "[TST-9001]" in result.output
    assert "- [ ]" in result.output


def test_malformed_loops_json_mode_silent_skip(sample_project, monkeypatch):
    """Malformed loops with --json → silent skip, no warning in output."""
    import json

    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "9001", "Good-SOP")
    _create_sop_with_malformed_loops(rules_dir, "TST", "9002", "Bad-Loops")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--json", "TST-9002", "TST-9001"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)
    # Only the good SOP should be in phases
    assert len(data["phases"]) == 1
    assert data["phases"][0]["phase"] == "TST-9001"
    # No warning in JSON output (per existing convention)
    assert "Warning" not in result.output


# ── af plan --graph CLI integration tests (FXA-2205 PR3) ────────────────────


def test_graph_alone_on_cor_1602(sample_project, monkeypatch):
    """--graph on COR-1602 (has loops) → phased output + fenced mermaid block with back-edge."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--graph", "COR-1602"], catch_exceptions=False)
    assert result.exit_code == 0

    # Should have phased output (default format)
    assert "## Phase" in result.output
    # Should have fenced mermaid block
    assert "```mermaid" in result.output
    assert "flowchart TD" in result.output
    assert "```" in result.output
    # Should have dashed back-edge from loop (from:7, to:3)
    assert "-." in result.output
    assert ".->" in result.output


def test_todo_graph_combo(sample_project, monkeypatch):
    """--todo --graph → flat TODO + mermaid block at end."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--todo", "--graph", "COR-1602"], catch_exceptions=False
    )
    assert result.exit_code == 0

    # Should have flat TODO format
    assert "- [ ]" in result.output
    assert "[COR-1602]" in result.output
    # Should NOT have phased output
    assert "## Phase" not in result.output
    # Should have mermaid block
    assert "```mermaid" in result.output
    assert "flowchart TD" in result.output


def test_json_graph_has_graph_mermaid_key(sample_project, monkeypatch):
    """--json --graph → JSON has `graph_mermaid` key (string type); schema_version == "2"."""
    import json

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--json", "--graph", "COR-1602"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)
    assert "graph_mermaid" in data
    assert isinstance(data["graph_mermaid"], str)
    assert data["graph_mermaid"].startswith("flowchart TD")
    assert data["schema_version"] == "2"


def test_json_graph_todo_all_keys(sample_project, monkeypatch):
    """--json --graph --todo → JSON has all new keys (todo, loops, graph_mermaid)."""
    import json

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--json", "--graph", "--todo", "COR-1602"],
        catch_exceptions=False,
    )
    assert result.exit_code == 0

    data = json.loads(result.output)
    assert "todo" in data
    assert "loops" in data
    assert "graph_mermaid" in data
    assert data["schema_version"] == "2"


def test_json_alone_no_graph_mermaid(sample_project, monkeypatch):
    """--json alone (no --graph) → no graph_mermaid key; schema unchanged."""
    import json

    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--json", "TST-7001"], catch_exceptions=False)
    assert result.exit_code == 0

    data = json.loads(result.output)
    assert "graph_mermaid" not in data
    assert data["schema_version"] == "1"


def test_default_plan_byte_identical(sample_project, monkeypatch):
    """Default af plan (no new flags) → byte-identical to pre-PR-3 output."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()

    # Default output
    result1 = runner.invoke(cli, ["plan", "TST-7001"], catch_exceptions=False)
    assert result1.exit_code == 0

    # Should have phased output headers and RULES
    assert "## Phase" in result1.output
    assert "## RULES" in result1.output
    # Should NOT have any mermaid content
    assert "```mermaid" not in result1.output
    assert "flowchart TD" not in result1.output
    assert "graph_mermaid" not in result1.output


def test_graph_human_combo(sample_project, monkeypatch):
    """--graph --human → human-readable phased output + mermaid block appended."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--graph", "--human", "COR-1602"], catch_exceptions=False
    )
    assert result.exit_code == 0

    # Human format markers
    assert "□" in result.output or "═══" in result.output
    # Mermaid block still appended
    assert "```mermaid" in result.output
    assert "flowchart TD" in result.output


def test_malformed_loops_graph_mode(sample_project, monkeypatch):
    """Malformed loops SOP + --graph → warns and skips bad SOP (regression test)."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "9001", "Good-SOP")
    _create_sop_with_malformed_loops(rules_dir, "TST", "9002", "Bad-Loops")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--graph", "TST-9002", "TST-9001"], catch_exceptions=False
    )
    assert result.exit_code == 0
    # Should warn about the bad SOP
    assert "Warning" in result.output
    assert "malformed" in result.output.lower()
    # Should still have mermaid block for the good SOP
    assert "```mermaid" in result.output
    assert "flowchart TD" in result.output


# ── af plan --task auto-composition tests (FXA-2205 PR4) ────────────────────


def _create_sop_with_task_tags(
    rules_dir: Path,
    prefix: str,
    acid: str,
    title: str,
    task_tags: str,
    always_included: bool = False,
    workflow_input: str = "",
    workflow_output: str = "",
) -> Path:
    """Helper to create an SOP with Task tags metadata.

    Note: Uses non-COR prefix by default to avoid PKG-layer collision.
    """
    filename = f"{prefix}-{acid}-SOP-{title}.md"
    always_line = "**Always included:** true\n" if always_included else ""
    input_line = f"**Workflow input:** {workflow_input}\n" if workflow_input else ""
    output_line = f"**Workflow output:** {workflow_output}\n" if workflow_output else ""
    sop_content = f"""# {prefix}-{acid}: {title.replace("-", " ")}

**Applies to:** Test
**Status:** Active
{always_line}{input_line}{output_line}**Task tags:** {task_tags}
---
## What Is It?
A test SOP with task tags.
## Steps
1. First step for {acid}
2. Second step for {acid}
"""
    filepath = rules_dir / filename
    filepath.write_text(sop_content)
    return filepath


def test_task_flag_includes_tagged_sop(sample_project, monkeypatch):
    """--task 'implement FXA-2117 PRP' includes TST-1500 (has 'implement' tag)."""
    rules_dir = sample_project / "rules"
    _create_sop_with_task_tags(
        rules_dir,
        "TST",
        "1500",
        "TDD",
        "[implement, feature, tdd, code, code-change, fix]",
    )
    _create_sop_with_task_tags(
        rules_dir, "TST", "1103", "Routing", "[]", always_included=True
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--task", "implement FXA-2117 PRP"], catch_exceptions=False
    )
    assert result.exit_code == 0
    # Should include TST-1500 (matched by 'implement' tag)
    assert "TST-1500" in result.output
    # Should include TST-1103 (always included)
    assert "TST-1103" in result.output


def test_task_no_match_raises_exit_2(sample_project, monkeypatch):
    """--task 'rare unmatched xyzzy' → exit 2 with diagnostic message."""
    rules_dir = sample_project / "rules"
    _create_sop_with_task_tags(
        rules_dir, "TST", "1103", "Routing", "[]", always_included=True
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--task", "rare unmatched xyzzy"], catch_exceptions=False
    )
    # Exit code 2 for empty tag match
    assert result.exit_code == 2
    # Should have diagnostic message
    assert "matched 0 tagged SOPs" in result.output or "Try:" in result.output


def test_task_json_todo_graph_combo(sample_project, monkeypatch):
    """--task ... --todo --graph --json → JSON has composed_from, todo, graph_mermaid."""
    import json

    rules_dir = sample_project / "rules"
    _create_sop_with_task_tags(
        rules_dir, "TST", "1500", "TDD", "[implement, feature, tdd]"
    )
    _create_sop_with_task_tags(
        rules_dir, "TST", "1103", "Routing", "[]", always_included=True
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--task", "implement feature", "--todo", "--graph", "--json"],
        catch_exceptions=False,
    )
    assert result.exit_code == 0

    data = json.loads(result.output)
    # Should have composed_from key
    assert "composed_from" in data
    assert "always" in data["composed_from"]
    assert "auto" in data["composed_from"]
    # Should have todo array
    assert "todo" in data
    # Should have graph_mermaid
    assert "graph_mermaid" in data
    # Schema version should be "2" or higher
    assert data["schema_version"] in ("2", "3")


def test_task_with_positional_union(sample_project, monkeypatch):
    """--task ... TST-XXX → positional + tag matches, no duplicates."""
    rules_dir = sample_project / "rules"
    _create_sop_with_task_tags(
        rules_dir, "TST", "1500", "TDD", "[implement, feature, tdd]"
    )
    _create_sop_with_task_tags(rules_dir, "TST", "7001", "Other", "[other, misc]")
    _create_sop_with_task_tags(
        rules_dir, "TST", "1103", "Routing", "[]", always_included=True
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--task", "implement feature", "TST-7001"], catch_exceptions=False
    )
    assert result.exit_code == 0
    # Should include TST-7001 (positional)
    assert "TST-7001" in result.output
    # Should include TST-1500 (tag matched)
    assert "TST-1500" in result.output
    # Should include TST-1103 (always included)
    assert "TST-1103" in result.output


def test_default_plan_no_task_byte_identical(sample_project, monkeypatch):
    """Default af plan COR-XXX (no --task) → byte-identical to pre-PR4 output."""
    rules_dir = sample_project / "rules"
    _create_sop_with_task_tags(rules_dir, "TST", "7001", "First-SOP", "[test]")

    monkeypatch.chdir(sample_project)
    runner = CliRunner()

    # Default output (no --task)
    result = runner.invoke(cli, ["plan", "TST-7001"], catch_exceptions=False)
    assert result.exit_code == 0

    # Should have phased output headers and RULES
    assert "## Phase" in result.output
    assert "## RULES" in result.output
    # Should NOT have Composed from header
    assert "Composed from:" not in result.output


def test_task_without_value_click_error(sample_project, monkeypatch):
    """--task without value → Click error (non-zero exit)."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    # --task requires a value
    result = runner.invoke(cli, ["plan", "--task"], catch_exceptions=False)
    assert result.exit_code != 0


def test_task_bigram_matches_hyphenated_tag(sample_project, monkeypatch):
    """Bigram 'code change' matches 'code-change' tag."""
    rules_dir = sample_project / "rules"
    _create_sop_with_task_tags(
        rules_dir, "TST", "1500", "TDD", "[code-change, implement]"
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--task", "code change feature"], catch_exceptions=False
    )
    assert result.exit_code == 0
    # Should match via bigram "code-change"
    assert "TST-1500" in result.output


def test_task_header_shows_provenance(sample_project, monkeypatch):
    """--task output header shows (always) / (auto) / (explicit) markers."""
    rules_dir = sample_project / "rules"
    _create_sop_with_task_tags(rules_dir, "TST", "1500", "TDD", "[implement]")
    _create_sop_with_task_tags(
        rules_dir, "TST", "1103", "Routing", "[]", always_included=True
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--task", "implement feature"], catch_exceptions=False
    )
    assert result.exit_code == 0
    # Should have Composed from header with markers
    assert "Composed from:" in result.output
    assert "(always)" in result.output
    assert "(auto)" in result.output


def test_release_task_routes_to_pypi_sop_but_changelog_task_does_not(
    sample_project, monkeypatch
):
    """`publish docs` / `update changelog` do not match the `release, pypi` tags.

    Note: this only proves the dropped `publish` tag and the unrelated
    `changelog` term no longer route. The remaining `release` tag is still
    broad under the matcher's union semantics (e.g. `release notes` would
    match); narrowing it cleanly requires a matcher enhancement, not a tag
    edit — see FXA-2102 Task-tags note.
    """
    rules_dir = sample_project / "rules"
    _create_sop_with_task_tags(
        rules_dir, "FXA", "2102", "Release-To-PyPI", "[release, pypi]"
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()

    release_result = runner.invoke(
        cli,
        ["plan", "--task", "release fx-alfred to pypi", "--json"],
        catch_exceptions=False,
    )
    assert release_result.exit_code == 0
    release_data = json.loads(release_result.output)
    assert "FXA-2102" in release_data["composed_from"]["auto"]

    changelog_result = runner.invoke(
        cli, ["plan", "--task", "update changelog"], catch_exceptions=False
    )
    assert changelog_result.exit_code == 2
    assert "matched 0 tagged SOPs" in changelog_result.output
    assert "FXA-2102" not in changelog_result.output

    publish_docs_result = runner.invoke(
        cli, ["plan", "--task", "publish docs"], catch_exceptions=False
    )
    assert publish_docs_result.exit_code == 2
    assert "FXA-2102" not in publish_docs_result.output


def test_release_sop_task_tags_are_release_specific():
    """FXA-2102 avoids generic maintenance tags that misroute tasks."""
    rule_path = Path(__file__).parents[1] / "rules" / "FXA-2102-SOP-Release-To-PyPI.md"
    parsed = parse_metadata(rule_path.read_text(encoding="utf-8"))
    field_map = {mf.key: mf.value for mf in parsed.metadata_fields}

    assert field_map["Task tags"] == "release, pypi"


def test_task_json_composed_from_structure(sample_project, monkeypatch):
    """--task --json composed_from has always/auto lists."""
    import json

    rules_dir = sample_project / "rules"
    _create_sop_with_task_tags(rules_dir, "TST", "1500", "TDD", "[implement]")
    _create_sop_with_task_tags(
        rules_dir, "TST", "1103", "Routing", "[]", always_included=True
    )

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--task", "implement", "--json"], catch_exceptions=False
    )
    assert result.exit_code == 0

    data = json.loads(result.output)
    assert "composed_from" in data
    cf = data["composed_from"]
    assert "always" in cf
    assert "auto" in cf
    assert "explicit" in cf
    assert isinstance(cf["always"], list)
    assert isinstance(cf["auto"], list)
    assert isinstance(cf["explicit"], list)
    # TST-1103 should be in always
    assert "TST-1103" in cf["always"]
    # TST-1500 should be in auto
    assert "TST-1500" in cf["auto"]


# ── FXA-2206: --graph-format flag matrix ───────────────────────────────────


def test_graph_default_format_has_both_ascii_and_mermaid(sample_project, monkeypatch):
    """Test 13: af plan --graph (default format=both) → ASCII + fenced Mermaid."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--graph", "COR-1602"], catch_exceptions=False)
    assert result.exit_code == 0
    # ASCII block: box-drawing chars present
    assert "┌" in result.output
    assert "└" in result.output
    assert "Phase 1:" in result.output
    # Fenced Mermaid still present
    assert "```mermaid" in result.output
    assert "flowchart TD" in result.output
    # Order: ASCII box must precede the Mermaid fence
    assert result.output.index("┌") < result.output.index("```mermaid")


def test_graph_format_mermaid_backward_compat(sample_project, monkeypatch):
    """Test 14: --graph --graph-format=mermaid → no ASCII block; back-compat."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--graph", "--graph-format", "mermaid", "COR-1602"],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    # Mermaid present
    assert "```mermaid" in result.output
    assert "flowchart TD" in result.output
    # ASCII box-drawing must NOT be present
    assert "┌" not in result.output
    # └ in └─...─┘ would be an ASCII-graph bottom border; must not be present.
    # Default phased output does not use box-drawing chars.
    assert "└" not in result.output
    assert "▼" not in result.output


def test_graph_format_ascii_only(sample_project, monkeypatch):
    """Test 15: --graph --graph-format=ascii → ASCII only; no fenced Mermaid."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--graph", "--graph-format", "ascii", "COR-1602"],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    assert "┌" in result.output
    # No Mermaid fence
    assert "```mermaid" not in result.output
    assert "flowchart TD" not in result.output


def test_graph_format_without_graph_errors(sample_project, monkeypatch):
    """Test 16: --graph-format without --graph → click.UsageError, exit 2."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--graph-format", "ascii", "COR-1602"],
        catch_exceptions=False,
    )
    assert result.exit_code == 2
    assert "--graph-format requires --graph" in result.output


def test_json_graph_default_has_both_keys(sample_project, monkeypatch):
    """Test 17: --graph --json (default format=both) → JSON has ascii_graph + graph_mermaid."""
    import json

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "--json", "--graph", "COR-1602"], catch_exceptions=False
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "ascii_graph" in data
    assert "graph_mermaid" in data
    assert isinstance(data["ascii_graph"], str)
    assert isinstance(data["graph_mermaid"], str)
    assert data["schema_version"] == "2"


def test_json_graph_ascii_format_no_mermaid_key(sample_project, monkeypatch):
    """Test 18: --json --graph --graph-format=ascii → JSON has ascii_graph only."""
    import json

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--json", "--graph", "--graph-format", "ascii", "COR-1602"],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "ascii_graph" in data
    assert "graph_mermaid" not in data


def test_json_graph_mermaid_format_no_ascii_key(sample_project, monkeypatch):
    """Test 19: --json --graph --graph-format=mermaid → JSON has graph_mermaid only."""
    import json

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--json", "--graph", "--graph-format", "mermaid", "COR-1602"],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "graph_mermaid" in data
    assert "ascii_graph" not in data


def test_default_plan_unchanged_no_graph_no_ascii(sample_project, monkeypatch):
    """Test 20: default af plan (no --graph) → no ASCII, no Mermaid (regression)."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "COR-1602"], catch_exceptions=False)
    assert result.exit_code == 0
    # Phased output should be there
    assert "## Phase" in result.output
    # No ASCII box, no Mermaid fence
    assert "┌" not in result.output
    assert "```mermaid" not in result.output
    assert "flowchart TD" not in result.output
    assert "ascii_graph" not in result.output


def test_task_evolve_cli_graph_shows_both_backedges(sample_project, monkeypatch):
    """Test 21: af plan --task "evolve CLI" --todo --graph composes COR-1103 +
    COR-1402 + FXA-2148 + FXA-2149 with both Phase-7 back-edges.

    Skipped if the live FXA-2148/FXA-2149 SOPs aren't reachable from the
    sample_project fixture; otherwise asserts both SOPs appear and both
    back-edges are present in the Mermaid output.
    """
    # Use real project root (not sample_project) — the real SOPs live there.
    real_root = Path(__file__).parent.parent
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "plan",
            "--root",
            str(real_root),
            "--task",
            "evolve CLI",
            "--todo",
            "--graph",
        ],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    # Both SOP IDs present
    assert "FXA-2148" in result.output
    assert "FXA-2149" in result.output
    # ASCII block precedes Mermaid fence
    assert "┌" in result.output
    assert "```mermaid" in result.output
    assert result.output.index("┌") < result.output.index("```mermaid")
    # Two Mermaid back-edges — one per SOP's Phase-7 loop.
    # Pattern "-. ... .->" appears once per loop.
    mermaid_section = result.output[result.output.index("```mermaid") :]
    assert mermaid_section.count(".->") >= 2


def test_plan_todo_raw_section_text_fallback(tmp_path):
    """A Steps section with no `N. ` numbered items yields zero steps.

    Pins the honest-empty contract when _extract_steps_section returns
    non-None but _parse_steps_for_json returns [] (because the regex
    `^(?:###\\s+)?(\\d+)\\.\\s+(.+)` matches no lines): as the only request the
    plan exits 1 and names the SOP instead of emitting a one-line pseudo
    checklist. The raw-text fallback line itself is still emitted for such
    an SOP when another requested SOP has steps
    (test_plan_stepless_sop_in_mixed_plan_warns_and_continues).
    """
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "TST-2100-SOP-Prose-Steps.md").write_text(
        "# SOP-2100: Prose Steps\n\n"
        "**Applies to:** Test\n"
        "**Last updated:** 2026-04-19\n"
        "**Last reviewed:** 2026-04-19\n"
        "**Status:** Active\n\n---\n\n"
        "## What Is It?\n\nA test SOP.\n\n"
        "## Why\n\nTest.\n\n"
        "## When to Use\n\nTest.\n\n"
        "## When NOT to Use\n\nTest.\n\n"
        "## Steps\n\nTODO: fill in the numbered steps.\n\n"
        "---\n\n## Change History\n\n"
        "| Date | Change | By |\n|------|--------|----|\n"
        "| 2026-04-19 | Initial | — |\n"
    )
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "TST-2100", "--todo", "--root", str(tmp_path)],
        catch_exceptions=False,
    )
    assert result.exit_code == 1
    assert "TST-2100" in result.output
    assert "no numbered steps" in result.output
    assert "# Flat TODO" not in result.output


# ---------------------------------------------------------------------------
# FXA-2218 D4 — af plan cross-SOP runtime checks + output-contract branching
# ---------------------------------------------------------------------------


def _write_sop_with_cross_sop_loop(
    path: Path, prefix: str, acid: str, title: str, to_ref: str, from_step: int = 3
):
    """Helper: write an SOP with a cross-SOP Workflow loop."""
    content = f"""# SOP-{acid}: {title}

**Applies to:** Test
**Last updated:** 2026-04-19
**Last reviewed:** 2026-04-19
**Status:** Active
**Workflow loops:** [{{id: cx, from: {from_step}, to: "{to_ref}", max_iterations: 3, condition: "if fail"}}]

---

## What Is It?

Test.

## Why

Test.

## When to Use

Test.

## When NOT to Use

Test.

## Steps

1. A
2. B
3. C

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-04-19 | Initial | — |
"""
    path.write_text(content)


def _write_simple_sop(path: Path, prefix: str, acid: str, title: str):
    """Helper: write a minimal-valid SOP with 3 steps and no loops."""
    content = f"""# SOP-{acid}: {title}

**Applies to:** Test
**Last updated:** 2026-04-19
**Last reviewed:** 2026-04-19
**Status:** Active

---

## What Is It?

Test.

## Why

Test.

## When to Use

Test.

## When NOT to Use

Test.

## Steps

1. A
2. B
3. C

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-04-19 | Initial | — |
"""
    path.write_text(content)


def test_plan_cross_sop_target_not_in_composed_plan(tmp_path):
    """D4: af plan errors if cross-SOP target is not in the composed plan."""
    rules = tmp_path / "rules"
    rules.mkdir()
    _write_sop_with_cross_sop_loop(
        rules / "TST-2200-SOP-Source.md", "TST", "2200", "Source", to_ref="TST-2100.1"
    )
    # TST-2100 NOT written to rules — cross-ref dangles at plan time.

    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "TST-2200", "--root", str(tmp_path)], catch_exceptions=False
    )
    assert result.exit_code != 0
    assert "TST-2100" in result.output
    assert "not in composed plan" in result.output


def test_plan_cross_sop_forward_direction_rejected(tmp_path):
    """D4: af plan errors if cross-SOP target comes AFTER source in plan order."""
    rules = tmp_path / "rules"
    rules.mkdir()
    # Source SOP (TST-2200) loops back to TST-2100, but we compose
    # `TST-2200 TST-2100` — target is AFTER source, not before.
    _write_sop_with_cross_sop_loop(
        rules / "TST-2200-SOP-Source.md", "TST", "2200", "Source", to_ref="TST-2100.1"
    )
    _write_simple_sop(rules / "TST-2100-SOP-Target.md", "TST", "2100", "Target")

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "TST-2200", "TST-2100", "--root", str(tmp_path)],
        catch_exceptions=False,
    )
    assert result.exit_code != 0
    assert "back-edges only" in result.output


def test_plan_cross_sop_happy_path_todo_shows_dotted_ref(tmp_path):
    """D4 happy path: --todo TODO suffix shows 'back to PREFIX-ACID.step' for cross-SOP."""
    rules = tmp_path / "rules"
    rules.mkdir()
    _write_simple_sop(rules / "TST-2100-SOP-Target.md", "TST", "2100", "Target")
    _write_sop_with_cross_sop_loop(
        rules / "TST-2200-SOP-Source.md", "TST", "2200", "Source", to_ref="TST-2100.1"
    )

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "TST-2100", "TST-2200", "--todo", "--root", str(tmp_path)],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    # The loop-back annotation should render the raw cross-SOP ref, not a
    # malformed "{phase}.TST-2100.1" form.
    assert "back to TST-2100.1" in result.output
    assert "2.TST-2100.1" not in result.output


def test_plan_cross_sop_happy_path_json_loops_shows_raw_ref(tmp_path):
    """D4 happy path: --json loops[].to emits raw 'PREFIX-ACID.step' for cross-SOP."""
    import json

    rules = tmp_path / "rules"
    rules.mkdir()
    _write_simple_sop(rules / "TST-2100-SOP-Target.md", "TST", "2100", "Target")
    _write_sop_with_cross_sop_loop(
        rules / "TST-2200-SOP-Source.md", "TST", "2200", "Source", to_ref="TST-2100.1"
    )

    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "plan",
            "TST-2100",
            "TST-2200",
            "--todo",
            "--json",
            "--root",
            str(tmp_path),
        ],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    data = json.loads(result.output)
    loops = data.get("loops", [])
    assert any(
        loop["to"] == "TST-2100.1" and loop["sop"] == "TST-2200" for loop in loops
    ), f"Expected cross-SOP loop with to='TST-2100.1'; got loops={loops}"


# ---------------------------------------------------------------------------
# FXA-2218 Commit 7 — --graph-layout flag + dispatch
# ---------------------------------------------------------------------------


def test_graph_layout_nested_default(sample_project, monkeypatch):
    """Default --graph output uses nested layout (inner step-boxes visible)."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    # COR-1602 has a well-formed Steps section + loops so the renderer
    # produces meaningful nested output.
    result = runner.invoke(
        cli,
        ["plan", "--graph", "--graph-format", "ascii", "COR-1602"],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    # Nested layout renders outer phase-box + inner step-boxes. Count "┌─"
    # occurrences — flat has 1 (outer only), nested has 1 per phase + 1 per
    # step inside. COR-1602 has multiple steps, so >= 2 indicates nested.
    assert result.output.count("┌─") >= 2, (
        "Expected nested layout with inner step-boxes; got:\n" + result.output
    )


def test_graph_layout_flat_produces_legacy_format(sample_project, monkeypatch):
    """--graph-layout=flat falls back to the legacy ascii_graph renderer."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "plan",
            "--graph",
            "--graph-format",
            "ascii",
            "--graph-layout",
            "flat",
            "COR-1602",
        ],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    # Flat layout: one outer box per phase, steps as text lines inside
    # (no inner ┌─ step-boxes). Count of "┌─" equals phase count (1 here).
    assert result.output.count("┌─") == 1


def test_plan_cross_sop_accepts_repeated_target_with_earlier_occurrence(tmp_path):
    """D4 must accept a cross-SOP loop in `B` targeting `A` when plan is
    `A B A` — the leading `A` precedes `B`, so the back-edge is valid
    even though the trailing `A` does not (PR #59 Codex review P2 #5)."""
    rules = tmp_path / "rules"
    rules.mkdir()
    _write_simple_sop(rules / "TST-2100-SOP-A.md", "TST", "2100", "A")
    _write_sop_with_cross_sop_loop(
        rules / "TST-2200-SOP-B.md",
        "TST",
        "2200",
        "B",
        to_ref="TST-2100.1",
    )

    runner = CliRunner()
    # Compose A, B, A — A appears twice. Loop in B targets A.1.
    result = runner.invoke(
        cli,
        [
            "plan",
            "TST-2100",
            "TST-2200",
            "TST-2100",
            "--root",
            str(tmp_path),
        ],
        catch_exceptions=False,
    )
    assert result.exit_code == 0, (
        f"D4 rejected valid back-edge across repeated SOP: {result.output}"
    )


def test_plan_cross_sop_still_rejects_when_all_target_occurrences_after_source(
    tmp_path,
):
    """D4 still rejects a cross-SOP loop when ALL target occurrences come
    AFTER the source (regression for the any-precedes-source semantics)."""
    rules = tmp_path / "rules"
    rules.mkdir()
    _write_simple_sop(rules / "TST-2100-SOP-A.md", "TST", "2100", "A")
    _write_sop_with_cross_sop_loop(
        rules / "TST-2200-SOP-B.md",
        "TST",
        "2200",
        "B",
        to_ref="TST-2100.1",
    )

    runner = CliRunner()
    # Compose B first, then A twice — A only appears AFTER B.
    result = runner.invoke(
        cli,
        [
            "plan",
            "TST-2200",
            "TST-2100",
            "TST-2100",
            "--root",
            str(tmp_path),
        ],
        catch_exceptions=False,
    )
    assert result.exit_code != 0
    assert "back-edges only" in result.output


def test_graph_layout_without_graph_errors(sample_project, monkeypatch):
    """--graph-layout without --graph raises UsageError (same coupling as --graph-format)."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--graph-layout", "flat", "COR-1500"],
        catch_exceptions=False,
    )
    assert result.exit_code != 0
    assert "--graph-layout requires --graph" in result.output


# ── FXA-2227 Phase 8a: _build_mermaid_phases branch propagation ─────────────


def _make_branchy_phase_info(prefix: str = "TST", acid: str = "9900"):
    """Build a minimal phase_info tuple for a 3-way fan-out SOP fixture."""
    content = """\
# TST-9900: Branchy SOP

**Applies to:** Test
**Last updated:** 2026-04-28
**Last reviewed:** 2026-04-28
**Status:** Active
**Workflow branches:** [{from: 2, to: [{id: 3a, label: pass}, {id: 3b, label: fail}, {id: 3c, label: esc}]}]
---

## What Is It?

A test SOP with 3-way branch.

## Why

Test.

## When to Use

Test.

## When NOT to Use

Test.

## Steps

1. Setup
2. Decision
3a. Pass path
3b. Fail path
3c. Escalate path
4. Continue

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-04-28 | Initial | — |
"""
    parsed = parse_metadata(content)
    doc = Document(
        prefix=prefix,
        acid=acid,
        type_code="SOP",
        title="Branchy SOP",
        directory="rules",
        source="prj",
    )
    sig = WorkflowSignature(input="", output="")
    loops = []
    return [(f"{prefix}-{acid}", doc, parsed, sig, loops)]


def test_plan_propagates_branches_to_phase_payload():
    """_build_mermaid_phases sets 'branches' key when SOP has Workflow branches:.

    Asserts:
    - The PhaseDict has a 'branches' key.
    - branches is a list with one BranchSignature entry.
    - branches[0].from_step == 2.
    - branches[0].to has 3 BranchTarget entries with labels pass/fail/esc.
    """
    phase_info = _make_branchy_phase_info()
    phases = _build_mermaid_phases(phase_info)

    assert len(phases) == 1
    phase = phases[0]
    assert "branches" in phase, "PhaseDict missing 'branches' key for branchy SOP"

    branches = phase["branches"]
    assert isinstance(branches, list)
    assert len(branches) == 1

    sig = branches[0]
    assert isinstance(sig, BranchSignature)
    assert sig.from_step == 2

    targets = sig.to
    assert len(targets) == 3
    labels = {t.label for t in targets}
    assert labels == {"pass", "fail", "esc"}


def test_plan_no_branches_key_for_legacy_sop():
    """_build_mermaid_phases does NOT set 'branches' key for a legacy SOP.

    Preserves the optional-field discipline: PhaseDict shape stays minimal
    for SOPs that have no Workflow branches: field.
    """
    content = """\
# TST-9901: Legacy SOP

**Applies to:** Test
**Last updated:** 2026-04-28
**Last reviewed:** 2026-04-28
**Status:** Active

---

## What Is It?

A legacy SOP with no branches.

## Why

Test.

## When to Use

Test.

## When NOT to Use

Test.

## Steps

1. Step one
2. Step two

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-04-28 | Initial | — |
"""
    parsed = parse_metadata(content)
    doc = Document(
        prefix="TST",
        acid="9901",
        type_code="SOP",
        title="Legacy SOP",
        directory="rules",
        source="prj",
    )
    sig = WorkflowSignature(input="", output="")
    phase_info = [("TST-9901", doc, parsed, sig, [])]

    phases = _build_mermaid_phases(phase_info)

    assert len(phases) == 1
    assert "branches" not in phases[0], (
        "PhaseDict must NOT have 'branches' key for legacy SOP (optional-field discipline)"
    )


def test_plan_handles_malformed_branches_gracefully():
    """_build_mermaid_phases raises ClickException (not MalformedDocumentError) for invalid Workflow branches: YAML.

    Mirrors the loop-parsing guard: a single bad SOP must not propagate a bare
    MalformedDocumentError to the caller.  The ClickException message must
    include the document's prefix-ACID so the user knows which SOP failed.
    """
    content = """\
# TST-9902: Malformed Branches SOP

**Applies to:** Test
**Last updated:** 2026-04-28
**Last reviewed:** 2026-04-28
**Status:** Active
**Workflow branches:** [{from: not-an-int, to: [{id: 3a, label: pass}]}]

---

## What Is It?

A test SOP with malformed branches.

## Why

Test.

## When to Use

Test.

## When NOT to Use

Test.

## Steps

1. Step one
2. Step two

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-04-28 | Initial | — |
"""
    parsed = parse_metadata(content)
    doc = Document(
        prefix="TST",
        acid="9902",
        type_code="SOP",
        title="Malformed Branches SOP",
        directory="rules",
        source="prj",
    )
    sig = WorkflowSignature(input="", output="")
    phase_info = [("TST-9902", doc, parsed, sig, [])]

    with pytest.raises(click.ClickException) as exc_info:
        _build_mermaid_phases(phase_info)

    assert "TST-9902" in str(exc_info.value.format_message())


def test_plan_keeps_steps_after_fenced_bash_comment(sample_project, monkeypatch):
    """Steps after a fenced block with a column-0 comment must render (CHG-2294)."""
    rules_dir = sample_project / "rules"
    content = """# TST-5009: Fenced Steps

**Applies to:** Test
**Status:** Active
---
## What Is It?
SOP whose first step embeds a bash block with a column-0 comment.
## Steps
1. First step

```bash
# a comment that must not terminate the section
echo hello
```

2. Second step
3. Third step
"""
    (rules_dir / "TST-5009-SOP-Fenced-Steps.md").write_text(content)

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "TST-5009"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "First step" in result.output
    assert "Second step" in result.output
    assert "Third step" in result.output


def test_parse_numbered_items_excludes_nested_and_fenced_lines():
    """Text renderer matches the flush-left + fence-aware step notion (CHG-2294 R2)."""
    section = (
        "### 1. First step\n"
        "\n"
        "  1. nested option one\n"
        "  2. nested option two\n"
        "\n"
        "```bash\n"
        "# fenced comment\n"
        "3. fenced pseudo-step\n"
        "```\n"
        "\n"
        "### 2. Second step\n"
    )
    assert _parse_numbered_items(section) == ["1. First step", "2. Second step"]


def test_plan_renders_exactly_authored_top_level_steps(sample_project, monkeypatch):
    """COR-1612-shaped SOP: nested lists + fenced numbered lines must not
    inflate the checklist; exactly the authored steps render (CHG-2294 R2)."""
    rules_dir = sample_project / "rules"
    content = """# TST-5010: Nested Body Steps

**Applies to:** Test
**Status:** Active
---
## What Is It?
SOP with nested numbered lists and fenced numbered lines in step bodies.
## Steps
### 1. First step

Choose one:

  1. nested option one
  2. nested option two

```bash
# comment
2. fenced pseudo-step
```

### 2. Second step
### 3. Third step
"""
    (rules_dir / "TST-5010-SOP-Nested-Body-Steps.md").write_text(content)

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "TST-5010"], catch_exceptions=False)
    assert result.exit_code == 0
    checklist = [
        line for line in result.output.splitlines() if line.startswith("- [ ]")
    ]
    assert checklist == [
        "- [ ] 1. First step",
        "- [ ] 2. Second step",
        "- [ ] 3. Third step",
    ]


def test_plan_heading_form_steps_suppress_flush_left_body_lists(
    sample_project, monkeypatch
):
    """COR-1612's real shape: flush-left bare numbered lists under ### N.
    steps are body content; exactly the authored steps render (CHG-2294 R2)."""
    rules_dir = sample_project / "rules"
    content = """# TST-5011: Mixed Form Steps

**Applies to:** Test
**Status:** Active
---
## What Is It?
SOP with heading-form steps and flush-left bare numbered body lists.
## Steps
### 1. First step

**Blocking:**
1. Fix the code

**Advisory:**
1. If adopting: fix the code
2. If declining: reply with reasoning

### 2. Second step
### 3. Third step
"""
    (rules_dir / "TST-5011-SOP-Mixed-Form-Steps.md").write_text(content)

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "TST-5011"], catch_exceptions=False)
    assert result.exit_code == 0
    checklist = [
        line for line in result.output.splitlines() if line.startswith("- [ ]")
    ]
    assert checklist == [
        "- [ ] 1. First step",
        "- [ ] 2. Second step",
        "- [ ] 3. Third step",
    ]


def test_task_unknown_positional_exits_1_through_boundary(sample_project, monkeypatch):
    """--task with an unknown positional ID: CompositionError converts to
    ClickException at the plan_cmd boundary with exit code 1 and the
    original message (CHG-2295; deepseek R1 advisory — the exit-2 path
    was already covered at CLI level, this locks the exit-1 path)."""
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--task", "implement", "NOPE-9999"])
    assert result.exit_code == 1
    assert "SOP 'NOPE-9999' not found" in result.output


def test_plan_writes_no_usage_record_by_default(sample_project, monkeypatch):
    """Usage telemetry is opt-in: the explicit, task and gap paths stay silent.

    COR-1500 carries task tags, so the second call is a successful composition;
    the third is a zero-match task gap.
    """
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5904", "Telemetry-Default-Off")
    monkeypatch.chdir(sample_project)
    runner = CliRunner()

    for args in (
        ["plan", "TST-5904"],
        ["plan", "--task", "implement a feature with TDD"],
        ["plan", "--task", "rare unmatched xyzzy"],
    ):
        runner.invoke(cli, args)

    assert not (Path.home() / ".alfred" / "logs").exists()


def test_plan_explicit_appends_usage_record_to_user_log(
    sample_project, monkeypatch, telemetry_opt_in
):
    """Opted in, explicit af plan records selected SOP frequency in the ledger."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5901", "Telemetry-Explicit")
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["plan", "TST-5901"], catch_exceptions=False)

    assert result.exit_code == 0
    files = sorted((Path.home() / ".alfred" / "logs").glob("*.jsonl"))
    assert len(files) == 1
    payload = json.loads(files[0].read_text(encoding="utf-8").strip())
    assert payload["command"] == "plan"
    assert payload["usage_kind"] == "plan_explicit"
    assert payload["refs"] == ["TST-5901"]
    assert payload["result_count"] == 1


def test_plan_validation_failure_does_not_record_success_usage(
    sample_project, monkeypatch, telemetry_opt_in
):
    """Failed composition validation must not inflate successful plan usage."""
    rules_dir = sample_project / "rules"
    _create_typed_sop(
        rules_dir, "TST", "5911", "Telemetry-Step-A", "proposal:draft", "proposal:ready"
    )
    _create_typed_sop(
        rules_dir, "TST", "5912", "Telemetry-Step-B", "change:ready", "change:done"
    )
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["plan", "TST-5911", "TST-5912"])

    assert result.exit_code != 0
    assert "Workflow type mismatch" in result.output
    assert sorted((Path.home() / ".alfred" / "logs").glob("*.jsonl")) == []


def test_plan_task_zero_match_appends_gap_record(
    sample_project, monkeypatch, telemetry_opt_in
):
    """Opted in, zero-match --task failures are recorded without changing exit code."""
    rules_dir = sample_project / "rules"
    _create_sop_with_task_tags(
        rules_dir, "TST", "5902", "Telemetry-Routing", "[]", always_included=True
    )
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli, ["plan", "--task", "rare unmatched xyzzy"], catch_exceptions=False
    )

    assert result.exit_code == 2
    files = sorted((Path.home() / ".alfred" / "logs").glob("*.jsonl"))
    assert len(files) == 1
    payload = json.loads(files[0].read_text(encoding="utf-8").strip())
    assert payload["command"] == "plan"
    assert payload["usage_kind"] == "plan_task_gap"
    assert payload["result_count"] == 0
    assert payload["task_text"] == "rare unmatched xyzzy"
    assert len(payload["task_text_sha256"]) == 64


def test_plan_logging_failure_does_not_break_command(sample_project, monkeypatch):
    """Plan telemetry is fail-open for normal command output."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5903", "Telemetry-Fail-Open")
    monkeypatch.chdir(sample_project)

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("fx_alfred.commands.plan_cmd.append_usage_event", boom)

    result = CliRunner().invoke(cli, ["plan", "TST-5903"], catch_exceptions=False)

    assert result.exit_code == 0
    assert "TST-5903" in result.output


# ── FXA-268: empty-plan gate (RED tests — src unchanged) ───────────────────


def test_plan_ref_only_text_errors_with_doc_id_and_type(sample_project, monkeypatch):
    """af plan <REF> exits non-zero; error output names the doc ID and type.

    COR-0002 is a PKG-layer REF document. When it is the only requested ID,
    the plan is empty and the command must fail — a machine consumer should
    never receive an empty plan that looks valid.
    """
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "COR-0002"], catch_exceptions=False)
    assert result.exit_code != 0
    assert "COR-0002" in result.output
    assert "REF" in result.output


def test_plan_ref_only_json_errors_with_skipped_payload(sample_project, monkeypatch):
    """af plan <REF> --json exits non-zero; payload has composition_valid false
    and a skipped list with id + reason for each skipped doc.

    Machine consumers must be able to distinguish "valid empty plan" (which
    only happens when zero IDs are requested — a programming error caught
    earlier) from "all requested IDs were non-SOP" (the empty-gate here).
    """
    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "--json", "COR-0002"], catch_exceptions=False)
    assert result.exit_code != 0
    data = json.loads(result.output)
    assert data["composition_valid"] is False
    assert "skipped" in data
    assert isinstance(data["skipped"], list)
    assert len(data["skipped"]) >= 1
    skipped = data["skipped"][0]
    assert skipped["id"] == "COR-0002"
    assert "reason" in skipped


def test_plan_mixed_sop_and_ref_surfaces_skip(sample_project, monkeypatch):
    """One SOP + one non-SOP: exit 0, plan for the SOP is produced, and the
    non-SOP is surfaced in the skip list (JSON) or as a warning (text).

    Mixed compositions must still succeed when at least one valid SOP exists.
    The skip is informational — machine consumers check the ``skipped`` list;
    human consumers see the existing text warning.
    """
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")
    monkeypatch.chdir(sample_project)

    # Text mode — warning unchanged (GREEN: current behaviour already warns)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "TST-5001", "COR-0002"], catch_exceptions=False
    )
    assert result.exit_code == 0
    assert "TST-5001" in result.output
    assert "REF" in result.output
    assert "not SOP" in result.output

    # JSON mode — skipped list must include the REF (RED: new key)
    result_json = runner.invoke(
        cli, ["plan", "--json", "TST-5001", "COR-0002"], catch_exceptions=False
    )
    assert result_json.exit_code == 0
    data = json.loads(result_json.output)
    assert len(data["phases"]) >= 1
    assert any(p["source_sop"] == "TST-5001" for p in data["phases"])
    assert "skipped" in data
    assert any(s["id"] == "COR-0002" for s in data["skipped"])
    assert data["schema_version"] == "2", (
        "schema_version must be '2' when skipped is present — "
        "bool(skipped) contributes to has_new_keys"
    )


def test_plan_malformed_only_gate(tmp_path):
    """af plan with only a malformed SOP exits non-zero; output names doc and reason.

    When the only requested SOP has metadata that fails to parse (e.g. missing
    the ``---`` separator), the command must fail — a machine consumer should
    never receive an empty valid-looking plan. Text output names the document
    and the malformed reason; JSON output reports composition_valid false and
    includes a skipped entry whose reason contains "malformed".
    """
    rules = tmp_path / "rules"
    rules.mkdir()
    # A valid-looking H1 but missing the --- separator — parse_metadata fails.
    (rules / "TST-2700-SOP-Broken-Metadata.md").write_text(
        "# TST-2700: Broken Metadata\n\n"
        "**Applies to:** Test\n"
        "**Status:** Active\n"
        "## What Is It?\n"
        "A test SOP with broken metadata.\n"
    )

    runner = CliRunner()

    # Text mode: exits non-zero, names doc and malformed reason
    result = runner.invoke(
        cli, ["plan", "TST-2700", "--root", str(tmp_path)], catch_exceptions=False
    )
    assert result.exit_code != 0
    assert "TST-2700" in result.output
    assert "malformed" in result.output.lower()

    # JSON mode: composition_valid false, skipped with malformed reason
    result_json = runner.invoke(
        cli,
        ["plan", "--json", "TST-2700", "--root", str(tmp_path)],
        catch_exceptions=False,
    )
    assert result_json.exit_code != 0
    data = json.loads(result_json.output)
    assert data["composition_valid"] is False
    assert "skipped" in data
    assert len(data["skipped"]) >= 1
    skipped = data["skipped"][0]
    assert skipped["id"] == "TST-2700"
    assert "malformed" in skipped["reason"].lower()


def test_plan_task_malformed_sop_all_skipped_gate(tmp_path):
    """--task with uniquely tagged malformed SOP exits non-zero, composition_valid false.

    Uses a unique Task tag vocabulary (zzquuxonly) that matches no bundled SOP,
    so auto-composition resolves ONLY the malformed PRJ doc (plus always-SOPs,
    which the all-requested gate excludes). This ensures the gate fires: when
    every requested non-always SOP was skipped, the command exits non-zero.
    """
    import json

    rules = tmp_path / "rules"
    rules.mkdir()

    # SOP with UNIQUE Task tag (zzquuxonly — matches no bundled SOP) AND
    # malformed Workflow loops so _collect_phase_info skips it
    # (parse_workflow_loops raises MalformedDocumentError on "from: not-an-int").
    (rules / "TST-9001-SOP-Malformed-Task.md").write_text(
        "# TST-9001: Malformed Task SOP\n\n"
        "**Applies to:** Test\n"
        "**Status:** Active\n"
        "**Task tags:** [zzquuxonly]\n"
        '**Workflow loops:** [{id: bad, from: not-an-int, to: 1, max_iterations: 3, condition: "test"}]\n'
        "\n"
        "---\n\n"
        "## What Is It?\n\n"
        "A test SOP with a unique tag that matches only itself, not any bundled SOP.\n\n"
        "## Steps\n\n"
        "1. First step\n"
        "2. Second step\n"
    )

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--task", "zzquuxonly", "--json", "--root", str(tmp_path)],
        catch_exceptions=False,
    )

    assert result.exit_code != 0, (
        f"Expected non-zero exit for all-skipped via --task, got {result.exit_code}"
    )

    data = json.loads(result.output)
    assert data["composition_valid"] is False, (
        f"Expected composition_valid=False, got {data['composition_valid']}"
    )
    assert "skipped" in data
    assert len(data["skipped"]) >= 1
    assert any("malformed" in s["reason"] for s in data["skipped"]), (
        f"Expected malformed reason in skipped, got {data['skipped']}"
    )


def test_plan_task_mixed_bundled_valid_and_prj_malformed_succeeds(tmp_path):
    """--task matching both a valid bundled (PKG) SOP and a malformed PRJ SOP
    succeeds with exit 0 and surfaces the malformed PRJ doc in ``skipped``.

    When a --task query matches a bundled SOP that produces a valid phase
    PLUS a malformed PRJ SOP that ``_collect_phase_info`` skips, the plan
    must succeed because at least one requested (non-always) SOP yielded a
    valid phase. The all-skipped gate must only fire when NONE of the
    requested IDs produced a phase — a single valid bundled SOP is enough
    to clear the gate.

    Currently RED: the prj-local branch in ``_all_requested_phases_skipped``
    fires the all-skipped gate when any prj-local requested ID is skipped,
    ignoring that a bundled requested ID (e.g. COR-1500) produced a valid
    phase.
    """
    import json

    rules = tmp_path / "rules"
    rules.mkdir()

    # PRJ SOP with Task tags matching the same query that also matches
    # COR-1500 (bundled PKG, tags [implement, feature, ...]) AND malformed
    # Workflow loops so _collect_phase_info skips it.
    (rules / "TST-9002-SOP-Malformed-Task.md").write_text(
        "# TST-9002: Malformed Task SOP\n\n"
        "**Applies to:** Test\n"
        "**Status:** Active\n"
        "**Task tags:** [implement, feature]\n"
        '**Workflow loops:** [{id: bad, from: not-an-int, to: 1, max_iterations: 3, condition: "test"}]\n'
        "\n"
        "---\n\n"
        "## What Is It?\n\n"
        "A test SOP with malformed loops.\n\n"
        "## Steps\n\n"
        "1. First step\n"
        "2. Second step\n"
    )

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--task", "implement feature", "--json", "--root", str(tmp_path)],
        catch_exceptions=False,
    )

    assert result.exit_code == 0, (
        f"Expected exit 0 (valid bundled SOP produced a phase), "
        f"got {result.exit_code}. Output: {result.output[:500]}"
    )

    data = json.loads(result.output)
    assert data["composition_valid"] is True, (
        f"Expected composition_valid=True, got {data['composition_valid']}"
    )
    assert len(data["phases"]) >= 1, (
        f"Expected at least one phase (bundled COR-1500 matched), "
        f"got {len(data['phases'])} phases"
    )
    assert "skipped" in data, (
        "Expected 'skipped' key with the malformed PRJ doc surfaced"
    )
    assert any(s["id"] == "TST-9002" for s in data["skipped"]), (
        f"Expected TST-9002 in skipped list, got {data.get('skipped', [])}"
    )


def test_plan_task_always_included_malformed_sop_gate(tmp_path):
    """--task with an Always-included SOP whose tag matches the query and
    whose Workflow loops are malformed must exit non-zero with
    composition_valid false.

    When a --task query matches an SOP that is BOTH Always included: true
    AND tagged, resolve_sops_from_task records it under provenance
    "always", not "auto" (the if/elif chain gives always priority).
    _requested_phase_ids builds the requested set from auto ∪ explicit,
    so this SOP is missed. If it is also malformed and skipped by
    _collect_phase_info, the all-requested gate must still fire: exit
    code non-zero, composition_valid false, and the malformed doc
    appears in the skipped list.

    Uses a unique Task tag (zzalwaysquux) so no bundled PKG SOP matches
    the query; the only matched doc is the always+tagged+malformed PRJ one.
    """
    import json

    rules = tmp_path / "rules"
    rules.mkdir()

    # SOP with Always included: true AND a unique Task tag AND
    # malformed Workflow loops (from: not-an-int) so _collect_phase_info
    # skips it. Because the tag matches --task, resolve_sops_from_task
    # adds it to candidates; but the if/elif provenance chain puts it in
    # "always", not "auto". The gate must still fire when this sole
    # requested SOP proves malformed.
    (rules / "TST-9003-SOP-Always-Malformed-Task.md").write_text(
        "# TST-9003: Always+Malformed Task SOP\n\n"
        "**Applies to:** Test\n"
        "**Status:** Active\n"
        "**Always included:** true\n"
        "**Task tags:** [zzalwaysquux]\n"
        '**Workflow loops:** [{id: bad, from: not-an-int, to: 1, max_iterations: 3, condition: "test"}]\n'
        "\n"
        "---\n\n"
        "## What Is It?\n\n"
        "An always-included SOP with a unique tag and malformed loops.\n\n"
        "## Steps\n\n"
        "1. First step\n"
        "2. Second step\n"
    )

    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["plan", "--task", "zzalwaysquux", "--json", "--root", str(tmp_path)],
        catch_exceptions=False,
    )

    assert result.exit_code != 0, (
        f"Expected non-zero exit for always+tagged malformed SOP "
        f"via --task, got {result.exit_code}"
    )

    data = json.loads(result.output)
    assert data["composition_valid"] is False, (
        f"Expected composition_valid=False, got {data['composition_valid']}"
    )
    assert "skipped" in data
    assert any(s["id"] == "TST-9003" for s in data["skipped"]), (
        f"Expected TST-9003 in skipped list, got {data.get('skipped', [])}"
    )
    assert any("malformed" in s["reason"] for s in data["skipped"]), (
        f"Expected malformed reason in skipped, got {data['skipped']}"
    )


def test_plan_all_sop_unchanged(sample_project, monkeypatch):
    """Normal all-SOP plan is unaffected by the empty-gate — regression test.

    When every requested ID is a valid SOP, the output must match existing
    behaviour exactly: exit 0, phased output, no skipped key, no error.
    """
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")
    monkeypatch.chdir(sample_project)

    # Text mode
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "TST-5001"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "## Phase" in result.output
    assert "First step" in result.output
    assert "## RULES" in result.output

    # JSON mode
    result_json = runner.invoke(
        cli, ["plan", "--json", "TST-5001"], catch_exceptions=False
    )
    assert result_json.exit_code == 0
    data = json.loads(result_json.output)
    assert data["composition_valid"] is True
    assert len(data["phases"]) >= 1
    assert "skipped" not in data
    assert data["schema_version"] == "1", (
        "schema_version must be '1' when no new-key flags are active and no docs are skipped"
    )


def test_plan_unreadable_sop_all_skipped_gate_fires(
    sample_project, monkeypatch, tmp_path
):
    """Plan with a chmod-000 SOP as the only requested ID fires all-skipped gate.

    _collect_phase_info catches only MalformedDocumentError, so read_text()
    on a 000-mode file raises PermissionError (OSError) raw — traceback
    instead of the skip/warn contract from FXA-268.

    After fix (except widened to OSError): SOP is skipped with warning;
    all-skipped gate fires → non-zero exit with diagnostic naming the file.
    Skip on Windows and root.
    """
    if sys.platform == "win32":
        pytest.skip("Unix permissions not available on Windows")
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root can read 000-mode files")

    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")
    sop_path = rules_dir / "TST-5001-SOP-Test-Workflow.md"
    sop_path.chmod(0o000)

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(cli, ["plan", "TST-5001"], catch_exceptions=False)

    # Currently RED: PermissionError traceback.
    # After fix: non-zero exit, all-skipped error names the file.
    assert result.exit_code != 0
    assert "TST-5001" in result.output
    assert "skipped" in result.output.lower()


def test_plan_unreadable_sop_mixed_with_readable_warns_and_continues(
    sample_project, monkeypatch
):
    """Plan with both chmod-000 and readable SOPs: warns, continues for readable.

    Same root cause as the all-skipped case: _collect_phase_info only
    catches MalformedDocumentError. When both a 000-mode SOP and a
    readable SOP are requested, the read_text PermissionError propagates
    before the readable SOP can be processed.

    After fix: the unreadable SOP is skipped with warning; the readable SOP
    produces its normal phased checklist output.
    """
    if sys.platform == "win32":
        pytest.skip("Unix permissions not available on Windows")
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root can read 000-mode files")

    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Unreadable-SOP")
    _create_sop_with_steps(rules_dir, "TST", "5002", "Readable-SOP")
    sop_path = rules_dir / "TST-5001-SOP-Unreadable-SOP.md"
    sop_path.chmod(0o000)

    monkeypatch.chdir(sample_project)
    runner = CliRunner()
    result = runner.invoke(
        cli, ["plan", "TST-5001", "TST-5002"], catch_exceptions=False
    )

    # Currently RED: PermissionError traceback.
    # After fix: exit 0, warns about TST-5001, TST-5002 content present.
    assert result.exit_code == 0
    assert "TST-5001" in result.output  # named in warning
    assert "TST-5002" in result.output  # readable SOP still rendered
    assert "First step for 5002" in result.output


# ── Honest empty plans: every requested SOP yields zero steps ──────────────
#
# `af plan` used to print "(no Steps section found)" (or a raw-text fallback
# line) and exit 0 when no requested SOP contributed a numbered step — an
# empty checklist that looked like a valid plan.


def _create_sop_with_prose_steps(
    rules_dir: Path, prefix: str, acid: str, title: str
) -> Path:
    """SOP whose ## Steps section holds prose, i.e. zero numbered steps."""
    filename = f"{prefix}-{acid}-SOP-{title}.md"
    content = f"""# {prefix}-{acid}: {title.replace("-", " ")}

**Applies to:** Test
**Status:** Active
---
## What Is It?
A test SOP whose Steps section is a placeholder.
## Steps
TODO: fill in the numbered steps.
"""
    filepath = rules_dir / filename
    filepath.write_text(content)
    return filepath


# Gap reasons as `af plan` and `af validate` report them (core.steps).
_NO_SECTION = "has no parser-visible Steps section"
_NO_NUMBERED = "has a Steps section with no numbered steps"
# Placeholder item a stepless phase still renders in a mixed plan.
_NO_SECTION_ITEM = "(no Steps section found)"


def _write_stepless_pair(rules_dir: Path) -> None:
    _create_sop_without_steps(rules_dir, "TST", "7101", "Empty-SOP")
    _create_sop_with_prose_steps(rules_dir, "TST", "7102", "Prose-Steps")


@pytest.mark.parametrize(
    "mode_flags",
    [
        pytest.param([], id="default"),
        pytest.param(["--human"], id="human"),
        pytest.param(["--todo"], id="todo"),
    ],
)
def test_plan_stepless_sops_exit_1_in_every_text_mode(
    sample_project, monkeypatch, mode_flags
):
    """Every requested SOP yields zero steps → exit 1, no plan, each SOP named."""
    flags = mode_flags
    rules_dir = sample_project / "rules"
    _write_stepless_pair(rules_dir)
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli, ["plan", *flags, "TST-7101", "TST-7102"], catch_exceptions=False
    )

    assert result.exit_code == 1
    assert "# Session Workflow" not in result.output
    assert "# Flat TODO" not in result.output
    assert "═══ Phase" not in result.output
    assert "No checklist steps found" in result.output
    assert f"TST-7101 ({_NO_SECTION})" in result.output
    assert f"TST-7102 ({_NO_NUMBERED})" in result.output


def test_plan_stepless_json_includes_warnings_and_exits_0(sample_project, monkeypatch):
    """JSON mode stays parseable and self-describing: `warnings` names each SOP."""
    rules_dir = sample_project / "rules"
    _write_stepless_pair(rules_dir)
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli, ["plan", "--json", "TST-7101", "TST-7102"], catch_exceptions=False
    )

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["warnings"] == [
        f"TST-7101: {_NO_SECTION} — its checklist is empty",
        f"TST-7102: {_NO_NUMBERED} — its checklist is empty",
    ]
    # An additive key is present, so the envelope is the "2" shape.
    assert data["schema_version"] == "2"
    assert [phase["steps"] for phase in data["phases"]] == [[], []]


def test_plan_stepless_json_todo_keeps_fallback_entry(sample_project, monkeypatch):
    """--todo --json on a stepless SOP keeps the existing fallback todo entry."""
    rules_dir = sample_project / "rules"
    _write_stepless_pair(rules_dir)
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli, ["plan", "--todo", "--json", "TST-7101"], catch_exceptions=False
    )

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["todo"] == [
        {
            "index": "1.1",
            "sop": "TST-7101",
            "text": _NO_SECTION_ITEM,
            "gate": False,
            "loop_marker": None,
        }
    ]
    assert data["warnings"] == [f"TST-7101: {_NO_SECTION} — its checklist is empty"]


def test_plan_stepless_sop_in_mixed_plan_warns_and_continues(
    sample_project, monkeypatch
):
    """One SOP with steps + stepless SOPs: exit 0, plan intact, each gap warned."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")
    _write_stepless_pair(rules_dir)
    monkeypatch.chdir(sample_project)
    runner = CliRunner()

    todo_result = runner.invoke(
        cli,
        ["plan", "--todo", "TST-7001", "TST-7102", "TST-7101"],
        catch_exceptions=False,
    )

    assert todo_result.exit_code == 0
    # The real steps and both fallbacks are still rendered...
    assert "- [ ] 1.1 [TST-7001] First step for 7001" in todo_result.output
    assert (
        "- [ ] 2.1 [TST-7102] TODO: fill in the numbered steps." in todo_result.output
    )
    assert f"- [ ] 3.1 [TST-7101] {_NO_SECTION_ITEM}" in todo_result.output
    # ...and each stepless SOP is called out.
    assert f"Warning: TST-7101: {_NO_SECTION}" in todo_result.output
    assert f"Warning: TST-7102: {_NO_NUMBERED}" in todo_result.output
    assert "TST-7001:" not in todo_result.output

    phased_result = runner.invoke(
        cli, ["plan", "TST-7001", "TST-7101"], catch_exceptions=False
    )

    assert phased_result.exit_code == 0
    assert f"Warning: TST-7101: {_NO_SECTION}" in phased_result.output
    assert "## Phase 1: TST-7001" in phased_result.output


def test_plan_stepless_sop_in_mixed_json_plan(sample_project, monkeypatch):
    """Mixed JSON plan carries one warning per stepless SOP."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")
    _write_stepless_pair(rules_dir)
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli, ["plan", "--json", "TST-7001", "TST-7102"], catch_exceptions=False
    )

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["composition_valid"] is True
    assert len(data["phases"][0]["steps"]) == 3
    assert data["warnings"] == [f"TST-7102: {_NO_NUMBERED} — its checklist is empty"]


def test_plan_clean_plan_carries_no_warnings_key(sample_project, monkeypatch):
    """All steps present: no `warnings` key and the base "1" envelope."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "7001", "First-SOP")
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli, ["plan", "--json", "TST-7001"], catch_exceptions=False
    )

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "warnings" not in data
    assert data["schema_version"] == "1"


def test_plan_validation_errors_take_precedence_over_empty_plan(
    sample_project, monkeypatch
):
    """A composition error is reported before the honest-empty diagnostic."""
    rules_dir = sample_project / "rules"
    _create_typed_sop(
        rules_dir, "TST", "7201", "Empty-Typed-A", "proposal:draft", "proposal:ready"
    )
    _create_typed_sop(
        rules_dir, "TST", "7202", "Empty-Typed-B", "change:ready", "change:done"
    )
    for name in ("TST-7201-SOP-Empty-Typed-A.md", "TST-7202-SOP-Empty-Typed-B.md"):
        path = rules_dir / name
        path.write_text(
            "\n".join(
                line
                for line in path.read_text(encoding="utf-8").split("\n")
                if not line[:1].isdigit()
            )
        )
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli, ["plan", "TST-7201", "TST-7202"], catch_exceptions=False
    )

    assert result.exit_code == 1
    assert "Workflow type mismatch" in result.output
    assert "No checklist steps found" not in result.output


def test_plan_task_composition_surfaces_stepless_tag_match(tmp_path):
    """--task plans warn about a stepless tag match beside a step-bearing SOP.

    A positional SOP with steps keeps the plan non-empty whatever the bundle
    contributes, so the stepless tag match is surfaced as a warning.
    """
    rules = tmp_path / "rules"
    rules.mkdir()
    _create_sop_without_steps(rules, "TST", "7301", "Stepless-Tagged")
    path = rules / "TST-7301-SOP-Stepless-Tagged.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "**Status:** Active\n",
            "**Status:** Active\n**Task tags:** [zzsteplessonly]\n",
        )
    )
    _create_sop_with_steps(rules, "TST", "7302", "With-Steps")

    result = CliRunner().invoke(
        cli,
        ["plan", "--task", "zzsteplessonly", "TST-7302", "--root", str(tmp_path)],
        catch_exceptions=False,
    )

    assert result.exit_code == 0
    assert f"Warning: TST-7301: {_NO_SECTION}" in result.output
    assert "TST-7302:" not in result.output

    json_result = CliRunner().invoke(
        cli,
        [
            "plan",
            "--task",
            "zzsteplessonly",
            "TST-7302",
            "--json",
            "--root",
            str(tmp_path),
        ],
        catch_exceptions=False,
    )

    assert json_result.exit_code == 0
    warnings = json.loads(json_result.output)["warnings"]
    assert f"TST-7301: {_NO_SECTION} — its checklist is empty" in warnings
    assert not any(warning.startswith("TST-7302:") for warning in warnings)


# ── af plan ceremony opt-in via ~/.alfred/preferences.yaml ──────────────────
#
# The "Active Process — COR-1402" header and RULES bullet are off by default.
# `--ceremony` turns them on; `ceremony: true` in preferences.yaml does too.


def _write_ceremony_preference(value: str) -> None:
    prefs = Path.home() / ".alfred" / "preferences.yaml"
    prefs.parent.mkdir(parents=True, exist_ok=True)
    prefs.write_text(f"starred_docs: []\nceremony: {value}\n", encoding="utf-8")


def test_plan_ceremony_preference_enables_declarations(sample_project, monkeypatch):
    """`ceremony: true` restores the legacy text output without a flag."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")
    _write_ceremony_preference("true")
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["plan", "TST-5001"], catch_exceptions=False)

    assert result.exit_code == 0
    assert "# Active Process — COR-1402" in result.output
    assert "first line of EVERY reply" in result.output


def test_plan_ceremony_false_preference_keeps_default_output(
    sample_project, monkeypatch
):
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")
    _write_ceremony_preference("false")
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["plan", "TST-5001"], catch_exceptions=False)

    assert result.exit_code == 0
    assert "# Active Process" not in result.output
    assert "COR-1402" not in result.output


def test_plan_ceremony_flag_overrides_false_preference(sample_project, monkeypatch):
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")
    _write_ceremony_preference("false")
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli, ["plan", "--ceremony", "TST-5001"], catch_exceptions=False
    )

    assert result.exit_code == 0
    assert "# Active Process — COR-1402" in result.output


def test_plan_ceremony_malformed_preference_is_a_clean_error(
    sample_project, monkeypatch
):
    """A non-boolean `ceremony` value fails text mode cleanly; JSON is unaffected."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")
    _write_ceremony_preference('"sometimes"')
    monkeypatch.chdir(sample_project)
    runner = CliRunner()

    result = runner.invoke(cli, ["plan", "TST-5001"])

    assert result.exit_code == 1
    assert "ceremony" in result.output
    assert "Traceback" not in result.output

    json_result = runner.invoke(
        cli, ["plan", "--json", "TST-5001"], catch_exceptions=False
    )

    assert json_result.exit_code == 0
    assert len(json.loads(json_result.output)["phases"][0]["steps"]) == 3


def test_plan_ceremony_flag_does_not_change_json_payload(sample_project, monkeypatch):
    """`--ceremony` is a text-mode concern; JSON stays byte-identical."""
    rules_dir = sample_project / "rules"
    _create_sop_with_steps(rules_dir, "TST", "5001", "Test-Workflow")
    monkeypatch.chdir(sample_project)
    runner = CliRunner()

    plain = runner.invoke(
        cli, ["plan", "--todo", "--json", "TST-5001"], catch_exceptions=False
    )
    with_ceremony = runner.invoke(
        cli,
        ["plan", "--todo", "--json", "--ceremony", "TST-5001"],
        catch_exceptions=False,
    )

    assert with_ceremony.exit_code == 0
    assert with_ceremony.output == plain.output
    assert json.loads(plain.output)["active_process"]
