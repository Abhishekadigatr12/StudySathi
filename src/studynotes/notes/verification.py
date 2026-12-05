"""Deterministic note coverage and evidence checks."""

from __future__ import annotations

from dataclasses import dataclass

from studynotes.analysis.models import AnalysisResult
from studynotes.notes.evidence import EvidenceCatalog
from studynotes.notes.models import NoteClaim, StudyNote


@dataclass(frozen=True)
class VerificationIssue:
    code: str
    message: str
    severity: str = "warning"
    evidence_ids: tuple[str, ...] = ()
    suggested_correction: str = ""


@dataclass(frozen=True)
class VerificationReport:
    issues: tuple[VerificationIssue, ...]
    reviewed: bool = True

    @property
    def passed(self) -> bool:
        return not self.issues


def verify_note(
    note: StudyNote,
    analysis: AnalysisResult,
    catalog: EvidenceCatalog,
    semantic_issues: tuple[VerificationIssue, ...] = (),
) -> VerificationReport:
    issues = list(semantic_issues)
    claims = [
        note.overview,
        *note.learning_objectives,
        *note.takeaways,
        *note.revision_notes,
    ]
    for section in note.sections:
        claims.extend(section.claims)
        claims.extend(NoteClaim("table", table.evidence_ids) for table in section.tables)
    claims.extend(answer for _, answer in note.questions)
    note_evidence_ids = {evidence_id for claim in claims for evidence_id in claim.evidence_ids}
    for claim in claims:
        if claim.status == "supported" and not claim.evidence_ids:
            issues.append(
                VerificationIssue("missing_evidence", f"Claim lacks evidence: {claim.text[:100]}")
            )
        if claim.status == "unsupported":
            issues.append(
                VerificationIssue(
                    "unsupported_claim", f"Unverified claim retained: {claim.text[:100]}"
                )
            )
        for evidence_id in claim.evidence_ids:
            if catalog.resolve(evidence_id) is None:
                issues.append(
                    VerificationIssue(
                        "invalid_evidence", "Claim references unknown evidence.", "error"
                    )
                )
    note_text = " ".join(
        [note.title, note.overview.text]
        + [claim.text for claim in note.learning_objectives]
        + [section.title for section in note.sections]
        + [claim.text for section in note.sections for claim in section.claims]
        + [
            cell
            for section in note.sections
            for table in section.tables
            for row in (table.headers, *table.rows)
            for cell in row
        ]
        + [claim.text for claim in note.takeaways]
        + [claim.text for claim in note.revision_notes]
        + [answer.text for _, answer in note.questions]
    ).casefold()
    for topic in analysis.topics:
        if topic.name.casefold() not in note_text:
            issues.append(
                VerificationIssue(
                    "topic_coverage",
                    f"Topic not represented in note: {topic.name}",
                    evidence_ids=tuple(
                        EvidenceCatalog.id_for_reference(reference)
                        for reference in topic.source_refs
                    ),
                    suggested_correction=f"Add a source-grounded section for {topic.name}.",
                )
            )
        for subtopic in topic.subtopics:
            if subtopic.text.casefold() not in note_text:
                issues.append(
                    VerificationIssue(
                        "subtopic_coverage",
                        f"Subtopic not represented in note: {subtopic.text}",
                        evidence_ids=tuple(
                            EvidenceCatalog.id_for_reference(reference)
                            for reference in subtopic.source_refs
                        ),
                        suggested_correction=(
                            "Add this source-supported subtopic under its parent topic."
                        ),
                    )
                )
        for term in topic.terminology:
            if term.term.casefold() not in note_text:
                issues.append(
                    VerificationIssue(
                        "definition_coverage",
                        f"Definition not represented in note: {term.term}",
                        evidence_ids=tuple(
                            EvidenceCatalog.id_for_reference(reference)
                            for reference in term.source_refs
                        ),
                        suggested_correction=f"Include the source definition of {term.term}.",
                    )
                )
    for comparison in analysis.comparisons:
        for contradiction in comparison.contradictions:
            contradiction_ids = {
                EvidenceCatalog.id_for_reference(reference)
                for reference in contradiction.source_refs
            }
            if not contradiction_ids.intersection(note_evidence_ids):
                issues.append(
                    VerificationIssue(
                        "contradiction_coverage",
                        f"Source disagreement not cited in notes: {comparison.topic}",
                        evidence_ids=tuple(sorted(contradiction_ids)),
                        suggested_correction=(
                            "Describe both source positions and attach their citations."
                        ),
                    )
                )
    for uncertainty in analysis.uncertainties:
        issues.append(
            VerificationIssue("source_uncertainty", f"Source uncertainty: {uncertainty.statement}")
        )
    for unsupported in analysis.unsupported:
        issues.append(
            VerificationIssue(
                "unsupported_source_content",
                f"Unsupported source content ({unsupported.source_id}): {unsupported.reason}",
            )
        )
    for ingestion_issue in analysis.ingestion_issues:
        issues.append(
            VerificationIssue(
                "ingestion_issue",
                "Source ingestion issue "
                f"({ingestion_issue.source_path}): {ingestion_issue.message}",
            )
        )
    return VerificationReport(tuple(issues))
