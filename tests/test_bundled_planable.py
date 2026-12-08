"""Kept core SOPs must be plan-able: `af plan <ID>` builds a real checklist.

Five SOPs sit at the centre of the bundle and every project inherits them:
COR-1500 (TDD), COR-1100 (ADR), COR-1101 (CHG), COR-1000 (create SOP) and
COR-1401 (language policy). A SOP that `af plan` cannot turn into a checklist
is dead weight there, so each carries a parser-visible `## Steps` section and
meets the SOP section contract without a single warning.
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
# doc ID -> exact number of checklist steps `af plan` must render. Pinned so
# an edit cannot quietly drop a step behind a fence or an indented list.
_KEPT_STEP_COUNTS = {
    "COR-1500": 5,
    "COR-1100": 5,
    "COR-1101": 5,
    "COR-1000": 5,
    "COR-1401": 3,
}
_KEPT_SOP_IDS = tuple(_KEPT_STEP_COUNTS)


def _body(doc_id: str) -> str:
    path = next(_RULES.glob(f"{doc_id}-SOP-*.md"))
    return parse_metadata(path.read_text(encoding="utf-8")).body


@pytest.mark.parametrize("doc_id", _KEPT_SOP_IDS)
def test_kept_sop_has_numbered_steps(doc_id: str) -> None:
    """A `## Steps` heading inside a template fence is not a checklist."""
    assert empty_steps_reason(_body(doc_id)) is None, doc_id


@pytest.mark.parametrize("doc_id", _KEPT_SOP_IDS)
def test_plan_builds_a_checklist_for_kept_sop(
    sample_project, monkeypatch, doc_id: str
) -> None:
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["plan", doc_id, "--json"], catch_exceptions=False)

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert "warnings" not in payload
    steps = [step for phase in payload["phases"] for step in phase["steps"]]
    assert len(steps) == _KEPT_STEP_COUNTS[doc_id], doc_id
    assert [step["index"] for step in steps] == list(range(1, len(steps) + 1))


@pytest.mark.parametrize("doc_id", _KEPT_SOP_IDS)
def test_kept_sop_meets_the_section_contract_without_warnings(
    tmp_path, doc_id: str
) -> None:
    """Bundled SOPs answer to the section contract too, as warnings.

    The bundle alone is the corpus: two of these SOPs carry illustrative
    `ALF-*` examples, which only count as dangling in a project that owns
    the ALF prefix.
    """
    result = CliRunner().invoke(
        cli,
        ["validate", doc_id, "--root", str(tmp_path), "--json"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0
    entry = json.loads(result.output)["results"][0]
    assert entry["errors"] == [], entry
    assert entry["warnings"] == [], entry["warnings"]


def test_plan_cor_1500_lists_the_tdd_cycle(sample_project, monkeypatch) -> None:
    """The checklist names the three phases the SOP is known for."""
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["plan", "COR-1500"], catch_exceptions=False)

    assert result.exit_code == 0
    assert result.output.count("- [ ] ") == 5
    for phase in ("RED", "GREEN", "REFACTOR"):
        assert phase in result.output
