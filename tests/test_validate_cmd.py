"""Tests for af validate command."""

import json
import pytest

from click.testing import CliRunner

from fx_alfred.cli import cli
from fx_alfred.commands.validate_cmd import _validate_governance_fields
from fx_alfred.core.document import Document
from fx_alfred.core.parser import parse_metadata


pytestmark = [pytest.mark.cli, pytest.mark.docs, pytest.mark.integration]


def _write_valid_document(path, prefix, acid, type_code, title, status="Active"):
    """Write a valid Alfred document to path."""
    content = f"""# {type_code}-{acid}: {title}

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** {status}

---

## What Is It?

This is a valid document.

## Why

This section explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    path.write_text(content)


def test_validate_valid_documents_exit_0(tmp_path):
    """Valid documents should result in exit code 0 and '0 issues found'."""
    # Create a valid project with valid documents
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Write two valid documents
    _write_valid_document(
        rules_dir / "SOP-1000-SOP-Create-SOP.md",
        "SOP",
        "1000",
        "SOP",
        "Create SOP",
    )
    _write_valid_document(
        rules_dir / "PRP-2000-PRP-Another-Doc.md",
        "PRP",
        "2000",
        "PRP",
        "Another Doc",
        status="Draft",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_h1_type_code_mismatch(tmp_path):
    """H1 type_code mismatch should be detected and reported."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Valid document
    _write_valid_document(
        rules_dir / "SOP-1000-SOP-Create-SOP.md",
        "SOP",
        "1000",
        "SOP",
        "Create SOP",
    )

    # Document with H1 type_code mismatch
    # Filename has type_code=SOP, but H1 has type_code=SSM
    mismatched_content = """# SSM-2000: Another Doc

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** Active

---

## What Is It?

This document has mismatched H1.

## Why

This section explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "SOP-2000-SOP-Another-Doc.md").write_text(mismatched_content)

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    # Should have issues
    assert "1 issues found" in result.output
    # Should report the H1 mismatch
    assert "SOP-2000" in result.output
    assert "H1" in result.output


def test_validate_missing_metadata_field(tmp_path):
    """Missing required metadata field should be detected."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Document missing 'Last reviewed' field
    missing_metadata_content = """# SOP-1000: Missing Metadata

**Applies to:** All projects
**Last updated:** 2026-03-14
**Status:** Active

---

## What Is It?

This document is missing 'Last reviewed'.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "SOP-1000-SOP-Missing-Metadata.md").write_text(
        missing_metadata_content
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    # Should have issues
    assert "SOP-1000" in result.output
    assert "Last reviewed" in result.output


def test_validate_invalid_change_history_table(tmp_path):
    """Invalid Change History table structure should be detected."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Document with missing 'By' column in Change History
    invalid_history_content = """# SOP-1000: Invalid History

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** Active

---

## What Is It?

This document has invalid Change History.

---

## Change History

| Date | Change |
|------|--------|
| 2026-03-14 | Initial version |
"""
    (rules_dir / "SOP-1000-SOP-Invalid-History.md").write_text(invalid_history_content)

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    # Should have issues
    assert "SOP-1000" in result.output
    assert "Change History" in result.output


def test_validate_malformed_document_reported_as_issue(tmp_path):
    """MalformedDocumentError should be reported as issue, not crash."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Document that will fail to parse (no separator ---)
    malformed_content = """# SOP-1000: Malformed Doc

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** Active

## What Is It?

This document has no separator.
"""
    (rules_dir / "SOP-1000-SOP-Malformed-Doc.md").write_text(malformed_content)

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    # Should not crash - should report issue
    assert "SOP-1000" in result.output
    assert "Malformed" in result.output or "missing" in result.output.lower()


def test_validate_cor_in_non_pkg_layer(tmp_path):
    """COR document in PRJ layer should be reported as issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # COR document in PRJ layer (should only be in PKG)
    cor_content = """# COR-9999: Bad Layer Doc

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** Active

---

## What Is It?

This COR document is in the wrong layer.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "COR-9999-SOP-Bad-Layer-Doc.md").write_text(cor_content)

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    # Validate command should report COR-in-wrong-layer as a validate issue
    # (not as a ClickException from the scanner)
    assert result.exit_code != 0
    assert "COR-9999" in result.output
    assert "COR document found in non-PKG layer (prj)" in result.output
    assert "issues found" in result.output


def test_validate_missing_change_history(tmp_path):
    """Document without Change History section should be reported as issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Document without any Change History section
    no_history_content = """# SOP-1000: No History

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** Active

---

## What Is It?

This document has no Change History section.

---
"""
    (rules_dir / "SOP-1000-SOP-No-History.md").write_text(no_history_content)

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    assert result.exit_code != 0
    assert "SOP-1000" in result.output
    assert "Missing Change History table" in result.output


def test_validate_h1_acid_mismatch(tmp_path):
    """H1 ACID that doesn't match filename ACID should be reported."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Filename has ACID 2000, but H1 has ACID 9999
    acid_mismatch_content = """# SOP-9999: Mismatched ACID

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** Active

---

## What Is It?

This document has ACID mismatch between H1 and filename.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "SOP-2000-SOP-Mismatched-ACID.md").write_text(acid_mismatch_content)

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    assert result.exit_code != 0
    assert "SOP-2000" in result.output
    assert "H1 ACID '9999' does not match filename ACID '2000'" in result.output


def test_validate_exit_code_1_on_issues(tmp_path):
    """Exit code should be 1 when issues are found."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Document with an issue (missing metadata)
    invalid_content = """# SOP-1000: Invalid Doc

**Applies to:** All projects
**Last updated:** 2026-03-14
**Status:** Active

---

## What Is It?

Missing Last reviewed.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "SOP-1000-SOP-Invalid-Doc.md").write_text(invalid_content)

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    # Should exit with code 1 when issues found
    assert result.exit_code == 1
    assert "issues found" in result.output


# ── CHG-2122 tests: per-type required fields, Status validation, ACID=0000 ──


def test_validate_sop_status_active_no_issue(tmp_path):
    """SOP with Status: Active should report no status issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "SOP-1000-SOP-Good-Status.md",
        "SOP",
        "1000",
        "SOP",
        "Good Status",
        status="Active",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_sop_status_invalid_reports_issue(tmp_path):
    """SOP with Status: InvalidValue should report invalid status issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "SOP-1000-SOP-Bad-Status.md",
        "SOP",
        "1000",
        "SOP",
        "Bad Status",
        status="InvalidValue",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "Invalid Status" in result.output
    assert "InvalidValue" in result.output


def test_validate_prp_status_draft_no_issue(tmp_path):
    """PRP with Status: Draft should report no status issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "PRP-2000-PRP-Draft-Proposal.md",
        "PRP",
        "2000",
        "PRP",
        "Draft Proposal",
        status="Draft",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_chg_status_in_progress_no_issue(tmp_path):
    """CHG with Status: In Progress should report no issue (space in value OK)."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "CHG-3000-CHG-In-Progress-Change.md",
        "CHG",
        "3000",
        "CHG",
        "In Progress Change",
        status="In Progress",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_chg_status_annotation_reports_issue(tmp_path):
    """CHG with Status containing parentheses should report annotation issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "CHG-3000-CHG-Annotated-Status.md",
        "CHG",
        "3000",
        "CHG",
        "Annotated Status",
        status="Draft (revised after review)",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "Invalid Status" in result.output
    assert "Draft (revised after review)" in result.output


def test_validate_ref_status_active_no_issue(tmp_path):
    """REF with Status: Active should report no issue (PLN override gives REF Status)."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "REF-4000-REF-Reference-Doc.md",
        "REF",
        "4000",
        "REF",
        "Reference Doc",
        status="Active",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_chg_missing_applies_to_reports_issue(tmp_path):
    """CHG missing Applies to should report per-type required field issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    # Write a CHG document missing "Applies to"
    content = """# CHG-3000: Missing Applies To

**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** Proposed

---

## What Is It?

A change request missing Applies to.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "CHG-3000-CHG-Missing-Applies-To.md").write_text(content)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "Applies to" in result.output


def test_validate_sop_missing_status_reports_issue(tmp_path):
    """SOP missing Status field should report per-type required field issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    # Write a SOP document without Status field
    content = """# SOP-1000: No Status Field

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14

---

## What Is It?

A SOP missing the Status field.

## Why

This section explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "SOP-1000-SOP-No-Status-Field.md").write_text(content)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "Status" in result.output


def test_validate_acid_0000_h1_exempt(tmp_path):
    """ACID=0000 document with non-standard H1 should skip H1 check."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    # Index document with non-standard H1 (no TYP-ACID: Title format)
    content = """# Document Index

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** Active

---

## What Is It?

This is the document index.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "FXA-0000-REF-Document-Index.md").write_text(content)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    # H1 check should be skipped for ACID=0000
    assert "H1 does not match" not in result.output


def test_validate_acid_0000_metadata_still_validated(tmp_path):
    """ACID=0000 document should still validate metadata (only H1 exempt)."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    # Index document missing required metadata field
    content = """# Document Index

**Applies to:** All projects
**Last updated:** 2026-03-14
**Status:** Active

---

## What Is It?

This index is missing Last reviewed.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "FXA-0000-REF-Document-Index.md").write_text(content)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    # Metadata should still be validated even for ACID=0000
    assert result.exit_code == 1
    assert "Last reviewed" in result.output


# -- CHG-2132 tests: SOP required section checking --


def _write_sop_with_body(path, acid, body_text, status="Active"):
    """Write a SOP document with custom body text for section testing."""
    content = f"""# SOP-{acid}: Test SOP

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** {status}

---

{body_text}

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    path.write_text(content)


def test_validate_sop_all_sections_present_no_issue(tmp_path):
    """SOP with all 5 required sections in body should pass."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    body = """## What Is It?

A complete SOP.

## Why

This explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two."""
    _write_sop_with_body(rules_dir / "SOP-1000-SOP-Complete.md", "1000", body)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_sop_missing_why_reports_issue(tmp_path):
    """SOP missing '## Why' section should report issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    body = """## What Is It?

A SOP without Why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two."""
    _write_sop_with_body(rules_dir / "SOP-1000-SOP-Missing-Why.md", "1000", body)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP missing required section: '## Why'" in result.output


def test_validate_sop_missing_when_to_use_reports_issue(tmp_path):
    """SOP missing '## When to Use' section should report issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    body = """## What Is It?

A SOP without When to Use.

## Why

