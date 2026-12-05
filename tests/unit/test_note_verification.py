import json

from studynotes.analysis.models import (
    AnalysisResult,
    AttributedText,
    Comparison,
    SourceAnalysis,
    SourceReference,
    Term,
    Topic,
)
from studynotes.notes.evidence import EvidenceCatalog
from studynotes.notes.models import StudyNote
from studynotes.notes.verification import verify_note


def test_reports_missing_subtopics_definitions_and_contradictions():
    refs = [SourceReference("s", index, {"page": index + 1}) for index in range(4)]
    analysis = AnalysisResult(
        source_analyses=(SourceAnalysis("s", "summary", "pdf", (refs[0],), "source.pdf"),),
        topics=(
            Topic(
                "Plants",
                "Growth",
                (AttributedText("Leaf structure", (refs[1],)),),
                (Term("chlorophyll", "green pigment", (refs[2],)),),
                (),
                (refs[0],),
            ),
        ),
        comparisons=(
            Comparison(
                "Photosynthesis",
                (),
                (),
                (AttributedText("Sources disagree about the rate", (refs[3],)),),
                (),
                (refs[3],),
            ),
        ),
    )
    catalog = EvidenceCatalog.from_analysis(analysis)
    note_json = {
        "title": "Plants",
        "overview": claim(catalog.records[0].id),
        "learning_objectives": [],
        "sections": [],
        "takeaways": [
            {
                "text": "An unverified statement.",
                "evidence_ids": [],
                "status": "unsupported",
                "explanation": "The source does not confirm this.",
            }
        ],
        "revision_notes": [],
        "questions": [],
    }
    note = StudyNote.from_json(json.dumps(note_json), catalog)
    report = verify_note(note, analysis, catalog)
    codes = {issue.code for issue in report.issues}
    assert {
        "subtopic_coverage",
        "definition_coverage",
        "contradiction_coverage",
        "unsupported_claim",
    } <= codes
    contradiction = next(i for i in report.issues if i.code == "contradiction_coverage")
    assert contradiction.evidence_ids
    assert contradiction.suggested_correction


def claim(evidence_id):
    return {
        "text": "A source-supported overview.",
        "evidence_ids": [evidence_id],
        "status": "supported",
        "explanation": "",
    }
