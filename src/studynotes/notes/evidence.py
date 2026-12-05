"""Local evidence catalog; generated citations always resolve to analysis references."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from studynotes.analysis.models import AnalysisResult, SourceReference


@dataclass(frozen=True)
class Evidence:
    id: str
    text: str
    source_id: str
    source_name: str
    locator: dict


class EvidenceCatalog:
    def __init__(self, records: tuple[Evidence, ...]):
        self.records = records
        self._by_id = {record.id: record for record in records}

    @classmethod
    def from_analysis(cls, analysis: AnalysisResult) -> EvidenceCatalog:
        source_names = {
            source.source_id: source.title or source.source_id
            for source in analysis.source_analyses
        }
        rows: dict[str, Evidence] = {}

        def add(text: str, refs: tuple[SourceReference, ...]) -> None:
            for ref in refs:
                key = json.dumps(
                    ref.to_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":")
                )
                identifier = "ev-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
                rows.setdefault(
                    identifier,
                    Evidence(
                        identifier,
                        text,
                        ref.source_id,
                        source_names.get(ref.source_id, ref.source_id),
                        ref.locator,
                    ),
                )

        for item in analysis.source_analyses:
            add(item.summary, item.source_refs)
        for item in analysis.understood_claims:
            add(item.text, item.source_refs)
        for topic in analysis.topics:
            add(f"{topic.name}: {topic.description}", topic.source_refs)
            for item in topic.subtopics:
                add(item.text, item.source_refs)
            for item in topic.terminology:
                add(f"{item.term}: {item.definition}", item.source_refs)
            for item in topic.examples:
                add(item.description, item.source_refs)
        for item in analysis.explanations:
            add(f"{item.concept}: {item.explanation}", item.source_refs)
        for item in analysis.comparisons:
            for collection in (
                item.agreements,
                item.differences,
                item.contradictions,
                item.missing_context,
            ):
                for claim in collection:
                    add(claim.text, claim.source_refs)
        for item in analysis.uncertainties:
            add(f"{item.statement}: {item.reason}", item.source_refs)
        return cls(tuple(rows[key] for key in sorted(rows)))

    def resolve(self, evidence_id: str) -> Evidence | None:
        return self._by_id.get(evidence_id)

    @staticmethod
    def id_for_reference(reference: SourceReference) -> str:
        key = json.dumps(
            reference.to_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":")
        )
        return "ev-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]

    def prompt_data(self) -> list[dict]:
        return [
            {"id": row.id, "text": row.text, "source": row.source_name, "locator": row.locator}
            for row in self.records
        ]