This explains why.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two."""
    _write_sop_with_body(
        rules_dir / "SOP-1000-SOP-Missing-When-To-Use.md", "1000", body
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP missing required section: '## When to Use'" in result.output


def test_validate_sop_missing_when_not_to_use_reports_issue(tmp_path):
    """SOP missing '## When NOT to Use' section should report issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    body = """## What Is It?

A SOP without When NOT to Use.

## Why

This explains why.

## When to Use

Use when needed.

## Steps

1. Step one.
2. Step two."""
    _write_sop_with_body(
        rules_dir / "SOP-1000-SOP-Missing-When-Not-To-Use.md", "1000", body
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP missing required section: '## When NOT to Use'" in result.output


def test_validate_sop_with_prerequisites_no_examples_reports_issue(tmp_path):
    """SOP with Prerequisites section but no Examples should report issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    body = """## What Is It?

A SOP with Prerequisites.

## Why

This explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Prerequisites

- Item one
- Item two

## Steps

1. Step one.
2. Step two."""
    _write_sop_with_body(
        rules_dir / "SOP-1000-SOP-Prerequisites-No-Examples.md", "1000", body
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP missing required section: '## Examples'" in result.output


def test_validate_sop_with_many_steps_no_examples_reports_issue(tmp_path):
    """SOP with more than 5 steps but no Examples should report issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    body = """## What Is It?

A SOP with many steps.

## Why

This explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two.
3. Step three.
4. Step four.
5. Step five.
6. Step six."""
    _write_sop_with_body(
        rules_dir / "SOP-1000-SOP-Many-Steps-No-Examples.md", "1000", body
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP missing required section: '## Examples'" in result.output


def test_validate_sop_with_substeps_counted_for_examples_rule(tmp_path):
    """Per PR #68 R2 review F4: sub-step lines (`3a.`, `3b.`) must count
    toward the > 5 → require ## Examples heuristic.

    Pre-fix, the regex `^\\d+\\.` undercounted branchy SOPs: a 3-plain +
    3-substep SOP (6 step-equivalents) was counted as 3 and silently
    bypassed the rule.
    """
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    body = """## What Is It?

A SOP with branches.

## Why

Branches need testing.

## When to Use

When deciding.

## When NOT to Use

Never.

## Steps

1. Setup
2. Decision
3a. Pass branch
3b. Fail branch
3c. Escalate branch
4. After"""
    _write_sop_with_body(rules_dir / "SOP-1000-SOP-Substep-Count.md", "1000", body)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    # 6 numbered lines (1, 2, 3a, 3b, 3c, 4) — exceeds threshold of 5.
    # Should require ## Examples.
    assert result.exit_code == 1
    assert "SOP missing required section: '## Examples'" in result.output


def test_validate_sop_few_steps_no_examples_no_issue(tmp_path):
    """SOP with 5 or fewer steps and no Examples should pass."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    body = """## What Is It?

A simple SOP.

## Why

This explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two.
3. Step three."""
    _write_sop_with_body(rules_dir / "SOP-1000-SOP-Few-Steps.md", "1000", body)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_non_sop_skips_section_check(tmp_path):
    """Non-SOP document should skip section checking."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    # PRP document with only one section (no SOP sections)
    content = """# PRP-2000: Minimal PRP

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** Draft

---

## What Is It?

This is a PRP with no SOP sections.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "PRP-2000-PRP-Minimal.md").write_text(content)
    runner = CliRunner()
    # Scoped to the document under test: bundled SOPs raise their own
    # section warnings, which would satisfy the negative assertion by accident.
    result = runner.invoke(cli, ["validate", "PRP-2000", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "SOP missing" not in result.output


# -- FXA-2132 code review: substring match false positive --


def test_validate_sop_section_in_prose_not_heading(tmp_path):
    """## Why appearing in prose (not as heading) should still report missing."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    # Body has "## Why" embedded in a paragraph (not at line start) but NOT as
    # an actual markdown heading on its own line.  The validator must detect
    # that the real heading is absent.
    body = """## What Is It?

A SOP that mentions ## Why in the middle of a sentence but does not
have it as a real heading.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two."""
    _write_sop_with_body(rules_dir / "SOP-1000-SOP-Prose-Why.md", "1000", body)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP missing required section: '## Why'" in result.output


def test_validate_sop_section_in_prose_prerequisites(tmp_path):
    """## Prerequisites in prose should not count as having that section."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    # Body mentions "## Prerequisites" inside prose, but has no real heading.
    # Since there's no real ## Prerequisites heading, ## Examples should NOT
    # be required by the conditional logic.
    body = """## What Is It?

A SOP that talks about ## Prerequisites in a paragraph.

## Why

This explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two."""
    _write_sop_with_body(rules_dir / "SOP-1000-SOP-Prose-Prereq.md", "1000", body)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    # No ## Examples should be required because ## Prerequisites is NOT a real heading
    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_sop_section_in_prose_examples(tmp_path):
    """## Examples in prose should not satisfy the Examples requirement."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    # Has real ## Prerequisites heading -> ## Examples required.
    # But ## Examples only appears in prose, not as a heading.
    body = """## What Is It?

A SOP that mentions ## Examples in a sentence but not as heading.

## Why

This explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Prerequisites

- Item one

## Steps

1. Step one.
2. Step two."""
    _write_sop_with_body(rules_dir / "SOP-1000-SOP-Prose-Examples.md", "1000", body)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP missing required section: '## Examples'" in result.output


# -- FXA-2132 code review: end-of-line anchor fix for prefix matches --


def test_validate_sop_prefix_heading_why_this_matters(tmp_path):
    """## Why This Matters should NOT satisfy ## Why requirement."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    body = """## What Is It?

A SOP with wrong heading.

## Why This Matters

This is not the same as ## Why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two."""
    _write_sop_with_body(rules_dir / "SOP-1000-SOP-Why-This-Matters.md", "1000", body)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP missing required section: '## Why'" in result.output


def test_validate_sop_prefix_heading_prerequisites_setup(tmp_path):
    """## Prerequisites Setup should NOT trigger Examples requirement."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    body = """## What Is It?

A SOP with Prerequisites Setup (not Prerequisites).

## Why

This explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Prerequisites Setup

This is not the same as ## Prerequisites.

## Steps

1. Step one.
2. Step two."""
    _write_sop_with_body(rules_dir / "SOP-1000-SOP-Prereq-Setup.md", "1000", body)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    # ## Prerequisites Setup should NOT be treated as ## Prerequisites
    # So ## Examples should NOT be required
    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_sop_prefix_heading_examples_notes(tmp_path):
    """## Examples Notes should NOT satisfy Examples requirement."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    body = """## What Is It?

A SOP with Examples Notes heading but not Examples.

## Why

This explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Prerequisites

- Item one

## Steps

1. Step one.
2. Step two.

## Examples Notes

This is not the same as ## Examples."""
    _write_sop_with_body(rules_dir / "SOP-1000-SOP-Examples-Notes.md", "1000", body)
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP missing required section: '## Examples'" in result.output


# -- FXA-2204 tests: workflow metadata validation for SOP docs --


def _write_sop_with_workflow(
    path,
    acid,
    wf_input="",
    wf_output="",
    wf_requires="",
    wf_provides="",
):
    """Write a valid SOP document with optional workflow metadata."""
    wf_lines = ""
    if wf_input:
        wf_lines += f"\n**Workflow input:** {wf_input}"
    if wf_output:
        wf_lines += f"\n**Workflow output:** {wf_output}"
    if wf_requires:
        wf_lines += f"\n**Workflow requires:** {wf_requires}"
    if wf_provides:
        wf_lines += f"\n**Workflow provides:** {wf_provides}"

    content = f"""# SOP-{acid}: Workflow Test

**Applies to:** Test
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** Active{wf_lines}

---

## What Is It?

A test SOP for workflow validation.

## Why

Testing.

## When to Use

Testing.

## When NOT to Use

Not testing.

## Steps

1. Step one.
2. Step two.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Test |
"""
    path.write_text(content)


def test_validate_valid_workflow_metadata_passes(tmp_path):
    """SOP with valid workflow metadata should report no issues."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_workflow(
        rules_dir / "SOP-3001-SOP-Valid-Workflow.md",
        "3001",
        wf_input="proposal:none",
        wf_output="proposal:draft",
        wf_requires="repo:clean",
        wf_provides="proposal:draft, proposal:editable",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_bad_token_format_reported(tmp_path):
    """SOP with invalid token format in workflow metadata should report error."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_workflow(
        rules_dir / "SOP-3002-SOP-Bad-Token.md",
        "3002",
        wf_input="BAD TOKEN!",
        wf_output="proposal:draft",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP-3002" in result.output
    assert "invalid token format" in result.output
    assert "BAD TOKEN!" in result.output


def test_validate_partial_signature_reported(tmp_path):
    """SOP with only Workflow input (no output) should report error."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_workflow(
        rules_dir / "SOP-3003-SOP-Partial-Sig.md",
        "3003",
        wf_input="proposal:none",
        wf_output="",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP-3003" in result.output
    assert "Workflow output is missing" in result.output


def test_validate_duplicate_provides_token_reported(tmp_path):
    """SOP with duplicate token in Workflow provides should report error."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_workflow(
        rules_dir / "SOP-3004-SOP-Dup-Provides.md",
        "3004",
        wf_input="proposal:none",
        wf_output="proposal:draft",
        wf_provides="proposal:draft, proposal:draft",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP-3004" in result.output
    assert "duplicate entry" in result.output
    assert "proposal:draft" in result.output


def test_validate_no_workflow_metadata_no_issue(tmp_path):
    """SOP without workflow metadata should pass (it's optional)."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_workflow(
        rules_dir / "SOP-3005-SOP-No-Workflow.md",
        "3005",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_json_output_exits_1_on_issues(tmp_path):
    """JSON output path should also exit with code 1 when issues exist."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Document with missing "Last reviewed" metadata
    invalid_content = """# SOP-1000: Invalid Doc

**Applies to:** All projects
**Last updated:** 2026-03-14
**Status:** Active

---

## What Is It?

Missing Last reviewed.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "SOP-1000-SOP-Invalid-Doc.md").write_text(invalid_content)

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--json", "--root", str(tmp_path)])

    assert result.exit_code == 1
    # JSON output should contain the invalid document
    import json

    output = json.loads(result.output)
    invalid_doc_ids = [r["doc_id"] for r in output["results"] if not r["valid"]]
    assert "SOP-1000" in invalid_doc_ids


def test_validate_history_header_early_return_arms():
    """_validate_history_header returns the documented diagnostic on malformed input.

    Exercises two early-return arms that user-visible behaviour depends on:
    - len(lines) < 2 (validate_cmd.py:60): header text is empty / single-line only.
    - not header_line (validate_cmd.py:70): multiple lines but no line starts with `|`.

    Pins the exact diagnostic strings so a regression that replaces them with an
    empty list (silently accepting malformed documents) is caught. Closes coverage
    gap at validate_cmd.py:60, 70.
    """
    from fx_alfred.commands.validate_cmd import _validate_history_header

    # Arm 1: empty input — .strip().split("\n") yields [""] (len == 1 < 2).
    assert _validate_history_header("") == [
        "Change History table header is missing or incomplete"
    ]

    # Arm 2: >= 2 lines but no line starts with `|`.
    assert _validate_history_header("Trailing text only\nMore text\n") == [
        "Change History table header is missing"
    ]


# ---------------------------------------------------------------------------
# FXA-2218 D2 + D3 — Cross-SOP Workflow loops validation
# ---------------------------------------------------------------------------


def _write_sop_with_cross_sop_loop(path, prefix, acid, title, to_ref):
    """Write an SOP with a cross-SOP Workflow loop referencing `to_ref`.

    Body has 3 numbered steps; from_step=3, to_step=to_ref, max=3.
    """
    content = f"""# SOP-{acid}: {title}

**Applies to:** Test
**Last updated:** 2026-04-19
**Last reviewed:** 2026-04-19
**Status:** Active
**Workflow loops:** [{{id: cx, from: 3, to: "{to_ref}", max_iterations: 3, condition: "if fail"}}]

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


def test_validate_cross_sop_target_missing(tmp_path):
    """D2: af validate reports cross-SOP loop pointing to nonexistent SOP."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    _write_sop_with_cross_sop_loop(
        rules_dir / "TST-2100-SOP-Source.md",
        "TST",
        "2100",
        "Source",
        to_ref="TST-9999.1",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    assert result.exit_code == 1
    assert "TST-9999" in result.output
    assert "no such SOP in corpus" in result.output


def test_validate_cross_sop_step_out_of_range(tmp_path):
    """D3: af validate reports cross-SOP step index beyond target's step count."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Target TST-2200 has 2 numbered steps; source references .99 (out of range).
    _write_valid_document(
        rules_dir / "TST-2200-SOP-Target.md",
        "TST",
        "2200",
        "SOP",
        "Target",
    )
    _write_sop_with_cross_sop_loop(
        rules_dir / "TST-2100-SOP-Source.md",
        "TST",
        "2100",
        "Source",
        to_ref="TST-2200.99",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    assert result.exit_code == 1
    # D3 now reports by index membership (PR #59 Codex P1) — diagnostic
    # lists the actual step indices found, not a count.
    assert "step index 99" in result.output
    assert "does not reference an existing step" in result.output
    assert "{1, 2}" in result.output


def test_validate_cross_sop_happy_path(tmp_path):
    """D2+D3 green when cross-SOP target exists and step index is in range."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Target TST-2200 has 2 steps; source references .1 (in range).
    _write_valid_document(
        rules_dir / "TST-2200-SOP-Target.md",
        "TST",
        "2200",
        "SOP",
        "Target",
    )
    _write_sop_with_cross_sop_loop(
        rules_dir / "TST-2100-SOP-Source.md",
        "TST",
        "2100",
        "Source",
        to_ref="TST-2200.1",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    assert result.exit_code == 0
    assert "0 issues found" in result.output


# ---------------------------------------------------------------------------
# PR #59 review fixes — sparse step numbering + non-SOP target filtering
# ---------------------------------------------------------------------------


def _write_sop_with_sparse_steps(path, prefix, acid, title):
    """Write an SOP whose ## Steps section has SPARSE numbering (1, 3, 5)."""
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
3. C
5. E

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-04-19 | Initial | — |
"""
    path.write_text(content)


def test_validate_cross_sop_accepts_sparse_but_present_index(tmp_path):
    """D3 accepts a cross-SOP ref to a sparse but present step index
    (PR #59 Codex P1 — old range check rejected sparse hits > len)."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_sparse_steps(
        rules_dir / "TST-2200-SOP-Target.md", "TST", "2200", "Target"
    )
    # Step 5 — in the sparse set {1, 3, 5}, but > len (which is 3).
    _write_sop_with_cross_sop_loop(
        rules_dir / "TST-2100-SOP-Source.md",
        "TST",
        "2100",
        "Source",
        to_ref="TST-2200.5",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "0 issues found" in result.output


def test_validate_cross_sop_rejects_sparse_gap_index(tmp_path):
    """D3 rejects a cross-SOP ref to a step that's <= len but NOT in the
    sparse set (PR #59 Codex P1 — old check accepted 2 for {1,3,5})."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_sparse_steps(
        rules_dir / "TST-2200-SOP-Target.md", "TST", "2200", "Target"
    )
    _write_sop_with_cross_sop_loop(
        rules_dir / "TST-2100-SOP-Source.md",
        "TST",
        "2100",
        "Source",
        to_ref="TST-2200.2",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "step index 2" in result.output
    assert "does not reference an existing step" in result.output
    assert "{1, 3, 5}" in result.output


def test_validate_cross_sop_does_not_resolve_non_sop_target(tmp_path):
    """D2 only resolves cross-SOP refs against SOP-type documents; a PRP
    (or any non-SOP) sharing PREFIX-ACID must NOT count (PR #59 Codex P2)."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "TST-2200-PRP-Not-A-SOP.md",
        "TST",
        "2200",
        "PRP",
        "Not A SOP",
        status="Draft",
    )
    _write_sop_with_cross_sop_loop(
        rules_dir / "TST-2100-SOP-Source.md",
        "TST",
        "2100",
        "Source",
        to_ref="TST-2200.1",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "no such SOP in corpus" in result.output


def test_validate_cross_sop_ignores_indented_sub_items(tmp_path):
    """D3 must count only flush-left top-level steps, not indented sub-items
    or numbered lines inside indented blocks (PR #59 Codex P1 #2)."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Target SOP has 2 top-level steps (1, 2) plus indented numbered sub-
    # items (1, 2 under step 1). The old `_parse_steps_for_json` would have
    # accepted a ref to step "3" (counting sub-items), "4" etc. Ref to
    # step 3 here must be rejected.
    target_content = """# SOP-2200: Target With Sub Items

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

1. Top-level A
  1. Sub-step of A
  2. Another sub-step of A
2. Top-level B

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-04-19 | Initial | — |
"""
    (rules_dir / "TST-2200-SOP-Target.md").write_text(target_content)

    # Reference step 3 — does not exist at top level (only 1, 2 do;
    # sub-items numbered 1, 2 don't count).
    _write_sop_with_cross_sop_loop(
        rules_dir / "TST-2100-SOP-Source.md",
        "TST",
        "2100",
        "Source",
        to_ref="TST-2200.3",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "step index 3" in result.output
    assert "does not reference an existing step" in result.output
    # Diagnostic lists top-level indices only ({1, 2}), not sub-item ones.
    assert "{1, 2}" in result.output


def test_validate_cross_sop_accepts_target_with_legacy_heading(tmp_path):
    """D3 must use the same heading-selection logic as plan rendering. If
    the target SOP uses a legacy heading like '## Rule' or '## Concepts'
    (recognised by the planner), D3 must resolve the section via the
    shared `extract_steps_section()` helper rather than hard-coding the
    literal string 'Steps' (PR #59 Codex review P2 #2).

    Note: the *overall* `af validate` run still fails on a legacy-heading
    SOP because the per-type REQUIRED_SECTIONS check is stricter than the
    planner. This test only asserts D3's specific diagnostic ('has no
    Steps section' for the cross-ref) is NOT emitted when the target has
    a legacy heading. The overall exit code is still 1 for unrelated
    reasons, but that's pre-existing behaviour out of this PR's scope."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    target_content = """# SOP-2200: Legacy Heading SOP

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

## Rule

1. Rule one
2. Rule two

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-04-19 | Initial | — |
"""
    (rules_dir / "TST-2200-SOP-Target.md").write_text(target_content)

    _write_sop_with_cross_sop_loop(
        rules_dir / "TST-2100-SOP-Source.md",
        "TST",
        "2100",
        "Source",
        to_ref="TST-2200.1",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    # The key D3 assertion: the cross-ref target now resolves via the shared
    # heading helper, so D3's "has no Steps section" diagnostic must NOT
    # appear on the SOURCE SOP.
    assert "Workflow loops[0].to" not in result.output or (
        "has no Steps section" not in result.output
    )
    # The cross-ref-specific "no such SOP in corpus" / "out of range"
    # diagnostics must also not fire.
    assert "no such SOP in corpus" not in result.output
    assert "does not reference an existing step" not in result.output


def test_validate_cross_sop_ignores_fenced_code_step_numbers(tmp_path):
    """D3 must not count numbered lines inside fenced code blocks as valid
    steps (PR #59 Codex review P2 #4). Cross-SOP ref to a fence-only
    index must be rejected."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Target SOP has 2 real top-level steps (1, 2) plus fenced code
    # containing lines that LOOK like numbered items (3., 4.).
    target_content = """# SOP-2200: Target With Fenced Code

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

1. Real step one

```python
3. fake step in code
4. another fake step
```

2. Real step two

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-04-19 | Initial | — |
"""
    (rules_dir / "TST-2200-SOP-Target.md").write_text(target_content)

    # Ref to step 3 — only appears inside the fence, not a real step.
    _write_sop_with_cross_sop_loop(
        rules_dir / "TST-2100-SOP-Source.md",
        "TST",
        "2100",
        "Source",
        to_ref="TST-2200.3",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "step index 3" in result.output
    assert "does not reference an existing step" in result.output
    # Found set is {1, 2}, the fence lines don't contribute.
    assert "{1, 2}" in result.output


def test_validate_cross_sop_fence_delimiter_must_match(tmp_path):
    """D3 must track fence delimiters by type — a ``` fence is NOT closed
    by a literal ~~~ line inside it, and vice versa (PR #59 Codex review
    P2 #7). Before the fix, my simple `in_fence = not in_fence` toggle
    exited the fence prematurely on mismatched delimiters."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Target SOP: ```-fenced block contains a literal ~~~ line AND numbered
    # lines. Real top-level steps are {1, 2}. Lines "3." and "4." inside the
    # ```-fence must NOT be counted, even though a mismatched "~~~" appears
    # between them.
    target_content = """# SOP-2200: Mismatched Fence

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

1. Real step one

```python
3. fake step in code
~~~ not a closer
4. another fake step
```

2. Real step two

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-04-19 | Initial | — |
"""
    (rules_dir / "TST-2200-SOP-Target.md").write_text(target_content)

    # Ref to step 3 — inside the mismatched-fence block. Must still be
    # rejected (the ~~~ does not close the ``` fence).
    _write_sop_with_cross_sop_loop(
        rules_dir / "TST-2100-SOP-Source.md",
        "TST",
        "2100",
        "Source",
        to_ref="TST-2200.3",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "step index 3" in result.output
    # Found set is still {1, 2} — all fence contents ignored.
    assert "{1, 2}" in result.output


def test_validate_cross_sop_fence_length_must_match_or_exceed(tmp_path):
    """D3 must honor CommonMark fence-length rules: a fence opened with 4
    backticks is NOT closed by 3 backticks inside it (PR #59 Codex review
    P2 #8). Closer must be the same delimiter char AND have length >=
    opener length."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Target SOP: ````-fenced block (4 backticks) with a 3-backtick line
    # inside. Real steps are {1, 2}. "3. fake" between the 3-tick line
    # and the 4-tick closer must not count.
    target_content = """# SOP-2200: 4-Tick Fence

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

1. Real step one

````markdown
3. fake step inside the 4-tick fence
```
4. still inside fence (3-tick line is content)
````

2. Real step two

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-04-19 | Initial | — |
"""
    (rules_dir / "TST-2200-SOP-Target.md").write_text(target_content)

    _write_sop_with_cross_sop_loop(
        rules_dir / "TST-2100-SOP-Source.md",
        "TST",
        "2100",
        "Source",
        to_ref="TST-2200.3",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "step index 3" in result.output
    assert "{1, 2}" in result.output


# ── Unknown TYPE code warnings (CHG-2296) ──────────────────────────────────


def test_unknown_type_emits_warning_exit_0(tmp_path):
    """A structurally-valid doc with an unknown TYPE warns but passes (A1)."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "TST-9001-XYZ-Weird-Doc.md", "TST", "9001", "XYZ", "Weird Doc"
    )

    runner = CliRunner()
    # Scoped to the doc under test: bundled SOPs raise their own warnings.
    result = runner.invoke(cli, ["validate", "TST-9001", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "Unknown document type 'XYZ'" in result.output
    assert "SOP, PRP, CHG, ADR, REF, PLN, INC" in result.output
    assert "0 issues found" in result.output
    assert "1 warning" in result.output


def test_unknown_type_warns_once_and_still_skips_status_check(tmp_path):
    """One warning per doc; Status validation stays skipped for unknown
    types — no false Status issues (A2)."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "TST-9002-XYZ-Odd-Status.md",
        "TST",
        "9002",
        "XYZ",
        "Odd Status",
        status="Totally Made Up",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert result.output.count("Unknown document type 'XYZ'") == 1
    assert "Invalid Status" not in result.output


def test_unknown_type_warning_in_json_output(tmp_path):
    """JSON mode: warnings key populated for unknown type, empty for known;
    valid stays true (A3)."""
    import json as json_mod

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "TST-9003-XYZ-Weird-Doc.md", "TST", "9003", "XYZ", "Weird Doc"
    )
    _write_valid_document(
        rules_dir / "TST-9004-SOP-Normal-Doc.md", "TST", "9004", "SOP", "Normal Doc"
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path), "--json"])
    assert result.exit_code == 0
    payload = json_mod.loads(result.output)
    by_id = {r["doc_id"]: r for r in payload["results"]}
    weird = by_id["TST-9003"]
    assert weird["valid"] is True
    assert len(weird["warnings"]) == 1
    assert "Unknown document type 'XYZ'" in weird["warnings"][0]
    assert by_id["TST-9004"]["warnings"] == []


def test_no_warnings_keeps_summary_line_unchanged(tmp_path):
    """Zero-warning corpora print the summary exactly as before (A4)."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "TST-9005-SOP-Normal-Doc.md", "TST", "9005", "SOP", "Normal Doc"
    )

    runner = CliRunner()
    # Scoped to the doc under test: bundled SOPs raise their own warnings.
    result = runner.invoke(cli, ["validate", "TST-9005", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "warning" not in result.output.lower()


def test_doc_with_both_issues_and_warnings_single_heading(tmp_path):
    """A doc with an unknown TYPE and a structural issue prints ONE doc_id
    heading with '-' issue lines and '~' warning lines beneath it; exit 1
    driven by the issue; summary reports both counts (R1 panel convergent
    advisory: glm + deepseek + minimax)."""
    import json as json_mod

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    # Unknown type AND missing Change History (structural issue).
    (rules_dir / "TST-9006-XYZ-Broken-Doc.md").write_text(
        """# XYZ-9006: Broken Doc

**Applies to:** All projects
**Last updated:** 2026-06-11
**Last reviewed:** 2026-06-11
**Status:** Active

---

## What Is It?

Doc with unknown type and no Change History.
"""
    )

    runner = CliRunner()
    # Scoped to the doc under test: bundled SOPs raise their own warnings.
    result = runner.invoke(cli, ["validate", "TST-9006", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert result.output.count("TST-9006:") == 1
    assert "  - Missing Change History table" in result.output
    assert "  ~ Unknown document type 'XYZ'" in result.output
    assert "1 issues found, 1 warning." in result.output

    json_result = runner.invoke(cli, ["validate", "--root", str(tmp_path), "--json"])
    payload = json_mod.loads(json_result.output)
    entry = next(r for r in payload["results"] if r["doc_id"] == "TST-9006")
    assert entry["valid"] is False
    assert any("Change History" in e for e in entry["errors"])
    assert any("Unknown document type 'XYZ'" in w for w in entry["warnings"])


def _write_sop_doc(path, prefix, acid, extra_metadata=""):
    """Write a minimal valid SOP document, optionally with extra metadata lines."""
    content = f"""# SOP-{acid}: Test SOP

**Applies to:** All projects
**Last updated:** 2026-06-14
**Last reviewed:** 2026-06-14
**Status:** Active
{extra_metadata}---
## What Is It?

Test.

## Why

Test.

## When to Use

Test.

## When NOT to Use

Test.

## Steps

1. Test.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-06-14 | Initial | Test |
"""
    path.write_text(content)


def _parsed_sop_doc(extra_metadata=""):
    """Build parsed metadata for governance-field helper tests."""
    content = f"""# SOP-9000: Test SOP

**Applies to:** All projects
**Last updated:** 2026-06-14
**Last reviewed:** 2026-06-14
**Status:** Active
{extra_metadata}---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-06-14 | Initial | Test |
"""
    return parse_metadata(content)


def _governance_doc(prefix="FXA", acid="9000", source="prj"):
    """Build a minimal document object for governance-field helper tests."""
    return Document(
        prefix=prefix,
        acid=acid,
        type_code="SOP",
        title="Test",
        directory="",
        source=source,
    )


@pytest.mark.parametrize(
    "value",
    ["mandatory-bind", "optional-overlay", "inherit-only"],
)
def test_validate_disposition_valid_values(value):
    """Valid Disposition values should not produce issues on PKG COR docs."""
    parsed = _parsed_sop_doc(f"**Disposition:** {value}\n")
    doc = _governance_doc(prefix="COR", acid="2040", source="pkg")

    assert _validate_governance_fields(doc, parsed, {}) == []


def test_validate_disposition_invalid_value(tmp_path):
    """Invalid Disposition value should be reported as issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    _write_sop_doc(
        rules_dir / "SOP-9001-SOP-Test.md",
        "SOP",
        "9001",
        "**Disposition:** mandatory\n",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP-9001" in result.output
    assert "Invalid Disposition value" in result.output


def test_validate_disposition_rejects_prj_layer(tmp_path):
    """Disposition belongs only on PKG COR documents."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    _write_sop_doc(
        rules_dir / "SOP-9002-SOP-Test.md",
        "SOP",
        "9002",
        "**Disposition:** mandatory-bind\n",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP-9002" in result.output
    assert "Disposition field is only allowed on COR documents in the PKG layer" in (
        result.output
    )


def test_validate_instantiates_valid_target_disposition():
    """Instantiates accepts an existing mandatory-bind COR target."""
    parsed = _parsed_sop_doc("**Instantiates:** COR-1622\n")
    doc = _governance_doc()

    assert (
        _validate_governance_fields(
            doc,
            parsed,
            {"COR-1622": "mandatory-bind"},
        )
        == []
    )


def test_validate_instantiates_accepts_multiple_mandatory_bind_targets():
    """Instantiates accepts comma-separated mandatory-bind COR targets."""
    parsed = _parsed_sop_doc("**Instantiates:** COR-1622, COR-1623\n")
    doc = _governance_doc()

    assert (
        _validate_governance_fields(
            doc,
            parsed,
            {"COR-1622": "mandatory-bind", "COR-1623": "mandatory-bind"},
        )
        == []
    )


def test_validate_instantiates_invalid_format(tmp_path):
    """Invalid Instantiates format should be reported as issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    _write_sop_doc(
        rules_dir / "SOP-9003-SOP-Test.md",
        "SOP",
        "9003",
        "**Instantiates:** FXA-1622\n",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP-9003" in result.output
    assert "Invalid Instantiates value" in result.output


def test_validate_instantiates_rejects_missing_target():
    """Instantiates must point at an existing PKG COR document."""
    parsed = _parsed_sop_doc("**Instantiates:** COR-9999\n")
    doc = _governance_doc()

    issues = _validate_governance_fields(doc, parsed, {})

    assert issues == [
        "Instantiates target 'COR-9999' does not exist in PKG COR documents"
    ]


def test_validate_instantiates_rejects_target_without_disposition():
    """Instantiates target must declare Disposition."""
    parsed = _parsed_sop_doc("**Instantiates:** COR-1622\n")
    doc = _governance_doc()

    issues = _validate_governance_fields(doc, parsed, {"COR-1622": None})

    assert issues == ["Instantiates target 'COR-1622' has no Disposition value"]


def test_validate_instantiates_requires_mandatory_bind_target():
    """Instantiates only binds to mandatory-bind COR documents."""
    parsed = _parsed_sop_doc("**Instantiates:** COR-1622\n")
    doc = _governance_doc()

    issues = _validate_governance_fields(
        doc,
        parsed,
        {"COR-1622": "optional-overlay"},
    )

    assert issues == [
        "Instantiates target 'COR-1622' has Disposition "
        "'optional-overlay' (expected 'mandatory-bind')"
    ]


def test_validate_overlays_valid_target_disposition():
    """Overlays accepts an existing optional-overlay COR target."""
    parsed = _parsed_sop_doc("**Overlays:** COR-1622\n")
    doc = _governance_doc()

    assert (
        _validate_governance_fields(
            doc,
            parsed,
            {"COR-1622": "optional-overlay"},
        )
        == []
    )


def test_validate_overlays_accepts_multiple_optional_overlay_targets():
    """Overlays accepts comma-separated optional-overlay COR targets."""
    parsed = _parsed_sop_doc("**Overlays:** COR-1617, COR-1618\n")
    doc = _governance_doc()

    assert (
        _validate_governance_fields(
            doc,
            parsed,
            {"COR-1617": "optional-overlay", "COR-1618": "optional-overlay"},
        )
        == []
    )


def test_validate_overlays_multiple_rejects_wrong_target_disposition():
    """Every Overlays target must be optional-overlay, even in a list."""
    parsed = _parsed_sop_doc("**Overlays:** COR-1617, COR-1622\n")
    doc = _governance_doc()

    issues = _validate_governance_fields(
        doc,
        parsed,
        {"COR-1617": "optional-overlay", "COR-1622": "mandatory-bind"},
    )

    assert issues == [
        "Overlays target 'COR-1622' has Disposition "
        "'mandatory-bind' (expected 'optional-overlay')"
    ]


def test_validate_overlays_requires_optional_overlay_target():
    """Overlays only binds to optional-overlay COR documents."""
    parsed = _parsed_sop_doc("**Overlays:** COR-1622\n")
    doc = _governance_doc()

    issues = _validate_governance_fields(
        doc,
        parsed,
        {"COR-1622": "mandatory-bind"},
    )

    assert issues == [
        "Overlays target 'COR-1622' has Disposition "
        "'mandatory-bind' (expected 'optional-overlay')"
    ]


def test_validate_overlays_invalid_format(tmp_path):
    """Invalid Overlays format should be reported as issue."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    _write_sop_doc(
        rules_dir / "SOP-9004-SOP-Test.md",
        "SOP",
        "9004",
        "**Overlays:** COR-123\n",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "SOP-9004" in result.output
    assert "Invalid Overlays value" in result.output


def test_validate_doc_without_governance_fields_still_valid(tmp_path):
    """Existing docs without Disposition/Instantiates/Overlays should pass."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    _write_sop_doc(rules_dir / "SOP-9005-SOP-Test.md", "SOP", "9005")

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "0 issues found" in result.output


# ---------------------------------------------------------------------------
# Single / multiple document selection (parity with `af fmt`/`af export`)
# ---------------------------------------------------------------------------


def test_validate_single_valid_doc_reports_only_that_doc(tmp_path):
    """`af validate <ID>` validates only the named document.

    Two valid docs exist; validating one must report 1 document checked
    and not surface the other.
    """
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "SOP-1000-SOP-One.md", "SOP", "1000", "SOP", "One"
    )
    _write_valid_document(
        rules_dir / "SOP-2000-SOP-Two.md", "SOP", "2000", "SOP", "Two"
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "SOP-1000", "--root", str(tmp_path)])

    assert result.exit_code == 0
    assert "1 documents checked" in result.output
    assert "0 issues found" in result.output
    # The other document is not part of this run.
    assert "SOP-2000" not in result.output


def test_validate_single_doc_reports_its_issues(tmp_path):
    """`af validate <ID>` surfaces that document's issues and exits 1.

    One healthy doc, one broken doc (missing Last reviewed). Validating
    the broken one must report its issue; the healthy one must be absent.
    """
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "SOP-1000-SOP-Healthy.md", "SOP", "1000", "SOP", "Healthy"
    )
    (rules_dir / "SOP-2000-SOP-Broken.md").write_text(
        """# SOP-2000: Broken

**Applies to:** All projects
**Last updated:** 2026-03-14
**Status:** Active

---

## What Is It?

Missing Last reviewed.

## Why
x
## When to Use
x
## When NOT to Use
x
## Steps

1. x

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial | Frank |
"""
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "SOP-2000", "--root", str(tmp_path)])

    assert result.exit_code == 1
    assert "SOP-2000" in result.output
    assert "Last reviewed" in result.output
    # The healthy document is not part of this run.
    assert "SOP-1000" not in result.output


def test_validate_multiple_docs_validates_each(tmp_path):
    """`af validate A B` validates exactly A and B."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "SOP-1000-SOP-One.md", "SOP", "1000", "SOP", "One"
    )
    _write_valid_document(
        rules_dir / "SOP-2000-SOP-Two.md", "SOP", "2000", "SOP", "Two"
    )
    _write_valid_document(
        rules_dir / "SOP-3000-SOP-Three.md", "SOP", "3000", "SOP", "Three"
    )

    runner = CliRunner()
    result = runner.invoke(
        cli, ["validate", "SOP-1000", "SOP-2000", "--root", str(tmp_path)]
    )

    assert result.exit_code == 0
    assert "2 documents checked" in result.output
    assert "SOP-3000" not in result.output


def test_validate_single_doc_by_acid_only(tmp_path):
    """`af validate <ACID>` resolves by ACID alone, like `af read`/`af fmt`.

    Uses ACID 9000 (no bundled COR-NNNN collides with it) so ACID-only
    resolution is unambiguous across all three layers.
    """
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "SOP-9000-SOP-One.md", "SOP", "9000", "SOP", "One"
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "9000", "--root", str(tmp_path)])

    assert result.exit_code == 0
    assert "1 documents checked" in result.output


def test_validate_unknown_doc_id_errors(tmp_path):
    """`af validate <unknown>` reports the missing document and exits non-zero.

    This is a document-resolution error, NOT a Click usage error: the ID
    is accepted as an argument and then fails to resolve. So the output
    must NOT be the Click "Got unexpected extra argument" usage message.
    """
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "SOP-1000-SOP-One.md", "SOP", "1000", "SOP", "One"
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "SOP-9999", "--root", str(tmp_path)])

    assert result.exit_code != 0
    # Must mention the identifier the operator asked for.
    assert "SOP-9999" in result.output
    # Must NOT be a Click usage error (that would mean the arg was rejected
    # at the CLI surface, not resolved against the corpus).
    assert "unexpected extra argument" not in result.output


def test_validate_single_doc_json_output(tmp_path):
    """`af validate <ID> --json` returns results for only that document."""
    import json as json_mod

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "SOP-1000-SOP-One.md", "SOP", "1000", "SOP", "One"
    )
    _write_valid_document(
        rules_dir / "SOP-2000-SOP-Two.md", "SOP", "2000", "SOP", "Two"
    )

    runner = CliRunner()
    result = runner.invoke(
        cli, ["validate", "SOP-1000", "--root", str(tmp_path), "--json"]
    )

    assert result.exit_code == 0
    payload = json_mod.loads(result.output)
    doc_ids = [r["doc_id"] for r in payload["results"]]
    assert doc_ids == ["SOP-1000"]


# ── FXA-2314: validate inherits projects.json redirect via scan_documents ─────


def test_validate_mapped_context_scans_subproject_docs(tmp_path):
    """af validate in a mapped context validates the subproject (PRJ) docs."""
    from pathlib import Path

    alfred = Path.home() / ".alfred"
    alfred.mkdir(parents=True, exist_ok=True)

    ext_repo = tmp_path / "ext_repo"
    ext_repo.mkdir()

    nrv_dir = alfred / "NRV"
    nrv_dir.mkdir(exist_ok=True)
    _write_valid_document(
        nrv_dir / "NRV-2500-SOP-Workflow-Routing-PRJ.md",
        "NRV",
        "2500",
        "SOP",
        "Workflow Routing PRJ",
    )

    (alfred / "projects.json").write_text(
        json.dumps({"projects": {str(ext_repo.resolve()): "NRV"}}),
        encoding="utf-8",
    )

    runner = CliRunner()
    result = runner.invoke(
        cli, ["validate", "--root", str(ext_repo)], catch_exceptions=False
    )
    assert result.exit_code == 0, result.output
    assert "0 issues found" in result.output, (
        "af validate must scan the subproject docs via projects.json redirect "
        "and find NRV-2500 valid"
    )


# ── FXA-2315: Controlled tag vocabulary checks ────────────────────────────


def test_validate_in_vocab_tags_no_out_of_vocab_warning(tmp_path):
    """Doc with in-vocabulary Tags produces no out-of-vocab warning."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(
        rules_dir / "SOP-7001-SOP-Tagged.md",
        "SOP",
        "7001",
        "**Tags:** routing, plan\n",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "out-of-vocabulary" not in result.output


def test_validate_out_of_vocab_tag_emits_warning_exit_0(tmp_path):
    """Default (summary) mode emits one aggregate line, not per-tag detail; exit 0."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(
        rules_dir / "SOP-7002-SOP-BadTag.md",
        "SOP",
        "7002",
        "**Tags:** bogus-tag\n",
    )
    runner = CliRunner()
    # Scoped to the doc under test: bundled SOPs raise their own warnings.
    result = runner.invoke(cli, ["validate", "SOP-7002", "--root", str(tmp_path)])
    assert result.exit_code == 0
    # Summary line present, wording neutral (no repo-specific SOP pointer).
    assert "1 out-of-vocabulary tag instance" in result.output
    assert "FXA-2315" not in result.output
    assert "1 warning" in result.output
    # Per-tag detail NOT printed in default (summary) mode.
    assert "out-of-vocabulary tag 'bogus-tag'" not in result.output


def test_validate_strict_tags_sop_without_tags_emits_warning(tmp_path):
    """--warn-untagged-sops: SOP missing Tags field emits a warning."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(rules_dir / "SOP-7003-SOP-NoTags.md", "SOP", "7003")
    runner = CliRunner()
    # Scoped to the doc under test: bundled SOPs raise their own warnings.
    result = runner.invoke(
        cli,
        ["validate", "SOP-7003", "--warn-untagged-sops", "--root", str(tmp_path)],
    )
    assert result.exit_code == 0
    assert "SOP has no Tags field" in result.output
    assert "1 warning" in result.output


def test_validate_no_strict_tags_sop_without_tags_no_warning(tmp_path):
    """Without --strict-tags, SOP missing Tags field produces no warning."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(rules_dir / "SOP-7004-SOP-NoTags.md", "SOP", "7004")
    runner = CliRunner()
    # Scoped to the doc under test: bundled SOPs raise their own warnings.
    result = runner.invoke(cli, ["validate", "SOP-7004", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "no Tags" not in result.output
    assert "warning" not in result.output.lower()


def test_validate_strict_tags_non_sop_without_tags_no_warning(tmp_path):
    """--warn-untagged-sops does not warn on non-SOP docs missing Tags."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "PRP-7005-PRP-NoTags.md",
        "PRP",
        "7005",
        "PRP",
        "No Tags",
        status="Draft",
    )
    runner = CliRunner()
    # Scoped to the doc under test: bundled SOPs raise their own warnings.
    result = runner.invoke(
        cli,
        ["validate", "PRP-7005", "--warn-untagged-sops", "--root", str(tmp_path)],
    )
    assert result.exit_code == 0
    assert "no Tags" not in result.output
    assert "warning" not in result.output.lower()


def test_validate_mixed_case_in_vocab_tag_accepted(tmp_path):
    """Mixed-case in-vocab tags (e.g. 'Routing, Plan') produce no out-of-vocab warning."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(
        rules_dir / "SOP-7010-SOP-MixedCase.md",
        "SOP",
        "7010",
        "**Tags:** Routing, Plan\n",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "out-of-vocabulary" not in result.output


def test_validate_multiple_out_of_vocab_tags_summary_count(tmp_path):
    """Summary line reports correct N instances across M docs."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    # Two docs, each with one distinct out-of-vocab tag.
    _write_sop_doc(
        rules_dir / "SOP-7011-SOP-BadTag1.md",
        "SOP",
        "7011",
        "**Tags:** bogus-one\n",
    )
    _write_sop_doc(
        rules_dir / "SOP-7012-SOP-BadTag2.md",
        "SOP",
        "7012",
        "**Tags:** bogus-two\n",
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert "2 out-of-vocabulary tag instances across 2 documents" in result.output
    assert "FXA-2315" not in result.output
    # Per-tag detail suppressed in summary mode.
    assert "bogus-one" not in result.output
    assert "bogus-two" not in result.output


def test_validate_tag_warnings_off(tmp_path):
    """--tag-warnings=off silences all out-of-vocab output."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(
        rules_dir / "SOP-7013-SOP-BadTag.md",
        "SOP",
        "7013",
        "**Tags:** bogus-tag\n",
    )
    runner = CliRunner()
    # Scoped to the doc under test: bundled SOPs raise their own warnings.
    result = runner.invoke(
        cli, ["validate", "SOP-7013", "--tag-warnings=off", "--root", str(tmp_path)]
    )
    assert result.exit_code == 0
    assert "out-of-vocabulary" not in result.output
    assert "warning" not in result.output.lower()


def test_validate_tag_warnings_detail(tmp_path):
    """--tag-warnings=detail emits one warning per out-of-vocab tag per doc."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(
        rules_dir / "SOP-7014-SOP-BadTag.md",
        "SOP",
        "7014",
        "**Tags:** bogus-tag\n",
    )
    runner = CliRunner()
    # Scoped to the doc under test: bundled SOPs raise their own warnings.
    result = runner.invoke(
        cli,
        ["validate", "SOP-7014", "--tag-warnings=detail", "--root", str(tmp_path)],
    )
    assert result.exit_code == 0
    # Per-tag detail present in detail mode.
    assert "out-of-vocabulary tag 'bogus-tag'" in result.output
    assert "FXA-2315" not in result.output
    assert "1 warning" in result.output


def test_validate_warn_untagged_sops_sop_with_tags_no_warning(tmp_path):
    """--warn-untagged-sops + a SOP that HAS tags → no untagged warning."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(
        rules_dir / "SOP-7015-SOP-Tagged.md",
        "SOP",
        "7015",
        "**Tags:** routing\n",
    )
    runner = CliRunner()
    # Scoped to the doc under test: bundled SOPs raise their own warnings.
    result = runner.invoke(
        cli, ["validate", "SOP-7015", "--warn-untagged-sops", "--root", str(tmp_path)]
    )
    assert result.exit_code == 0
    assert "no Tags" not in result.output
    assert "warning" not in result.output.lower()


def test_validate_json_out_of_vocab_warnings_shape(tmp_path):
    """--tag-warnings=detail --json: out-of-vocab warnings appear in per-doc warnings list."""
    import json as json_mod

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(
        rules_dir / "SOP-7016-SOP-BadTag.md",
        "SOP",
        "7016",
        "**Tags:** bogus-tag\n",
    )
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["validate", "--tag-warnings=detail", "--root", str(tmp_path), "--json"],
    )
    assert result.exit_code == 0
    payload = json_mod.loads(result.output)
    by_id = {r["doc_id"]: r for r in payload["results"]}
    entry = by_id["SOP-7016"]
    assert entry["valid"] is True
    assert any("bogus-tag" in w for w in entry["warnings"])


def test_validate_duplicate_out_of_vocab_deduped(tmp_path):
    """Tags: bogus, bogus → only one out-of-vocab instance counted/emitted.

    Note: duplicate Tags are also a structural issue (exit code 1), but this
    test focuses on the out-of-vocab deduplication — the warning for 'bogus'
    must appear exactly once, not twice.
    """
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(
        rules_dir / "SOP-7017-SOP-DupBadTag.md",
        "SOP",
        "7017",
        "**Tags:** bogus, bogus\n",
    )
    runner = CliRunner()
    # Duplicate tags is a structural ISSUE (exit code 1), but the out-of-vocab
    # warning for 'bogus' must appear only once (deduped).
    result = runner.invoke(
        cli, ["validate", "--tag-warnings=detail", "--root", str(tmp_path)]
    )
    assert result.exit_code == 1  # structural issue: duplicate tags
    assert result.output.count("out-of-vocabulary tag 'bogus'") == 1

    # In summary mode, dedup means 1 instance counted (not 2).
    result2 = runner.invoke(cli, ["validate", "--root", str(tmp_path)])
    assert result2.exit_code == 1  # structural issue: duplicate tags
    assert "1 out-of-vocabulary tag instance" in result2.output


def test_validate_fallback_scan_respects_mapped_layer_in_error_path(tmp_path):
    """FXA-2314 P2 (RED): _scan_all_layers fallback must classify subproject
    docs as 'prj', not 'usr', and exclude the registered subdir from USR.

    Bug: when scan_documents raises LayerValidationError, _load_corpus_and_targets
    falls back to _scan_all_layers, which scans ~/.alfred/ recursively as 'usr'
    (no exclude_subdirs) and uses root/rules/ as 'prj' (ignores mapping).
    So NRV docs come back with source='usr' instead of source='prj'.

    Setup:
    - ~/.alfred/projects.json maps ext_repo → "NRV"
    - ~/.alfred/NRV/NRV-2500-SOP-*.md: valid subproject doc
    - ALF-9901 duplicate in ~/.alfred/ (usr) AND ~/.alfred/NRV/ (prj) forces
      scan_documents to raise LayerValidationError, exercising the fallback.

    Target behavior (post-fix): NRV-2500 has source='prj'; no NRV doc has
    source='usr'.  Currently FAILS because _scan_all_layers is not mapping-aware.
    """
    from pathlib import Path
    from fx_alfred.commands.validate_cmd import _load_corpus_and_targets
    from fx_alfred.core.scanner import scan_documents, LayerValidationError

    alfred = Path.home() / ".alfred"
    alfred.mkdir(parents=True, exist_ok=True)

    ext_repo = tmp_path / "ext_repo"
    ext_repo.mkdir()

    # Subproject dir with a valid NRV doc (the one that must come back as 'prj').
    nrv_dir = alfred / "NRV"
    nrv_dir.mkdir(exist_ok=True)
    _write_valid_document(
        nrv_dir / "NRV-2500-SOP-Workflow-Routing-PRJ.md",
        "NRV",
        "2500",
        "SOP",
        "Workflow Routing PRJ",
    )

    # Register ext_repo → "NRV" in projects.json.
    (alfred / "projects.json").write_text(
        json.dumps({"projects": {str(ext_repo.resolve()): "NRV"}}),
        encoding="utf-8",
    )

    # Introduce ALF-9901 in both USR top-level and the NRV subproject dir.
    # scan_documents sees it in usr AND prj → LayerValidationError (duplicate).
    _write_valid_document(
        alfred / "ALF-9901-SOP-DupDoc.md", "ALF", "9901", "SOP", "DupDoc"
    )
    _write_valid_document(
        nrv_dir / "ALF-9901-SOP-DupDoc-NRV.md", "ALF", "9901", "SOP", "DupDoc NRV"
    )

    # Verify the trigger fires: scan_documents must raise so the fallback is reached.
    with pytest.raises(LayerValidationError, match="Duplicate ALF-9901"):
        scan_documents(ext_repo)

    # Exercise the exact code path af validate uses.
    all_docs, _, _, _ = _load_corpus_and_targets(ext_repo, ())

    # TARGET BEHAVIOR (currently FAILS — _scan_all_layers returns source='usr'):
    # The NRV-2500 subproject doc must be classified as 'prj'.
    nrv_docs = [d for d in all_docs if d.prefix == "NRV" and d.acid == "2500"]
    assert len(nrv_docs) == 1
    assert nrv_docs[0].source == "prj", (
        f"NRV-2500 must be 'prj' (subproject layer) in the fallback scan, "
        f"but _scan_all_layers returned source={nrv_docs[0].source!r}"
    )

    # The registered NRV subdir must be excluded from the USR scan.
    usr_nrv = [d for d in all_docs if d.prefix == "NRV" and d.source == "usr"]
    assert usr_nrv == [], (
        f"No NRV doc should appear as 'usr' when NRV is a registered subproject, "
        f"but found: {usr_nrv}"
    )


# ── FXA-2315/feat-256: malformed preferences regression (perf-hoist fix) ──


def test_validate_malformed_prefs_tag_warnings_default_click_exception(tmp_path):
    """Malformed custom_tags (string, not list) with default --tag-warnings (summary)
    must produce a clean ClickException message and non-zero exit — NOT an uncaught
    PreferencesError traceback.
    """
    from pathlib import Path
    from fx_alfred.core.preferences import PreferencesError

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(rules_dir / "SOP-8001-SOP-PrefsTest.md", "SOP", "8001")

    # Write a malformed preferences.yaml: custom_tags must be a list, not a string.
    prefs_dir = Path.home() / ".alfred"
    prefs_dir.mkdir(parents=True, exist_ok=True)
    (prefs_dir / "preferences.yaml").write_text("custom_tags: todo\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    # Click converts ClickException → SystemExit; a raw PreferencesError must never
    # escape to the caller (i.e., result.exception must not be a PreferencesError).
    assert not isinstance(result.exception, PreferencesError), (
        f"PreferencesError must be caught and converted to ClickException, "
        f"but got uncaught domain exception: {result.exception!r}"
    )
    # Must exit non-zero (ClickException triggers exit 1).
    assert result.exit_code != 0
    # Error message must mention the file path and that custom_tags must be a list.
    assert "preferences.yaml" in result.output
    assert "list" in result.output


def test_validate_malformed_prefs_tag_warnings_off_succeeds(tmp_path):
    """--tag-warnings=off with malformed custom_tags (string) must succeed (exit 0)
    because the vocab is never loaded when tag-warnings is off.
    This is the key regression assertion from the perf-hoist PR.
    """
    from pathlib import Path
    from fx_alfred.core.preferences import PreferencesError

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(rules_dir / "SOP-8002-SOP-PrefsTest.md", "SOP", "8002")

    # Same malformed preferences file.
    prefs_dir = Path.home() / ".alfred"
    prefs_dir.mkdir(parents=True, exist_ok=True)
    (prefs_dir / "preferences.yaml").write_text("custom_tags: todo\n", encoding="utf-8")

    runner = CliRunner()
    result = runner.invoke(
        cli, ["validate", "--tag-warnings=off", "--root", str(tmp_path)]
    )

    assert not isinstance(result.exception, PreferencesError), (
        f"No PreferencesError expected when tag-warnings=off (vocab not loaded), "
        f"but got: {result.exception!r}"
    )
    assert result.exit_code == 0, result.output


def test_validate_valid_custom_tags_list_accepted_as_vocab(tmp_path):
    """Valid custom_tags list in preferences lets a matching tag pass vocab check."""
    from pathlib import Path

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(
        rules_dir / "SOP-8003-SOP-PrefsTest.md",
        "SOP",
        "8003",
        "**Tags:** my-custom-tag\n",
    )

    prefs_dir = Path.home() / ".alfred"
    prefs_dir.mkdir(parents=True, exist_ok=True)
    (prefs_dir / "preferences.yaml").write_text(
        "custom_tags:\n- my-custom-tag\n", encoding="utf-8"
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    assert result.exit_code == 0, result.output
    assert "out-of-vocabulary" not in result.output


# ── FXA-266: duplicate PREFIX-ACID validation ────────────────────────────────
#
# Bug: _load_corpus_and_targets catches LayerValidationError and re-scans
# with validate_layers=False, so duplicates are silently swallowed.  Moreover,
# issues_by_doc is keyed by doc_id (PREFIX-ACID), so two same-ID files collide:
# one file's issues shadow the other's, printed line count disagrees with the
# summary, and JSON output produces only one entry for both files.
#
# Tests 1-3 cover same-layer duplicates (both in PRJ rules/).
# Test 4 covers cross-layer duplicates (PRJ + USR via ~/.alfred/).
# Guard (clean corpus → exit 0, no duplicates) is already covered by
# test_validate_valid_documents_exit_0 (two docs with distinct PREFIX-ACID).


def test_validate_duplicate_exits_nonzero_and_names_both_files(tmp_path):
    """Two docs sharing SOP-2100 in same layer → exit non-zero, duplicate issue
    names BOTH file paths (substring assertions on both filenames)."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    _write_valid_document(
        rules_dir / "SOP-2100-SOP-First-Doc.md",
        "SOP",
        "2100",
        "SOP",
        "First Doc",
    )
    _write_valid_document(
        rules_dir / "SOP-2100-SOP-Second-Doc.md",
        "SOP",
        "2100",
        "SOP",
        "Second Doc",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    assert result.exit_code != 0, (
        f"Expected non-zero exit for duplicate docs, "
        f"got {result.exit_code}\n{result.output}"
    )
    assert "SOP-2100" in result.output
    assert "duplicate" in result.output.lower()
    # Both filenames must appear (substring assertions)
    assert "SOP-2100-SOP-First-Doc.md" in result.output
    assert "SOP-2100-SOP-Second-Doc.md" in result.output


def test_validate_duplicate_issue_count_matches_printed_lines(tmp_path):
    """Duplicate docs where one has an extra issue: each file's issues
    attributed to its own path only; number of printed '- ' issue lines
    equals the summary count (parse 'N issues found')."""
    import re

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # First doc: valid SOP
    _write_valid_document(
        rules_dir / "SOP-2100-SOP-First-Doc.md",
        "SOP",
        "2100",
        "SOP",
        "First Doc",
    )

    # Second doc: same prefix+acid, BUT missing "Last reviewed" metadata
    content_missing = """# SOP-2100: Second Doc

**Applies to:** All projects
**Last updated:** 2026-03-14
**Status:** Active

---

## What Is It?

Missing Last reviewed.

## Why

Test.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "SOP-2100-SOP-Second-Doc.md").write_text(content_missing)

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    assert result.exit_code != 0

    # Each duplicate file gets a duplicate issue; the second file also has a
    # "Missing required metadata field: 'Last reviewed'" issue.
    # Total: 3 issue lines printed (2 duplicate + 1 missing-field).
    match = re.search(r"(\d+) issues found", result.output)
    assert match is not None, f"Summary line not found in:\n{result.output}"
    reported_count = int(match.group(1))

    issue_lines = [
        line for line in result.output.split("\n") if line.startswith("  - ")
    ]
    assert len(issue_lines) == reported_count, (
        f"Printed {len(issue_lines)} issue line(s) but summary says "
        f"{reported_count}\nOutput:\n{result.output}"
    )

    # The second doc's own issue is present (not shadowed by the first doc)
    assert "Missing required metadata field: 'Last reviewed'" in result.output

    # Both filenames appear somewhere in the output
    assert "SOP-2100-SOP-First-Doc.md" in result.output
    assert "SOP-2100-SOP-Second-Doc.md" in result.output


def test_validate_duplicate_json_has_path_field_and_distinct_entries(tmp_path):
    """JSON mode: duplicate docs produce distinct entries with a 'path' field
    disambiguating them."""
    import json

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    _write_valid_document(
        rules_dir / "SOP-2100-SOP-First-Doc.md",
        "SOP",
        "2100",
        "SOP",
        "First Doc",
    )
    _write_valid_document(
        rules_dir / "SOP-2100-SOP-Second-Doc.md",
        "SOP",
        "2100",
        "SOP",
        "Second Doc",
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path), "--json"])

    # Duplicate issues → exit non-zero
    assert result.exit_code != 0

    payload = json.loads(result.output)
    results = payload["results"]

    # Both duplicate-doc entries MUST be present (each with a "path" field,
    # distinct paths, and the duplicate issue in errors).  Do NOT constrain
    # the total result count — JSON now emits an entry for every scanned
    # document (including PKG layer), so the count depends on the corpus.
    first = next((r for r in results if "First-Doc" in r.get("path", "")), None)
    second = next((r for r in results if "Second-Doc" in r.get("path", "")), None)
    assert first is not None, (
        f"First-Doc entry missing from results (got {len(results)} entries)"
    )
    assert second is not None, (
        f"Second-Doc entry missing from results (got {len(results)} entries)"
    )

    # Each carries a "path" field (verified by the lookup above via .get("path")).
    assert "path" in first
    assert "path" in second

    # Paths must be distinct (different files).
    assert first["path"] != second["path"], (
        f"Both duplicate entries have same path: {first['path']}"
    )

    # Each entry's errors must include the duplicate issue.
    assert any("Duplicate SOP-2100" in e for e in first["errors"]), (
        f"First-Doc errors missing duplicate issue: {first['errors']}"
    )
    assert any("Duplicate SOP-2100" in e for e in second["errors"]), (
        f"Second-Doc errors missing duplicate issue: {second['errors']}"
    )


def test_validate_duplicate_issues_from_layer_errors_round_trip(tmp_path):
    """_duplicate_issues_from_layer_errors correctly parses the real scanner
    LayerValidationError message format.  A format change in scanner.py
    (~line 145) breaks THIS test loudly instead of silently dropping
    duplicate reporting.

    Covers two cases:
    1. Synthetic: construct a known error string matching the scanner's
       ``f"Duplicate {key} found in: {', '.join(sources)}"`` format and
       assert the parser produces the expected mapping.
    2. Parity: generate a REAL LayerValidationError by scanning a temp
       root with actual duplicate docs, then feed its .errors through the
       parser — result must be non-empty.
    """
    from fx_alfred.commands.validate_cmd import _duplicate_issues_from_layer_errors
    from fx_alfred.core.scanner import LayerValidationError, scan_documents

    # -- Case 1: synthetic, mirroring scanner.py ~line 145 format --
    errors = [
        "Duplicate TST-8898 found in: prj:TST-8898-SOP-A.md, prj:TST-8898-SOP-B.md"
    ]
    result = _duplicate_issues_from_layer_errors(errors)

    expected_issue = (
        "Duplicate TST-8898 found in: prj:TST-8898-SOP-A.md, prj:TST-8898-SOP-B.md"
    )
    assert len(result) == 2, f"Expected 2 source keys, got {len(result)}: {result}"
    assert result["prj:TST-8898-SOP-A.md"] == [expected_issue]
    assert result["prj:TST-8898-SOP-B.md"] == [expected_issue]

    # -- Case 2: parity — real LayerValidationError from scan_documents --
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(rules_dir / "TST-8899-SOP-A.md", "TST", "8899", "SOP", "A")
    _write_valid_document(rules_dir / "TST-8899-SOP-B.md", "TST", "8899", "SOP", "B")

    try:
        scan_documents(tmp_path)
        pytest.fail(
            "scan_documents should have raised LayerValidationError for "
            "duplicate TST-8899"
        )
    except LayerValidationError as exc:
        real_result = _duplicate_issues_from_layer_errors(exc.errors)
        assert len(real_result) > 0, (
            f"Real LayerValidationError.errors should produce non-empty "
            f"result; errors={exc.errors}"
        )
        # At least one source key should reference a TST-8899 doc.
        assert any("TST-8899" in k for k in real_result), (
            f"Real result keys should include TST-8899 source labels: "
            f"{list(real_result.keys())}"
        )


def test_validate_explicit_id_with_duplicates_ambiguous_error(tmp_path):
    """``af validate TST-2100`` with two TST-2100 docs raises
    AmbiguousDocumentError (via ClickException).  Pins the CURRENT
    observed behavior so future changes to explicit-ID duplicate handling
    are deliberate.

    Observed behavior (2026-07-04, FXA-266 branch):
    - Exit code 1 (ClickException propagated as SystemExit).
    - Error message: "Ambiguous ACID TST-2100. Multiple matches: TST-2100,
      TST-2100. Use PREFIX-ACID to be precise."
    - The duplicate docs share prefix+acid, so both matches display the
      same ID — the current AmbiguousDocumentError only renders PREFIX-ACID,
      not filenames.

    If this test breaks, the change to explicit-ID-vs-duplicates handling
    was intentional — update this docstring and the assertion below.
    """
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    _write_valid_document(rules_dir / "TST-2100-SOP-A.md", "TST", "2100", "SOP", "A")
    _write_valid_document(rules_dir / "TST-2100-SOP-B.md", "TST", "2100", "SOP", "B")

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "TST-2100", "--root", str(tmp_path)])

    # Pinning CURRENT observed behavior:
    assert result.exit_code != 0
    assert "Ambiguous" in result.output
    assert "TST-2100" in result.output
    assert "PREFIX-ACID" in result.output
    # Confirm it's the ClickException path, not a usage error.
    assert "unexpected extra argument" not in result.output


def test_validate_duplicate_cross_layer_reported(tmp_path):
    """Cross-layer duplicate (PRJ + USR with same PREFIX-ACID) → flagged as
    duplicate, exit non-zero.

    RED guard: currently _load_corpus_and_targets catches LayerValidationError,
    re-scans without validation, and the duplicate is never surfaced per-doc.
    This test pins the expected behaviour after the fix.
    """
    from pathlib import Path

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # PRJ layer doc
    _write_valid_document(
        rules_dir / "SOP-2669-SOP-PRJ-Doc.md",
        "SOP",
        "2669",
        "SOP",
        "PRJ Doc",
    )

    # USR layer doc — same prefix+acid, different filename
    alfred_dir = Path.home() / ".alfred"
    alfred_dir.mkdir(parents=True, exist_ok=True)
    usr_doc_path = alfred_dir / "SOP-2669-SOP-USR-Doc.md"

    try:
        _write_valid_document(
            usr_doc_path,
            "SOP",
            "2669",
            "SOP",
            "USR Doc",
        )

        runner = CliRunner()
        result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

        # Cross-layer duplicates must be reported
        assert result.exit_code != 0, (
            f"Expected non-zero exit for cross-layer duplicate, "
            f"got {result.exit_code}\n{result.output}"
        )
        assert "SOP-2669" in result.output
        assert "duplicate" in result.output.lower()

        # Both source:filename references should appear
        assert "PRJ-Doc" in result.output
        assert "USR-Doc" in result.output
    finally:
        if usr_doc_path.exists():
            usr_doc_path.unlink()


def test_validate_duplicate_recursive_usr_same_basename(tmp_path):
    """Recursive USR scan with same-basename docs in different subdirectories
    produces exactly one duplicate issue per colliding file.

    When two files share the same PREFIX-ACID AND the same basename (e.g.
    ``~/.alfred/sub1/TST-7700-SOP-Same-Name.md`` and
    ``~/.alfred/sub2/TST-7700-SOP-Same-Name.md``), the scanner emits a
    ``source:filename`` label that is identical for both.  The
    ``_duplicate_issues_from_layer_errors`` helper keys by that label and
    must not inflate the issue count (4 lines instead of 2).
    """
    import json as json_mod
    from pathlib import Path

    # A valid PRJ doc so tmp_path is a real project root.
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_valid_document(
        rules_dir / "TST-7701-SOP-PRJ-Doc.md",
        "TST",
        "7701",
        "SOP",
        "PRJ Doc",
    )

    alfred_dir = Path.home() / ".alfred"
    alfred_dir.mkdir(parents=True, exist_ok=True)

    sub1 = alfred_dir / "_test_dup_sub1"
    sub2 = alfred_dir / "_test_dup_sub2"
    sub1.mkdir(exist_ok=True)
    sub2.mkdir(exist_ok=True)

    doc1_path = sub1 / "TST-7700-SOP-Same-Name.md"
    doc2_path = sub2 / "TST-7700-SOP-Same-Name.md"

    try:
        _write_valid_document(doc1_path, "TST", "7700", "SOP", "Same Name One")
        _write_valid_document(doc2_path, "TST", "7700", "SOP", "Same Name Two")

        runner = CliRunner()
        result = runner.invoke(cli, ["validate", "--root", str(tmp_path), "--json"])

        assert result.exit_code != 0, (
            f"Expected non-zero exit for recursive-USR duplicate, "
            f"got {result.exit_code}\n{result.output}"
        )

        payload = json_mod.loads(result.output)
        results = payload["results"]

        # Find the two colliding entries by their distinct relative paths.
        entry_sub1 = next(
            (r for r in results if "_test_dup_sub1" in r.get("path", "")), None
        )
        entry_sub2 = next(
            (r for r in results if "_test_dup_sub2" in r.get("path", "")), None
        )
        assert entry_sub1 is not None, (
            f"Missing entry for _test_dup_sub1 in results: "
            f"{[r.get('path') for r in results]}"
        )
        assert entry_sub2 is not None, (
            f"Missing entry for _test_dup_sub2 in results: "
            f"{[r.get('path') for r in results]}"
        )

        # Each colliding file must carry EXACTLY ONE duplicate issue.
        dup_errors_1 = [e for e in entry_sub1["errors"] if "Duplicate" in e]
        dup_errors_2 = [e for e in entry_sub2["errors"] if "Duplicate" in e]

        assert len(dup_errors_1) == 1, (
            f"Expected 1 duplicate error for _test_dup_sub1 doc, "
            f"got {len(dup_errors_1)}: {dup_errors_1}"
        )
        assert len(dup_errors_2) == 1, (
            f"Expected 1 duplicate error for _test_dup_sub2 doc, "
            f"got {len(dup_errors_2)}: {dup_errors_2}"
        )

        # Total duplicate-issue count across ALL results must be exactly 2.
        total_dup = sum(
            len([e for e in r.get("errors", []) if "Duplicate" in e]) for r in results
        )
        assert total_dup == 2, (
            f"Expected 2 total duplicate issues across all entries, got {total_dup}"
        )
    finally:
        for p in (doc1_path, doc2_path):
            if p.exists():
                p.unlink()
        for d in (sub1, sub2):
            if d.exists():
                d.rmdir()


def test_validate_duplicate_comma_in_filename_preserves_labels(tmp_path):
    """Two colliding docs where one filename contains a comma: each file receives
    exactly one duplicate issue with both complete filenames intact.  The comma
    inside the filename must not cause the source-label join/split round-trip to
    truncate the label at the comma."""
    import json as json_mod

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # Doc 1: filename contains a comma (slugify leaves commas in filenames)
    doc1_path = rules_dir / "TST-7600-SOP-Foo,-Bar.md"
    _write_valid_document(doc1_path, "TST", "7600", "SOP", "Foo, Bar")

    # Doc 2: plain filename, same PREFIX-ACID
    doc2_path = rules_dir / "TST-7600-SOP-Other.md"
    _write_valid_document(doc2_path, "TST", "7600", "SOP", "Other")

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path), "--json"])

    assert result.exit_code != 0, (
        f"Expected non-zero exit for duplicate docs, "
        f"got {result.exit_code}\n{result.output}"
    )

    payload = json_mod.loads(result.output)
    results = payload["results"]

    # Find the two colliding entries by their distinct paths
    entry_foobar = next((r for r in results if "Foo,-Bar" in r.get("path", "")), None)
    entry_other = next((r for r in results if "Other" in r.get("path", "")), None)
    assert entry_foobar is not None, (
        f"Missing entry for Foo,-Bar doc in results: {[r.get('path') for r in results]}"
    )
    assert entry_other is not None, (
        f"Missing entry for Other doc in results: {[r.get('path') for r in results]}"
    )

    # Each colliding file must carry EXACTLY ONE duplicate issue.
    dup_foobar = [e for e in entry_foobar["errors"] if "Duplicate" in e]
    dup_other = [e for e in entry_other["errors"] if "Duplicate" in e]

    assert len(dup_foobar) == 1, (
        f"Expected 1 duplicate error for Foo,-Bar doc, "
        f"got {len(dup_foobar)}: {dup_foobar}"
    )
    assert len(dup_other) == 1, (
        f"Expected 1 duplicate error for Other doc, got {len(dup_other)}: {dup_other}"
    )

    # The duplicate issue text must contain BOTH complete filenames intact.
    # The comma inside the filename must not be treated as a separator.
    issue_text = dup_foobar[0]
    assert "Foo,-Bar" in issue_text, (
        f"Comma-containing filename truncated in issue text: {issue_text!r}"
    )
    assert "Other" in issue_text, (
        f"Other filename missing from issue text: {issue_text!r}"
    )


def test_validate_duplicate_docs_distinguishable_headings_text_mode(tmp_path):
    """When two documents collide on the same PREFIX-ACID and exactly one has
    an extra validation issue, text-mode section headings include the filename
    so each document's issues are attributable to the correct file.  The extra
    issue appears under the heading that names the offending file, not the
    clean one."""
    import re

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()

    # First doc: valid SOP (all required sections present)
    _write_valid_document(
        rules_dir / "TST-2100-SOP-First-Doc.md",
        "TST",
        "2100",
        "SOP",
        "First Doc",
    )

    # Second doc: same PREFIX-ACID but missing ## Why section
    second_content = """# SOP-2100: Second Doc

**Applies to:** All projects
**Last updated:** 2026-03-14
**Last reviewed:** 2026-03-14
**Status:** Active

---

## What Is It?

This document is missing the Why section.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two.

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-03-14 | Initial version | Frank |
"""
    (rules_dir / "TST-2100-SOP-Second-Doc.md").write_text(second_content)

    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--root", str(tmp_path)])

    assert result.exit_code != 0

    # Each heading must include its own filename — distinguishable when
    # two docs share the same TST-2100 doc_id.
    assert "TST-2100 (TST-2100-SOP-First-Doc.md):" in result.output
    assert "TST-2100 (TST-2100-SOP-Second-Doc.md):" in result.output

    # The missing-section issue must appear under the second doc's heading
    # (the broken file), not under the first doc's clean section.
    section_pattern = re.compile(
        r"TST-2100 \(TST-2100-SOP-Second-Doc\.md\):\n"
        r"(.*?)"
        r"(?=\n[A-Z]{3}-\d{4}|\n\d+ documents checked|\Z)",
        re.DOTALL,
    )
    section_match = section_pattern.search(result.output)
    assert section_match is not None, (
        f"Second-Doc heading section not found in output:\n{result.output}"
    )
    assert "SOP missing required section: '## Why'" in section_match.group(1), (
        f"Missing-section error not under Second-Doc heading:\n{result.output}"
    )


# -- Plan-ability warnings: SOP that yields no checklist steps ----------------
#
# `af plan` builds checklists from numbered `## Steps` lines. An SOP without
# them produces an empty plan, so `af validate` warns (never errors) using the
# same classifier the planner uses. These tests validate an explicit doc ID so
# the summary line reflects only the document under test — bundled SOPs raise
# their own plan-ability warnings.


_NO_SECTION_WARNING = (
    "SOP has no parser-visible Steps section — `af plan` yields an empty checklist"
)
_NO_NUMBERED_WARNING = (
    "SOP has a Steps section with no numbered steps — "
    "`af plan` yields an empty checklist"
)

_FULL_BODY = """## What Is It?

A complete SOP.

## Why

This explains why.

## When to Use

Use when needed.

## When NOT to Use

Do not use when not needed.

## Steps

1. Step one.
2. Step two."""


def _prose_body(steps: str) -> str:
    """_FULL_BODY with its numbered steps replaced by *steps*."""
    head, _, _tail = _FULL_BODY.partition("## Steps")
    return f"{head}## Steps\n\n{steps}"


def test_validate_warns_when_steps_section_has_no_numbered_steps(tmp_path):
    """Prose-only ## Steps: no issue, one warning, exit code stays 0."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_body(
        rules_dir / "SOP-1000-SOP-Prose.md",
        "1000",
        _prose_body("TODO: fill in the numbered steps."),
    )

    result = CliRunner().invoke(cli, ["validate", "SOP-1000", "--root", str(tmp_path)])

    assert result.exit_code == 0
    assert _NO_NUMBERED_WARNING in result.output
    assert "0 issues found, 1 warning." in result.output


def test_validate_warns_when_steps_heading_is_not_parser_visible(tmp_path):
    """A ## Steps heading that only exists inside a fenced block does not count.

    The required-section regex sees the heading (so no error), but the fence
    aware planner does not — exactly the shape of a SOP that ships its Steps
    only inside a template.
    """
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_body(
        rules_dir / "SOP-1000-SOP-Fenced.md",
        "1000",
        _FULL_BODY.partition("## Steps")[0].rstrip()
        + "\n\n```markdown\n## Steps\n1. Step one.\n```",
    )

    result = CliRunner().invoke(cli, ["validate", "SOP-1000", "--root", str(tmp_path)])

    assert result.exit_code == 0
    assert _NO_SECTION_WARNING in result.output
    assert "SOP missing required section" not in result.output


def test_validate_missing_steps_section_reports_error_and_warning(tmp_path):
    """A PRJ/USR SOP without ## Steps keeps its error and gains the warning."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_body(
        rules_dir / "SOP-1000-SOP-No-Steps.md",
        "1000",
        _FULL_BODY.partition("## Steps")[0].rstrip(),
    )

    result = CliRunner().invoke(cli, ["validate", "SOP-1000", "--root", str(tmp_path)])

    assert result.exit_code == 1
    assert "SOP missing required section: '## Steps'" in result.output
    assert f"~ {_NO_SECTION_WARNING}" in result.output


def test_validate_sop_with_numbered_steps_has_no_planability_warning(tmp_path):
    """A plan-able SOP produces no warning."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_body(rules_dir / "SOP-1000-SOP-Complete.md", "1000", _FULL_BODY)

    result = CliRunner().invoke(cli, ["validate", "SOP-1000", "--root", str(tmp_path)])

    assert result.exit_code == 0
    assert "parser-visible" not in result.output
    assert "no numbered steps" not in result.output


def test_validate_deprecated_sop_without_steps_is_not_warned(tmp_path):
    """A Deprecated stub is intentionally thin: no plan-ability warning."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_body(
        rules_dir / "SOP-1000-SOP-Old.md",
        "1000",
        _FULL_BODY.partition("## Steps")[0].rstrip(),
        status="Deprecated",
    )

    result = CliRunner().invoke(cli, ["validate", "SOP-1000", "--root", str(tmp_path)])

    # The required-section error is unchanged; only the warning is suppressed.
    assert result.exit_code == 1
    assert "SOP missing required section: '## Steps'" in result.output
    assert "parser-visible" not in result.output


def test_validate_non_sop_documents_are_not_warned(tmp_path):
    """REF/PRP/... documents are never planned, so never warned."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    (rules_dir / "TST-2000-REF-No-Steps.md").write_text(
        "# REF-2000: No Steps\n\n"
        "**Applies to:** Test\n"
        "**Last updated:** 2026-03-14\n"
        "**Last reviewed:** 2026-03-14\n"
        "**Status:** Active\n\n---\n\n## What Is It?\n\nNo steps here.\n\n"
        "---\n\n## Change History\n\n"
        "| Date | Change | By |\n|------|--------|----|\n"
        "| 2026-03-14 | Initial version | Test |\n"
    )

    result = CliRunner().invoke(cli, ["validate", "TST-2000", "--root", str(tmp_path)])

    assert result.exit_code == 0
    assert "0 issues found." in result.output
    assert "parser-visible" not in result.output
    assert "no numbered steps" not in result.output


def test_validate_planability_warning_in_json(tmp_path):
    """--json carries the warning on the document, `valid` stays true."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_with_body(
        rules_dir / "SOP-1000-SOP-Prose.md",
        "1000",
        _prose_body("TODO: fill in the numbered steps."),
    )

    result = CliRunner().invoke(cli, ["validate", "--root", str(tmp_path), "--json"])

    assert result.exit_code == 0
    entry = next(
        r for r in json.loads(result.output)["results"] if r["doc_id"] == "SOP-1000"
    )
    assert entry["valid"] is True
    assert entry["warnings"] == [_NO_NUMBERED_WARNING]


def test_validate_bundled_stepless_sop_warns_but_exits_0(sample_project, monkeypatch):
    """Bundled SOPs are no longer silent: COR-1608 has no Steps section."""
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["validate", "COR-1608", "--json"])

    assert result.exit_code == 0
    entry = json.loads(result.output)["results"][0]
    assert entry["doc_id"] == "COR-1608"
    assert _NO_SECTION_WARNING in entry["warnings"]


def test_validate_bundled_deprecated_stub_is_not_warned(sample_project, monkeypatch):
    """COR-1607 is a Deprecated stub: it must not raise plan-ability warnings."""
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["validate", "COR-1607", "--json"])

    assert result.exit_code == 0
    entry = json.loads(result.output)["results"][0]
    assert entry["warnings"] == []


# -- Dangling references: cited ids that resolve to no document ---------------
#
# `Related`, `Depends on`, binding targets and free-text `PREFIX-ACID` mentions
# are checked against the corpus. Only references whose prefix the corpus holds
# are judged; an unknown prefix is an external reference. Warnings never change
# the exit code.


def _write_citing_doc(
    rules_dir, acid, extra_metadata="", body_tail="See COR-1103 for routing.\n"
):
    """Write a valid SOP that cites other documents in metadata and body."""
    content = f"""# SOP-{acid}: Citing SOP

**Applies to:** All projects
**Last updated:** 2026-06-14
**Last reviewed:** 2026-06-14
**Status:** Active
{extra_metadata}---
## What Is It?

Test.

## Why

Test.

## When to Use

Test.

## When NOT to Use

Test.

## Steps

1. Test.

{body_tail}
---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-06-14 | Initial | Test |
"""
    (rules_dir / f"SOP-{acid}-SOP-Citing-SOP.md").write_text(content)


def _rules(tmp_path):
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    return rules_dir


def _validate_doc(acid, *options, tmp_path):
    return CliRunner().invoke(
        cli, ["validate", f"SOP-{acid}", *options, "--root", str(tmp_path)]
    )


def test_validate_warns_on_dangling_body_reference(tmp_path):
    """A body mention of a known-prefix id that does not exist warns, exit 0."""
    _write_citing_doc(_rules(tmp_path), "8001", body_tail="Migrated per COR-6001.\n")

    result = _validate_doc("8001", tmp_path=tmp_path)

    assert result.exit_code == 0
    assert (
        "~ Dangling reference 'COR-6001': not found in the corpus (cited in body)"
        in result.output
    )
    assert "0 issues found, 1 warning." in result.output


def test_validate_warns_on_dangling_related_reference(tmp_path):
    """`Related:` is parsed; a missing target is reported with its field."""
    _write_citing_doc(_rules(tmp_path), "8002", "**Related:** COR-1103, COR-2102\n")

    result = _validate_doc("8002", tmp_path=tmp_path)

    assert result.exit_code == 0
    assert (
        "~ Dangling reference 'COR-2102': not found in the corpus (cited in Related)"
        in result.output
    )
    # The resolvable part of the same field is not reported.
    assert "COR-1103" not in result.output


def test_validate_dangling_reference_lists_every_source(tmp_path):
    """A reference cited in a field and in the body names both, once."""
    _write_citing_doc(
        _rules(tmp_path),
        "8003",
        "**Depends on:** COR-7000\n",
        body_tail="Blocked by COR-7000 until it exists.\n",
    )

    result = _validate_doc("8003", tmp_path=tmp_path)

    assert result.output.count("Dangling reference 'COR-7000'") == 1
    assert "cited in Depends on and body" in result.output


def test_validate_ignores_references_to_unknown_prefixes(tmp_path):
    """Other projects' and personal-layer ids are external, not dangling."""
    _write_citing_doc(
        _rules(tmp_path),
        "8004",
        "**Related:** BAB-1504, PRP-2230\n",
        body_tail="Worked example: KIW-0710; USR note ALF-2205.\n",
    )

    result = _validate_doc("8004", tmp_path=tmp_path)

    assert result.exit_code == 0
    assert "Dangling reference" not in result.output
    assert "0 issues found." in result.output


def test_validate_dangling_reference_in_json(tmp_path):
    _write_citing_doc(_rules(tmp_path), "8005", body_tail="Per COR-6001.\n")

    result = _validate_doc("8005", "--json", tmp_path=tmp_path)

    assert result.exit_code == 0
    entry = json.loads(result.output)["results"][0]
    assert entry["valid"] is True
    assert entry["warnings"] == [
        "Dangling reference 'COR-6001': not found in the corpus (cited in body)"
    ]


def test_validate_same_prefix_typo_is_dangling(tmp_path):
    """A mistyped id in the project's own prefix is caught (prefix is known)."""
    rules_dir = _rules(tmp_path)
    _write_citing_doc(rules_dir, "8006", "**Related:** SOP-8999\n")

    result = _validate_doc("8006", tmp_path=tmp_path)

    assert "Dangling reference 'SOP-8999'" in result.output


def test_validate_missing_binding_target_is_not_reported_twice(tmp_path):
    """A missing Instantiates/Overlays target keeps its governance error only."""
    _write_citing_doc(_rules(tmp_path), "8007", "**Overlays:** COR-9999\n")

    result = _validate_doc("8007", tmp_path=tmp_path)

    assert result.exit_code == 1
    assert "Overlays target 'COR-9999' does not exist in PKG COR documents" in (
        result.output
    )
    assert "Dangling reference" not in result.output


def test_validate_bundled_corpus_has_no_dangling_references(tmp_path):
    """The shipped bundle must pass its own dangling-reference check."""
    result = CliRunner().invoke(cli, ["validate", "--root", str(tmp_path), "--json"])

    assert result.exit_code == 0
    dangling = [
        warning
        for entry in json.loads(result.output)["results"]
        for warning in entry["warnings"]
        if warning.startswith("Dangling reference")
    ]
    assert dangling == []


def test_validate_help_and_warnings_cite_no_repo_specific_document(tmp_path):
    """Downstream repos do not carry FXA-* documents: never point at them."""
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    _write_sop_doc(
        rules_dir / "SOP-7017-SOP-BadTag.md",
        "SOP",
        "7017",
        "**Tags:** bogus-tag\n",
    )

    help_result = CliRunner().invoke(cli, ["validate", "--help"])
    detail_result = CliRunner().invoke(
        cli,
        ["validate", "SOP-7017", "--tag-warnings=detail", "--root", str(tmp_path)],
    )
    summary_result = CliRunner().invoke(
        cli, ["validate", "SOP-7017", "--root", str(tmp_path)]
    )

    # Warnings carry no repo-specific pointer; neither do the option
    # descriptions (the epilog's usage examples are out of scope).
    assert "FXA-" not in detail_result.output, detail_result.output
    assert "FXA-" not in summary_result.output, summary_result.output
    assert "(FXA-2315)" not in help_result.output
    # The actionable hint survives the rewording.
    assert "af tag vocab add bogus-tag" in detail_result.output
    assert "use --tag-warnings=detail for specifics" in summary_result.output


# -- Bundled section contract: PKG findings are warnings ----------------------
#
# A missing SOP section is an error for USR/PRJ authors, who fix it before
# shipping. The bundled PKG layer can only be fixed upstream, so the same
# findings are reported as warnings that never change the exit code. A
# Deprecated stub is thin by design and exempt.


def test_validate_warns_when_bundled_sop_lacks_a_required_section(
    sample_project, monkeypatch
):
    """COR-1608 ships none of the narrative sections: warned, still valid."""
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["validate", "COR-1608", "--json"])

    assert result.exit_code == 0
    entry = json.loads(result.output)["results"][0]
    assert entry["errors"] == []
    assert entry["valid"] is True
    for section in ("## Why", "## When to Use", "## When NOT to Use", "## Steps"):
        assert f"SOP missing required section: '{section}'" in entry["warnings"]


def test_validate_prints_bundled_section_gaps_as_tilde_lines(
    sample_project, monkeypatch
):
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["validate", "COR-1608"])

    assert result.exit_code == 0
    assert "~ SOP missing required section: '## Why'" in result.output
    assert "0 issues found" in result.output


def test_validate_bundled_section_gaps_never_fail_the_run(tmp_path):
    """Whatever the bundle is missing, it is never reported as an error."""
    result = CliRunner().invoke(cli, ["validate", "--root", str(tmp_path), "--json"])

    assert result.exit_code == 0
    section_errors = [
        message
        for entry in json.loads(result.output)["results"]
        for message in entry["errors"]
        if message.startswith("SOP missing required section")
    ]
    assert section_errors == []


def test_validate_deprecated_bundled_stub_is_exempt_from_the_section_contract(
    sample_project, monkeypatch
):
    """COR-1607 lacks four required sections and is Deprecated: no warning."""
    monkeypatch.chdir(sample_project)

    result = CliRunner().invoke(cli, ["validate", "COR-1607", "--json"])

    assert result.exit_code == 0
    entry = json.loads(result.output)["results"][0]
    assert entry["warnings"] == []
