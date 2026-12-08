"""Single-read corpus loader shared across CLI commands and core services.

Reads and parses each scanned :class:`~fx_alfred.core.document.Document` once,
exposing pre-extracted metadata (status, tags, task tags, related IDs, dates,
routing role) alongside the verbatim content and :class:`ParsedDocument`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from fx_alfred.core.document import Document
from fx_alfred.core.parser import (
    H1_PATTERN,
    ParsedDocument,
    parse_metadata,
    parse_tags,
)
from fx_alfred.core.references import RELATED, extract_reference_ids
from fx_alfred.core.routing import document_status, is_routing_document
from fx_alfred.core.schema import TASK_TAGS


@dataclass(frozen=True)
class CorpusEntry:
    """Single-read, parsed representation of a corpus document."""

    doc: Document
    content: str
    parsed: ParsedDocument
    status: str | None
    tags: tuple[str, ...]
    task_tags: tuple[str, ...]
    related_ids: tuple[str, ...]
    last_updated: str | None = None
    last_reviewed: str | None = None
    is_routing: bool = False

    @property
    def doc_id(self) -> str:
        """Return the canonical ``PREFIX-ACID`` identifier."""
        return f"{self.doc.prefix}-{self.doc.acid}"


@dataclass(frozen=True)
class CorpusSkip:
    """Record of a document skipped during corpus loading."""

    doc: Document
    reason: str
    error: Exception


def parse_related_ids(raw: str | None) -> tuple[str, ...]:
    """Extract deduplicated, ordered ``PREFIX-ACID`` IDs from a ``Related:`` value.

    Delegates to :func:`fx_alfred.core.references.extract_reference_ids` so
    ``Related:`` parsing stays consistent with dangling-reference detection and
    routing-brief extraction (handles ``-TYP`` suffixes, slash-compressed
    siblings like ``COR-1600/1601``, and free-text annotations cleanly).
    """
    if not raw:
        return ()
    return tuple(extract_reference_ids(raw))


def _parse_doc_content(doc: Document, content: str) -> ParsedDocument:
    """Parse *content*, tolerating legacy ACID=0000 index H1s."""
    parse_content = content
    if doc.acid == "0000":
        lines = content.split("\n")
        if lines and not H1_PATTERN.match(lines[0]):
            dummy_h1 = f"# {doc.type_code}-{doc.acid}: Index"
            parse_content = dummy_h1 + content[len(lines[0]) :]
    return parse_metadata(parse_content)


def load_entry(doc: Document) -> CorpusEntry:
    """Read and parse a single document once into a :class:`CorpusEntry`."""
    content = doc.resolve_resource().read_text(encoding="utf-8")
    parsed = _parse_doc_content(doc, content)

    raw_tags = parsed.field("Tags")
    raw_task_tags = parsed.field(TASK_TAGS)

    return CorpusEntry(
        doc=doc,
        content=content,
        parsed=parsed,
        status=document_status(parsed),
        tags=tuple(parse_tags(raw_tags)) if raw_tags else (),
        task_tags=tuple(parse_tags(raw_task_tags)) if raw_task_tags else (),
        related_ids=parse_related_ids(parsed.field(RELATED)),
        last_updated=parsed.field("Last updated"),
        last_reviewed=parsed.field("Last reviewed"),
        is_routing=is_routing_document(doc, parsed),
    )


def load_corpus_with_skips(
    docs: Iterable[Document],
) -> tuple[list[CorpusEntry], list[CorpusSkip]]:
    """Read and parse every document in *docs* once, collecting skips.

    Unreadable or malformed documents are recorded in the returned skip list
    rather than aborting the scan (broad catch mirrors ``export_cmd`` and
    ``Document.tags`` semantics: OSError, MalformedDocumentError,
    UnicodeDecodeError, ValueError, and Traversable failures).
    """
    entries: list[CorpusEntry] = []
    skipped: list[CorpusSkip] = []
    for doc in docs:
        doc_id = f"{doc.prefix}-{doc.acid}"
        try:
            entries.append(load_entry(doc))
        except Exception as exc:
            skipped.append(
                CorpusSkip(
                    doc=doc,
                    reason=f"{doc_id}: {type(exc).__name__}: {exc}",
                    error=exc,
                )
            )
    return entries, skipped


def load_corpus(docs: Iterable[Document]) -> list[CorpusEntry]:
    """Read and parse every valid document in *docs* once, skipping invalid ones."""
    entries, _skipped = load_corpus_with_skips(docs)
    return entries
