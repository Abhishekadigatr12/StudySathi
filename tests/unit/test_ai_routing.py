from dataclasses import dataclass

import pytest

from studynotes.ai.config import ProviderConfig
from studynotes.ai.contracts import (
    CostRates,
    FailureCategory,
    GenerationRequest,
    ImagePart,
    Message,
    ModelCapabilities,
    ModelInfo,
    ProviderAccount,
    ProviderFailure,
    ProviderResponse,
    ProviderStreamChunk,
    TokenUsage,
)
from studynotes.ai.providers.registry import ProviderRegistry
from studynotes.ai.routing.capabilities import CapabilityRegistry
from studynotes.ai.routing.router import RetryPolicy, Router, RoutingError
from studynotes.ai.usage.tracker import UsageTracker


@dataclass
class FakeAdapter:
    provider: str
    failures: list[ProviderFailure]
    calls: int = 0
    stream_failure: ProviderFailure | None = None
    quality_tier: int | None = 1

    def list_models(self, api_key, *, base_url=None):
        return (
            ModelInfo(
                self.provider,
                "model-" + self.provider,
                ModelCapabilities(
                    input_modalities=frozenset({"text_input", "image_input"}),
                    output_modalities=frozenset({"text_output"}),
                    structured_output=True,
                    streaming=True,
                    context_window=4096,
                    max_output_tokens=2048,
                    costs=CostRates(input_per_million=1.0, output_per_million=2.0),
                    quality_tier=self.quality_tier,
                ),
            ),
        )

    def generate(self, api_key, request, *, base_url=None):
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        return ProviderResponse(
            "ok", self.provider, request.model, TokenUsage(10, 5), duration_seconds=0.1
        )

    def stream(self, api_key, request, *, base_url=None):
        self.calls += 1
        yield ProviderStreamChunk("streamed")
        if self.stream_failure is not None:
            raise self.stream_failure


def _router(monkeypatch, account_rows, adapters, *, retry=None, tracker=None, sleeps=None):
    accounts = tuple(
        ProviderAccount(
            account_id=row[0],
            provider=row[1],
            secret_env=row[2],
            priority=row[3],
            model="model-" + row[1],
            monthly_spend_limit_usd=row[4] if len(row) > 4 else None,
            spend_warning_at_usd=row[5] if len(row) > 5 else None,
        )
        for row in account_rows
    )
    for account in accounts:
        monkeypatch.setenv(account.secret_env, "synthetic-secret-" + account.account_id)
    config = ProviderConfig(accounts, {})
    registry = ProviderRegistry(config, adapters=adapters)
    return Router(
        registry,
        CapabilityRegistry(),
        tracker=tracker or UsageTracker(),
        retry_policy=retry or RetryPolicy(max_rate_limit_retries=0),
        sleeper=(sleeps.append if sleeps is not None else lambda _delay: None),
        random_value=lambda: 0.5,
    )


def _request(required=frozenset({"text_input", "text_output"})):
    return GenerationRequest(
        None,
        (),
        required_capabilities=required,
        max_output_tokens=5,
        estimated_input_tokens=10,
    )


def test_quota_exhaustion_fails_over_to_next_provider_and_reports_event(monkeypatch):
    openai = FakeAdapter("openai", [ProviderFailure(FailureCategory.QUOTA_EXHAUSTED, "quota")])
    gemini = FakeAdapter("gemini", [])
    openai.quality_tier = 3
    gemini.quality_tier = 1
    tracker = UsageTracker()
    router = _router(
        monkeypatch,
        [("openai-main", "openai", "K_OPENAI", 1), ("gemini-main", "gemini", "K_GEMINI", 2)],
        {"openai": openai, "gemini": gemini},
        tracker=tracker,
    )

    result = router.execute(_request())

    assert result.provider == "gemini"
    assert openai.calls == 1
    assert gemini.calls == 1
    assert tracker.events[0].error_category == "quota_exhausted"
    assert tracker.events[0].fallback_to == "gemini-main"
    assert tracker.events[1].fallback_from == "openai-main"
    assert tracker.events[1].fallback_from_model == "model-openai"
    assert tracker.events[1].model_changed is True
    assert tracker.events[1].quality_downgrade is True
    assert all("synthetic-secret" not in str(event.to_dict()) for event in tracker.events)


