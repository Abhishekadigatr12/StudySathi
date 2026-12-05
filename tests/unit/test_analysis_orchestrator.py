import json

import pytest

from studynotes.ai.checkpoints.manager import CheckpointStore
from studynotes.ai.config import ProviderConfig
from studynotes.ai.contracts import (
    FailureCategory,
    ImagePart,
    ModelCapabilities,
    ModelInfo,
    ProviderAccount,
    ProviderFailure,
    ProviderResponse,
    TokenUsage,
)
from studynotes.ai.providers.registry import ProviderRegistry
from studynotes.ai.routing.capabilities import CapabilityRegistry
from studynotes.ai.routing.router import Router, RoutingError
from studynotes.ai.usage.tracker import UsageTracker
from studynotes.analysis import StudyAnalyzer
from studynotes.analysis.models import SourceReference
from studynotes.ingestion.models import (
    DocumentRecord,
    ImageReference,
    IngestionReport,
    SourceMetadata,
    TextSegment,
)


class FakeRouter:
    def __init__(self):
        self.requests = []

    def execute(self, request):
        self.requests.append(request)
        stage = request.stage.split(":", 1)[0]
        message_content = request.messages[-1].content
        prompt = (
            message_content
            if isinstance(message_content, str)
            else " ".join(part.text for part in message_content if hasattr(part, "text"))
        )
        source_payload = json.loads(prompt) if stage == "source_analysis" else {}
        source_id = source_payload.get(
            "source_id", "source-2" if '"source_id": "source-2"' in prompt else "source-1"
        )
        ref = (
            source_payload.get("source_refs")
            or [SourceReference(source_id, 0, {"page": 1}).to_dict()]
        )[0]
        outputs = {
            "source_analysis": {
                "source_analyses": [
                    {
                        "source_id": source_id,
                        "summary": "Linear equations",
                        "kind": source_payload.get("kind", "pdf"),
                        "source_refs": [ref],
                    }
                ],
                "understood_claims": [{"text": "Solve for x.", "source_refs": [ref]}],
                "unsupported": [],
            },
            "topic_extraction": {"topics": []},
            "explanation": {"explanations": []},
            "cross_source_synthesis": {"comparisons": [], "uncertainties": [], "unsupported": []},
        }
        return ProviderResponse(json.dumps(outputs[stage]), "fake", "test-model", TokenUsage(10, 5))

    def routing_fingerprint(self):
        return "fake-route-v1"


def document(source_id="source-1", text="Solve for x.", images=()):
    return DocumentRecord(
        source_id,
        "image" if images and not text else "pdf",
        "Linear equations",
        SourceMetadata(
            source_id, f"{source_id}.pdf", f"{source_id}.pdf", "application/pdf", 1, "", source_id
        ),
        segments=(TextSegment(0, text, {"page": 1}),) if text else (),
        images=images,
    )


def test_analysis_runs_logical_stages_and_retains_traceable_results(tmp_path):
    router = FakeRouter()
    analyzer = StudyAnalyzer(router, CheckpointStore(tmp_path))

    result = analyzer.analyze(IngestionReport((document(),)), "run-1")

    assert [request.stage.split(":", 1)[0] for request in router.requests] == [
        "source_analysis",
        "topic_extraction",
        "explanation",
        "cross_source_synthesis",
    ]
    assert result.understood_claims[0].source_refs == (
        SourceReference("source-1", 0, {"page": 1, "char_start": 0, "char_end": 12}),
    )
    assert result.models == tuple((r.stage, "fake", "test-model") for r in router.requests)


def test_analysis_namespace_is_applied_to_checkpoint_stage_names(tmp_path):
    router = FakeRouter()
    StudyAnalyzer(router, CheckpointStore(tmp_path)).analyze(
        IngestionReport((document(),)), "run-batched", stage_namespace="batch-3"
    )
    assert [request.stage for request in router.requests] == [
        "source_analysis:batch-3:source-1:0",
        "topic_extraction:batch-3:source-1:0",
        "explanation:batch-3:source-1:0",
        "cross_source_synthesis:batch-3:0:0",
    ]


