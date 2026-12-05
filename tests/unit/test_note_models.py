import json

import pytest

from studynotes.analysis.models import AnalysisResult, SourceAnalysis, SourceReference
from studynotes.notes.evidence import EvidenceCatalog
from studynotes.notes.models import StudyNote


def test_study_note_rejects_unknown_evidence_id():
    ref = SourceReference("s", 0, {"page": 1})
    catalog = EvidenceCatalog.from_analysis(
        AnalysisResult(source_analyses=(SourceAnalysis("s", "Summary", "pdf", (ref,), "a.pdf"),))
    )
    raw = {
        "title": "Notes",
        "overview": "Overview",
        "learning_objectives": [],
        "sections": [],
        "takeaways": [],
        "revision_notes": [],
        "questions": [],
    }
    raw["overview"] = {
        "text": "Overview",
        "evidence_ids": ["fake"],
        "status": "supported",
        "explanation": "",
    }
    with pytest.raises(ValueError, match="unknown evidence"):
        StudyNote.from_json(json.dumps(raw), catalog)


def test_study_note_requires_exact_shape_and_valid_status():
    with pytest.raises(ValueError, match="exactly"):
        StudyNote.from_json('{"title":"Only"}', EvidenceCatalog.from_analysis(AnalysisResult()))
