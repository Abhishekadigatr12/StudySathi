import json
from pathlib import Path
from types import SimpleNamespace

from studynotes.ai.config import ProviderConfig
from studynotes.ai.contracts import ProviderResponse, TokenUsage
from studynotes.ai.usage.tracker import UsageEvent, UsageTracker
from studynotes.analysis.models import AnalysisResult, SourceAnalysis, SourceReference
from studynotes.application import LocalApplication


def test_local_application_composes_stages_exports_and_preserves_input(tmp_path, monkeypatch):
    import studynotes.application as application

    input_dir = tmp_path / "input"
    input_dir.mkdir()
    source = input_dir / "lesson.txt"
    source.write_text("Synthetic lesson about energy.", encoding="utf-8")
    original = source.read_bytes()
    calls = []

    class Analyzer:
        def __init__(self, router, checkpoints):
            pass

        def analyze(self, report, run_id, *, stage_namespace):
            calls.append(("analysis", stage_namespace, len(report.documents)))
            return AnalysisResult(
                source_analyses=(
                    SourceAnalysis(
                        "synthetic-source",
                        "Synthetic summary",
                        "text",
                        (SourceReference("synthetic-source", 0, {}),),
                    ),
                )
            )

    class Pipeline:
        def __init__(self, router, checkpoints):
            pass

        def generate(self, analysis, run_id, detail):
            calls.append(("notes", detail))
            return SimpleNamespace(
                note=SimpleNamespace(title="Synthetic Notes"),
                catalog=object(),
                verification=object(),
                to_report=lambda: {"verified": True},
            )

    class Pdf:
        def __init__(self, root):
            self.root = Path(root)

        def export(self, title, markdown):
            target = self.root / "pdf" / "synthetic.pdf"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"synthetic-pdf")
            return target

    monkeypatch.setattr(application, "StudyAnalyzer", Analyzer)
    monkeypatch.setattr(application, "StudyNotePipeline", Pipeline)
    monkeypatch.setattr(application, "PdfExporter", Pdf)
    monkeypatch.setattr(
        application, "render_markdown", lambda note, catalog, verification: "# Synthetic Notes\n"
    )

    app = LocalApplication(
        ProviderConfig((), {}),
        input_dir=input_dir,
        output_dir=tmp_path / "output",
        router=SimpleNamespace(routing_fingerprint=lambda: "synthetic"),
    )
    result = app.run(detail="concise", export_pdf=True)

    assert result.markdown_path.is_file()
    assert result.pdf_path.is_file()
    assert source.read_bytes() == original
    assert calls == [("analysis", "batch-0", 1), ("notes", "concise")]


def test_resume_reuses_run_manifest_and_checkpoints(tmp_path, monkeypatch):
    import studynotes.application as application

    input_dir = tmp_path / "input"
    input_dir.mkdir()
    (input_dir / "lesson.txt").write_text("Synthetic lesson.", encoding="utf-8")
    calls = []
    attempts = 0

    class Analyzer:
        def __init__(self, router, checkpoints):
            pass

        def analyze(self, report, run_id, *, stage_namespace):
            calls.append(stage_namespace)
            return AnalysisResult(
                source_analyses=(
                    SourceAnalysis(
                        "synthetic-source",
                        "Synthetic summary",
                        "text",
                        (SourceReference("synthetic-source", 0, {}),),
                    ),
                )
            )

    class Pipeline:
        def __init__(self, router, checkpoints):
            pass

        def generate(self, analysis, run_id, detail):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("synthetic interruption")
            return SimpleNamespace(
                note=SimpleNamespace(title="Notes"), catalog=None, verification=None, to_report=dict
            )

    monkeypatch.setattr(application, "StudyAnalyzer", Analyzer)
    monkeypatch.setattr(application, "StudyNotePipeline", Pipeline)
    monkeypatch.setattr(application, "render_markdown", lambda *args: "# Notes\n")
    app = LocalApplication(
        ProviderConfig((), {}),
        input_dir=input_dir,
        output_dir=tmp_path / "output",
        router=SimpleNamespace(routing_fingerprint=lambda: "synthetic"),
    )
    try:
        app.run(detail="standard")
    except RuntimeError as exc:
        assert "synthetic interruption" in str(exc)
    else:
        raise AssertionError("synthetic failure should interrupt the first run")
    run_id = next((tmp_path / "output" / "reports" / "runs").glob("*.json")).stem
    resumed = app.resume(
        run_id,
        detail="standard",
        export_pdf=False,
        max_tokens=None,
        max_cost_usd=None,
        batch_files=25,
        batch_bytes=32 * 1024 * 1024,
    )
    assert resumed.status == "complete"
    assert calls == ["batch-0", "batch-0"]


