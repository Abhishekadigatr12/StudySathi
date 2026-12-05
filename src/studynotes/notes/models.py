"""Strict note output contracts and evidence ID validation."""

from __future__ import annotations

import json
from dataclasses import dataclass

from studynotes.notes.evidence import EvidenceCatalog

STATUSES = {"supported", "inferred", "unsupported"}


@dataclass(frozen=True)
class NoteClaim:
    text: str
    evidence_ids: tuple[str, ...]
    status: str = "supported"
    explanation: str = ""


@dataclass(frozen=True)
class NoteSection:
    title: str
    claims: tuple[NoteClaim, ...]
    tables: tuple[NoteTable, ...] = ()


@dataclass(frozen=True)
class NoteTable:
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class StudyNote:
    title: str
    overview: NoteClaim
    learning_objectives: tuple[NoteClaim, ...]
    sections: tuple[NoteSection, ...]
    takeaways: tuple[NoteClaim, ...]
    revision_notes: tuple[NoteClaim, ...]
    questions: tuple[tuple[str, NoteClaim], ...]

    @classmethod
    def from_json(cls, text: str, catalog: EvidenceCatalog) -> StudyNote:
        try:
            value = json.loads(text)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Note response must be valid JSON.") from exc
        required = {
            "title",
            "overview",
            "learning_objectives",
            "sections",
            "takeaways",
            "revision_notes",
            "questions",
        }
        if not isinstance(value, dict) or set(value) != required:
            raise ValueError("Note response must contain exactly the required fields.")
        title = _text(value["title"])
        overview = _claim(value["overview"], catalog)
        objectives = _claims(value["learning_objectives"], catalog)
        sections = []
        if not isinstance(value["sections"], list):
            raise ValueError("Note sections must be an array.")
        for row in value["sections"]:
            if (
                not isinstance(row, dict)
                or set(row) != {"title", "claims", "tables"}
                or not isinstance(row["claims"], list)
                or not isinstance(row["tables"], list)
            ):
                raise ValueError("Note section has invalid fields.")
            sections.append(
                NoteSection(
                    _text(row["title"]),
                    tuple(_claim(c, catalog) for c in row["claims"]),
                    tuple(_table(table, catalog) for table in row["tables"]),
                )
            )
        takeaways = _claims(value["takeaways"], catalog)
        revision = _claims(value["revision_notes"], catalog)
        questions = value["questions"]
        if not isinstance(questions, list):
            raise ValueError("Questions must be an array.")
        parsed_questions = []
        for row in questions:
            if not isinstance(row, dict) or set(row) != {"question", "answer"}:
                raise ValueError("Question has invalid fields.")
            parsed_questions.append((_text(row["question"]), _claim(row["answer"], catalog)))
        return cls(
            title,
            overview,
            objectives,
            tuple(sections),
            takeaways,
            revision,
            tuple(parsed_questions),
        )


def _text(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Note text must be non-empty.")
    return value.strip()


def _claim(value, catalog: EvidenceCatalog) -> NoteClaim:
    if not isinstance(value, dict) or set(value) != {
        "text",
        "evidence_ids",
        "status",
        "explanation",
    }:
        raise ValueError("Note claim has invalid fields.")
    text = _text(value["text"])
    ids = value["evidence_ids"]
    status = value["status"]
    explanation = value["explanation"]
    if not isinstance(ids, list) or any(
        not isinstance(i, str) or not catalog.resolve(i) for i in ids
    ):
        raise ValueError("Note claim contains unknown evidence ID.")
    if not isinstance(status, str) or status not in STATUSES or not isinstance(explanation, str):
        raise ValueError("Note claim has invalid status or explanation.")
    if status == "supported" and not ids:
        raise ValueError("Supported note claims require evidence.")
    return NoteClaim(text, tuple(ids), status, explanation)


def _claims(value, catalog):
    if not isinstance(value, list):
        raise ValueError("Note claims must be an array.")
    return tuple(_claim(item, catalog) for item in value)


def _table(value, catalog):
    if not isinstance(value, dict) or set(value) != {"headers", "rows", "evidence_ids"}:
        raise ValueError("Note table has invalid fields.")
    headers = value["headers"]
    rows = value["rows"]
    ids = value["evidence_ids"]
    if (
        not isinstance(headers, list)
        or not headers
        or any(not isinstance(cell, str) for cell in headers)
        or not isinstance(rows, list)
        or any(
            not isinstance(row, list)
            or len(row) != len(headers)
            or any(not isinstance(cell, str) for cell in row)
            for row in rows
        )
        or not isinstance(ids, list)
        or any(
            not isinstance(identifier, str) or not catalog.resolve(identifier) for identifier in ids
        )
    ):
        raise ValueError("Note table contains invalid cells or unknown evidence ID.")
    if not ids:
        raise ValueError("Note tables require source evidence.")
    return NoteTable(tuple(headers), tuple(tuple(row) for row in rows), tuple(ids))
