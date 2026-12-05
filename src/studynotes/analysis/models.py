"""Validated intermediate analysis records and structured response schemas."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class SourceReference:
    source_id: str
    segment_ordinal: int | None
    locator: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "segment_ordinal": self.segment_ordinal,
            "locator": self.locator,
        }


@dataclass(frozen=True)
class AttributedText:
    text: str
    source_refs: tuple[SourceReference, ...]


@dataclass(frozen=True)
class SourceAnalysis:
    source_id: str
    summary: str
    kind: str
    source_refs: tuple[SourceReference, ...]
    title: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Term:
    term: str
    definition: str
    source_refs: tuple[SourceReference, ...]


@dataclass(frozen=True)
class Example:
    description: str
    source_refs: tuple[SourceReference, ...]


@dataclass(frozen=True)
class Topic:
    name: str
    description: str
    subtopics: tuple[AttributedText, ...]
    terminology: tuple[Term, ...]
    examples: tuple[Example, ...]
    source_refs: tuple[SourceReference, ...]


@dataclass(frozen=True)
class Explanation:
    concept: str
    explanation: str
    uncertainty: str | None
    source_refs: tuple[SourceReference, ...]


@dataclass(frozen=True)
class Comparison:
    topic: str
    agreements: tuple[AttributedText, ...]
    differences: tuple[AttributedText, ...]
    contradictions: tuple[AttributedText, ...]
    missing_context: tuple[AttributedText, ...]
    source_refs: tuple[SourceReference, ...]


@dataclass(frozen=True)
class Uncertainty:
    statement: str
    reason: str
    source_refs: tuple[SourceReference, ...]


@dataclass(frozen=True)
class UnsupportedContent:
    source_id: str
    reason: str
    locator: dict[str, Any]
    segment_ordinal: int | None = None


@dataclass(frozen=True)
class AnalysisIssue:
    code: str
    message: str
    source_path: str
    locator: dict[str, Any]


@dataclass(frozen=True)
class AnalysisResult:
    source_analyses: tuple[SourceAnalysis, ...] = ()
    understood_claims: tuple[AttributedText, ...] = ()
    topics: tuple[Topic, ...] = ()
    explanations: tuple[Explanation, ...] = ()
    comparisons: tuple[Comparison, ...] = ()
    uncertainties: tuple[Uncertainty, ...] = ()
    unsupported: tuple[UnsupportedContent, ...] = ()
    models: tuple[tuple[str, str, str], ...] = ()
    ingestion_issues: tuple[AnalysisIssue, ...] = ()

    @classmethod
    def from_json(cls, text: str, known_references: Iterable[SourceReference]) -> AnalysisResult:
        value = _decode(text)
        required = {
            "source_analyses",
            "understood_claims",
            "topics",
            "explanations",
            "comparisons",
            "uncertainties",
            "unsupported",
        }
        _require_keys(value, required)
        if set(value) != required:
            raise ValueError("Analysis result contains unexpected fields.")
        known_references = tuple(known_references)
        known = {_reference_key(reference) for reference in known_references}
        allowed_sources = {reference.source_id for reference in known_references}
        return cls(
            source_analyses=tuple(
                _source_analysis(row, allowed_sources, known)
                for row in _rows(value, "source_analyses")
            ),
            understood_claims=tuple(
                _attributed(row, known) for row in _rows(value, "understood_claims")
            ),
            topics=tuple(_topic(row, known) for row in _rows(value, "topics")),
            explanations=tuple(_explanation(row, known) for row in _rows(value, "explanations")),
            comparisons=tuple(_comparison(row, known) for row in _rows(value, "comparisons")),
            uncertainties=tuple(_uncertainty(row, known) for row in _rows(value, "uncertainties")),
            unsupported=tuple(
                _unsupported(row, allowed_sources, known) for row in _rows(value, "unsupported")
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of the validated analysis."""
        return asdict(self)


def stage_schema(stage: str) -> dict[str, Any]:
    """Return a strict provider JSON schema for one logical role's output."""
    fields: dict[str, dict[str, Any]] = {
        "source_analysis": {
            "source_analyses": {"type": "array", "items": _source_schema()},
            "understood_claims": {"type": "array", "items": _attributed_schema()},
            "unsupported": {"type": "array", "items": _unsupported_schema()},
        },
        "topic_extraction": {"topics": {"type": "array", "items": _topic_schema()}},
        "explanation": {"explanations": {"type": "array", "items": _explanation_schema()}},
        "cross_source_synthesis": {
            "comparisons": {"type": "array", "items": _comparison_schema()},
            "uncertainties": {"type": "array", "items": _uncertainty_schema()},
            "unsupported": {"type": "array", "items": _unsupported_schema()},
        },
    }
    if stage not in fields:
        raise ValueError(f"Unknown analysis stage: {stage}")
    properties = fields[stage]
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def parse_stage(
    stage: str, text: str, known_references: tuple[SourceReference, ...]
) -> dict[str, Any]:
    """Decode one stage response and validate its shape and source traceability."""
    full = {
        "source_analyses": [],
        "understood_claims": [],
        "topics": [],
        "explanations": [],
        "comparisons": [],
        "uncertainties": [],
        "unsupported": [],
    }
    output = _decode(text)
    schema_keys = set(stage_schema(stage)["required"])
    if set(output) != schema_keys:
        raise ValueError(f"Malformed {stage} output fields.")
    full.update(output)
    parsed = AnalysisResult.from_json(json.dumps(full), known_references)
    return {key: getattr(parsed, key) for key in schema_keys}


