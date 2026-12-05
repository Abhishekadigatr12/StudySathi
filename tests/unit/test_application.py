from pathlib import Path

import pytest

from studynotes.ai.config import ProviderConfig
from studynotes.ai.contracts import (
    CostRates,
    GenerationRequest,
    ModelCapabilities,
    ModelInfo,
    ProviderAccount,
)
from studynotes.ai.routing.capabilities import CapabilityRegistry
from studynotes.ai.usage.tracker import UsageTracker
from studynotes.application import BudgetRouter, InputScanner, RunStore
from studynotes.ingestion.service import SUPPORTED_EXTENSIONS


def test_supported_extensions_include_every_ingestion_parser_format():
    assert SUPPORTED_EXTENSIONS == {
        ".json",
        ".pdf",
        ".docx",
        ".pptx",
        ".md",
        ".text",
        ".txt",
        ".bmp",
        ".gif",
        ".jpeg",
        ".jpg",
        ".png",
        ".tif",
        ".tiff",
        ".webp",
    }


def test_scanner_recurses_skips_unsupported_and_deduplicates(tmp_path: Path):
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "a.txt").write_text("same", encoding="utf-8")
    (tmp_path / "copy.txt").write_text("same", encoding="utf-8")
    (tmp_path / "notes.md").write_text("supported", encoding="utf-8")
    (tmp_path / "audio.mp3").write_bytes(b"audio")

    result = InputScanner(tmp_path).scan()

    assert [item.path.name for item in result.files] == ["copy.txt", "notes.md"]
    assert {issue.code for issue in result.issues} == {"unsupported_format", "duplicate_input"}


def test_scanner_batches_by_file_count_and_bytes(tmp_path: Path):
    for name, value in (("a.txt", "1234"), ("b.txt", "5678"), ("c.txt", "abcd")):
        (tmp_path / name).write_text(value, encoding="utf-8")
    result = InputScanner(tmp_path).scan(batch_files=2, batch_bytes=8)
    assert [[item.path.name for item in batch] for batch in result.batches] == [
        ["a.txt", "b.txt"],
        ["c.txt"],
    ]


def test_run_store_rejects_changed_inputs(tmp_path: Path):
    store = RunStore(tmp_path)
    manifest = store.create("run-1", {}, "routing", [])
    store.save(manifest)
    with pytest.raises(ValueError, match="input"):
        store.validate("run-1", [{"path": "x.txt", "sha256": "changed"}], "routing")


def test_token_budget_rejects_before_call(tmp_path: Path):
    class Router:
        calls = 0

        def execute(self, request):
            self.calls += 1

    account = ProviderAccount("a", "openai", "KEY", model="m")
    router = Router()
    budgeted = BudgetRouter(
        router,
        UsageTracker(tmp_path / "usage.jsonl"),
        "run",
        max_tokens=10,
        max_cost_usd=None,
        capabilities=CapabilityRegistry(),
        config=ProviderConfig((account,), {}),
    )
    request = GenerationRequest(None, (), estimated_input_tokens=6, max_output_tokens=5)
    with pytest.raises(RuntimeError, match="token budget"):
        budgeted.execute(request)
    assert router.calls == 0


def test_cost_budget_requires_rates_for_every_enabled_account():
    account = ProviderAccount("a", "openai", "KEY", model="m")
    config = ProviderConfig((account,), {})
    capabilities = CapabilityRegistry()
    capabilities.register(ModelInfo("openai", "m", ModelCapabilities(costs=CostRates(1.0, 2.0))))
    BudgetRouter(
        object(),
        UsageTracker(),
        "run",
        max_tokens=None,
        max_cost_usd=1,
        capabilities=capabilities,
        config=config,
    )
    with pytest.raises(ValueError, match="cost cap requires"):
        BudgetRouter(
            object(),
            UsageTracker(),
            "run",
            max_tokens=None,
            max_cost_usd=1,
            capabilities=CapabilityRegistry(),
            config=config,
        )
