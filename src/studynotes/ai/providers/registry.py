"""Configured provider adapter registry and model discovery cache."""

from __future__ import annotations

import time
from typing import Any

import httpx

from studynotes.ai.config import ProviderConfig
from studynotes.ai.contracts import ModelInfo, ProviderAccount, ProviderFailure
from studynotes.ai.providers.adapters import create_provider_adapter


class ProviderRegistry:
    def __init__(
        self,
        config: ProviderConfig,
        *,
        adapters: dict[str, Any] | None = None,
        client: httpx.Client | None = None,
        clock=time.monotonic,
    ) -> None:
        self.config = config
        self.adapters = adapters or {}
        self.client = client
        self.clock = clock
        self._catalogs: dict[str, tuple[ModelInfo, ...]] = {}
        self._health: dict[str, tuple[str, float | None]] = {}

    def adapter(self, provider: str):
        if provider not in self.adapters:
            self.adapters[provider] = create_provider_adapter(provider, client=self.client)
        return self.adapters[provider]

    def secret(self, account: ProviderAccount) -> str:
        return self.config.resolve_secret(account)

    def discover(self, account: ProviderAccount, *, refresh: bool = False) -> tuple[ModelInfo, ...]:
        if not refresh and account.account_id in self._catalogs:
            return self._catalogs[account.account_id]
        models = self.adapter(account.provider).list_models(
            self.secret(account), base_url=account.base_url
        )
        self._catalogs[account.account_id] = models
        return models

    def check_health(self, account: ProviderAccount) -> bool:
        try:
            healthy = self.adapter(account.provider).health(
                self.secret(account), base_url=account.base_url
            )
        except (ValueError, ProviderFailure):
            healthy = False
        if healthy:
            self._health[account.provider] = ("healthy", None)
        else:
            self.mark_unavailable(account.provider)
        return healthy

    def mark_unavailable(self, provider: str, *, cooldown_seconds: float = 30.0) -> None:
        self._health[provider] = ("unavailable", self.clock() + max(0.0, cooldown_seconds))

    def mark_healthy(self, provider: str) -> None:
        self._health[provider] = ("healthy", None)

    def is_available(self, provider: str) -> bool:
        current = self._health.get(provider)
        if current is None or current[0] != "unavailable":
            return True
        if current[1] is not None and self.clock() >= current[1]:
            self._health.pop(provider, None)
            return True
        return False

    def health_report(self) -> dict[str, dict[str, str]]:
        report = {}
        for account in self.config.accounts:
            state = self._health.get(account.provider)
            status = state[0] if state else "unknown"
            if status == "unavailable" and self.is_available(account.provider):
                status = "unknown"
            report[account.account_id] = {"provider": account.provider, "status": status}
        return report
