"""Shared, provider-neutral records produced by source ingestion."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from zipfile import ZipFile


@dataclass(frozen=True)
class SourceMetadata:
    source_id: str
    source_path: str
    name: str
    media_type: str
    size_bytes: int
    modified_at: str
    sha256: str


@dataclass(frozen=True)
class TextSegment:
    ordinal: int
    text: str
    locator: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ImageReference:
    source_id: str
    source_path: str
    media_type: str
    size_bytes: int
    source_sha256: str
    locator: dict[str, Any] = field(default_factory=dict)
    container_part: str | None = None

    def read_bytes(self) -> bytes:
        """Read the original image bytes for a future multimodal consumer."""
        if self.container_part is not None:
            with ZipFile(self.source_path) as archive:
                return archive.read(self.container_part)
        return Path(self.source_path).read_bytes()


@dataclass(frozen=True)
class ConversationMessage:
    message_id: str
    role: str
    content: str
    order: int
    parent_id: str | None = None
    child_ids: tuple[str, ...] = ()
    active_path: bool = False
    created_at: Any = None
    author: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    content_parts: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class DocumentRecord:
    document_id: str
    kind: str
    title: str
    source: SourceMetadata
    metadata: dict[str, Any] = field(default_factory=dict)
    segments: tuple[TextSegment, ...] = ()
    images: tuple[ImageReference, ...] = ()
    messages: tuple[ConversationMessage, ...] = ()


@dataclass(frozen=True)
class IngestionIssue:
    code: str
    message: str
    source_path: str
    severity: str = "error"
    locator: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class IngestionReport:
    documents: tuple[DocumentRecord, ...] = ()
    issues: tuple[IngestionIssue, ...] = ()

    @property
    def summary(self) -> dict[str, int]:
        seen = {document.source.source_path for document in self.documents}
        seen.update(issue.source_path for issue in self.issues)
        ingested = {document.source.source_path for document in self.documents}
        with_issues = {issue.source_path for issue in self.issues}
        return {
            "files_seen": len(seen),
            "files_ingested": len(ingested),
            "files_with_issues": len(with_issues),
            "documents_created": len(self.documents),
            "issues": len(self.issues),
        }

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report without reading source contents."""
        return {
            "summary": self.summary,
            "documents": [asdict(document) for document in self.documents],
            "issues": [asdict(issue) for issue in self.issues],
        }
