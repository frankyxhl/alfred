import pytest


from pathlib import Path

from fx_alfred.core.document import Document


pytestmark = pytest.mark.unit


def test_resolve_resource_for_prj():
    """resolve_resource() returns Path for PRJ layer."""
    doc = Document.from_filename(
        "TST-1000-SOP-Test.md",
        directory="rules",
        source="prj",
        base_path=Path("/tmp/project"),
    )
    res = doc.resolve_resource()
    assert isinstance(res, Path)
    assert str(res).endswith("TST-1000-SOP-Test.md")


def test_resolve_resource_for_pkg():
    """resolve_resource() returns Traversable for PKG layer."""
    doc = Document.from_filename(
        "COR-1000-SOP-Create-SOP.md",
        directory="rules",
        source="pkg",
        base_path=None,
    )
    res = doc.resolve_resource()
    # Traversable has read_text method
    assert hasattr(res, "read_text")
    content = res.read_text()
    assert "SOP" in content


def test_resolve_resource_without_base_path_raises():
    """resolve_resource() raises for non-PKG without base_path."""
    doc = Document.from_filename(
        "TST-1000-SOP-Test.md",
        directory="rules",
        source="prj",
        base_path=None,
    )
    try:
        doc.resolve_resource()
        assert False, "Expected ValueError"
    except ValueError as e:
        assert "Cannot resolve resource" in str(e)


def test_document_source_field():
    doc = Document.from_filename(
        "COR-1000-SOP-Create-SOP.md",
        directory=".alfred",
        source="prj",
        base_path=Path("/tmp/project"),
    )
    assert doc.source == "prj"
    assert doc.base_path == Path("/tmp/project")


def test_document_source_defaults():
    doc = Document.from_filename(
        "COR-1000-SOP-Create-SOP.md",
        directory=".alfred",
    )
    assert doc.source == "prj"
    assert doc.base_path is None


def test_parse_cor_filename():
    doc = Document.from_filename("COR-1000-SOP-Create-SOP.md", directory=".alfred")
    assert doc.prefix == "COR"
    assert doc.acid == "1000"
    assert doc.type_code == "SOP"
    assert doc.title == "Create SOP"
    assert doc.directory == ".alfred"


def test_parse_business_filename():
    doc = Document.from_filename("ALF-2201-PRP-AF-CLI-Tool.md", directory="docs")
    assert doc.prefix == "ALF"
    assert doc.acid == "2201"
    assert doc.type_code == "PRP"
    assert doc.title == "AF CLI Tool"
    assert doc.directory == "docs"


def test_parse_invalid_filename_returns_none():
    doc = Document.from_filename("README.md", directory=".")
    assert doc is None


def test_status_parses_from_file(tmp_path):
    """Status property reads **Status:** metadata from the document file."""
    doc = Document.from_filename(
        "TST-2100-SOP-Test.md",
        directory="rules",
        source="prj",
        base_path=tmp_path,
    )
    (tmp_path / "TST-2100-SOP-Test.md").write_text(
        "# SOP-2100: Test\n"
        "\n"
        "**Applies to:** TST project\n"
        "**Last updated:** 2026-06-14\n"
        "**Last reviewed:** 2026-06-14\n"
        "**Status:** Rejected\n"
        "\n"
        "---\n"
    )
    assert doc.status == "Rejected"


def test_status_returns_empty_for_no_status_field(tmp_path):
    """Status property returns '' when file has no **Status:** metadata field."""
    doc = Document.from_filename(
        "TST-2100-SOP-Test.md",
        directory="rules",
        source="prj",
        base_path=tmp_path,
    )
    (tmp_path / "TST-2100-SOP-Test.md").write_text(
        "# SOP-2100: Test\n"
        "\n"
        "**Applies to:** TST project\n"
        "**Last updated:** 2026-06-14\n"
        "**Last reviewed:** 2026-06-14\n"
        "\n"
        "---\n"
    )
    assert doc.status == ""


def test_status_handles_acid_0000_non_standard_h1(tmp_path):
    """Status property handles ACID=0000 docs with non-standard H1 format."""
    doc = Document.from_filename(
        "TST-0000-REF-Document-Index.md",
        directory="rules",
        source="prj",
        base_path=tmp_path,
    )
    # ACID=0000 index docs sometimes have H1 like "Document Index" (no PREFIX-ACID: prefix)
    (tmp_path / "TST-0000-REF-Document-Index.md").write_text(
        "Document Index\n"
        "\n"
        "**Applies to:** TST project\n"
        "**Status:** Active\n"
        "\n"
        "---\n"
        "\n"
        "Body text.\n"
    )
    assert doc.status == "Active"


def test_document_caches_parsed_metadata_across_status_and_tags(tmp_path):
    """Repeated tags/status reads on one Document instance hit disk only once."""
    path = tmp_path / "TST-2101-SOP-Cached.md"
    path.write_text(
        "# SOP-2101: Cached\n\n"
        "**Applies to:** TST project\n"
        "**Status:** Active\n"
        "**Tags:** tdd, review\n\n"
        "---\n",
        encoding="utf-8",
    )
    doc = Document.from_filename(
        "TST-2101-SOP-Cached.md",
        directory="rules",
        source="prj",
        base_path=tmp_path,
    )
    assert doc is not None
    other = Document.from_filename(
        "TST-2101-SOP-Cached.md",
        directory="rules",
        source="prj",
        base_path=tmp_path,
    )

    reads = 0

    class _Probe:
        def read_text(self, encoding: str | None = None) -> str:
            nonlocal reads
            reads += 1
            return path.read_text(encoding=encoding)

    doc.resolve_resource = lambda: _Probe()  # type: ignore[method-assign]

    assert doc.status == "Active"
    tags_first = doc.tags
    assert tags_first == ["tdd", "review"]
    tags_first.append("mutated")
    assert doc.tags == ["tdd", "review"]
    assert doc.status == "Active"
    assert reads == 1
    # Cache fields must not disturb dataclass equality or repr.
    assert doc == other
    assert "_parsed_cache" not in repr(doc)
