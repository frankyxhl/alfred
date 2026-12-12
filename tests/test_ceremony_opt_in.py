"""Session ceremony stays opt-in on every agent-facing surface.

COR-1402 (declare the active process on every reply), the COR-1208 startup
sanity check and the COR-1615 review-bot loop used to be mandatory on every
surface that teaches agents how to work: this repo's runbook, the bundled
start page and the cross-platform skill. The SOPs stay bundled and readable
by ID, and `af plan` prints the declaration rule only with `--ceremony`.
This guard keeps the mandates out of the default surfaces so the ceremony
cannot creep back one wording at a time.

It replaces tests/test_cor1402_literal_drift.py, which pinned the opposite:
the declaration literal present in all ten surfaces.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from fx_alfred.cli import cli

pytestmark = [pytest.mark.docs, pytest.mark.cli]

_REPO = Path(__file__).resolve().parents[1]
_SKILL = _REPO / "skills" / "alfred"

# Wording that turns an optional SOP into a per-session or per-reply ritual.
_RITUAL_PHRASES = (
    "COR-1402",
    "COR-1208",
    "first line of every reply",
    "active-process line",
    "Declare Active Process",
    "Session Startup Sanity Check",
)

_RUNBOOK = _REPO / "CLAUDE.md"
_START_PAGE = _REPO / "src" / "fx_alfred" / "rules" / "INIT.md"
_SKILL_SURFACES = [
    _SKILL / "alfred-contract.md",
    _SKILL / "README.md",
    _SKILL / "claude" / "SKILL.md",
    _SKILL / "agents" / "AGENTS.md",
    _SKILL / "copilot" / "copilot-instructions.md",
]


def _rituals(path: Path, banned: tuple[str, ...]) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [phrase for phrase in banned if phrase in text]


def test_runbook_teachs_no_ceremony() -> None:
    """The runbook keeps document commands, TDD and the rubric pointers only."""
    assert _rituals(_RUNBOOK, _RITUAL_PHRASES + ("trinity panel",)) == []


def test_start_page_teachs_no_ceremony() -> None:
    assert _rituals(_START_PAGE, _RITUAL_PHRASES + ("COR-1615",)) == []


@pytest.mark.parametrize(
    "surface", _SKILL_SURFACES, ids=lambda path: f"{path.parent.name}/{path.name}"
)
def test_skill_surface_teachs_no_ceremony(surface: Path) -> None:
    """The skill names no SOP at all: the routing document decides."""
    assert _rituals(surface, _RITUAL_PHRASES + ("COR-1615",)) == []


def test_cli_default_output_teachs_no_ceremony(tmp_path, monkeypatch) -> None:
    """`af guide`, `af setup` and `af plan` stay neutral unless asked."""
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    for args in (["guide"], ["guide", "--brief"], ["setup"], ["plan", "COR-1500"]):
        result = runner.invoke(cli, args, catch_exceptions=False)

        assert result.exit_code == 0, args
        assert "first line of every reply" not in result.output, args
        assert "Active Process" not in result.output, args

    # `af setup` and a default plan name no ceremony SOP; the router may
    # legitimately route to one.
    for args in (["setup"], ["plan", "COR-1500"]):
        output = runner.invoke(cli, args, catch_exceptions=False).output
        for sop in ("COR-1402", "COR-1208", "COR-1615"):
            assert sop not in output, (args, sop)


def test_setup_prompt_does_not_name_af_plan(tmp_path, monkeypatch) -> None:
    """The suggested prompt leaves `af plan` out; the command list keeps it."""
    monkeypatch.chdir(tmp_path)
    output = CliRunner().invoke(cli, ["setup"], catch_exceptions=False).output
    prompt = output.split("## Suggested prompt", 1)[1].split("## Commands", 1)[0]
    assert "af plan" not in prompt
    assert "af plan <SOP_IDs>" in output
