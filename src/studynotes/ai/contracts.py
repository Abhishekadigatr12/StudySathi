"""Provider-neutral request, model, usage, and failure contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class FailureCategory(StrEnum):
    RATE_LIMIT = "rate_limit"
    QUOTA_EXHAUSTED = "quota_exhausted"
    BILLING_LIMIT = "billing_limit"
    AUTHENTICATION = "authentication"
    INVALID_REQUEST = "invalid_request"
    UNSUPPORTED = "unsupported"
    OUTAGE = "outage"
    NETWORK_TIMEOUT = "network_timeout"
    UNKNOWN = "unknown"


class ProviderFailure(RuntimeError):
    """Sanitized provider failure; never carries request or response bodies."""

    def __init__(
        self,
        category: FailureCategory,
        safe_message: str,
        *,
        status_code: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        self.category = category
        self.status_code = status_code
        self.retry_after = retry_after
        super().__init__(safe_message)


@dataclass(frozen=True)
class CostRates:
    input_per_million: float | None = None
    output_per_million: float | None = None
    currency: str = "USD"
    observed_at: str | None = None


@dataclass(frozen=True)
class ModelCapabilities:
    input_modalities: frozenset[str] = frozenset()
    output_modalities: frozenset[str] = frozenset()
    structured_output: bool | None = None
    tool_calling: bool | None = None
    streaming: bool | None = None
    audio_transcription: bool | None = None
    quality_tier: int | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None
    costs: CostRates = field(default_factory=CostRates)

    def supports(self, required: frozenset[str]) -> bool:
        known = self.input_modalities | self.output_modalities
        for capability in required:
            if capability in {"structured_output", "tool_calling"}:
                if getattr(self, capability) is not True:
                    return False
            elif capability in {"streaming", "audio_transcription"}:
                if getattr(self, capability) is not True:
                    return False
            elif capability not in known:
                return False
        return True


@dataclass(frozen=True)
class ModelInfo:
    provider: str
    model_id: str
    capabilities: ModelCapabilities = field(default_factory=ModelCapabilities)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TextPart:
    text: str


@dataclass(frozen=True)
class ImagePart:
    data: bytes
    media_type: str


@dataclass(frozen=True)
class Message:
    role: str
    content: str | tuple[TextPart | ImagePart, ...]


@dataclass(frozen=True)
class GenerationRequest:
    model: str | None
    messages: tuple[Message, ...]
    required_capabilities: frozenset[str] = frozenset({"text_input", "text_output"})
    max_output_tokens: int | None = None
    estimated_input_tokens: int | None = None
    temperature: float | None = None
    structured_schema: dict[str, Any] | None = None
    stream: bool = False
    run_id: str | None = None
    stage: str | None = None


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    provider: str
    model: str
    usage: TokenUsage = field(default_factory=TokenUsage)
    finish_reason: str | None = None
    duration_seconds: float = 0.0


@dataclass(frozen=True)
class ProviderStreamChunk:
    text: str = ""
    usage: TokenUsage | None = None
    finish_reason: str | None = None


@dataclass(frozen=True)
class ProviderAccount:
    account_id: str
    provider: str
    secret_env: str
    enabled: bool = True
    priority: int = 100
    model: str | None = None
    base_url: str | None = None
    monthly_spend_limit_usd: float | None = None
    spend_warning_at_usd: float | None = None

    def __repr__(self) -> str:
        return (
            f"ProviderAccount(account_id={self.account_id!r}, provider={self.provider!r}, "
            f"secret_env=<redacted>, enabled={self.enabled!r}, priority={self.priority!r}, "
            f"model={self.model!r}, base_url={self.base_url!r}, "
            f"monthly_spend_limit_usd={self.monthly_spend_limit_usd!r})"
        )