def test_quota_exhaustion_does_not_rotate_to_another_account_at_same_provider(monkeypatch):
    openai = FakeAdapter("openai", [ProviderFailure(FailureCategory.QUOTA_EXHAUSTED, "quota")])
    gemini = FakeAdapter("gemini", [])
    router = _router(
        monkeypatch,
        [
            ("openai-first", "openai", "K_OPENAI_1", 1),
            ("openai-second", "openai", "K_OPENAI_2", 2),
            ("gemini-main", "gemini", "K_GEMINI", 3),
        ],
        {"openai": openai, "gemini": gemini},
    )

    assert router.execute(_request()).provider == "gemini"
    assert openai.calls == 1
    assert gemini.calls == 1


def test_rate_limit_retries_respect_retry_after_then_fail_over(monkeypatch):
    limited = FakeAdapter(
        "openai",
        [
            ProviderFailure(FailureCategory.RATE_LIMIT, "rate", retry_after=2),
            ProviderFailure(FailureCategory.RATE_LIMIT, "rate", retry_after=2),
        ],
    )
    backup = FakeAdapter("gemini", [])
    sleeps = []
    router = _router(
        monkeypatch,
        [("openai-main", "openai", "K_OPENAI", 1), ("gemini-main", "gemini", "K_GEMINI", 2)],
        {"openai": limited, "gemini": backup},
        retry=RetryPolicy(max_rate_limit_retries=1, max_delay_seconds=3),
        sleeps=sleeps,
    )

    result = router.execute(_request())

    assert result.provider == "gemini"
    assert limited.calls == 2
    assert sleeps == [2]


def test_retry_after_beyond_configured_cap_is_not_retried_early(monkeypatch):
    limited = FakeAdapter(
        "openai", [ProviderFailure(FailureCategory.RATE_LIMIT, "rate", retry_after=9)]
    )
    backup = FakeAdapter("gemini", [])
    sleeps = []
    router = _router(
        monkeypatch,
        [("openai-main", "openai", "K_OPENAI", 1), ("gemini-main", "gemini", "K_GEMINI", 2)],
        {"openai": limited, "gemini": backup},
        retry=RetryPolicy(max_rate_limit_retries=3, max_delay_seconds=3),
        sleeps=sleeps,
    )

    assert router.execute(_request()).provider == "gemini"
    assert limited.calls == 1
    assert sleeps == []


def test_exponential_backoff_uses_bounded_jitter_when_retry_after_is_missing(monkeypatch):
    adapter = FakeAdapter("openai", [ProviderFailure(FailureCategory.RATE_LIMIT, "rate")])
    sleeps = []
    router = _router(
        monkeypatch,
        [("openai-main", "openai", "K_OPENAI", 1)],
        {"openai": adapter},
        retry=RetryPolicy(
            max_rate_limit_retries=1,
            base_delay_seconds=2,
            max_delay_seconds=3,
            max_total_wait_seconds=3,
        ),
        sleeps=sleeps,
    )

    assert router.execute(_request()).text == "ok"
    assert sleeps == [3]
    assert adapter.calls == 2


def test_invalid_request_stops_without_provider_switch(monkeypatch):
    broken = FakeAdapter(
        "openai", [ProviderFailure(FailureCategory.INVALID_REQUEST, "bad request")]
    )
    backup = FakeAdapter("gemini", [])
    router = _router(
        monkeypatch,
        [("openai-main", "openai", "K_OPENAI", 1), ("gemini-main", "gemini", "K_GEMINI", 2)],
        {"openai": broken, "gemini": backup},
    )

    with pytest.raises(ProviderFailure) as caught:
        router.execute(_request())

    assert caught.value.category is FailureCategory.INVALID_REQUEST
    assert backup.calls == 0


def test_capability_mismatch_makes_no_provider_request(monkeypatch):
    text_only = FakeAdapter("openai", [])
    text_only.list_models = lambda *_args, **_kwargs: (
        ModelInfo("openai", "model-openai", ModelCapabilities()),
    )
    router = _router(monkeypatch, [("openai-main", "openai", "K_OPENAI", 1)], {"openai": text_only})

    with pytest.raises(RoutingError, match="capability"):
        router.execute(_request(frozenset({"text_input", "text_output", "image_input"})))

    assert text_only.calls == 0


