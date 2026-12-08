"""Guards for the bundled routing document COR-1103 (slim router).

`af guide` prints every active routing document in full at session start, so
COR-1103 doubles as the per-session token cost of the tool. It must stay a
compact intent-to-SOP router that still covers the whole bundle, remains
plan-able, and stops mandating session ceremony.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from fx_alfred.cli import cli
from fx_alfred.core.parser import parse_metadata
from fx_alfred.core.references import extract_reference_ids
from fx_alfred.core.steps import empty_steps_reason

pytestmark = [pytest.mark.docs, pytest.mark.cli]

_RULES = Path(__file__).resolve().parents[1] / "src" / "fx_alfred" / "rules"
_ROUTER = _RULES / "COR-1103-SOP-Workflow-Routing.md"
# The audit measures KB in decimal bytes: 28,493 B of `af guide` = "28.5 KB".
_BUDGET_BYTES = 8_000

_TEXT = _ROUTER.read_text(encoding="utf-8")
_PARSED = parse_metadata(_TEXT)
_METADATA = {field.key: field.value for field in _PARSED.metadata_fields}
# COR-0002 §Section Rule 4: Change History may cite author-project IDs
# (FXA-2223, ...) as provenance. Only metadata and body are routing claims.
_ROUTING_CLAIMS = "\n".join(
    [field.raw_line for field in _PARSED.metadata_fields] + [_PARSED.body]
)


def _bundled_sop_ids() -> set[str]:
    ids = set()
    for path in _RULES.glob("COR-*-SOP-*.md"):
        parsed = parse_metadata(path.read_text(encoding="utf-8"))
        status = next(f.value for f in parsed.metadata_fields if f.key == "Status")
        if status != "Deprecated":
            ids.add(f"{path.name[:3]}-{path.name[4:8]}")
    return ids


def test_cor_1103_stays_under_8kb() -> None:
    assert len(_TEXT.encode("utf-8")) < _BUDGET_BYTES, (
        f"COR-1103 is {len(_TEXT.encode('utf-8'))} bytes; budget {_BUDGET_BYTES}"
    )


def test_cor_1103_keeps_its_identity_and_routing_metadata() -> None:
    assert _TEXT.splitlines()[0] == "# SOP-1103: Workflow Routing"
    assert _METADATA["Status"] == "Active"
    assert _METADATA["Always included"] == "true"
    assert _METADATA["Disposition"] == "inherit-only"
    # Typed workflow signature: compositions chain on these values.
    assert _METADATA["Workflow input"] == "proposal:draft"
    assert _METADATA["Workflow output"] == "task:routed"


def test_cor_1103_routes_every_bundled_sop() -> None:
    """Slimming must not orphan a document: each active SOP is one row away."""
    routed = set(extract_reference_ids(_ROUTING_CLAIMS))
    unrouted = sorted(_bundled_sop_ids() - routed - {"COR-1103"})
    assert unrouted == [], f"bundled SOPs missing from the router: {unrouted}"


def test_cor_1103_cites_only_existing_documents() -> None:
    """No row may point at a document that is not bundled."""
    existing = {f"{p.name[:3]}-{p.name[4:8]}" for p in _RULES.glob("COR-*.md")}
    unknown = sorted(set(extract_reference_ids(_ROUTING_CLAIMS)) - existing)
    assert unknown == [], f"router cites unknown documents: {unknown}"


def test_cor_1103_is_plannable() -> None:
    """`af plan COR-1103` produces a real checklist, not an empty plan."""
    assert empty_steps_reason(_PARSED.body) is None
    assert "## Intent-Based Router" in _PARSED.body


def test_cor_1103_has_every_required_sop_section() -> None:
    for section in (
        "## What Is It?",
        "## Why",
        "## When to Use",
        "## When NOT to Use",
        "## Steps",
    ):
        assert section in _PARSED.body, section


def test_cor_1103_mandates_no_session_ceremony() -> None:
    """The router offers optional SOPs by intent; it no longer demands them."""
    for mandate in (
        "first line of every reply",
        "first action of every active session",
        "before every task",
        "do not skip review gates",
    ):
        assert mandate not in _TEXT.lower(), mandate


def test_cor_1103_change_history_is_append_only() -> None:
    """COR-1300: never delete Change History entries."""
    rows = _PARSED.history_rows
    assert len(rows) >= 35, len(rows)
    assert rows[0].change.startswith("Initial version, replaces COR-1607")
    assert rows[-1].date == "2026-12-07"


def test_guide_brief_output_for_the_bundle_is_under_8kb(tmp_path, monkeypatch) -> None:
    """`af guide --brief` on the bundled router stays inside the 8 KB budget.

    The budget is set for the routing document; full `af guide` output adds
    its layer headers and footer on top, so the brief is the sub-8KB surface.
    """
    (tmp_path / "rules").mkdir()
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(cli, ["guide", "--brief"], catch_exceptions=False)

    assert result.exit_code == 0
    assert "| Create a new SOP | COR-1000" in result.output
    assert len(result.output.encode("utf-8")) < _BUDGET_BYTES


def test_plan_cor_1103_yields_a_checklist(sample_project, monkeypatch) -> None:
    monkeypatch.chdir(sample_project)

    text = CliRunner().invoke(cli, ["plan", "COR-1103"], catch_exceptions=False)
    payload = CliRunner().invoke(
        cli, ["plan", "COR-1103", "--json"], catch_exceptions=False
    )

    assert text.exit_code == 0
    assert "- [ ] 1. Match the task" in text.output
    data = json.loads(payload.output)
    assert len(data["phases"][0]["steps"]) >= 3
    assert "warnings" not in data
