from __future__ import annotations

import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Protocol, runtime_checkable

from fx_alfred.core.parser import (
    H1_PATTERN,
    MalformedDocumentError,
    ParsedDocument,
    parse_metadata,
    parse_tags,
)

FILENAME_PATTERN = re.compile(r"^([A-Z]{3})-(\d{4})-([A-Z]{3})-(.+)\.md$")


@runtime_checkable
class Resource(Protocol):
    """Protocol for objects that support read_text()."""

    def read_text(self, encoding: str | None = None) -> str:
        """Read and return the content as text."""
        ...


@dataclass
class Document:
    prefix: str
    acid: str
    type_code: str
    title: str
    directory: str
    source: str = "prj"
    base_path: Path | None = None
    _parsed_cache: ParsedDocument | None = field(
        default=None, init=False, repr=False, compare=False
    )
    _parsed_loaded: bool = field(default=False, init=False, repr=False, compare=False)

    @classmethod
    def from_filename(
        cls,
        filename: str,
        directory: str,
        source: str = "prj",
        base_path: Path | None = None,
    ) -> Document | None:
        match = FILENAME_PATTERN.match(filename)
        if not match:
            return None
        prefix, acid, type_code, raw_title = match.groups()
        title = raw_title.replace("-", " ")
        return cls(
            prefix=prefix,
            acid=acid,
            type_code=type_code,
            title=title,
            directory=directory,
            source=source,
            base_path=base_path,
        )

    @property
    def filename(self) -> str:
        return f"{self.prefix}-{self.acid}-{self.type_code}-{self.title.replace(' ', '-')}.md"

    def _parse_cached(self) -> ParsedDocument | None:
        """Read and parse document metadata once per instance.

        Returns None if the document is unreadable or malformed.
        Applies the ACID=0000 dummy-H1 substitution so index docs with
        non-standard H1s still expose metadata fields.
        """
        if not self._parsed_loaded:
            self._parsed_loaded = True
            try:
                content = self.resolve_resource().read_text(encoding="utf-8")
                if self.acid == "0000":
                    lines = content.split("\n")
                    if lines and not H1_PATTERN.match(lines[0]):
                        dummy_h1 = f"# {self.type_code}-{self.acid}: Index"
                        content = dummy_h1 + content[len(lines[0]) :]
                self._parsed_cache = parse_metadata(content)
            except (ValueError, OSError, MalformedDocumentError):
                self._parsed_cache = None
        return self._parsed_cache

    def _metadata_value(self, key: str) -> str | None:
        """Read a single metadata field's raw value from the source file.

        Returns None if the field is absent or the document is unreadable.
        """
        parsed = self._parse_cached()
        return parsed.field(key) if parsed is not None else None

    @property
    def tags(self) -> list[str]:
        """Parse Tags metadata field. Returns [] if absent or unreadable."""
        value = self._metadata_value("Tags")
        return parse_tags(value) if value else []

    @property
    def status(self) -> str:
        """Parse Status metadata field. Returns '' if absent or unreadable."""
        return self._metadata_value("Status") or ""

    def resolve_resource(self) -> Resource:
        """Return a resource that supports read_text().

        For PKG layer: returns Traversable from importlib.resources.
        For USR/PRJ layers: returns Path object.
        """
        if self.source == "pkg":
            return (
                resources.files("fx_alfred").joinpath("rules").joinpath(self.filename)
            )
        if self.base_path:
            return self.base_path / self.filename
        raise ValueError(
            f"Cannot resolve resource for document without base_path: {self.filename}"
        )
