"""Bundled content must not re-index ceremony into `af plan --task` compositions.

``Always included`` puts a SOP into every composition and ``Task tags`` make it
a tag match. The process-cop review / loop SOPs stay bundled, readable and
plannable by explicit ID, but they no longer inject themselves into every
task. Only delivery SOPs keep task tags.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from fx_alfred.cli import cli
from fx_alfred.core.parser import parse_metadata
from fx_alfred.core.steps import empty_steps_reason

pytestmark = [pytest.mark.docs, pytest.mark.cli]

_RULES = Path(__file__).resolve().parents[1] / "src" / "fx_alfred" / "rules"

# Review and multi-agent loop SOPs that used to match generic task words
# ("review", "implement", "prp", ...) and so joined nearly every composition.
_DEINDEXED = {
    "COR-1602-SOP-Workflow-Multi-Model-Parallel-Review.md",
    "COR-1608-SOP-PRP-Review-Scoring.md",
    "COR-1609-SOP-CHG-Review-Scoring.md",
    "COR-1610-SOP-Code-Review-Scoring.md",
    "COR-1611-SOP-Reviewer-Calibration-Guide.md",
    "COR-1614-SOP-Multi-Phase-Execution-Contract.md",
    "COR-1615-SOP-GitHub-App-PR-Review-Bot-Loop.md",
    "COR-1616-SOP-Contract-First-Delivery-Workflow.md",
    "COR-1706-SOP-Code-Review-Structural-Checks.md",
    "COR-1707-SOP-Code-Review-Cross-Cutting-Concerns.md",
    "COR-1708-SOP-Code-Review-Domain-Specific-Checks.md",
    "COR-1709-SOP-Code-Review-AI-Assisted-Code-Quick-Reference.md",
}


def _metadata(filename: str) -> dict[str, str]:
    parsed = parse_metadata((_RULES / filename).read_text(encoding="utf-8"))
    return {field.key: field.value for field in parsed.metadata_fields}


def test_cor_1402_is_not_always_included() -> None:
    """COR-1402 stays bundled but is no longer in every composition."""
    assert "Always included" not in _metadata("COR-1402-SOP-Declare-Active-Process.md")


@pytest.mark.parametrize("filename", sorted(_DEINDEXED))
def test_review_loop_sop_carries_no_task_tags(filename: str) -> None:
    assert "Task tags" not in _metadata(filename), (
        f"{filename} is indexed into `af plan --task` again"
    )


@pytest.mark.parametrize("filename", sorted(_DEINDEXED))
def test_deindexed_sop_is_still_parseable_with_required_metadata(filename: str) -> None:
    """De-indexing removes one optional field only."""
    fields = _metadata(filename)
    for required in ("Applies to", "Last updated", "Last reviewed", "Status"):
        assert required in fields, f"{filename} lost required metadata {required!r}"


def test_delivery_sop_keeps_its_task_tags() -> None:
    """COR-1500 (TDD) is delivery process, not process-cop: it stays matchable."""
    assert (
        "implement"
        in _metadata("COR-1500-SOP-TDD-Development-Workflow.md")["Task tags"]
    )


def test_task_composition_no_longer_injects_process_cop(sample_project, monkeypatch):
    """The audit's example composition shrinks to the router plus TDD."""
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli,
        ["plan", "--task", "implement a feature with TDD", "--json"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["sop_ids"] == ["COR-1103", "COR-1500"]
    assert data["composed_from"] == {
        "always": ["COR-1103"],
        "explicit": [],
        "auto": ["COR-1500"],
    }


def test_deindexed_sops_remain_plannable_by_explicit_id(sample_project, monkeypatch):
    """`af plan COR-1602` (and the other step-bearing SOPs) is unaffected."""
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(
        cli, ["plan", "--todo", "COR-1602"], catch_exceptions=False
    )

    assert result.exit_code == 0
    assert "[COR-1602]" in result.output


@pytest.mark.parametrize(
    "filename",
    sorted(
        name
        for name in _DEINDEXED
        if name
        in {
            "COR-1602-SOP-Workflow-Multi-Model-Parallel-Review.md",
            "COR-1614-SOP-Multi-Phase-Execution-Contract.md",
            "COR-1615-SOP-GitHub-App-PR-Review-Bot-Loop.md",
            "COR-1616-SOP-Contract-First-Delivery-Workflow.md",
        }
    ),
)
def test_deindexed_sop_steps_are_untouched(filename: str) -> None:
    """Removing a metadata line must not disturb the authored checklist."""
    parsed = parse_metadata((_RULES / filename).read_text(encoding="utf-8"))
    assert empty_steps_reason(parsed.body) is None, filename
