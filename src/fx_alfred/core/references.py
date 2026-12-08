"""Document-reference extraction and dangling-reference detection.

A *reference* is a ``PREFIX-ACID`` token, optionally carrying a ``-TYP`` suffix
(``FXA-2100-SOP``) or slash-compressed siblings (``COR-1600/1601``). References
live in the structured link fields (``Related``, ``Depends on``,
``Instantiates``, ``Overlays``) and as free text in the body. A reference is
*dangling* when its prefix is known to the corpus but no document with that id
exists — the safety net for retiring documents: nothing else checks that a
cited id still resolves.

Framework-agnostic: ``commands/validate_cmd.py`` turns the findings into
``af validate`` warnings.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass

from fx_alfred.core.parser import ParsedDocument, iter_lines_with_fence_state
from fx_alfred.core.schema import INSTANTIATES, OVERLAYS

# Metadata fields whose values are links to other documents, in report order.
RELATED = "Related"
DEPENDS_ON = "Depends on"
REFERENCE_FIELDS = (RELATED, DEPENDS_ON, INSTANTIATES, OVERLAYS)
# Governance bindings: their targets are additionally validated (as errors) by
# ``af validate``, so callers suppress a dangling warning already reported.
BINDING_FIELDS = (INSTANTIATES, OVERLAYS)
# Source label for a free-text mention in the document body.
BODY = "body"

# PREFIX-ACID with an optional -TYP suffix. The trailing boundary keeps
# longer digit runs (``FXA-12345``) and longer suffix words from matching.
_REFERENCE_RE = re.compile(r"\b([A-Z]{3})-(\d{4})(?:-([A-Z]{3}))?\b")
# ``/1609`` continuing a reference: sibling sharing the prefix just matched.
_SLASH_SIBLING_RE = re.compile(r"\s?/\s*(\d{4})(?!\d)")


def extract_reference_ids(text: str) -> list[str]:
    """Return canonical ``PREFIX-ACID`` ids referenced by *text*, in order.

    Ids come back in first-appearance order without duplicates. A ``-TYP``
    suffix is tolerated (``FXA-2100-SOP`` is ``FXA-2100``) and
    slash-compressed siblings expand (``COR-1600/1601`` is ``COR-1600`` and
    ``COR-1601``).
    """
    seen: dict[str, None] = {}
    for match in _REFERENCE_RE.finditer(text):
        prefix = match.group(1)
        refs = [f"{prefix}-{match.group(2)}"]
        pos = match.end()
        while (sibling := _SLASH_SIBLING_RE.match(text, pos)) is not None:
            refs.append(f"{prefix}-{sibling.group(1)}")
            pos = sibling.end()
        for ref in refs:
            seen.setdefault(ref, None)
    return list(seen)


@dataclass(frozen=True)
class DanglingReference:
    """A referenced id whose prefix is in the corpus but which does not exist."""

    ref_id: str
    # Where it is cited: field names (REFERENCE_FIELDS) and/or ``BODY``.
    sources: tuple[str, ...]


def dangling_references(
    parsed: ParsedDocument,
    known_ids: Collection[tuple[str, str]],
    known_prefixes: Collection[str],
) -> list[DanglingReference]:
    """Return every reference in *parsed* that resolves to no corpus document.

    Only references whose prefix the corpus holds are judged: an unknown
    prefix is an external reference (another project, a personal layer) that
    this corpus cannot confirm or refute. Fenced body content is skipped —
    templates and examples are not citations — and Change History is not
    scanned, because it records the past rather than the current shape.
    """
    sources_by_ref: dict[str, list[str]] = {}
    for field in parsed.metadata_fields:
        if field.key in REFERENCE_FIELDS:
            for ref in extract_reference_ids(field.value):
                sources_by_ref.setdefault(ref, []).append(field.key)
    for line, fenced in iter_lines_with_fence_state(parsed.body):
        if fenced:
            continue
        for ref in extract_reference_ids(line):
            sources_by_ref.setdefault(ref, []).append(BODY)

    dangling: list[DanglingReference] = []
    for ref, sources in sources_by_ref.items():
        prefix, _, acid = ref.partition("-")
        if prefix in known_prefixes and (prefix, acid) not in known_ids:
            dangling.append(DanglingReference(ref, tuple(dict.fromkeys(sources))))
    return dangling
