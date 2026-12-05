"""Provider-neutral source ingestion interfaces."""

from studynotes.ingestion.models import (
    ConversationMessage,
    DocumentRecord,
    ImageReference,
    IngestionIssue,
    IngestionReport,
    SourceMetadata,
    TextSegment,
)
from studynotes.ingestion.service import IngestionService

__all__ = [
    "ConversationMessage",
    "DocumentRecord",
    "ImageReference",
    "IngestionIssue",
    "IngestionReport",
    "IngestionService",
    "SourceMetadata",
    "TextSegment",
]