def test_multiple_sources_are_processed_and_compared(tmp_path):
    router = FakeRouter()
    analyzer = StudyAnalyzer(router, CheckpointStore(tmp_path))

    result = analyzer.analyze(
        IngestionReport((document(), document("source-2", "A second source."))), "run-2"
    )

    assert {item.source_id for item in result.source_analyses} == {"source-1", "source-2"}
    assert len([r for r in router.requests if r.stage.startswith("source_analysis:")]) == 2
    assert router.requests[-1].stage.startswith("cross_source_synthesis")


def test_actual_image_bytes_require_vision_capability(tmp_path):
    image_path = tmp_path / "photo.png"
    image_path.write_bytes(b"synthetic-image-bytes")
    image = ImageReference("source-1", str(image_path), "image/png", 21, "hash", {"image": 0})
    router = FakeRouter()

    StudyAnalyzer(router, CheckpointStore(tmp_path / "checkpoints")).analyze(
        IngestionReport((document(text="", images=(image,)),)), "image-run"
    )

    request = router.requests[0]
    assert "image_input" in request.required_capabilities
    assert any(
        isinstance(part, ImagePart) and part.data == b"synthetic-image-bytes"
        for message in request.messages
        for part in (message.content if isinstance(message.content, tuple) else ())
    )


def test_unreadable_image_is_reported_without_claiming_visual_analysis(tmp_path):
    image = ImageReference(
        "source-1", str(tmp_path / "missing.png"), "image/png", 1, "hash", {"image": 0}
    )
    router = FakeRouter()

    result = StudyAnalyzer(router, CheckpointStore(tmp_path / "checkpoints")).analyze(
        IngestionReport((document(text="", images=(image,)),)), "bad-image"
    )

    assert router.requests == []
    assert result.unsupported[0].reason == "Image bytes could not be read."


def test_image_over_size_limit_is_reported_without_provider_call(tmp_path):
    image_path = tmp_path / "large.png"
    image_path.write_bytes(b"synthetic")
    image = ImageReference("source-1", str(image_path), "image/png", 100, "hash", {"image": 0})
    router = FakeRouter()

    result = StudyAnalyzer(
        router, CheckpointStore(tmp_path / "checkpoints"), max_image_bytes=10
    ).analyze(IngestionReport((document(text="", images=(image,)),)), "large-image")

    assert router.requests == []
    assert result.unsupported[0].reason == "Image exceeds the configured byte limit."


def test_repeated_analysis_reuses_completed_checkpoints(tmp_path):
    router = FakeRouter()
    store = CheckpointStore(tmp_path)
    analyzer = StudyAnalyzer(router, store)
    report = IngestionReport((document(),))

    first = analyzer.analyze(report, "resume-1")
    second = analyzer.analyze(report, "resume-1")

    assert len(router.requests) == 4
    assert first.understood_claims == second.understood_claims


def test_cross_source_synthesis_batches_large_intermediate_results(tmp_path):
    class LargeOutputRouter(FakeRouter):
        def execute(self, request):
            response = super().execute(request)
            if request.stage.startswith("source_analysis:"):
                payload = json.loads(response.text)
                payload["source_analyses"][0]["summary"] = "x" * 13_000
                return ProviderResponse(json.dumps(payload), "fake", "test-model")
            return response

    router = LargeOutputRouter()
    report = IngestionReport(tuple(document(f"source-{i}") for i in range(4)))

    StudyAnalyzer(router, CheckpointStore(tmp_path)).analyze(report, "large-analysis")

    synthesis_requests = [
        request
        for request in router.requests
        if request.stage.startswith("cross_source_synthesis:")
    ]
    assert [request.stage for request in synthesis_requests] == [
        "cross_source_synthesis:0:0",
        "cross_source_synthesis:0:1",
        "cross_source_synthesis:1:0",
    ]
    assert all(len(request.messages[-1].content) <= 36_000 for request in synthesis_requests)


