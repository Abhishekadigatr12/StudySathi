"""Parsers for documents and multimodal file references."""

from __future__ import annotations

import hashlib
import mimetypes
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from docx import Document as open_docx
from docx.table import Table
from docx.text.paragraph import Paragraph
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pypdf import PdfReader

from studynotes.ingestion.models import (
    DocumentRecord,
    ImageReference,
    IngestionIssue,
    SourceMetadata,
    TextSegment,
)

IMAGE_TYPES = {
    ".bmp",
    ".gif",
    ".jpeg",
    ".jpg",
    ".png",
    ".tif",
    ".tiff",
    ".webp",
}


def parse_text_file(path: Path, source: SourceMetadata) -> DocumentRecord:
    text = path.read_text(encoding="utf-8-sig")
    segments = (TextSegment(ordinal=0, text=text, locator={"line_start": 1}),) if text else ()
    return _document(path, source, "text", segments)


def parse_pdf(
    path: Path, source: SourceMetadata
) -> tuple[DocumentRecord, tuple[IngestionIssue, ...]]:
    reader = PdfReader(path, strict=False)
    metadata = _properties_metadata(reader.metadata)
    issues: list[IngestionIssue] = []
    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except Exception:
            unlocked = 0
        if not unlocked:
            document = _document(path, source, "pdf", (), {**metadata, "page_count": 0})
            issues.append(
                _issue(
                    source,
                    "encrypted_pdf",
                    "The PDF is encrypted and could not be opened.",
                )
            )
            return document, tuple(issues)

    segments: list[TextSegment] = []
    try:
        pages = reader.pages
        page_count = len(pages)
    except Exception:
        document = _document(path, source, "pdf", (), metadata)
        issues.append(_issue(source, "invalid_pdf", "The PDF page structure could not be read."))
        return document, tuple(issues)

    for index, page in enumerate(pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            issues.append(
                _issue(
                    source,
                    "page_extraction_failed",
                    "Text could not be extracted from this PDF page.",
                    {"page": index},
                    severity="warning",
                )
            )
            continue
        if text.strip():
            segments.append(TextSegment(len(segments), text, {"page": index}))

    if page_count and not segments:
        issues.append(
            _issue(
                source,
                "no_extractable_text",
                "The PDF contains no extractable text; it may be scanned or image-only.",
                severity="warning",
            )
        )
    document = _document(
        path,
        source,
        "pdf",
        segments,
        {**metadata, "page_count": page_count},
    )
    return document, tuple(issues)


def parse_docx(
    path: Path, source: SourceMetadata
) -> tuple[DocumentRecord, tuple[IngestionIssue, ...]]:
    document = open_docx(path)
    segments: list[TextSegment] = []
    images: list[ImageReference] = []
    issues: list[IngestionIssue] = []
    paragraph_index = 0
    table_index = 0
    for item in document.iter_inner_content():
        if isinstance(item, Paragraph):
            text = item.text
            if text.strip():
                segments.append(
                    TextSegment(len(segments), text, {"paragraph": paragraph_index + 1})
                )
            paragraph_index += 1
        elif isinstance(item, Table):
            rows = [" | ".join(cell.text for cell in row.cells) for row in item.rows]
            text = "\n".join(row for row in rows if row.strip())
            if text:
                segments.append(TextSegment(len(segments), text, {"table": table_index + 1}))
            table_index += 1
    for image_index, inline_shape in enumerate(document.inline_shapes, start=1):
        try:
            relationship_id = inline_shape._inline.graphic.graphicData.pic.blipFill.blip.embed
            image_part = document.part.related_parts[relationship_id]
            locator = {
                "inline_shape": image_index,
                "package_part": str(image_part.partname).lstrip("/"),
            }
            images.append(_embedded_image_reference(source, image_part, locator))
        except Exception:
            issues.append(
                _issue(
                    source,
                    "embedded_image_unavailable",
                    "An embedded DOCX image could not be exposed for multimodal processing.",
                    {"inline_shape": image_index},
                    severity="warning",
                )
            )
    record = _document(
        path,
        source,
        "docx",
        segments,
        _properties_metadata(document.core_properties),
        images=tuple(images),
    )
    return record, tuple(issues)


def parse_pptx(
    path: Path, source: SourceMetadata
) -> tuple[DocumentRecord, tuple[IngestionIssue, ...]]:
    presentation = Presentation(path)
    segments: list[TextSegment] = []
    images: list[ImageReference] = []
    issues: list[IngestionIssue] = []
    for slide_index, slide in enumerate(presentation.slides, start=1):
        for shape_index, shape in enumerate(slide.shapes):
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    relationship_id = shape._pic.blipFill.blip.rEmbed
                    image_part = shape.part.related_part(relationship_id)
                    locator = {
                        "slide": slide_index,
                        "shape": shape_index + 1,
                        "package_part": str(image_part.partname).lstrip("/"),
                    }
                    images.append(_embedded_image_reference(source, image_part, locator))
                except Exception:
                    issues.append(
                        _issue(
                            source,
                            "embedded_image_unavailable",
                            "An embedded PPTX image could not be exposed "
                            "for multimodal processing.",
                            {"slide": slide_index, "shape": shape_index + 1},
                            severity="warning",
                        )
                    )
                continue
            if getattr(shape, "has_table", False):
                rows = [" | ".join(cell.text for cell in row.cells) for row in shape.table.rows]
                text = "\n".join(row for row in rows if row.strip())
                locator = {"slide": slide_index, "shape": shape_index + 1, "table": True}
            elif getattr(shape, "has_text_frame", False):
                text = shape.text
                locator = {"slide": slide_index, "shape": shape_index + 1}
            else:
                continue
            if text.strip():
                segments.append(TextSegment(len(segments), text, locator))
    record = _document(
        path,
        source,
        "pptx",
        segments,
        {
            **_properties_metadata(presentation.core_properties),
            "slide_count": len(presentation.slides),
        },
        images=tuple(images),
    )
    return record, tuple(issues)


def parse_image(path: Path, source: SourceMetadata) -> DocumentRecord:
    media_type = mimetypes.guess_type(path.name)[0]
    if (
        path.suffix.lower() not in IMAGE_TYPES
        or not media_type
        or not media_type.startswith("image/")
    ):
        raise ValueError("The image format is not recognized.")
    with path.open("rb") as stream:
        signature = stream.read(12)
    if not _matches_image_signature(path.suffix.lower(), signature):
        raise ValueError("The image file signature does not match its extension.")
    image = ImageReference(
        source_id=source.source_id,
        source_path=source.source_path,
        media_type=media_type,
        size_bytes=source.size_bytes,
        source_sha256=source.sha256.removeprefix("sha256:"),
        locator={"asset": 0},
    )
    return _document(path, source, "image", (), images=(image,))


def _matches_image_signature(suffix: str, signature: bytes) -> bool:
    if suffix == ".png":
        return signature.startswith(b"\x89PNG\r\n\x1a\n")
    if suffix in {".jpg", ".jpeg"}:
        return signature.startswith(b"\xff\xd8\xff")
    if suffix == ".gif":
        return signature.startswith((b"GIF87a", b"GIF89a"))
    if suffix == ".bmp":
        return signature.startswith(b"BM")
    if suffix in {".tif", ".tiff"}:
        return signature.startswith((b"II*\x00", b"MM\x00*"))
    if suffix == ".webp":
        return signature.startswith(b"RIFF") and signature[8:12] == b"WEBP"
    return False


def _properties_metadata(properties: Any) -> dict[str, Any]:
    if properties is None:
        return {}
    names = ("title", "subject", "author", "keywords", "category", "comments", "creator")
    metadata = {
        name: value
        for name in names
        if isinstance((value := getattr(properties, name, None)), str) and value.strip()
    }
    for name, attribute in (
        ("created", "created"),
        ("modified", "modified"),
        ("created", "creation_date"),
        ("modified", "modification_date"),
    ):
        value = getattr(properties, attribute, None)
        if value is not None:
            metadata.setdefault(
                name, value.isoformat() if hasattr(value, "isoformat") else str(value)
            )
    return metadata


def _embedded_image_reference(
    source: SourceMetadata, image_part: Any, locator: dict[str, Any]
) -> ImageReference:
    image_bytes = image_part.blob
    digest = hashlib.sha256(image_bytes).hexdigest()
    return ImageReference(
        source_id=f"sha256:{digest}",
        source_path=source.source_path,
        media_type=image_part.content_type,
        size_bytes=len(image_bytes),
        source_sha256=digest,
        locator=locator,
        container_part=locator["package_part"],
    )


def _document(
    path: Path,
    source: SourceMetadata,
    kind: str,
    segments: Sequence[TextSegment],
    metadata: dict[str, Any] | None = None,
    images: tuple[ImageReference, ...] = (),
) -> DocumentRecord:
    return DocumentRecord(
        document_id=source.source_id,
        kind=kind,
        title=path.stem,
        source=source,
        metadata=metadata or {},
        segments=tuple(segments),
        images=images,
    )


def _issue(
    source: SourceMetadata,
    code: str,
    message: str,
    locator: dict[str, Any] | None = None,
    *,
    severity: str = "error",
) -> IngestionIssue:
    return IngestionIssue(code, message, source.source_path, severity, locator or {})