def _decode(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Model response must be valid JSON.") from exc
    if not isinstance(value, dict):
        raise ValueError("Model response must be a JSON object.")
    return value


def _require_keys(value: dict[str, Any], required: set[str]) -> None:
    if not required.issubset(value):
        missing = ", ".join(sorted(required - value.keys()))
        raise ValueError(f"Analysis result is missing required fields: {missing}.")


def _rows(value: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = value.get(key)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"Analysis field '{key}' must be an array of objects.")
    return rows


def _exact_keys(row: dict[str, Any], expected: set[str]) -> None:
    if set(row) != expected:
        raise ValueError("Model response contains missing or unexpected fields.")


def _string(row: dict[str, Any], key: str, *, optional: bool = False) -> str | None:
    value = row.get(key)
    if optional and value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Analysis field '{key}' must be a non-empty string.")
    return value


def _reference_key(reference: SourceReference) -> str:
    return json.dumps(reference.to_dict(), sort_keys=True, separators=(",", ":"))


def _references(row: dict[str, Any], known: set[str]) -> tuple[SourceReference, ...]:
    values = row.get("source_refs")
    if not isinstance(values, list) or not values:
        raise ValueError("Each attributed analysis claim requires source_refs.")
    result: list[SourceReference] = []
    for value in values:
        if not isinstance(value, dict):
            raise ValueError("Each source reference must be an object.")
        _exact_keys(value, {"source_id", "segment_ordinal", "locator"})
        ordinal = value["segment_ordinal"]
        if ordinal is not None and (not isinstance(ordinal, int) or isinstance(ordinal, bool)):
            raise ValueError("Source reference segment_ordinal must be an integer or null.")
        if not isinstance(value["locator"], dict):
            raise ValueError("Source reference locator must be an object.")
        reference = SourceReference(
            _string(value, "source_id"),
            ordinal,
            value["locator"],
        )
        if _reference_key(reference) not in known:
            raise ValueError("Analysis contains an unknown source reference.")
        result.append(reference)
    return tuple(result)


def _source_analysis(row: dict[str, Any], sources: set[str], known: set[str]) -> SourceAnalysis:
    _exact_keys(row, {"source_id", "summary", "kind", "source_refs"})
    source_id = _string(row, "source_id")
    if source_id not in sources:
        raise ValueError("Analysis contains an unknown source reference.")
    references = _references(row, known)
    if any(reference.source_id != source_id for reference in references):
        raise ValueError("Source analysis references a different source.")
    return SourceAnalysis(source_id, _string(row, "summary"), _string(row, "kind"), references)


def _attributed(row: dict[str, Any], known: set[str]) -> AttributedText:
    _exact_keys(row, {"text", "source_refs"})
    return AttributedText(_string(row, "text"), _references(row, known))


def _term(row: dict[str, Any], known: set[str]) -> Term:
    _exact_keys(row, {"term", "definition", "source_refs"})
    return Term(_string(row, "term"), _string(row, "definition"), _references(row, known))


def _example(row: dict[str, Any], known: set[str]) -> Example:
    _exact_keys(row, {"description", "source_refs"})
    return Example(_string(row, "description"), _references(row, known))


def _topic(row: dict[str, Any], known: set[str]) -> Topic:
    _exact_keys(row, {"name", "description", "subtopics", "terminology", "examples", "source_refs"})
    return Topic(
        _string(row, "name"),
        _string(row, "description"),
        tuple(_attributed(item, known) for item in _rows(row, "subtopics")),
        tuple(_term(item, known) for item in _rows(row, "terminology")),
        tuple(_example(item, known) for item in _rows(row, "examples")),
        _references(row, known),
    )


def _explanation(row: dict[str, Any], known: set[str]) -> Explanation:
    _exact_keys(row, {"concept", "explanation", "uncertainty", "source_refs"})
    return Explanation(
        _string(row, "concept"),
        _string(row, "explanation"),
        _string(row, "uncertainty", optional=True),
        _references(row, known),
    )


def _comparison(row: dict[str, Any], known: set[str]) -> Comparison:
    _exact_keys(
        row,
        {"topic", "agreements", "differences", "contradictions", "missing_context", "source_refs"},
    )
    return Comparison(
        _string(row, "topic"),
        tuple(_attributed(item, known) for item in _rows(row, "agreements")),
        tuple(_attributed(item, known) for item in _rows(row, "differences")),
        tuple(_attributed(item, known) for item in _rows(row, "contradictions")),
        tuple(_attributed(item, known) for item in _rows(row, "missing_context")),
        _references(row, known),
    )


def _uncertainty(row: dict[str, Any], known: set[str]) -> Uncertainty:
    _exact_keys(row, {"statement", "reason", "source_refs"})
    return Uncertainty(_string(row, "statement"), _string(row, "reason"), _references(row, known))


def _unsupported(row: dict[str, Any], sources: set[str], known: set[str]) -> UnsupportedContent:
    _exact_keys(row, {"source_id", "reason", "segment_ordinal", "locator"})
    source_id = _string(row, "source_id")
    if source_id not in sources:
        raise ValueError("Analysis contains an unknown source reference.")
    locator = row.get("locator", {})
    if not isinstance(locator, dict):
        raise ValueError("Unsupported content locator must be an object.")
    ordinal = row["segment_ordinal"]
    if ordinal is not None and (not isinstance(ordinal, int) or isinstance(ordinal, bool)):
        raise ValueError("Unsupported content segment_ordinal must be an integer or null.")
    if locator or ordinal is not None:
        reference = SourceReference(source_id, ordinal, locator)
        if _reference_key(reference) not in known:
            raise ValueError("Unsupported content contains an unknown source locator.")
    return UnsupportedContent(source_id, _string(row, "reason"), locator, ordinal)


def _ref_schema() -> dict[str, Any]:
    return _object(
        {
            "source_id": {"type": "string"},
            "segment_ordinal": {"type": ["integer", "null"]},
            "locator": {"type": "object"},
        },
        ["source_id", "segment_ordinal", "locator"],
    )


def _attributed_schema() -> dict[str, Any]:
    return _object(
        {"text": {"type": "string"}, "source_refs": _array(_ref_schema())}, ["text", "source_refs"]
    )


def _source_schema() -> dict[str, Any]:
    return _object(
        {
            "source_id": {"type": "string"},
            "summary": {"type": "string"},
            "kind": {"type": "string"},
            "source_refs": _array(_ref_schema()),
        },
        ["source_id", "summary", "kind", "source_refs"],
    )


def _term_schema() -> dict[str, Any]:
    return _object(
        {
            "term": {"type": "string"},
            "definition": {"type": "string"},
            "source_refs": _array(_ref_schema()),
        },
        ["term", "definition", "source_refs"],
    )


def _example_schema() -> dict[str, Any]:
    return _object(
        {"description": {"type": "string"}, "source_refs": _array(_ref_schema())},
        ["description", "source_refs"],
    )


def _topic_schema() -> dict[str, Any]:
    return _object(
        {
            "name": {"type": "string"},
            "description": {"type": "string"},
            "subtopics": _array(_attributed_schema()),
            "terminology": _array(_term_schema()),
            "examples": _array(_example_schema()),
            "source_refs": _array(_ref_schema()),
        },
        ["name", "description", "subtopics", "terminology", "examples", "source_refs"],
    )


def _explanation_schema() -> dict[str, Any]:
    return _object(
        {
            "concept": {"type": "string"},
            "explanation": {"type": "string"},
            "uncertainty": {"type": ["string", "null"]},
            "source_refs": _array(_ref_schema()),
        },
        ["concept", "explanation", "uncertainty", "source_refs"],
    )


def _comparison_schema() -> dict[str, Any]:
    return _object(
        {
            "topic": {"type": "string"},
            "agreements": _array(_attributed_schema()),
            "differences": _array(_attributed_schema()),
            "contradictions": _array(_attributed_schema()),
            "missing_context": _array(_attributed_schema()),
            "source_refs": _array(_ref_schema()),
        },
        ["topic", "agreements", "differences", "contradictions", "missing_context", "source_refs"],
    )


def _uncertainty_schema() -> dict[str, Any]:
    return _object(
        {
            "statement": {"type": "string"},
            "reason": {"type": "string"},
            "source_refs": _array(_ref_schema()),
        },
        ["statement", "reason", "source_refs"],
    )


def _unsupported_schema() -> dict[str, Any]:
    return _object(
        {
            "source_id": {"type": "string"},
            "reason": {"type": "string"},
            "segment_ordinal": {"type": ["integer", "null"]},
            "locator": {"type": "object"},
        },
        ["source_id", "reason", "segment_ordinal", "locator"],
    )


def _array(items: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": items}


def _object(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }
