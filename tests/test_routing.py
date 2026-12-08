"""Unit tests for core.routing: routing-document detection and the brief form.

``routing_brief`` is the compact form ``af guide --brief`` prints: only the
blocks of a routing document that route (reference another document), with
structural blocks — fenced code and tables — kept whole.
"""

from __future__ import annotations

import pytest

from fx_alfred.core.routing import is_routing_document, routing_brief

pytestmark = pytest.mark.unit

_ROUTING_DOC = """\
# SOP-2125: Workflow Routing PRJ

**Applies to:** FXA
**Status:** Active

---

## What Is It?

Project-level narrative that mentions no document at all.

---

## Project Decision Tree

```
What do you need to do?

1. Release a new version?
   └── FXA-2102 (Release To PyPI)
```

Plain paragraph without references.

| Intent | SOP |
|--------|-----|
| Do a thing | COR-1000 |
| Nothing relevant | no reference here |

- Follow COR-1103 first
- An unrelated bullet

---

## Change History

| Date | Change | By |
|------|--------|----|
| 2026-01-01 | Mentions COR-9999 in history | X |
"""

_EXPECTED_BRIEF = """\
## Project Decision Tree

```
What do you need to do?

1. Release a new version?
   └── FXA-2102 (Release To PyPI)
```

| Intent | SOP |
|--------|-----|
| Do a thing | COR-1000 |
| Nothing relevant | no reference here |

- Follow COR-1103 first"""


def test_brief_keeps_only_blocks_that_route() -> None:
    """Exact shape: routing blocks in order, narrative dropped."""
    assert routing_brief(_ROUTING_DOC) == _EXPECTED_BRIEF


def test_brief_keeps_headings_only_above_a_kept_block() -> None:
    brief = routing_brief(_ROUTING_DOC)
    assert "## Project Decision Tree" in brief
    assert "## What Is It?" not in brief


def test_brief_keeps_fenced_blocks_whole() -> None:
    """A decision tree loses its meaning line by line: keep every line."""
    brief = routing_brief(_ROUTING_DOC)
    assert "What do you need to do?" in brief
    assert "1. Release a new version?" in brief


def test_brief_keeps_tables_whole() -> None:
    """A Markdown table needs its header and every row to render."""
    brief = routing_brief(_ROUTING_DOC)
    assert "| Intent | SOP |" in brief
    assert "|--------|-----|" in brief
    assert "| Nothing relevant | no reference here |" in brief


def test_brief_excludes_change_history() -> None:
    """History records the past; its citations are not routing."""
    assert "COR-9999" not in routing_brief(_ROUTING_DOC)
    assert "Change History" not in routing_brief(_ROUTING_DOC)


def test_brief_falls_back_to_the_summary_when_nothing_routes() -> None:
    content = """\
# SOP-2126: Thin Router

**Status:** Active

---

## What Is It?

First paragraph of the summary.

Second paragraph of the summary.

## Steps

1. Ask the operator.
"""
    assert routing_brief(content) == "First paragraph of the summary."


def test_brief_of_a_body_without_summary_is_empty() -> None:
    content = """\
# SOP-2127: Empty Router

**Status:** Active

---

No summary heading and no references.
"""
    assert routing_brief(content) == ""


def test_brief_drops_trailing_separator_and_blank_lines() -> None:
    assert not routing_brief(_ROUTING_DOC).endswith("\n")


def test_is_routing_document_still_detects_filename_pattern() -> None:
    """Regression: the detection helper is untouched by the brief addition."""
    from fx_alfred.core.document import Document
    from fx_alfred.core.parser import parse_metadata

    doc = Document(
        prefix="FXA",
        acid="2125",
        type_code="SOP",
        title="Workflow Routing PRJ",
        directory="rules",
        base_path=None,
    )
    assert is_routing_document(doc, parse_metadata(_ROUTING_DOC))


@pytest.mark.parametrize("content", ["", "not a document"])
def test_brief_of_malformed_content_is_empty(content: str) -> None:
    """Callers hand over already-parsed routing documents; never raise here."""
    assert routing_brief(content) == ""


def test_brief_keeps_a_numbered_step_run_whole() -> None:
    """Steps 1-3 are one procedure: keep all of them when one cites a document."""
    content = """\
# SOP-2128: Steps Router

**Status:** Active

---

## Steps

1. Read the router.
2. Ask a question.
3. Create the SOP (COR-1000).

## After

Nothing here.
"""
    assert routing_brief(content) == (
        "## Steps\n\n1. Read the router.\n2. Ask a question.\n3. Create the SOP (COR-1000)."
    )


def test_brief_keeps_a_bullets_wrapped_line_with_it() -> None:
    """An indented continuation belongs to the bullet above it."""
    content = """\
# SOP-2129: Wrapped Router

**Status:** Active

---

- Route releases through
  FXA-2102
- Nothing to see
"""
    assert routing_brief(content) == "- Route releases through\n  FXA-2102"


def test_brief_keeps_adjacent_bullets_that_route_drops_the_rest() -> None:
    content = """\
# SOP-2130: Bullets

**Status:** Active

---

- See COR-1100
- See COR-1101
- No reference
"""
    assert routing_brief(content) == "- See COR-1100\n\n- See COR-1101"


def test_brief_heading_is_dropped_when_the_next_heading_follows_at_once() -> None:
    content = """\
# SOP-2131: Empty Section

**Status:** Active

---

## Empty Section

## Real Section

Use COR-1000.
"""
    assert routing_brief(content) == "## Real Section\n\nUse COR-1000."


def test_brief_keeps_a_block_that_ends_the_document() -> None:
    """No blank line after the last block: it is still flushed."""
    content = """\
# SOP-2132: Abrupt Router

**Status:** Active

---

## Steps

1. Use COR-1000.
2. Ask."""
    assert routing_brief(content) == "## Steps\n\n1. Use COR-1000.\n2. Ask."
