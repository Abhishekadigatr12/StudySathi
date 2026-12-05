"""Load local provider accounts and explicit model capability overrides."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from dotenv import load_dotenv

from studynotes.ai.contracts import (
    CostRates,
    ModelCapabilities,
    ProviderAccount,
)


@dataclass(frozen=True)
class ProviderConfig:
    accounts: tuple[ProviderAccount, ...]
    model_overrides: dict[tuple[str, str], ModelCapabilities]

    def resolve_secret(self, account: ProviderAccount) -> str:
        value = os.environ.get(account.secret_env, "")
        if not value:
            raise ValueError("A configured provider credential is unavailable.")
        return value


def load_provider_config(
    path: Path | str = "studynotes.local.toml", *, env_file: Path | str | None = None
) -> ProviderConfig:
    """Load local configuration; read a dotenv file only when explicitly selected."""
    if env_file is not None:
        load_dotenv(Path(env_file).expanduser(), override=False)
    config_path = Path(path).expanduser()
    if not config_path.is_file():
        return ProviderConfig((), {})
    with config_path.open("rb") as stream:
        payload = tomllib.load(stream)

    accounts = tuple(_parse_account(item) for item in payload.get("accounts", []))
    if len({account.account_id for account in accounts}) != len(accounts):
        raise ValueError("Provider account IDs must be unique.")
    models: dict[tuple[str, str], ModelCapabilities] = {}
    for item in payload.get("models", []):
        if not isinstance(item, dict) or not item.get("provider") or not item.get("model"):
            raise ValueError("Each model override requires provider and model values.")
        key = (str(item["provider"]), str(item["model"]))
        if key in models:
            raise ValueError("Provider model overrides must be unique.")
        models[key] = _parse_capabilities(item)
    return ProviderConfig(accounts, models)


def _parse_account(item: Any) -> ProviderAccount:
    if not isinstance(item, dict):
        raise ValueError("Provider accounts must be TOML tables.")
    required = ("id", "provider", "secret_env")
    if any(not isinstance(item.get(key), str) or not item[key].strip() for key in required):
        raise ValueError("Each provider account requires id, provider, and secret_env.")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", item["secret_env"]):
        raise ValueError("secret_env must name an environment variable, not contain a credential.")
    if "enabled" in item and not isinstance(item["enabled"], bool):
        raise ValueError("Provider account enabled must be a TOML boolean.")
    limit = item.get("monthly_spend_limit_usd")
    if limit is not None and (not isinstance(limit, (int, float)) or limit < 0):
        raise ValueError("Monthly spending limits must be non-negative numbers.")
    warning = item.get("spend_warning_at_usd")
    if warning is not None and (not isinstance(warning, (int, float)) or warning < 0):
        raise ValueError("Spending warning thresholds must be non-negative numbers.")
    provider = item["provider"].lower()
    base_url = item.get("base_url")
    if provider == "freemodel" and not base_url:
        base_url = os.environ.get("STUDYSATHI_FREEMODEL_BASE_URL") or "https://freemodel.in/v1"
    if base_url:
        parsed = urlsplit(str(base_url))
        valid_freemodel_url = (
            provider == "freemodel"
            and parsed.scheme == "https"
            and parsed.hostname == "freemodel.in"
            and parsed.port in (None, 443)
            and parsed.path in {"", "/v1"}
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
        )
        if not valid_freemodel_url:
            raise ValueError(
                "A custom base URL is only allowed for the official FreeModel HTTPS API."
            )
    return ProviderAccount(
        account_id=item["id"],
        provider=provider,
        secret_env=item["secret_env"],
        enabled=bool(item.get("enabled", True)),
        priority=int(item.get("priority", 100)),
        model=item.get("model"),
        base_url=base_url,
        monthly_spend_limit_usd=float(limit) if limit is not None else None,
        spend_warning_at_usd=float(warning) if warning is not None else None,
    )


def _parse_capabilities(item: dict[str, Any]) -> ModelCapabilities:
    capabilities = set(item.get("capabilities", []))
    aliases = {"vision": "image_input", "audio": "audio_input", "tools": "tool_calling"}
    capabilities = {aliases.get(value, value) for value in capabilities}
    costs = item.get("costs", {})
    return ModelCapabilities(
        input_modalities=frozenset(value for value in capabilities if value.endswith("_input")),
        output_modalities=frozenset(value for value in capabilities if value.endswith("_output")),
        structured_output=(
            bool(item["structured_output"])
            if "structured_output" in item
            else ("structured_output" in capabilities if capabilities else None)
        ),
        tool_calling=(
            bool(item["tool_calling"])
            if "tool_calling" in item
            else ("tool_calling" in capabilities if capabilities else None)
        ),
        streaming=(
            bool(item["streaming"])
            if "streaming" in item
            else ("streaming" in capabilities if capabilities else None)
        ),
        audio_transcription=(
            bool(item["audio_transcription"])
            if "audio_transcription" in item
            else ("audio_transcription" in capabilities if capabilities else None)
        ),
        quality_tier=_optional_int(item.get("quality_tier")),
        context_window=_optional_int(item.get("context_window")),
        max_output_tokens=_optional_int(item.get("max_output_tokens")),
        costs=CostRates(
            input_per_million=_optional_float(costs.get("input_per_million")),
            output_per_million=_optional_float(costs.get("output_per_million")),
            currency=str(costs.get("currency", "USD")),
            observed_at=costs.get("observed_at"),
        ),
    )


def _optional_int(value: Any) -> int | None:
    return int(value) if value is not None else None


def _optional_float(value: Any) -> float | None:
    return float(value) if value is not None else None
