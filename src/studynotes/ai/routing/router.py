"""Capability-aware account selection, bounded retry, and provider failover."""

from __future__ import annotations

import hashlib
import json
import random
import time
from dataclasses import dataclass, replace

from studynotes.ai.contracts import (
    FailureCategory,
    GenerationRequest,
    ImagePart,
    ModelInfo,
    ProviderAccount,
    ProviderFailure,
    ProviderResponse,
    TokenUsage,
)
from studynotes.ai.providers.registry import ProviderRegistry
from studynotes.ai.routing.capabilities import CapabilityRegistry
from studynotes.ai.usage.tracker import UsageEvent, UsageTracker


class RoutingError(RuntimeError):
    """No configured route satisfies an AI task."""


@dataclass(frozen=True)
class RetryPolicy:
    max_rate_limit_retries: int = 2
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 30.0
    max_total_wait_seconds: float = 45.0

    def delay(
        self,
        failure: ProviderFailure,
        retry_index: int,
        waited_seconds: float,
        random_value: float,
    ) -> float | None:
        if failure.retry_after is not None:
            delay = failure.retry_after
        else:
            exponential = self.base_delay_seconds * (2 ** (retry_index - 1))
            delay = exponential + (random_value * self.base_delay_seconds)
        if delay > self.max_delay_seconds or waited_seconds + delay > self.max_total_wait_seconds:
            return None
        return delay


