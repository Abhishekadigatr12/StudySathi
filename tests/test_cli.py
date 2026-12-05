from pathlib import Path

import pytest

from studynotes.cli import create_parser


def test_cli_help_and_arguments():
    parser = create_parser()
    assert parser.parse_args(["run", "--detail", "detailed"]).detail == "detailed"
    with pytest.raises(SystemExit):
        parser.parse_args(["run", "--detail", "verbose"])
    with pytest.raises(SystemExit):
        parser.parse_args(["run", "--max-tokens", "0"])


def test_env_file_is_explicit_and_configured_secret_is_not_printed(
    tmp_path: Path, monkeypatch, capsys
):
    from studynotes.cli import main

    config_path = tmp_path / "providers.toml"
    env_path = tmp_path / ".env.test"
    config_path.write_text(
        '[[accounts]]\nid="test"\nprovider="openai"\nsecret_env="TEST_STUDYSATHI_KEY"\nenabled=true\npriority=1\nmodel="model-a"\n',
        encoding="utf-8",
    )
    env_path.write_text("TEST_STUDYSATHI_KEY=synthetic-secret-not-a-real-key\n", encoding="utf-8")
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    (input_dir / "lesson.txt").write_text("Synthetic source.", encoding="utf-8")
    monkeypatch.delenv("TEST_STUDYSATHI_KEY", raising=False)
    assert (
        main(
            [
                "check",
                "--config",
                str(config_path),
                "--env-file",
                str(env_path),
                "--input-dir",
                str(input_dir),
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert '"credential_available": true' in output
    assert "TEST_STUDYSATHI_KEY" in output
    assert "synthetic-secret" not in output
    monkeypatch.delenv("TEST_STUDYSATHI_KEY", raising=False)