def test_real_application_pipeline_with_mock_provider(tmp_path):
    class MockRouter:
        def __init__(self, tracker):
            self.tracker = tracker
            self.calls = []
            self.interrupt_review = True

        def routing_fingerprint(self):
            return "synthetic-route"

        def execute(self, request):
            stage = request.stage.split(":", 1)[0]
            self.calls.append(stage)
            if stage == "note_review" and self.interrupt_review:
                self.interrupt_review = False
                raise RuntimeError("synthetic interruption")
            if stage == "source_analysis":
                prompt = request.messages[-1].content
                if not isinstance(prompt, str):
                    prompt = next(part.text for part in prompt if hasattr(part, "text"))
                payload = json.loads(prompt)
                result = {
                    "source_analyses": [
                        {
                            "source_id": payload["source_id"],
                            "summary": "Energy is conserved.",
                            "kind": payload["kind"],
                            "source_refs": payload["source_refs"],
                        }
                    ],
                    "understood_claims": [
                        {"text": "Energy is conserved.", "source_refs": payload["source_refs"]}
                    ],
                    "unsupported": [],
                }
            elif stage == "topic_extraction":
                result = {"topics": []}
            elif stage == "explanation":
                result = {"explanations": []}
            elif stage == "cross_source_synthesis":
                result = {"comparisons": [], "uncertainties": [], "unsupported": []}
            elif stage == "note_outline":
                result = {"learning_objectives": [], "sections": []}
            elif stage == "note_draft":
                prompt = request.messages[-1].content
                evidence_text = prompt.split("Evidence: ", 1)[1].split("\nAnalysis:", 1)[0]
                evidence_id = json.loads(evidence_text)[0]["id"]
                claim = {
                    "text": "Energy is conserved.",
                    "evidence_ids": [evidence_id],
                    "status": "supported",
                    "explanation": "",
                }
                result = {
                    "title": "Energy Notes",
                    "overview": claim,
                    "learning_objectives": [],
                    "sections": [],
                    "takeaways": [],
                    "revision_notes": [],
                    "questions": [],
                }
            else:
                result = {"issues": []}
            self.tracker.record(
                UsageEvent(
                    provider="mock",
                    account_id="synthetic",
                    model="synthetic-model",
                    status="success",
                    input_tokens=12,
                    output_tokens=8,
                    run_id=request.run_id,
                    stage=request.stage,
                )
            )
            return ProviderResponse(
                json.dumps(result), "mock", "synthetic-model", TokenUsage(12, 8)
            )

    input_dir = tmp_path / "input"
    input_dir.mkdir()
    (input_dir / "lesson.txt").write_text("Energy is conserved.", encoding="utf-8")
    tracker = UsageTracker(tmp_path / "output" / "reports" / "usage.jsonl")
    router = MockRouter(tracker)
    app = LocalApplication(
        ProviderConfig((), {}),
        input_dir=input_dir,
        output_dir=tmp_path / "output",
        tracker=tracker,
        router=router,
    )

    try:
        app.run(run_id="synthetic-e2e", detail="detailed")
    except RuntimeError as exc:
        assert "synthetic interruption" in str(exc)
    else:
        raise AssertionError("mock provider should interrupt note review once")
    result = app.resume(
        "synthetic-e2e",
        detail="detailed",
        export_pdf=False,
        max_tokens=None,
        max_cost_usd=None,
        batch_files=25,
        batch_bytes=32 * 1024 * 1024,
    )

    assert result.markdown_path.read_text(encoding="utf-8").startswith("# Energy Notes")
    assert result.status == "complete"
    assert result.usage["summary"]["successful_requests"] == 7
    assert router.calls[-1] == "note_review"
    assert router.calls.count("source_analysis") == 1
    assert router.calls.count("note_outline") == 1
