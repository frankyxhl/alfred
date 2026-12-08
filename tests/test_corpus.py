"""Unit tests for fx_alfred.core.corpus and single-read migrations."""

from __future__ import annotations

from pathlib import Path

import pytest

from fx_alfred.commands.export_cmd import _load_corpus as export_load_corpus
from fx_alfred.core.corpus import (
    CorpusEntry,
    CorpusSkip,
    load_corpus,
    load_corpus_with_skips,
    load_entry,
    parse_related_ids,
)
from fx_alfred.core.document import Document
from fx_alfred.core.parser import MalformedDocumentError
from fx_alfred.core.skills import list_skills, read_skill, skill_metadata

pytestmark = pytest.mark.unit


def _write_doc(
    rules_dir: Path,
    filename: str,
    content: str,
    *,
    source: str = "prj",
) -> Document:
    path = rules_dir / filename
    path.write_text(content, encoding="utf-8")
    doc = Document.from_filename(
        filename,
        directory=rules_dir.name,
        source=source,
        base_path=rules_dir,
    )
    assert doc is not None
    return doc


def _doc_text(
    type_code: str,
    acid: str,
    title: str,
    *,
    status: str | None = "Active",
    tags: str | None = None,
    task_tags: str | None = None,
    related: str | None = None,
    last_updated: str | None = "2026-06-01",
    last_reviewed: str | None = "2026-06-02",
    role: str | None = None,
    body: str = "Body text.",
) -> str:
    lines = [f"# {type_code}-{acid}: {title}", "", "**Applies to:** Test"]
    if last_updated is not None:
        lines.append(f"**Last updated:** {last_updated}")
    if last_reviewed is not None:
        lines.append(f"**Last reviewed:** {last_reviewed}")
    if status is not None:
        lines.append(f"**Status:** {status}")
    if tags is not None:
        lines.append(f"**Tags:** {tags}")
    if task_tags is not None:
        lines.append(f"**Task tags:** {task_tags}")
    if related is not None:
        lines.append(f"**Related:** {related}")
    if role is not None:
        lines.append(f"**Document role:** {role}")
    lines.extend(["", "---", "", "## What Is It?", "", body, ""])
    return "\n".join(lines)


class _CountingResource:
    """Wrapper around Path that counts read_text() calls."""

    def __init__(self, path: Path, counter: dict[str, int], key: str) -> None:
        self._path = path
        self._counter = counter
        self._key = key

    def read_text(self, encoding: str | None = None) -> str:
        self._counter[self._key] = self._counter.get(self._key, 0) + 1
        return self._path.read_text(encoding=encoding)

    def __str__(self) -> str:
        return str(self._path)


def _instrument_doc(doc: Document, counter: dict[str, int]) -> Document:
    key = f"{doc.prefix}-{doc.acid}"
    orig = doc.resolve_resource()
    assert isinstance(orig, Path)
    doc.resolve_resource = lambda: _CountingResource(orig, counter, key)  # type: ignore[method-assign]
    return doc


# ── parse_related_ids ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, ()),
        ("", ()),
        ("   ", ()),
        ("COR-1103, COR-1402", ("COR-1103", "COR-1402")),
        (
            "COR-1615 (GitHub App PR Review Bot Loop), GitHub issue #175, COR-1612",
            ("COR-1615", "COR-1612"),
        ),
        (
            "FXA-2100-SOP (Leader Mediated), COR-1504-REF-Diagnose-Phase-Gates",
            ("FXA-2100", "COR-1504"),
        ),
        (
            "COR-1600/1601 (Review Loops), COR-1608 / 1609 / 1610",
            ("COR-1600", "COR-1601", "COR-1608", "COR-1609", "COR-1610"),
        ),
        (
            "COR-1614, COR-1103, COR-1614, COR-1616, COR-1103",
            ("COR-1614", "COR-1103", "COR-1616"),
        ),
        (
            'OpenClaw memory lifecycle, Elliot Chen "State of AI Agent Memory 2026"',
            (),
        ),
        (
            "<ALF-NNNN, ALF-NNNN>; SOP-NNNN; cor-1614; FXA-12345; AB-1234; ABCD-1234; UTF-8; 2026-04-04",
            (),
        ),
    ],
    ids=[
        "none",
        "empty",
        "whitespace",
        "plain-comma-list",
        "free-text-annotations",
        "type-suffix-and-filename",
        "slash-siblings",
        "dedupe-order-preserved",
        "prose-only",
        "placeholders-and-non-ids",
    ],
)
def test_parse_related_ids(raw: str | None, expected: tuple[str, ...]) -> None:
    assert parse_related_ids(raw) == expected


