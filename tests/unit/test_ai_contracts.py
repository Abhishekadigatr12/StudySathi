import pytest

from studynotes.ai.config import load_provider_config
from studynotes.ai.contracts import FailureCategory, ProviderFailure


def test_provider_config_loads_named_accounts_without_storing_secrets(tmp_path, monkeypatch):
    config_path = tmp_path / "providers.toml"
    config_path.write_text(
        "[[accounts]]\n"
        'id = "fm-primary"\n'
        'provider = "freemodel"\n'
        'secret_env = "STUDYSATHI_FREEMODEL_API_KEY"\n'
        'enabled = true\npriority = 1\nmodel = "model-a"\n'
        'base_url = "https://freemodel.in/v1"\n'
        '\n[[models]]\nprovider = "freemodel"\nmodel = "model-a"\n'
        'capabilities = ["text_input", "text_output", "vision"]\n'
        "context_window = 32768\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("STUDYSATHI_FREEMODEL_API_KEY", "secret-value")

    config = load_provider_config(config_path)

    account = config.accounts[0]
    assert account.account_id == "fm-primary"
    assert account.model == "model-a"
    assert account.secret_env == "STUDYSATHI_FREEMODEL_API_KEY"
    assert config.resolve_secret(account) == "secret-value"
    assert "secret-value" not in repr(config)
    assert config.model_overrides[("freemodel", "model-a")].context_window == 32768


def test_missing_secret_error_does_not_echo_secret_value_or_name(tmp_path, monkeypatch):
    config_path = tmp_path / "providers.toml"
    config_path.write_text(
        '[[accounts]]\nid="fm"\nprovider="freemodel"\nsecret_env="MISSING_KEY"\n',
        encoding="utf-8",
    )
    monkeypatch.delenv("MISSING_KEY", raising=False)

    config = load_provider_config(config_path)

    with pytest.raises(ValueError, match="credential") as caught:
        config.resolve_secret(config.accounts[0])
    assert "MISSING_KEY" not in str(caught.value)


def test_failure_contract_keeps_only_sanitized_fields():
    failure = ProviderFailure(
        FailureCategory.RATE_LIMIT,
        "rate limited",
        status_code=429,
        retry_after=3.0,
    )

    assert failure.category is FailureCategory.RATE_LIMIT
    assert failure.retry_after == 3.0
    assert "api_key" not in str(failure)


def test_env_file_is_loaded_only_when_explicitly_selected(tmp_path, monkeypatch):
    config_path = tmp_path / "providers.toml"
    config_path.write_text(
        '[[accounts]]\nid="fm"\nprovider="freemodel"\nsecret_env="TEST_LOCAL_KEY"\n',
        encoding="utf-8",
    )
    env_path = tmp_path / "synthetic.env"
    env_path.write_text("TEST_LOCAL_KEY=synthetic-test-key\n", encoding="utf-8")
    monkeypatch.delenv("TEST_LOCAL_KEY", raising=False)

    config = load_provider_config(config_path, env_file=env_path)

    assert config.resolve_secret(config.accounts[0]) == "synthetic-test-key"


def test_provider_account_rejects_untrusted_custom_base_urls(tmp_path):
    config_path = tmp_path / "providers.toml"
    config_path.write_text(
        '[[accounts]]\nid="openai-custom"\nprovider="openai"\n'
        'secret_env="OPENAI_KEY"\nbase_url="https://attacker.invalid/v1"\n',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="base URL"):
        load_provider_config(config_path)


def test_freemodel_base_url_rejects_nonstandard_port(tmp_path):
    config_path = tmp_path / "providers.toml"
    config_path.write_text(
        '[[accounts]]\nid="fm"\nprovider="freemodel"\nsecret_env="FM_KEY"\n'
        'base_url="https://freemodel.in:444/v1"\n',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="base URL"):
        load_provider_config(config_path)


def test_secret_reference_must_be_an_environment_variable_name(tmp_path):
    config_path = tmp_path / "providers.toml"
    config_path.write_text(
        '[[accounts]]\nid="openai-main"\nprovider="openai"\n'
        'secret_env="sk-example-not-a-variable"\n',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="secret_env"):
        load_provider_config(config_path)
