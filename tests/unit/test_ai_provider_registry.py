from studynotes.ai.config import ProviderConfig
from studynotes.ai.contracts import ProviderAccount
from studynotes.ai.providers.registry import ProviderRegistry


class HealthAdapter:
    def health(self, api_key, *, base_url=None):
        assert api_key == "synthetic-key"
        return True


def test_registry_reports_account_health_without_exposing_credentials(monkeypatch):
    monkeypatch.setenv("TEST_PROVIDER_KEY", "synthetic-key")
    account = ProviderAccount("account-1", "fake", "TEST_PROVIDER_KEY", model="model-1")
    registry = ProviderRegistry(ProviderConfig((account,), {}), adapters={"fake": HealthAdapter()})

    assert registry.check_health(account) is True
    assert registry.health_report() == {"account-1": {"provider": "fake", "status": "healthy"}}
    assert "synthetic-key" not in str(registry.health_report())


def test_registry_cooldown_prevents_repeated_attempts_until_expired(monkeypatch):
    now = [10.0]
    monkeypatch.setenv("TEST_PROVIDER_KEY", "synthetic-key")
    account = ProviderAccount("account-1", "fake", "TEST_PROVIDER_KEY", model="model-1")
    registry = ProviderRegistry(ProviderConfig((account,), {}), clock=lambda: now[0])

    registry.mark_unavailable("fake", cooldown_seconds=5)

    assert not registry.is_available("fake")
    now[0] = 16
    assert registry.is_available("fake")