class Router:
    def __init__(
        self,
        providers: ProviderRegistry,
        capabilities: CapabilityRegistry,
        *,
        tracker: UsageTracker | None = None,
        retry_policy: RetryPolicy | None = None,
        sleeper=time.sleep,
        random_value=random.random,
    ) -> None:
        self.providers = providers
        self.capabilities = capabilities
        self.tracker = tracker or UsageTracker("output/reports/usage.jsonl")
        self.retry_policy = retry_policy or RetryPolicy()
        self.sleeper = sleeper
        self.random_value = random_value

    def routing_fingerprint(self) -> str:
        """Return a secret-free fingerprint of account and model routing choices."""
        routes = [
            {
                "id": account.account_id,
                "provider": account.provider,
                "enabled": account.enabled,
                "priority": account.priority,
                "model": account.model,
                "base_url": account.base_url,
                "spend_limit": account.monthly_spend_limit_usd,
            }
            for account in sorted(
                self.providers.config.accounts,
                key=lambda entry: (entry.priority, entry.account_id),
            )
        ]
        payload = {"routes": routes, "capabilities": self.capabilities.fingerprint()}
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def execute(self, request: GenerationRequest) -> ProviderResponse:
        accounts = sorted(
            (account for account in self.providers.config.accounts if account.enabled),
            key=lambda account: (account.priority, account.account_id),
        )
        candidates: list[tuple[ProviderAccount, str, ModelInfo, float | None]] = []
        last_discovery_error: ProviderFailure | None = None
        discovery_failures: dict[tuple[str, str], ProviderFailure] = {}
        mismatch_seen = False
        for account in accounts:
            if not self.providers.is_available(account.provider):
                continue
            if request.model and account.model != request.model:
                continue
            if not account.model:
                continue
            try:
                secret = self.providers.secret(account)
            except ValueError:
                self.tracker.record(
                    UsageEvent(
                        account.provider,
                        account.account_id,
                        account.model,
                        "skipped",
                        error_category="authentication",
                        run_id=request.run_id,
                        stage=request.stage,
                    )
                )
                continue
            discovery_key = (account.provider, _credential_fingerprint(secret))
            model = self.capabilities.get(account.provider, account.model)
            if model is None or not _fits(model, request):
                prior_discovery_failure = discovery_failures.get(discovery_key)
                if prior_discovery_failure is not None:
                    self.tracker.record(
                        UsageEvent(
                            account.provider,
                            account.account_id,
                            account.model,
                            "skipped",
                            error_category=prior_discovery_failure.category.value,
                            run_id=request.run_id,
                            stage=request.stage,
                        )
                    )
                    continue
                try:
                    for discovered in self.providers.discover(account):
                        self.capabilities.register(discovered)
                except ProviderFailure as failure:
                    last_discovery_error = failure
                    discovery_failures[discovery_key] = failure
                    self.tracker.record(
                        UsageEvent(
                            account.provider,
                            account.account_id,
                            account.model,
                            "error",
                            error_category=failure.category.value,
                            run_id=request.run_id,
                            stage=request.stage,
                        )
                    )
                    if failure.category is FailureCategory.OUTAGE:
                        self.providers.mark_unavailable(account.provider)
                    continue
                model = self.capabilities.get(account.provider, account.model)
            if model is None or not _fits(model, request):
                mismatch_seen = True
                continue
            estimated_cost = _estimate(model, request)
            if not _within_budget(account, estimated_cost, self.tracker):
                mismatch_seen = True
                self.tracker.record(
                    UsageEvent(
                        account.provider,
                        account.account_id,
                        account.model,
                        "skipped",
                        error_category="local_spending_limit",
                        run_id=request.run_id,
                        stage=request.stage,
                    )
                )
                continue
            candidates.append((account, secret, model, estimated_cost))

        if not candidates:
            if last_discovery_error:
                raise last_discovery_error
            if mismatch_seen:
                raise RoutingError(
                    "No configured provider model satisfies the requested capability or budget."
                )
            raise RoutingError(
                "No enabled provider account has a usable model and credential configured."
            )

        skipped_providers: set[str] = set()
        failed_auth_credentials: set[str] = set()
        prior_account: str | None = None
        prior_model: str | None = None
        prior_quality_tier: int | None = None
        last_failure: ProviderFailure | None = None
        for account, secret, model, estimated_cost in candidates:
            if account.provider in skipped_providers:
                continue
            credential_fingerprint = _credential_fingerprint(secret)
            if credential_fingerprint in failed_auth_credentials:
                continue
            adapter = self.providers.adapter(account.provider)
            routed_request = replace(request, model=account.model)
            retries = 0
            waited = 0.0
            started = time.perf_counter()
            while True:
                try:
                    if request.stream:
                        text_chunks = []
                        stream_usage = TokenUsage()
                        try:
                            for chunk in adapter.stream(
                                secret, routed_request, base_url=account.base_url
                            ):
                                text_chunks.append(chunk.text)
                                if chunk.usage is not None:
                                    stream_usage = TokenUsage(
                                        chunk.usage.input_tokens
                                        if chunk.usage.input_tokens is not None
                                        else stream_usage.input_tokens,
                                        chunk.usage.output_tokens
                                        if chunk.usage.output_tokens is not None
                                        else stream_usage.output_tokens,
                                    )
                        except ProviderFailure as failure:
                            if text_chunks:
                                raise ProviderFailure(
                                    FailureCategory.NETWORK_TIMEOUT,
                                    f"{account.provider}: stream interrupted; "
                                    "completion status is uncertain.",
                                ) from failure
                            raise
                        response = ProviderResponse(
                            "".join(text_chunks), account.provider, account.model, stream_usage
                        )
                    else:
                        response = adapter.generate(
                            secret, routed_request, base_url=account.base_url
                        )
                    duration = time.perf_counter() - started
                    response = replace(response, duration_seconds=duration)
                    actual_estimate = _estimate(
                        model,
                        routed_request,
                        response.usage.input_tokens,
                        response.usage.output_tokens,
                    )
                    warning = (
                        account.spend_warning_at_usd is not None
                        and actual_estimate is not None
                        and self.tracker.monthly_cost(account.account_id) + actual_estimate
                        >= account.spend_warning_at_usd
                    )
                    self.tracker.record(
                        UsageEvent(
                            response.provider,
                            account.account_id,
                            response.model,
                            "success",
                            response.usage.input_tokens,
                            response.usage.output_tokens,
                            actual_estimate if actual_estimate is not None else estimated_cost,
                            duration,
                            fallback_from=prior_account,
                            fallback_from_model=prior_model,
                            model_changed=prior_model is not None and prior_model != response.model,
                            quality_tier_from=prior_quality_tier,
                            quality_tier_to=model.capabilities.quality_tier,
                            quality_downgrade=(
                                prior_quality_tier > model.capabilities.quality_tier
                                if prior_quality_tier is not None
                                and model.capabilities.quality_tier is not None
                                else None
                            ),
                            pricing_observed_at=model.capabilities.costs.observed_at,
                            run_id=request.run_id,
                            stage=request.stage,
                            spending_warning=warning,
                        )
                    )
                    self.providers.mark_healthy(account.provider)
                    return response
                except ProviderFailure as failure:
                    last_failure = failure
                    retries += 1
                    if failure.category is FailureCategory.AUTHENTICATION:
                        failed_auth_credentials.add(credential_fingerprint)
                    next_account = _next_account(
                        candidates,
                        account,
                        failure.category,
                        failed_auth_credentials,
                    )
                    if (
                        failure.category is FailureCategory.RATE_LIMIT
                        and retries <= self.retry_policy.max_rate_limit_retries
                    ):
                        delay = self.retry_policy.delay(
                            failure, retries, waited, self.random_value()
                        )
                        if delay is not None:
                            self.tracker.record(
                                UsageEvent(
                                    account.provider,
                                    account.account_id,
                                    account.model,
                                    "retry",
                                    error_category=failure.category.value,
                                    retry_after_seconds=delay,
                                    retry_count=retries,
                                    run_id=request.run_id,
                                    stage=request.stage,
                                )
                            )
                            self.sleeper(delay)
                            waited += delay
                            continue
                    self.tracker.record(
                        UsageEvent(
                            account.provider,
                            account.account_id,
                            account.model,
                            "error",
                            duration_seconds=time.perf_counter() - started,
                            error_category=failure.category.value,
                            retry_count=retries,
                            fallback_to=next_account.account_id if next_account else None,
                            fallback_to_model=next_account.model if next_account else None,
                            run_id=request.run_id,
                            stage=request.stage,
                        )
                    )
                    if failure.category in {
                        FailureCategory.INVALID_REQUEST,
                        FailureCategory.UNSUPPORTED,
                        FailureCategory.NETWORK_TIMEOUT,
                    }:
                        raise
                    if failure.category is not FailureCategory.AUTHENTICATION:
                        skipped_providers.add(account.provider)
                    if failure.category is FailureCategory.OUTAGE:
                        self.providers.mark_unavailable(account.provider)
                    prior_account = account.account_id
                    prior_model = model.model_id
                    prior_quality_tier = model.capabilities.quality_tier
                    break

        if last_failure:
            raise last_failure
        raise RoutingError("No eligible provider remained after failover.")


