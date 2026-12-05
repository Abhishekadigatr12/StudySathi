"""Safe, atomic output management under the ignored output tree."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True)
class NoteOutput:
    markdown_path: Path
    metadata_path: Path


class OutputManager:
    def __init__(self, root: Path | str = "output") -> None:
        self.root = Path(root).resolve()

    def write_markdown(
        self,
        title: str,
        markdown: str,
        *,
        run_id: str,
        detail_level: str,
        report: dict | None = None,
    ) -> NoteOutput:
        folder = (self.root / "markdown").resolve()
        folder.mkdir(parents=True, exist_ok=True)
        stem = _slug(title)
        target = _unique_path(folder, stem, ".md")
        _atomic_write(target, markdown)
        metadata = {
            "run_id": run_id,
            "detail_level": detail_level,
            "created_at": datetime.now(UTC).isoformat(),
            "markdown_sha256": hashlib.sha256(markdown.encode("utf-8")).hexdigest(),
            "verification": report or {},
        }
        sidecar = target.with_suffix(".metadata.json")
        _atomic_write(sidecar, json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
        return NoteOutput(target, sidecar)


def _slug(title: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9]+", "-", title.strip().lower()).strip("-")
    return value[:72].rstrip("-") or "study-notes"


def _unique_path(folder: Path, stem: str, suffix: str) -> Path:
    target = (folder / f"{stem}{suffix}").resolve()
    if target.parent != folder:
        raise ValueError("Output path escapes the configured folder.")
    counter = 2
    while target.exists() or target.with_suffix(".metadata.json").exists():
        target = folder / f"{stem}-{counter}{suffix}"
        counter += 1
    return target


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
    ) as handle:
        temporary = Path(handle.name)
        handle.write(content)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
