"""Routing-document detection and brief form — shared by `af guide` and `af export`.

Extracted from guide_cmd (FXA-2303) so the two commands cannot drift on
what counts as a routing document: either the ``Document role: routing``
metadata field, or the legacy ``SOP-Workflow-Routing`` filename pattern.
``routing_brief`` is the compact form ``af guide --brief`` prints.
"""

from __future__ import annotations

import re

from fx_alfred.core.document import Document
from fx_alfred.core.parser import (
    MalformedDocumentError,
    ParsedDocument,
    extract_section,
    iter_lines_with_fence_state,
    parse_metadata,
)
from fx_alfred.core.references import extract_reference_ids
from fx_alfred.core.schema import ROUTING_ROLE_METADATA_KEY, ROUTING_ROLE_VALUE

ROUTING_FILENAME_PATTERN = "SOP-Workflow-Routing"

_HEADING_RE = re.compile(r"^#{1,6}\s+\S")
_STEP_RE = re.compile(r"^\d+[.)]\s")
_BULLET_RE = re.compile(r"^[-*+]\s")

# Block kinds of a routing document body.
_HEADING, _FENCE, _TABLE, _STEPS, _ITEM, _PARAGRAPH = range(6)
# Kinds an indented line continues (the wrapped text of a bullet or a step).
_CONTINUEABLE = (_ITEM, _STEPS)


def document_status(parsed: ParsedDocument) -> str | None:
    """Return the document's ``Status:`` metadata value, or None."""
    return next((mf.value for mf in parsed.metadata_fields if mf.key == "Status"), None)


def is_routing_document(doc: Document, parsed: ParsedDocument) -> bool:
    """True when the document is a routing document (role metadata first,
    filename pattern fallback — same precedence as `af guide`)."""
    role = next(
        (
            mf.value
            for mf in parsed.metadata_fields
            if mf.key == ROUTING_ROLE_METADATA_KEY
        ),
        None,
    )
    return role == ROUTING_ROLE_VALUE or ROUTING_FILENAME_PATTERN in doc.filename


def _line_kind(line: str, fenced: bool) -> int:
    if fenced:
        return _FENCE
    if _HEADING_RE.match(line):
        return _HEADING
    if line.startswith("|"):
        return _TABLE
    if _STEP_RE.match(line):
        return _STEPS
    if _BULLET_RE.match(line):
        return _ITEM
    return _PARAGRAPH


def _body_blocks(body: str) -> list[tuple[int, list[str]]]:
    """Split *body* into ``(kind, lines)`` blocks.

    Blank lines end a block, except inside a fenced block. A heading and a
    bullet always start a block of their own; consecutive table rows,
    numbered steps and paragraph lines form one block; an indented line
    continues the bullet or step above it.
    """
    blocks: list[tuple[int, list[str]]] = []
    kind = _PARAGRAPH
    current: list[str] = []

    for line, fenced in iter_lines_with_fence_state(body):
        if not fenced and not line.strip():
            if current:
                blocks.append((kind, current))
                current = []
            continue
        line_kind = _line_kind(line, fenced)
        if current and (line_kind != kind or line_kind == _ITEM):
            continues_block = (
                kind in _CONTINUEABLE and line_kind == _PARAGRAPH and line[:1].isspace()
            )
            if not continues_block:
                blocks.append((kind, current))
                current = []
        if not current:
            kind = line_kind
        current.append(line)
    if current:
        blocks.append((kind, current))
    return blocks


def routing_brief(content: str) -> str:
    """Return the compact form of a routing document: only the blocks that route.

    A block is kept when any of its lines references a document. Fenced
    blocks, tables and numbered steps are kept whole because they only make
    sense whole; paragraphs and bullets are dropped when they cite nothing.
    A heading is kept only when a kept block follows it before the next
    heading. Change History is not part of the body, so history citations
    never count as routing.

    When nothing routes, the first paragraph of ``What Is It?`` is returned
    instead; ``""`` when there is neither.
    """
    try:
        body = parse_metadata(content).body
    except MalformedDocumentError:
        return ""

    blocks = _body_blocks(body)
    routes = [
        kind != _HEADING and any(extract_reference_ids(line) for line in lines)
        for kind, lines in blocks
    ]
    # A heading survives only when a kept block follows it before the next
    # heading: walking backwards, each heading claims what its section kept.
    section_routes = False
    for index in range(len(blocks) - 1, -1, -1):
        if blocks[index][0] == _HEADING:
            routes[index] = section_routes
            section_routes = False
        else:
            section_routes = section_routes or routes[index]

    kept = ["\n".join(lines) for (kind, lines), keep in zip(blocks, routes) if keep]
    if kept:
        return "\n\n".join(kept)
    summary = extract_section(body, "What Is It?")
    return summary.split("\n\n")[0].strip() if summary else ""
