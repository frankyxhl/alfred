"""Unit tests for core/references: reference extraction and dangling detection.

A *reference* is a ``PREFIX-ACID`` token found in a document's structured link
fields (``Related``, ``Depends on``, ``Instantiates``, ``Overlays``) or as free
text in its body. It is *dangling* when its prefix is known to the corpus but
no document with that id exists — the safety net for retiring documents.
"""

from __future__ import annotations

import pytest

from fx_alfred.core.parser import parse_metadata
from fx_alfred.core.references import (
    dangling_references,
    extract_reference_ids,
)

pytestmark = pytest.mark.unit


# ── extract_reference_ids ────────────────────────────────────────────────────


def test_extracts_plain_comma_separated_ids():
    assert extract_reference_ids("COR-1607 (deprecated), COR-1614, COR-1616") == [
        "COR-1607",
        "COR-1614",
        "COR-1616",
    ]


def test_expands_slash_compressed_siblings():
    text = "COR-1600/1601 (Review Loops), COR-1608 / 1609 / 1610 (Scoring)"
    assert extract_reference_ids(text) == [
        "COR-1600",
        "COR-1601",
        "COR-1608",
        "COR-1609",
        "COR-1610",
    ]


def test_tolerates_type_suffix_and_filename_forms():
    text = (
        "FXA-2100-SOP (Leader Mediated Development), COR-1204-REF, "
        "rules/COR-2102-REF-Skill-Release-To-PyPI.md"
    )
    assert extract_reference_ids(text) == ["FXA-2100", "COR-1204", "COR-2102"]


def test_dedupes_keeping_first_appearance_order():
    text = "COR-1614 then COR-1103 again COR-1614 then COR-1616, COR-1103"
    assert extract_reference_ids(text) == ["COR-1614", "COR-1103", "COR-1616"]


def test_placeholders_and_non_ids_are_ignored():
    text = (
        "<ALF-NNNN, ALF-NNNN, ...>; SOP-NNNN; YYYY-MM-DD; cor-1614; "
        "FXA-12345; ISO-9001-certified; v1.31.1"
    )
    # ISO-9001 is a well-formed token; everything else is not.
    assert extract_reference_ids(text) == ["ISO-9001"]


def test_range_enumeration_yields_only_its_first_member():
    assert extract_reference_ids("COR-1600–1605") == ["COR-1600"]


def test_empty_text_yields_nothing():
    assert extract_reference_ids("") == []


# ── dangling_references ──────────────────────────────────────────────────────

_KNOWN_IDS = {("COR", "1103"), ("COR", "1402"), ("COR", "1500"), ("FXA", "2100")}
_KNOWN_PREFIXES = {"COR", "FXA"}


def _parsed(header_extra: str = "", body: str = ""):
    content = (
        "# FXA-8000: Subject\n\n"
        "**Applies to:** Test\n"
        "**Status:** Active\n"
        f"{header_extra}\n---\n\n"
        f"{body}\n\n---\n\n## Change History\n\n"
        "| Date | Change | By |\n|------|--------|----|\n"
        "| 2026-03-14 | Initial | Test |\n"
    )
    return parse_metadata(content)


def _ids(references):
    return [reference.ref_id for reference in references]


def test_related_field_reference_is_resolved_against_the_corpus():
    parsed = _parsed("**Related:** COR-1103, COR-1402 (Declare Active Process)\n")

    assert dangling_references(parsed, _KNOWN_IDS, _KNOWN_PREFIXES) == []


def test_missing_related_target_is_dangling_with_its_source():
    parsed = _parsed("**Related:** COR-1103, COR-2102\n")

    references = dangling_references(parsed, _KNOWN_IDS, _KNOWN_PREFIXES)

    assert _ids(references) == ["COR-2102"]
    assert references[0].sources == ("Related",)


def test_depends_on_field_is_scanned_in_list_style_too():
    parsed = _parsed("- **Depends on:** COR-1402 (Declare Active Process), COR-9999\n")

    references = dangling_references(parsed, _KNOWN_IDS, _KNOWN_PREFIXES)

    assert _ids(references) == ["COR-9999"]
    assert references[0].sources == ("Depends on",)


def test_binding_targets_are_parsed_like_other_references():
    parsed = _parsed("**Overlays:** COR-1630\n")

    references = dangling_references(parsed, _KNOWN_IDS, _KNOWN_PREFIXES)

    assert _ids(references) == ["COR-1630"]
    assert references[0].sources == ("Overlays",)


def test_body_mention_is_dangling():
    parsed = _parsed(body="Follow COR-1500 and then COR-6001 before shipping.\n")

    references = dangling_references(parsed, _KNOWN_IDS, _KNOWN_PREFIXES)

    assert _ids(references) == ["COR-6001"]
    assert references[0].sources == ("body",)


def test_reference_cited_in_field_and_body_lists_both_sources_once():
    parsed = _parsed(
        "**Related:** COR-2102\n", body="Per COR-2102 and again COR-2102.\n"
    )

    references = dangling_references(parsed, _KNOWN_IDS, _KNOWN_PREFIXES)

    assert _ids(references) == ["COR-2102"]
    assert references[0].sources == ("Related", "body")


def test_unknown_prefix_is_an_external_reference_not_dangling():
    """A prefix the corpus does not hold cannot be judged (other project, USR layer)."""
    parsed = _parsed(
        "**Related:** BAB-1504, PRP-2230\n",
        body="See also KIW-0710 and ALF-2205 (USR).\n",
    )

    assert dangling_references(parsed, _KNOWN_IDS, _KNOWN_PREFIXES) == []


def test_fenced_body_content_is_ignored():
    parsed = _parsed(
        body="```markdown\n## Related: COR-9999\n```\n\nReal cite: COR-1103.\n"
    )

    assert dangling_references(parsed, _KNOWN_IDS, _KNOWN_PREFIXES) == []


def test_change_history_rows_are_not_scanned():
    content = (
        "# FXA-8000: Subject\n\n"
        "**Applies to:** Test\n"
        "**Status:** Active\n\n---\n\n"
        "Body cites nothing.\n\n"
        "---\n\n## Change History\n\n"
        "| Date | Change | By |\n|------|--------|----|\n"
        "| 2026-03-14 | Replaced COR-6001 in this revision | Test |\n"
    )
    parsed = parse_metadata(content)

    assert dangling_references(parsed, _KNOWN_IDS, _KNOWN_PREFIXES) == []


def test_self_reference_resolves():
    parsed = _parsed("**Related:** FXA-8000\n")

    assert (
        dangling_references(parsed, _KNOWN_IDS | {("FXA", "8000")}, _KNOWN_PREFIXES)
        == []
    )


def test_references_are_reported_in_first_appearance_order():
    parsed = _parsed("**Related:** COR-3000, COR-1103\n", body="then COR-2000\n")

    references = dangling_references(parsed, _KNOWN_IDS, _KNOWN_PREFIXES)

    assert _ids(references) == ["COR-3000", "COR-2000"]
