"""File discovery, parser dispatch, and per-file ingestion reporting."""

from __future__ import annotations

import hashlib
import mimetypes
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from studynotes.ingestion.models import (
    DocumentRecord,
    IngestionIssue,
    IngestionReport,
    SourceMetadata,
)
from studynotes.ingestion.parsers.chatgpt import ChatGPTExportError, parse_chatgpt_export
from studynotes.ingestion.parsers.documents import (
    IMAGE_TYPES,
    parse_docx,
    parse_image,
    parse_pdf,
    parse_pptx,
    parse_text_file,
)

SUPPORTED_EXTENSIONS = frozenset(
    {".json", ".pdf", ".docx", ".pptx", ".md", ".text", ".txt", *IMAGE_TYPES}
)


class IngestionService:
    """Read supplied files without changing or copying their source bytes."""

    def __init__(self, input_root: Path | str = "input") -> None:
        self.input_root = Path(input_root).expanduser().resolve()

    def ingest_directory(self, root: Path | str | None = None) -> IngestionReport:
        directory = Path(root).expanduser().resolve() if root is not None else self.input_root
        if not directory.is_dir():
            return IngestionReport(
                issues=(
                    IngestionIssue(
                        "input_directory_missing",
                        "The input directory does not exist or is not a directory.",
                        directory.as_posix(),
                    ),
                )
            )
        files = sorted(
            (path for path in directory.rglob("*") if path.is_file() and path.name != ".gitkeep"),
            key=lambda path: (
                path.relative_to(directory).as_posix().casefold(),
                path.relative_to(directory).as_posix(),
            ),
        )
        return self.ingest_paths(files)

    def ingest_paths(self, paths: Iterable[Path | str]) -> IngestionReport:
        documents: list[DocumentRecord] = []
        issues: list[IngestionIssue] = []
        for raw_path in paths:
            path = Path(raw_path).expanduser().resolve()
            if path.name == ".gitkeep":
                continue
            if not path.is_file():
                issues.append(
                    IngestionIssue(
                        "source_unavailable",
                        "The source file is missing or is not a regular file.",
                        path.as_posix(),
                    )
                )
                continue
            try:
                source = _source_metadata(path)
            except OSError:
                issues.append(
                    IngestionIssue(
                        "source_unreadable",
                        "The source file could not be read.",
                        path.as_posix(),
                    )
                )
                continue

            suffix = path.suffix.lower()
            try:
                if suffix == ".json":
                    documents.extend(parse_chatgpt_export(path, source))
                elif suffix == ".pdf":
                    document, parse_issues = parse_pdf(path, source)
                    documents.append(document)
                    issues.extend(parse_issues)
                elif suffix == ".docx":
                    document, parse_issues = parse_docx(path, source)
                    documents.append(document)
                    issues.extend(parse_issues)
                elif suffix == ".pptx":
                    document, parse_issues = parse_pptx(path, source)
                    documents.append(document)
                    issues.extend(parse_issues)
                elif suffix in IMAGE_TYPES:
                    documents.append(parse_image(path, source))
                elif suffix in {".md", ".text", ".txt"}:
                    documents.append(parse_text_file(path, source))
                else:
                    issues.append(
                        IngestionIssue(
                            "unsupported_format",
                            f"Files with the {suffix or '(no extension)'} "
                            "format are not supported.",
                            source.source_path,
                            severity="warning",
                        )
                    )
            except ChatGPTExportError as exc:
                issues.append(IngestionIssue(exc.code, str(exc), source.source_path))
            except ValueError as exc:
                if suffix == ".json":
                    code, message = "malformed_json", "The JSON file is malformed."
                elif suffix in IMAGE_TYPES:
                    code, message = "invalid_image", str(exc)
                else:
                    code, message = "parse_failed", "The file could not be parsed."
                issues.append(IngestionIssue(code, message, source.source_path))
            except (OSError, UnicodeError):
                issues.append(
                    IngestionIssue(
                        "source_unreadable",
                        "The source file could not be decoded or read.",
                        source.source_path,
                    )
                )
            except Exception as exc:
                issues.append(
                    IngestionIssue(
                        "parse_failed",
                        f"Could not parse this file ({type(exc).__name__}). "
                        "The original source has been preserved.",
                        source.source_path,
                    )
                )
        return IngestionReport(tuple(documents), tuple(issues))


def _source_metadata(path: Path) -> SourceMetadata:
    stat = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    sha256 = f"sha256:{digest.hexdigest()}"
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return SourceMetadata(
        source_id=sha256,
        source_path=path.as_posix(),
        name=path.name,
        media_type=media_type,
        size_bytes=stat.st_size,
        modified_at=datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
        sha256=sha256,
    )
