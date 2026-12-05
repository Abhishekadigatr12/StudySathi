"""Bounded, source-locator-preserving document preparation."""

from __future__ import annotations

from dataclasses import dataclass

from studynotes.analysis.models import SourceReference
from studynotes.ingestion.models import DocumentRecord, ImageReference


@dataclass(frozen=True)
class SourceChunk:
    source_id: str
    kind: str
    title: str
    text: str
    references: tuple[SourceReference, ...]
    images: tuple[ImageReference, ...] = ()


def build_source_chunks(
    document: DocumentRecord, max_chars: int = 12_000
) -> tuple[SourceChunk, ...]:
    """Split source text to a bounded size while retaining segment/message locators."""
    if max_chars < 1:
        raise ValueError("max_chars must be positive.")
    if document.messages:
        segments = [
            (
                message.order,
                _message_text(message),
                {
                    "message_id": message.message_id,
                    "order": message.order,
                    "role": message.role,
                    "active_path": message.active_path,
                },
            )
            for message in document.messages
        ]
    else:
        segments = [
            (segment.ordinal, segment.text, segment.locator) for segment in document.segments
        ]
    chunks: list[SourceChunk] = []
    for ordinal, text, locator in segments:
        for piece, start, end in _split(text, max_chars):
            chunk_locator = {**locator, "char_start": start, "char_end": end}
            reference = SourceReference(document.source.source_id, ordinal, chunk_locator)
            chunks.append(
                SourceChunk(
                    document.source.source_id, document.kind, document.title, piece, (reference,)
                )
            )
    if document.images:
        image_refs = tuple(
            SourceReference(document.source.source_id, None, image.locator)
            for image in document.images
        )
        for start in range(0, len(document.images), 1):
            chunks.append(
                SourceChunk(
                    document.source.source_id,
                    document.kind,
                    document.title,
                    "",
                    (image_refs[start],),
                    (document.images[start],),
                )
            )
    if not chunks:
        chunks.append(SourceChunk(document.source.source_id, document.kind, document.title, "", ()))
    return tuple(chunks)


def _split(text: str, max_chars: int) -> tuple[tuple[str, int, int], ...]:
    leading = len(text) - len(text.lstrip())
    text = text.strip()
    if not text:
        return ()
    pieces: list[tuple[str, int, int]] = []
    offset = leading
    while len(text) > max_chars:
        boundary = text.rfind(" ", 0, max_chars + 1)
        if boundary <= 0:
            boundary = max_chars
        raw_piece = text[:boundary]
        piece = raw_piece.strip()
        piece_start = offset + len(raw_piece) - len(raw_piece.lstrip())
        pieces.append((piece, piece_start, piece_start + len(piece)))
        remainder = text[boundary:]
        trim = len(remainder) - len(remainder.lstrip())
        offset += boundary + trim
        text = remainder.lstrip()
    if text:
        pieces.append((text, offset, offset + len(text)))
    return tuple(pieces)


def _message_text(message) -> str:
    branch = "" if message.active_path else " (non-active branch)"
    return f"{message.role}{branch}: {message.content}"
