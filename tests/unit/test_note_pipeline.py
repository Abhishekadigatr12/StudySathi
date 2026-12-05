import json

import pytest

from studynotes.ai.checkpoints.manager import CheckpointStore
from studynotes.analysis.models import AnalysisResult, SourceAnalysis, SourceReference, Topic
from studynotes.notes.evidence import EvidenceCatalog
from studynotes.notes.pipeline import StudyNotePipeline


class FakeRouter:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []
        self.requests = []

    def execute(self, request):
        self.calls.append(request.stage)
        self.requests.append(request)
        text = self.responses[request.stage]
        if isinstance(text, Exception):
            raise text
        return type(
            "Response",
            (),
            {
                "text": text,
                "provider": "fake",
                "model": "synthetic",
                "usage": type("Usage", (), {"input_tokens": 1, "output_tokens": 1})(),
                "duration_seconds": 0.0,
            },
        )()


def test_pipeline_preserves_analysis_and_corrects_once(tmp_path):
    ref = SourceReference("s", 0, {"page": 1})
    analysis = AnalysisResult(
        source_analyses=(SourceAnalysis("s", "Summary", "pdf", (ref,), "source.pdf"),),
        topics=(Topic("Cells", "Basic unit", (), (), (), (ref,)),),
    )
    evidence_id = EvidenceCatalog.from_analysis(analysis).records[0].id

    def note(with_topic):
        return json.dumps(
            {
                "title": "Cell Notes",
                "overview": {
                    "text": "Overview summary.",
                    "evidence_ids": [evidence_id],
                    "status": "supported",
                    "explanation": "",
                },
                "learning_objectives": [],
                "sections": [{"title": "Cells", "claims": [claim(evidence_id)], "tables": []}]
                if with_topic
                else [],
                "takeaways": [],
                "revision_notes": [],
                "questions": [],
            }
        )

    router = FakeRouter(
        {
            "note_outline": json.dumps(
                {
                    "learning_objectives": [],
                    "sections": [{"title": "Cells", "subtopics": [], "dependencies": []}],
                }
            ),
            "note_draft": note(False),
            "note_review": '{"issues":[]}',
            "note_correction": note(True),
            "note_correction_review": '{"issues":[]}',
        }
    )
    result = StudyNotePipeline(
        router, checkpoints=CheckpointStore(tmp_path), max_corrections=1
    ).generate(analysis, "synthetic", "standard")
    assert result.corrections == 1
    assert result.verification.passed
    assert result.to_report()["stages"][0] == {
        "stage": "note_outline",
        "provider": "fake",
        "model": "synthetic",
        "input_tokens": 1,
        "output_tokens": 1,
    }
    assert router.calls == [
        "note_outline",
        "note_draft",
        "note_review",
        "note_correction",
        "note_correction_review",
    ]


def test_invalid_draft_is_not_checkpointed(tmp_path):
    ref = SourceReference("s", 0, {"page": 1})
    analysis = AnalysisResult(
        source_analyses=(SourceAnalysis("s", "Summary", "pdf", (ref,), "source.pdf"),)
    )
    router = FakeRouter(
        {
            "note_outline": '{"learning_objectives":[],"sections":[]}',
            "note_draft": "not JSON",
            "note_review": '{"issues":[]}',
        }
    )
    store = CheckpointStore(tmp_path)
    with pytest.raises(ValueError, match="valid JSON"):
        StudyNotePipeline(router, checkpoints=store, max_corrections=0).generate(
            analysis, "bad-run"
        )
    assert store.get("bad-run", "note_draft", _fingerprint_for_draft(store, router)) is None


def test_interrupted_review_resumes_from_completed_stages(tmp_path):
    ref = SourceReference("s", 0, {"page": 1})
    analysis = AnalysisResult(
        source_analyses=(SourceAnalysis("s", "Summary", "pdf", (ref,), "source.pdf"),)
    )
    evidence_id = EvidenceCatalog.from_analysis(analysis).records[0].id
    outline = '{"learning_objectives":[],"sections":[]}'
    note = json.dumps(
        {
            "title": "Notes",
            "overview": claim(evidence_id),
            "learning_objectives": [],
            "sections": [],
            "takeaways": [],
            "revision_notes": [],
            "questions": [],
        }
    )
    store = CheckpointStore(tmp_path)
    interrupted = FakeRouter(
        {"note_outline": outline, "note_draft": note, "note_review": RuntimeError("offline")}
    )
    with pytest.raises(RuntimeError, match="offline"):
        StudyNotePipeline(interrupted, checkpoints=store, max_corrections=0).generate(
            analysis, "resume"
        )
    resumed = FakeRouter(
        {"note_outline": outline, "note_draft": note, "note_review": '{"issues":[]}'}
    )
    result = StudyNotePipeline(resumed, checkpoints=store, max_corrections=0).generate(
        analysis, "resume"
    )
    assert result.note.title == "Notes"
    assert resumed.calls == ["note_review"]


@pytest.mark.parametrize("detail_level", ["concise", "standard", "detailed"])
def test_detail_level_is_passed_to_planning_and_drafting(tmp_path, detail_level):
    ref = SourceReference("s", 0, {"page": 1})
    analysis = AnalysisResult(
        source_analyses=(SourceAnalysis("s", "Summary", "pdf", (ref,), "source.pdf"),)
    )
    evidence_id = EvidenceCatalog.from_analysis(analysis).records[0].id
    note = json.dumps(
        {
            "title": "Notes",
            "overview": claim(evidence_id),
            "learning_objectives": [],
            "sections": [],
            "takeaways": [],
            "revision_notes": [],
            "questions": [],
        }
    )
    router = FakeRouter(
        {
            "note_outline": '{"learning_objectives":[],"sections":[]}',
            "note_draft": note,
            "note_review": '{"issues":[]}',
        }
    )
    StudyNotePipeline(router, checkpoints=CheckpointStore(tmp_path), max_corrections=0).generate(
        analysis, f"detail-{detail_level}", detail_level
    )
    assert detail_level in router.requests[0].messages[1].content
    assert detail_level in router.requests[1].messages[1].content
    assert router.requests[1].estimated_input_tokens


def claim(evidence_id):
    return {
        "text": "Cells are basic units.",
        "evidence_ids": [evidence_id],
        "status": "supported",
        "explanation": "",
    }


def _fingerprint_for_draft(store, router):
    # A failed validation should leave the checkpoint file with no draft stage.
    data = json.loads(store.path_for("bad-run").read_text(encoding="utf-8"))
    return data["stages"].get("note_draft", {}).get("input_fingerprint", "missing")