def test_image_parts_require_vision_even_if_caller_omits_capability_flag(monkeypatch):
    text_only = FakeAdapter("openai", [])
    text_only.list_models = lambda *_args, **_kwargs: (
        ModelInfo(
            "openai",
            "model-openai",
            ModelCapabilities(
                input_modalities=frozenset({"text_input"}),
                output_modalities=frozenset({"text_output"}),
            ),
        ),
    )
    router = _router(monkeypatch, [("openai-main", "openai", "K_OPENAI", 1)], {"openai": text_only})

    with pytest.raises(RoutingError, match="capability"):
        router.execute(
            GenerationRequest(None, (Message("user", (ImagePart(b"data", "image/png"),)),))
        )

    assert text_only.calls == 0


def test_structured_schema_requires_model_capability_automatically(monkeypatch):
    adapter = FakeAdapter("openai", [])
    adapter.list_models = lambda *_args, **_kwargs: (
        ModelInfo(
            "openai",
            "model-openai",
            ModelCapabilities(
                input_modalities=frozenset({"text_input"}),
                output_modalities=frozenset({"text_output"}),
                structured_output=False,
            ),
        ),
    )
    router = _router(monkeypatch, [("openai-main", "openai", "K_OPENAI", 1)], {"openai": adapter})

    with pytest.raises(RoutingError, match="capability"):
        router.execute(
            GenerationRequest(
                None, (Message("user", "json"),), structured_schema={"type": "object"}
            )
        )

    assert adapter.calls == 0


def test_unknown_output_limit_rejects_route_when_task_requests_a_limit(monkeypatch):
    adapter = FakeAdapter("openai", [])
    adapter.list_models = lambda *_args, **_kwargs: (
        ModelInfo(
            "openai",
            "model-openai",
            ModelCapabilities(
                input_modalities=frozenset({"text_input"}),
                output_modalities=frozenset({"text_output"}),
                context_window=10000,
                max_output_tokens=None,
            ),
        ),
    )
    router = _router(monkeypatch, [("openai-main", "openai", "K_OPENAI", 1)], {"openai": adapter})

    with pytest.raises(RoutingError, match="capability"):
        router.execute(
            GenerationRequest(
                None,
                (Message("user", "x"),),
                max_output_tokens=100,
                estimated_input_tokens=10,
            )
        )

    assert adapter.calls == 0


def test_authentication_failure_can_try_another_named_account_but_quota_cannot(monkeypatch):
    adapter = FakeAdapter("openai", [ProviderFailure(FailureCategory.AUTHENTICATION, "auth")])
    router = _router(
        monkeypatch,
        [
            ("openai-first", "openai", "K_OPENAI_FIRST", 1),
            ("openai-second", "openai", "K_OPENAI_SECOND", 2),
        ],
        {"openai": adapter},
    )

    assert router.execute(_request()).provider == "openai"
    assert adapter.calls == 2


def test_authentication_failure_does_not_retry_duplicate_secret_value(monkeypatch):
    monkeypatch.setenv("SAME_OPENAI_KEY", "synthetic-duplicate-key")
    accounts = (
        ProviderAccount(
            "openai-first", "openai", "SAME_OPENAI_KEY", priority=1, model="model-openai"
        ),
        ProviderAccount(
            "openai-second", "openai", "SAME_OPENAI_KEY", priority=2, model="model-openai"
        ),
    )
    adapter = FakeAdapter("openai", [ProviderFailure(FailureCategory.AUTHENTICATION, "auth")])
    router = Router(
        ProviderRegistry(ProviderConfig(accounts, {}), adapters={"openai": adapter}),
        CapabilityRegistry(),
        retry_policy=RetryPolicy(max_rate_limit_retries=0),
        sleeper=lambda _delay: None,
    )

    with pytest.raises(ProviderFailure) as caught:
        router.execute(_request())

    assert caught.value.category is FailureCategory.AUTHENTICATION
    assert adapter.calls == 1


