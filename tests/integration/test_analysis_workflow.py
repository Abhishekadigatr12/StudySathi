import json
from dataclasses import replace

from studynotes.ai.checkpoints.manager import CheckpointStore
from studynotes.ai.config import ProviderConfig
from studynotes.ai.contracts import (
    FailureCategory,
    ModelCapabilities,
    ModelInfo,
    ProviderAccount,
    ProviderFailure,
    ProviderResponse,
)
from studynotes.ai.providers.registry import ProviderRegistry
from studynotes.ai.routing.capabilities import CapabilityRegistry
from studynotes.ai.routing.router import RetryPolicy, Router
from studynotes.ai.usage.tracker import UsageTracker
from studynotes.analysis.orchestrator import StudyAnalyzer
from studynotes.ingestion import IngestionService


class SourceAwareMockRouter:
    def __init__(self):
        self.requests = []

    def execute(self, request):
        self.requests.append(request)
        stage = request.stage.split(":", 1)[0]
        if stage == "source_analysis":
            user_content = request.messages[-1].content
            payload = json.loads(next(part.text for part in user_content if hasattr(part, "text")))
            result = {
                "source_analyses": [
                    {
                        "source_id": payload["source_id"],
                        "summary": payload["text"][:200] or "Image source",
                        "kind": payload["kind"],
                        "source_refs": payload["source_refs"],
                    }
                ],
                "understood_claims": (
                    [{"text": payload["text"], "source_refs": payload["source_refs"]}]
                    if payload["text"]
                    else []
                ),
                "unsupported": [],
            }
        elif stage == "topic_extraction":
            result = {"topics": []}
        elif stage == "explanation":
            result = {"explanations": []}
        else:
            result = {"comparisons": [], "uncertainties": [], "unsupported": []}
        return ProviderResponse(json.dumps(result), "mock", "synthetic-model")

    def routing_fingerprint(self):
        return "offline-integration-test"


def test_ingested_chatgpt_and_markdown_sources_keep_order_and_traceability(tmp_path):
    inputs = tmp_path / "input"
    inputs.mkdir()
    (inputs / "lesson.md").write_text("Limits describe function behavior.", encoding="utf-8")
    (inputs / "conversation.json").write_text(
        json.dumps(
            [
                {
                    "id": "c1",
                    "title": "Synthetic calculus discussion",
                    "messages": [
                        {
                            "id": "m1",
                            "author": {"role": "user"},
                            "content": {"text": "Define a limit."},
                        },
                        {
                            "id": "m2",
                            "author": {"role": "assistant"},
                            "content": {"text": "A value approached by a function."},
                        },
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )
    report = IngestionService(inputs).ingest_directory()
    router = SourceAwareMockRouter()

    result = StudyAnalyzer(router, CheckpointStore(tmp_path / "checkpoints")).analyze(
        report, "synthetic-integration"
    )

    assert len(result.source_analyses) == 2
    assert {summary.kind for summary in result.source_analyses} == {"text", "chatgpt_conversation"}
    markdown_summary = next(item for item in result.source_analyses if item.kind == "text")
    source_record = next(doc.source for doc in report.documents if doc.kind == "text")
    assert markdown_summary.metadata["source"]["media_type"] == source_record.media_type
    assert markdown_summary.title == "lesson"
    assert len(result.understood_claims) == 3
    chat_refs = [
        reference
        for claim in result.understood_claims
        for reference in claim.source_refs
        if "message_id" in reference.locator
    ]
    assert [reference.locator["order"] for reference in chat_refs] == [0, 1]
    assert all(
        reference.source_id in {doc.source.source_id for doc in report.documents}
        for claim in result.understood_claims
        for reference in claim.source_refs
    )
    assert any(request.stage == "cross_source_synthesis:0:0" for request in router.requests)


def test_analysis_stage_uses_phase4_provider_failover(tmp_path, monkeypatch):
    mock = SourceAwareMockRouter()

    class Adapter:
        def __init__(self, provider, model, fail_once=False):
            self.provider = provider
            self.model = model
            self.fail_once = fail_once

        def list_models(self, _key, *, base_url=None):
            return (
                ModelInfo(
                    self.provider,
                    self.model,
                    ModelCapabilities(
                        input_modalities=frozenset({"text_input", "image_input"}),
                        output_modalities=frozenset({"text_output"}),
                        structured_output=True,
                        context_window=32_000,
                        max_output_tokens=4096,
                    ),
                ),
            )

        def generate(self, _key, request, *, base_url=None):
            if self.fail_once:
                self.fail_once = False
                raise ProviderFailure(FailureCategory.QUOTA_EXHAUSTED, "synthetic quota exhaustion")
            return replace(mock.execute(request), provider=self.provider, model=self.model)

    monkeypatch.setenv("STUDYSATHI_MOCK_OPENAI", "synthetic-only")
    monkeypatch.setenv("STUDYSATHI_MOCK_ANTHROPIC", "synthetic-only")
    adapters = {
        "openai": Adapter("openai", "openai-test", fail_once=True),
        "anthropic": Adapter("anthropic", "anthropic-test"),
    }
    accounts = (
        ProviderAccount(
            "openai-test-account",
            "openai",
            "STUDYSATHI_MOCK_OPENAI",
            priority=1,
            model="openai-test",
        ),
        ProviderAccount(
            "anthropic-test-account",
            "anthropic",
            "STUDYSATHI_MOCK_ANTHROPIC",
            priority=2,
            model="anthropic-test",
        ),
    )
    providers = ProviderRegistry(ProviderConfig(accounts, {}), adapters=adapters)
    router = Router(
        providers,
        CapabilityRegistry(),
        tracker=UsageTracker(tmp_path / "usage.jsonl"),
        retry_policy=RetryPolicy(max_rate_limit_retries=0),
    )
    inputs = tmp_path / "input"
    inputs.mkdir()
    (inputs / "lesson.txt").write_text("A limit describes an approached value.", encoding="utf-8")
    ingestion = IngestionService(inputs).ingest_directory()

    result = StudyAnalyzer(router, CheckpointStore(tmp_path / "checkpoints")).analyze(
        ingestion, "provider-failover-run"
    )

    assert result.models[0][1:] == ("anthropic", "anthropic-test")
    events = [
        json.loads(line)
        for line in (tmp_path / "usage.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert any(event["fallback_from"] == "openai-test-account" for event in events)
    assert all(
        "synthetic-only" not in line for line in (tmp_path / "usage.jsonl").read_text().splitlines()
    )