# ── load_entry ───────────────────────────────────────────────────────────────


def test_load_entry_extracts_all_metadata_fields(tmp_path: Path) -> None:
    content = _doc_text(
        "SOP",
        "3001",
        "Full Entry",
        status="Active",
        tags="Skill, TDD, release",
        task_tags="Release, PyPI",
        related="COR-1103 (router), FXA-2100-SOP, COR-1600/1601",
        last_updated="2026-05-10",
        last_reviewed="2026-05-11",
        role="routing",
        body="Some useful content.",
    )
    doc = _write_doc(tmp_path, "TST-3001-SOP-Full-Entry.md", content)

    entry = load_entry(doc)

    assert isinstance(entry, CorpusEntry)
    assert entry.doc is doc
    assert entry.doc_id == "TST-3001"
    assert entry.content == content
    assert entry.status == "Active"
    assert entry.tags == ("skill", "tdd", "release")
    assert entry.task_tags == ("release", "pypi")
    assert entry.related_ids == ("COR-1103", "FXA-2100", "COR-1600", "COR-1601")
    assert entry.last_updated == "2026-05-10"
    assert entry.last_reviewed == "2026-05-11"
    assert entry.is_routing is True


def test_load_entry_defaults_absent_optional_fields(tmp_path: Path) -> None:
    content = _doc_text(
        "REF",
        "3002",
        "Minimal Entry",
        status=None,
        last_updated=None,
        last_reviewed=None,
    )
    doc = _write_doc(tmp_path, "TST-3002-REF-Minimal-Entry.md", content)

    entry = load_entry(doc)

    assert entry.status is None
    assert entry.tags == ()
    assert entry.task_tags == ()
    assert entry.related_ids == ()
    assert entry.last_updated is None
    assert entry.last_reviewed is None
    assert entry.is_routing is False


def test_load_entry_handles_acid_0000_non_standard_h1_verbatim(tmp_path: Path) -> None:
    content = (
        "# TST Document Index\n\n"
        "**Applies to:** TST\n"
        "**Status:** Active\n"
        "**Tags:** index, reference\n\n"
        "---\n\n"
        "Index table.\n"
    )
    doc = _write_doc(tmp_path, "TST-0000-REF-Document-Index.md", content)

    entry = load_entry(doc)

    assert entry.content == content
    assert entry.status == "Active"
    assert entry.tags == ("index", "reference")


def test_load_entry_raises_on_malformed_document(tmp_path: Path) -> None:
    doc = _write_doc(tmp_path, "TST-3003-SOP-Broken.md", "not a valid doc")
    with pytest.raises(MalformedDocumentError):
        load_entry(doc)


# ── load_corpus / load_corpus_with_skips ─────────────────────────────────────


def test_load_corpus_reads_each_doc_once_and_preserves_order(tmp_path: Path) -> None:
    d1 = _write_doc(
        tmp_path, "TST-3010-SOP-One.md", _doc_text("SOP", "3010", "One", tags="a")
    )
    d2 = _write_doc(
        tmp_path, "TST-3011-REF-Two.md", _doc_text("REF", "3011", "Two", tags="b")
    )
    counts: dict[str, int] = {}
    docs = [_instrument_doc(d1, counts), _instrument_doc(d2, counts)]

    # Pass a generator to verify Iterable[Document] support.
    entries = load_corpus(d for d in docs)

    assert [e.doc_id for e in entries] == ["TST-3010", "TST-3011"]
    assert counts == {"TST-3010": 1, "TST-3011": 1}


def test_load_corpus_with_skips_collects_malformed_and_missing(tmp_path: Path) -> None:
    good = _write_doc(
        tmp_path, "TST-3020-SOP-Good.md", _doc_text("SOP", "3020", "Good")
    )
    broken = _write_doc(tmp_path, "TST-3021-SOP-Broken.md", "garbage")
    missing = Document.from_filename(
        "TST-3022-SOP-Missing.md",
        directory="rules",
        source="prj",
        base_path=tmp_path,
    )
    assert missing is not None

    entries, skips = load_corpus_with_skips([good, broken, missing])

    assert [e.doc_id for e in entries] == ["TST-3020"]
    assert len(skips) == 2
    assert all(isinstance(s, CorpusSkip) for s in skips)
    assert skips[0].doc is broken
    assert "TST-3021: MalformedDocumentError:" in skips[0].reason
    assert isinstance(skips[0].error, MalformedDocumentError)
    assert skips[1].doc is missing
    assert "TST-3022: FileNotFoundError:" in skips[1].reason
    assert isinstance(skips[1].error, FileNotFoundError)


