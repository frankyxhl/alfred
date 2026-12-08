from __future__ import annotations

import re
from typing import Any

from fx_alfred.core.corpus import CorpusEntry, load_corpus, load_entry
from fx_alfred.core.document import Document
from fx_alfred.core.parser import (
    MalformedDocumentError,
    ParsedDocument,
    parse_tags,
)
from fx_alfred.core.schema import TASK_TAGS


SCHEMA_VERSION = "1"
_SKILL_TYPES = {"REF", "SOP"}
_SOURCE_PRECEDENCE = {"prj": 0, "usr": 1, "pkg": 2}


class SkillLookupError(ValueError):
    """Raised when a skill identifier cannot be resolved."""


def doc_id(doc: Document) -> str:
    return f"{doc.prefix}-{doc.acid}"


def is_skill_doc(doc: Document) -> bool:
    """Return True only for REF/SOP documents explicitly tagged as skills."""
    return doc.type_code in _SKILL_TYPES and "skill" in doc.tags


def task_tags(parsed: ParsedDocument | None) -> list[str]:
    raw = parsed.field(TASK_TAGS) if parsed is not None else None
    return parse_tags(raw) if raw else []


def _source(doc: Document) -> dict[str, str]:
    try:
        path = str(doc.resolve_resource())
    except ValueError:
        path = doc.filename
    return {"layer": doc.source.upper(), "path": path}


def skill_metadata(
    doc: Document, parsed: ParsedDocument | None = None
) -> dict[str, Any]:
    if parsed is None:
        try:
            entry = load_entry(doc)
        except (OSError, ValueError, MalformedDocumentError):
            tags: list[str] = []
            t_tags: list[str] = []
        else:
            tags = list(entry.tags)
            t_tags = list(entry.task_tags)
    else:
        raw_tags = parsed.field("Tags")
        tags = parse_tags(raw_tags) if raw_tags else []
        t_tags = task_tags(parsed)
    return {
        "id": doc_id(doc),
        "prefix": doc.prefix,
        "acid": doc.acid,
        "type_code": doc.type_code,
        "title": doc.title,
        "source": _source(doc),
        "tags": tags,
        "task_tags": t_tags,
    }


def _tokenize(text: str) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        if token in seen:
            continue
        seen.add(token)
        result.append(token)
    return result


def _normalize(text: str) -> str:
    return " ".join(_tokenize(text))


def _slug(text: str) -> str:
    return _normalize(text).replace(" ", "-")


def _score_entry(entry: CorpusEntry, task: str) -> tuple[int, list[str]]:
    score = 0
    reasons: list[str] = []
    tokens = _tokenize(task)

    task_tag_set = set(entry.task_tags)
    tag_set = set(entry.tags)
    title_tokens = set(_tokenize(entry.doc.title))
    body_tokens = set(_tokenize(entry.parsed.body))

    for token in tokens:
        if token in task_tag_set:
            score += 4
            reasons.append(f"task_tags:{token}")
        if token in tag_set:
            score += 3
            reasons.append(f"tags:{token}")
        if token in title_tokens:
            score += 2
            reasons.append(f"title:{token}")
        if token in body_tokens:
            score += 1
            reasons.append(f"body:{token}")
    return score, reasons


def list_skills(
    docs: list[Document],
    task: str | None = None,
    layer: str = "all",
) -> list[dict[str, Any]]:
    """Return skill metadata, optionally scored against a task description."""
    layer_filter = layer.lower()
    candidates = [
        doc
        for doc in docs
        if doc.type_code in _SKILL_TYPES
        and (layer_filter == "all" or doc.source == layer_filter)
    ]
    skill_entries = [
        entry for entry in load_corpus(candidates) if "skill" in entry.tags
    ]

    results: list[dict[str, Any]] = []
    for entry in skill_entries:
        item = skill_metadata(entry.doc, entry.parsed)
        if task:
            score, reasons = _score_entry(entry, task)
            if score <= 0:
                continue
            item["score"] = score
            item["match_reasons"] = reasons
        else:
            item["score"] = None
            item["match_reasons"] = []
        results.append(item)

    def sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
        source_layer = item["source"]["layer"].lower()
        source_rank = _SOURCE_PRECEDENCE.get(source_layer, 99)
        if task:
            return (-int(item["score"]), source_rank, item["id"])
        return (source_rank, item["id"])

    results.sort(key=sort_key)
    return results


def read_skill(docs: list[Document], identifier: str) -> tuple[Document, str]:
    """Resolve and read one skill document."""
    candidates = [doc for doc in docs if doc.type_code in _SKILL_TYPES]
    skill_entries = [
        entry for entry in load_corpus(candidates) if "skill" in entry.tags
    ]
    identifier_norm = identifier.strip()
    identifier_upper = identifier_norm.upper()
    identifier_title = _normalize(identifier_norm)
    identifier_slug = _slug(identifier_norm)

    if "-" in identifier_norm and re.match(r"^[A-Za-z]{3}-\d{4}$", identifier_norm):
        matches = [e for e in skill_entries if e.doc_id.upper() == identifier_upper]
    elif re.match(r"^\d{4}$", identifier_norm):
        matches = [e for e in skill_entries if e.doc.acid == identifier_norm]
    else:
        matches = [
            e
            for e in skill_entries
            if _normalize(e.doc.title) == identifier_title
            or _slug(e.doc.title) == identifier_slug
        ]

    if not matches:
        raise SkillLookupError(f"No skill found: {identifier}")
    if len(matches) > 1:
        options = ", ".join(e.doc_id for e in matches)
        raise SkillLookupError(
            f"Ambiguous skill identifier {identifier}. Multiple matches: {options}."
        )

    entry = matches[0]
    return entry.doc, entry.content