def _fits(model: ModelInfo, request: GenerationRequest) -> bool:
    capabilities = model.capabilities
    required = request.required_capabilities | (
        frozenset({"streaming"}) if request.stream else frozenset()
    )
    if request.structured_schema is not None:
        required |= {"structured_output"}
    if any(
        isinstance(part, ImagePart)
        for message in request.messages
        if isinstance(message.content, tuple)
        for part in message.content
    ):
        required |= {"image_input"}
    if not capabilities.supports(required):
        return False
    if request.max_output_tokens is not None:
        if capabilities.max_output_tokens is None:
            return False
        if request.max_output_tokens > capabilities.max_output_tokens:
            return False
    if request.estimated_input_tokens is not None:
        if capabilities.context_window is None:
            return False
        if (
            request.estimated_input_tokens + (request.max_output_tokens or 0)
            > capabilities.context_window
        ):
            return False
    return True


def _estimate(
    model: ModelInfo, request: GenerationRequest, input_tokens=None, output_tokens=None
) -> float | None:
    rates = model.capabilities.costs
    input_count = input_tokens if input_tokens is not None else request.estimated_input_tokens
    output_count = output_tokens if output_tokens is not None else request.max_output_tokens
    if input_count is None or output_count is None:
        return None
    if rates.input_per_million is None or rates.output_per_million is None:
        return None
    return (
        input_count * rates.input_per_million + output_count * rates.output_per_million
    ) / 1_000_000


def _within_budget(
    account: ProviderAccount, estimated: float | None, tracker: UsageTracker
) -> bool:
    if account.monthly_spend_limit_usd is None:
        return True
    if estimated is None:
        return False
    spent = tracker.monthly_cost(account.account_id)
    return spent + estimated <= account.monthly_spend_limit_usd


def _next_account(
    candidates: list[tuple[ProviderAccount, str, ModelInfo, float | None]],
    failed: ProviderAccount,
    category: FailureCategory,
    failed_auth_credentials: set[str],
) -> ProviderAccount | None:
    for account, secret, _model, _cost in candidates:
        if account.account_id == failed.account_id:
            continue
        if _credential_fingerprint(secret) not in failed_auth_credentials and (
            category is FailureCategory.AUTHENTICATION or account.provider != failed.provider
        ):
            return account
    return None


def _credential_fingerprint(secret: str) -> str:
    """Compare repeated credentials in memory without storing/logging key values."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()