def test_load_corpus_skips_invalid_silently(tmp_path: Path) -> None:
    good = _write_doc(
        tmp_path, "TST-3025-SOP-Good.md", _doc_text("SOP", "3025", "Good")
    )
    broken = _write_doc(tmp_path, "TST-3026-SOP-Broken.md", "not valid")

    entries = load_corpus([good, broken])

    assert [e.doc_id for e in entries] == ["TST-3025"]


# ── Migration single-read guarantees (skills + export_cmd) ───────────────────


def test_list_skills_reads_candidate_docs_once_and_skips_non_skill_types(
    tmp_path: Path,
) -> None:
    skill = _write_doc(
        tmp_path,
        "TST-4001-REF-Skill-Deploy.md",
        _doc_text(
            "REF",
            "4001",
            "Skill Deploy",
            tags="skill, deploy",
            task_tags="deploy",
            body="Deploy application safely.",
        ),
    )
    non_skill_sop = _write_doc(
        tmp_path,
        "TST-4002-SOP-Regular.md",
        _doc_text("SOP", "4002", "Regular", tags="tdd"),
    )
    prp = _write_doc(
        tmp_path,
        "TST-4003-PRP-Proposal.md",
        _doc_text("PRP", "4003", "Proposal", tags="skill"),
    )
    usr_skill = _write_doc(
        tmp_path,
        "USR-4004-REF-User-Skill.md",
        _doc_text("REF", "4004", "User Skill", tags="skill", task_tags="deploy"),
        source="usr",
    )

    counts: dict[str, int] = {}
    docs = [_instrument_doc(d, counts) for d in (skill, non_skill_sop, prp, usr_skill)]

    results = list_skills(docs, task="deploy", layer="prj")

    assert [r["id"] for r in results] == ["TST-4001"]
    assert results[0]["score"] > 0
    # Candidate PRJ REF/SOP docs read once; PRP and filtered USR doc never read.
    assert counts == {"TST-4001": 1, "TST-4002": 1}


def test_read_skill_reads_matched_doc_only_once(tmp_path: Path) -> None:
    skill = _write_doc(
        tmp_path,
        "TST-4010-REF-Skill-Release.md",
        _doc_text("REF", "4010", "Skill Release", tags="skill, release"),
    )
    prp = _write_doc(
        tmp_path,
        "TST-4011-PRP-Other.md",
        _doc_text("PRP", "4011", "Other", tags="skill"),
    )
    counts: dict[str, int] = {}
    docs = [_instrument_doc(skill, counts), _instrument_doc(prp, counts)]

    doc, content = read_skill(docs, "TST-4010")

    assert doc is skill
    assert "Skill Release" in content
    assert counts == {"TST-4010": 1}


def test_skill_metadata_single_read_and_malformed_fallback(tmp_path: Path) -> None:
    skill = _write_doc(
        tmp_path,
        "TST-4020-REF-Skill-Meta.md",
        _doc_text(
            "REF",
            "4020",
            "Skill Meta",
            tags="skill, meta",
            task_tags="release",
        ),
    )
    broken = _write_doc(tmp_path, "TST-4021-REF-Broken.md", "broken content")

    counts: dict[str, int] = {}
    _instrument_doc(skill, counts)

    meta = skill_metadata(skill)
    assert meta["tags"] == ["skill", "meta"]
    assert meta["task_tags"] == ["release"]
    assert counts == {"TST-4020": 1}

    broken_meta = skill_metadata(broken)
    assert broken_meta["tags"] == []
    assert broken_meta["task_tags"] == []


def test_export_load_corpus_returns_corpus_entries_with_single_read(
    tmp_path: Path,
) -> None:
    good = _write_doc(
        tmp_path,
        "TST-4030-SOP-Exportable.md",
        _doc_text("SOP", "4030", "Exportable", tags="export-tag"),
    )
    broken = _write_doc(tmp_path, "TST-4031-SOP-Bad.md", "invalid")

    counts: dict[str, int] = {}
    docs = [_instrument_doc(good, counts), _instrument_doc(broken, counts)]

    loaded, skipped = export_load_corpus(docs)

    assert list(loaded.keys()) == ["TST-4030"]
    assert isinstance(loaded["TST-4030"], CorpusEntry)
    assert loaded["TST-4030"].tags == ("export-tag",)
    assert len(skipped) == 1
    assert skipped[0][0] is broken
    assert "MalformedDocumentError" in skipped[0][1]
    assert counts == {"TST-4030": 1, "TST-4031": 1}