def test_malformed_model_response_is_not_checkpointed(tmp_path):
    class MalformedRouter(FakeRouter):
        def execute(self, request):
            if request.stage.startswith("source_analysis:"):
                self.requests.append(request)
                return ProviderResponse("not json", "fake", "test-model")
            return super().execute(request)

    store = CheckpointStore(tmp_path)
    with pytest.raises(ValueError, match="valid JSON"):
        StudyAnalyzer(MalformedRouter(), store).analyze(
            IngestionReport((document(),)), "bad-output"
        )

    assert not store.path_for("bad-output").exists()


def test_model_cannot_override_ingested_source_type(tmp_path):
    class WrongKindRouter(FakeRouter):
        def execute(self, request):
            response = super().execute(request)
            if request.stage.startswith("source_analysis:"):
                payload = json.loads(response.text)
                payload["source_analyses"][0]["kind"] = "audio"
                return ProviderResponse(json.dumps(payload), "fake", "test-model")
            return response

    with pytest.raises(ValueError, match="match ingestion metadata"):
        StudyAnalyzer(WrongKindRouter(), CheckpointStore(tmp_path)).analyze(
            IngestionReport((document(),)), "wrong-kind"
        )


def test_interrupted_later_stage_reuses_completed_source_analysis(tmp_path):
    class InterruptOnceRouter(FakeRouter):
        interrupted = False

        def execute(self, request):
            if request.stage.startswith("topic_extraction:") and not self.interrupted:
                self.interrupted = True
                raise ProviderFailure(FailureCategory.OUTAGE, "synthetic outage")
            return super().execute(request)

    router = InterruptOnceRouter()
    analyzer = StudyAnalyzer(router, CheckpointStore(tmp_path))
    report = IngestionReport((document(),))

    with pytest.raises(ProviderFailure):
        analyzer.analyze(report, "interrupted")
    result = analyzer.analyze(report, "interrupted")

    assert [request.stage.split(":", 1)[0] for request in router.requests].count(
        "source_analysis"
    ) == 1
    assert result.understood_claims[0].text == "Solve for x."


def test_real_router_rejects_text_only_model_for_image_analysis(tmp_path, monkeypatch):
    class TextOnlyAdapter:
        calls = 0

        def list_models(self, _key, *, base_url=None):
            return (
                ModelInfo(
                    "test-provider",
                    "text-model",
                    ModelCapabilities(
                        input_modalities=frozenset({"text_input"}),
                        output_modalities=frozenset({"text_output"}),
                        structured_output=True,
                        context_window=4096,
                        max_output_tokens=2048,
                    ),
                ),
            )

        def generate(self, _key, _request, *, base_url=None):
            self.calls += 1
            raise AssertionError("incompatible model must not be called")

    monkeypatch.setenv("STUDYSATHI_TEST_KEY", "synthetic-only")
    adapter = TextOnlyAdapter()
    account = ProviderAccount(
        "text-account", "test-provider", "STUDYSATHI_TEST_KEY", model="text-model"
    )
    registry = ProviderRegistry(ProviderConfig((account,), {}), adapters={"test-provider": adapter})
    router = Router(
        registry,
        CapabilityRegistry(),
        tracker=UsageTracker(tmp_path / "usage.jsonl"),
    )
    image_path = tmp_path / "actual.png"
    image_path.write_bytes(b"synthetic image payload")
    image = ImageReference("source-1", str(image_path), "image/png", 23, "hash", {"image": 0})

    with pytest.raises(RoutingError, match="No configured provider model"):
        StudyAnalyzer(router, CheckpointStore(tmp_path / "checkpoints")).analyze(
            IngestionReport((document(text="", images=(image,)),)), "no-vision"
        )

    assert adapter.calls == 0