def test_model_discovery_does_not_repeat_same_rejected_credential(monkeypatch):
    class RejectedCatalog(FakeAdapter):
        catalog_calls: int = 0

        def list_models(self, api_key, *, base_url=None):
            self.catalog_calls += 1
            raise ProviderFailure(FailureCategory.AUTHENTICATION, "catalog auth")

    monkeypatch.setenv("SHARED_BAD_KEY", "synthetic-bad-key")
    accounts = (
        ProviderAccount("openai-first", "openai", "SHARED_BAD_KEY", 1, model="model-openai"),
        ProviderAccount("openai-second", "openai", "SHARED_BAD_KEY", 2, model="model-openai"),
        ProviderAccount("gemini-main", "gemini", "GEMINI_KEY", 3, model="model-gemini"),
    )
    monkeypatch.setenv("GEMINI_KEY", "synthetic-gemini-key")
    openai = RejectedCatalog("openai", [])
    gemini = FakeAdapter("gemini", [])
    router = Router(
        ProviderRegistry(
            ProviderConfig(accounts, {}), adapters={"openai": openai, "gemini": gemini}
        ),
        CapabilityRegistry(),
        retry_policy=RetryPolicy(max_rate_limit_retries=0),
        sleeper=lambda _delay: None,
    )

    assert router.execute(_request()).provider == "gemini"
    assert openai.catalog_calls == 1


def test_local_spend_limit_blocks_unknown_cost_and_estimates_known_usage(monkeypatch):
    adapter = FakeAdapter("openai", [])
    tracker = UsageTracker()
    router = _router(
        monkeypatch,
        [("openai-main", "openai", "K_OPENAI", 1, 0.00002)],
        {"openai": adapter},
        tracker=tracker,
    )

    response = router.execute(_request())

    assert response.text == "ok"
    assert tracker.events[-1].estimated_cost_usd == pytest.approx(0.00002)


def test_configured_budget_warning_is_recorded_without_double_counting_cost(monkeypatch):
    adapter = FakeAdapter("openai", [])
    tracker = UsageTracker()
    router = _router(
        monkeypatch,
        [("openai-main", "openai", "K_OPENAI", 1, 0.00005, 0.00001)],
        {"openai": adapter},
        tracker=tracker,
    )

    router.execute(_request())

    report = tracker.report()
    assert report["summary"]["estimated_cost_usd"] == pytest.approx(0.00002)
    assert report["summary"]["spending_warnings"] == 1


def test_timeout_does_not_resend_ambiguous_request(monkeypatch):
    timed_out = FakeAdapter(
        "openai", [ProviderFailure(FailureCategory.NETWORK_TIMEOUT, "timed out")]
    )
    backup = FakeAdapter("gemini", [])
    router = _router(
        monkeypatch,
        [("openai-main", "openai", "K_OPENAI", 1), ("gemini-main", "gemini", "K_GEMINI", 2)],
        {"openai": timed_out, "gemini": backup},
    )

    with pytest.raises(ProviderFailure) as caught:
        router.execute(_request())

    assert caught.value.category is FailureCategory.NETWORK_TIMEOUT
    assert backup.calls == 0


def test_outage_cooldown_avoids_repeating_unavailable_provider(monkeypatch):
    primary = FakeAdapter("openai", [ProviderFailure(FailureCategory.OUTAGE, "offline")])
    backup = FakeAdapter("gemini", [])
    router = _router(
        monkeypatch,
        [("openai-main", "openai", "K_OPENAI", 1), ("gemini-main", "gemini", "K_GEMINI", 2)],
        {"openai": primary, "gemini": backup},
    )

    assert router.execute(_request()).provider == "gemini"
    assert router.execute(_request()).provider == "gemini"
    assert primary.calls == 1
    assert backup.calls == 2


def test_streaming_task_requires_declared_streaming_capability(monkeypatch):
    adapter = FakeAdapter("openai", [])
    router = _router(monkeypatch, [("openai-main", "openai", "K_OPENAI", 1)], {"openai": adapter})

    response = router.execute(
        GenerationRequest(
            None,
            (),
            required_capabilities=frozenset({"text_input", "text_output"}),
            stream=True,
        )
    )

    assert response.text == "streamed"
    assert response.usage.input_tokens is None


def test_interrupted_partial_stream_is_not_failed_over(monkeypatch):
    primary = FakeAdapter(
        "openai",
        [],
        stream_failure=ProviderFailure(FailureCategory.OUTAGE, "connection closed"),
    )
    backup = FakeAdapter("gemini", [])
    router = _router(
        monkeypatch,
        [("openai-main", "openai", "K_OPENAI", 1), ("gemini-main", "gemini", "K_GEMINI", 2)],
        {"openai": primary, "gemini": backup},
    )

    with pytest.raises(ProviderFailure) as caught:
        router.execute(
            GenerationRequest(
                None,
                (),
                required_capabilities=frozenset({"text_input", "text_output"}),
                stream=True,
            )
        )

    assert caught.value.category is FailureCategory.NETWORK_TIMEOUT
    assert backup.calls == 0
