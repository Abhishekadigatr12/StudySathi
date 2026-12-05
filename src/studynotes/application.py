"""Local application composition, bounded input discovery, and safe run state."""

from __future__ import annotations

import hashlib
import json
import math
import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from studynotes.ai.checkpoints.manager import CheckpointStore
from studynotes.ai.config import ProviderConfig
from studynotes.ai.providers.registry import ProviderRegistry
from studynotes.ai.routing.capabilities import CapabilityRegistry
from studynotes.ai.routing.router import Router
from studynotes.ai.usage.tracker import UsageTracker
from studynotes.analysis.models import AnalysisResult
from studynotes.analysis.orchestrator import StudyAnalyzer
from studynotes.ingestion.models import IngestionIssue
from studynotes.ingestion.service import SUPPORTED_EXTENSIONS, IngestionService
from studynotes.notes.markdown import render_markdown
from studynotes.notes.output import OutputManager
from studynotes.notes.pdf import PdfExporter
from studynotes.notes.pipeline import StudyNotePipeline


@dataclass(frozen=True)
class ScannedFile:
    path: Path
    relative_path: str
    size_bytes: int
    sha256: str

    def manifest_entry(self) -> dict[str, Any]:
        return {"path": self.relative_path, "size_bytes": self.size_bytes, "sha256": self.sha256}


@dataclass(frozen=True)
class ScanResult:
    files: tuple[ScannedFile, ...]
    issues: tuple[IngestionIssue, ...]
    batches: tuple[tuple[ScannedFile, ...], ...]


class InputScanner:
    """Scan recursively using bounded file reads; never opens unsupported files."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).expanduser().resolve()

    def scan(self, *, batch_files: int = 25, batch_bytes: int = 32 * 1024 * 1024) -> ScanResult:
        if batch_files < 1 or batch_bytes < 1:
            raise ValueError("Batch file and byte limits must be positive.")
        if not self.root.is_dir():
            return ScanResult(
                (),
                (
                    IngestionIssue(
                        "input_directory_missing",
                        "Input directory is unavailable.",
                        self.root.as_posix(),
                    ),
                ),
                (),
            )
        issues: list[IngestionIssue] = []
        seen: dict[str, str] = {}
        files: list[ScannedFile] = []
        paths = sorted(
            (p for p in self.root.rglob("*") if p.is_file() and p.name != ".gitkeep"),
            key=lambda p: (
                p.relative_to(self.root).as_posix().casefold(),
                p.relative_to(self.root).as_posix(),
            ),
        )
        for path in paths:
            relative = path.relative_to(self.root).as_posix()
            if not path.resolve().is_relative_to(self.root):
                issues.append(
                    IngestionIssue(
                        "source_outside_input",
                        "A linked source points outside the configured input directory; skipped.",
                        path.as_posix(),
                        severity="warning",
                    )
                )
                continue
            if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                issues.append(
                    IngestionIssue(
                        "unsupported_format",
                        f"Unsupported file extension: {path.suffix or '(none)'}.",
                        path.as_posix(),
                        severity="warning",
                    )
                )
                continue
            try:
                digest = hashlib.sha256()
                with path.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                sha = f"sha256:{digest.hexdigest()}"
                size = path.stat().st_size
            except OSError:
                issues.append(
                    IngestionIssue(
                        "source_unreadable", "The source file could not be read.", path.as_posix()
                    )
                )
                continue
            if sha in seen:
                issues.append(
                    IngestionIssue(
                        "duplicate_input",
                        f"Duplicate of {seen[sha]} by content hash; skipped.",
                        path.as_posix(),
                        severity="warning",
                    )
                )
                continue
            seen[sha] = relative
            files.append(ScannedFile(path, relative, size, sha))
        batches: list[tuple[ScannedFile, ...]] = []
        current: list[ScannedFile] = []
        current_bytes = 0
        for item in files:
            if current and (
                len(current) >= batch_files or current_bytes + item.size_bytes > batch_bytes
            ):
                batches.append(tuple(current))
                current, current_bytes = [], 0
            current.append(item)
            current_bytes += item.size_bytes
        if current:
            batches.append(tuple(current))
        return ScanResult(tuple(files), tuple(issues), tuple(batches))


class RunStore:
    """Store secret-free manifests under the ignored reports directory."""

    def __init__(self, root: Path | str = "output/reports/runs") -> None:
        self.root = Path(root).expanduser().resolve()

    def create(self, run_id: str, options: dict, routing: str, inputs: list[dict]) -> dict:
        return {
            "version": 1,
            "run_id": run_id,
            "status": "created",
            "created_at": datetime.now(UTC).isoformat(),
            "updated_at": datetime.now(UTC).isoformat(),
            "options": options,
            "routing_fingerprint": routing,
            "inputs": inputs,
            "outputs": [],
            "error_category": None,
        }

    def save(self, manifest: dict) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        path = self._path(manifest["run_id"])
        manifest["updated_at"] = datetime.now(UTC).isoformat()
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        temporary.replace(path)
        return path

    def load(self, run_id: str) -> dict:
        path = self._path(run_id)
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("Run manifest is unavailable or malformed.") from exc
        if (
            not isinstance(value, dict)
            or value.get("version") != 1
            or value.get("run_id") != run_id
        ):
            raise ValueError("Run manifest is invalid.")
        return value

    def validate(self, run_id: str, inputs: list[dict], routing: str) -> dict:
        manifest = self.load(run_id)
        if manifest.get("inputs") != inputs:
            raise ValueError("Run inputs changed since the previous attempt.")
        if manifest.get("routing_fingerprint") != routing:
            raise ValueError("Provider routing configuration changed since the previous attempt.")
        if manifest.get("status") == "complete":
            raise ValueError("This run is already complete.")
        return manifest

    def newest_incomplete(self) -> str:
        manifests = []
        for path in self.root.glob("*.json") if self.root.is_dir() else ():
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
                if value.get("status") != "complete":
                    manifests.append((value.get("updated_at", ""), value.get("run_id", "")))
            except (OSError, json.JSONDecodeError):
                continue
        if not manifests:
            raise ValueError("No incomplete run is available to resume.")
        return max(manifests)[1]

    def _path(self, run_id: str) -> Path:
        safe = "".join(ch for ch in run_id if ch.isalnum() or ch in "-_.")
        if not safe or safe != run_id:
            raise ValueError("Run ID contains invalid characters.")
        return self.root / f"{safe}.json"


class BudgetRouter:
    def __init__(
        self,
        router,
        tracker: UsageTracker,
        run_id: str,
        *,
        max_tokens: int | None,
        max_cost_usd: float | None,
        capabilities: CapabilityRegistry,
        config: ProviderConfig,
    ) -> None:
        self.router, self.tracker, self.run_id = router, tracker, run_id
        self.max_tokens, self.max_cost_usd = max_tokens, max_cost_usd
        self.capabilities, self.config = capabilities, config
        self.reserved_tokens = 0
        self.reserved_cost = 0.0
        self.token_prices: tuple[float, float] | None = None
        if max_cost_usd is not None:
            rates = []
            for account in config.accounts:
                if not account.enabled or not account.model:
                    continue
                model = capabilities.get(account.provider, account.model)
                if (
                    model is None
                    or model.capabilities.costs.input_per_million is None
                    or model.capabilities.costs.output_per_million is None
                ):
                    raise ValueError(
                        "A cost cap requires configured input and output prices "
                        "for every enabled model."
                    )
                rates.append(
                    (
                        model.capabilities.costs.input_per_million,
                        model.capabilities.costs.output_per_million,
                    )
                )
            if not rates:
                raise ValueError(
                    "A cost cap requires at least one enabled model with configured prices."
                )
            self.token_prices = (max(r[0] for r in rates), max(r[1] for r in rates))

    def routing_fingerprint(self):
        return self.router.routing_fingerprint()

    def execute(self, request):
        estimate = (request.estimated_input_tokens or 0) + (request.max_output_tokens or 0)
        existing = self.tracker.report(run_id=self.run_id)["summary"]
        if (
            self.max_tokens is not None
            and existing["input_tokens"]
            + existing["output_tokens"]
            + self.reserved_tokens
            + estimate
            > self.max_tokens
        ):
            raise RuntimeError(
                "Configured run token budget would be exceeded; provider call was not made."
            )
        cost = 0.0
        if self.token_prices:
            cost = (
                (request.estimated_input_tokens or 0) * self.token_prices[0]
                + (request.max_output_tokens or 0) * self.token_prices[1]
            ) / 1_000_000
            recorded_cost = existing["estimated_cost_usd"] or 0.0
            if recorded_cost + self.reserved_cost + cost > self.max_cost_usd:
                raise RuntimeError(
                    "Configured estimated cost budget would be exceeded; "
                    "provider call was not made."
                )
        self.reserved_tokens += estimate
        self.reserved_cost += cost
        try:
            return self.router.execute(request)
        finally:
            self.reserved_tokens -= estimate
            self.reserved_cost -= cost


@dataclass(frozen=True)
class ApplicationResult:
    run_id: str
    status: str
    markdown_path: Path | None
    pdf_path: Path | None
    issues: tuple[IngestionIssue, ...]
    usage: dict[str, Any]
    estimated_cost_warning: str | None = None


class LocalApplication:
    def __init__(
        self,
        config: ProviderConfig,
        *,
        input_dir: Path | str = "input",
        output_dir: Path | str = "output",
        tracker: UsageTracker | None = None,
        checkpoints: CheckpointStore | None = None,
        http_client: httpx.Client | None = None,
        router=None,
    ) -> None:
        self.config = config
        self.input_dir, self.output_dir = Path(input_dir).resolve(), Path(output_dir).resolve()
        self.tracker = tracker or UsageTracker(self.output_dir / "reports" / "usage.jsonl")
        self.checkpoints = checkpoints or CheckpointStore(
            self.output_dir / "reports" / "checkpoints"
        )
        self.capabilities = CapabilityRegistry(config.model_overrides)
        self.providers = ProviderRegistry(config, client=http_client)
        self.router = router or Router(self.providers, self.capabilities, tracker=self.tracker)
        self._custom_router = router is not None

    def check(self) -> dict[str, Any]:
        scan = InputScanner(self.input_dir).scan()
        from studynotes.ai.providers.adapters import ADAPTERS

        accounts = [
            {
                "id": a.account_id,
                "provider": a.provider,
                "enabled": a.enabled,
                "secret_env": a.secret_env,
                "credential_available": bool(os.environ.get(a.secret_env)) if a.enabled else False,
                "model_configured": bool(a.model),
                "provider_supported": a.provider in ADAPTERS,
            }
            for a in self.config.accounts
        ]
        return {
            "input_dir_exists": self.input_dir.is_dir(),
            "supported_files": len(scan.files),
            "accounts": accounts,
            "issues": scan.issues,
            "ready": self.input_dir.is_dir()
            and bool(scan.files)
            and any(
                a["enabled"]
                and a["credential_available"]
                and a["model_configured"]
                and a["provider_supported"]
                for a in accounts
            ),
            "providers_checked_online": False,
        }

    def models(self, *, configured_only: bool = False) -> list[dict[str, Any]]:
        result = []
        for account in sorted(self.config.accounts, key=lambda a: (a.priority, a.account_id)):
            row = {
                "account": account.account_id,
                "provider": account.provider,
                "enabled": account.enabled,
                "model": account.model,
                "discovered_models": [],
            }
            if account.enabled and not configured_only and os.environ.get(account.secret_env):
                try:
                    discovered = self.providers.discover(account)
                    for item in discovered:
                        self.capabilities.register(item)
                    row["discovered_models"] = [item.model_id for item in discovered]
                except Exception as exc:
                    row["discovery_error"] = _safe_error(exc)
            result.append(row)
        return result

    def run(
        self,
        *,
        run_id: str | None = None,
        detail: str = "standard",
        export_pdf: bool = False,
        max_tokens: int | None = None,
        max_cost_usd: float | None = None,
        batch_files: int = 25,
        batch_bytes: int = 32 * 1024 * 1024,
        resume: bool = False,
    ) -> ApplicationResult:
        if detail not in {"concise", "standard", "detailed"}:
            raise ValueError("Detail must be concise, standard, or detailed.")
        if max_tokens is not None and max_tokens < 1:
            raise ValueError("The token budget must be greater than zero.")
        if max_cost_usd is not None and (not math.isfinite(max_cost_usd) or max_cost_usd < 0):
            raise ValueError("The cost budget must be a finite, non-negative amount.")
        if _paths_overlap(self.input_dir, self.output_dir):
            raise ValueError("Input and output directories must not overlap.")
        scan = InputScanner(self.input_dir).scan(batch_files=batch_files, batch_bytes=batch_bytes)
        if not scan.files:
            raise ValueError("No supported input files were found.")
        if not self._custom_router:
            from studynotes.ai.providers.adapters import ADAPTERS

            eligible = [
                account
                for account in self.config.accounts
                if account.enabled
                and account.model
                and account.provider in ADAPTERS
                and os.environ.get(account.secret_env)
            ]
            if not eligible:
                raise ValueError(
                    "No enabled provider account has both a configured model and credential. "
                    "Run 'studysathi check' for configuration status."
                )
        run_id = run_id or str(uuid.uuid4())
        store = RunStore(self.output_dir / "reports" / "runs")
        inputs = [item.manifest_entry() for item in scan.files]
        options = {
            "detail": detail,
            "export_pdf": export_pdf,
            "max_tokens": max_tokens,
            "max_cost_usd": max_cost_usd,
            "batch_files": batch_files,
            "batch_bytes": batch_bytes,
            "input_dir": str(self.input_dir),
            "output_dir": str(self.output_dir),
        }
        if resume:
            manifest = store.validate(run_id, inputs, self.router.routing_fingerprint())
            if manifest.get("options") != options:
                raise ValueError("Run options changed since the previous attempt.")
        else:
            manifest = store.create(run_id, options, self.router.routing_fingerprint(), inputs)
        manifest["status"] = "running"
        store.save(manifest)
        try:
            budget_router = BudgetRouter(
                self.router,
                self.tracker,
                run_id,
                max_tokens=max_tokens,
                max_cost_usd=max_cost_usd,
                capabilities=self.capabilities,
                config=self.config,
            )
            batches: list[AnalysisResult] = []
            issues = list(scan.issues)
            for index, batch in enumerate(scan.batches):
                report = IngestionService(self.input_dir).ingest_paths(item.path for item in batch)
                issues.extend(report.issues)
                analysis = StudyAnalyzer(budget_router, self.checkpoints).analyze(
                    report, run_id, stage_namespace=f"batch-{index}"
                )
                batches.append(analysis)
            if not any(batch.source_analyses or batch.topics for batch in batches):
                raise ValueError("No readable source content was available for note generation.")
            analysis = _merge_analysis(batches)
            note = StudyNotePipeline(budget_router, self.checkpoints).generate(
                analysis, run_id, detail
            )
            markdown = render_markdown(note.note, note.catalog, note.verification)
            output = OutputManager(self.output_dir).write_markdown(
                note.note.title,
                markdown,
                run_id=run_id,
                detail_level=detail,
                report=note.to_report(),
            )
            pdf_path = (
                PdfExporter(self.output_dir).export(note.note.title, markdown)
                if export_pdf
                else None
            )
            usage = self.tracker.report(run_id=run_id)
            manifest.update(
                status="complete",
                outputs=[output.markdown_path.relative_to(self.output_dir).as_posix()]
                + ([pdf_path.relative_to(self.output_dir).as_posix()] if pdf_path else []),
                error_category=None,
                usage=usage["summary"],
            )
            store.save(manifest)
            warning = (
                "Some successful requests have unknown pricing; reported cost is an estimate."
                if usage["summary"]["unknown_cost_events"]
                else "Provider cost is estimated where pricing is configured; "
                "it is not a billing statement."
            )
            return ApplicationResult(
                run_id, "complete", output.markdown_path, pdf_path, tuple(issues), usage, warning
            )
        except Exception as exc:
            manifest.update(status="failed", error_category=_error_category(exc))
            store.save(manifest)
            raise

    def resume(self, run_id: str | None = None, **options) -> ApplicationResult:
        store = RunStore(self.output_dir / "reports" / "runs")
        return self.run(run_id=run_id or store.newest_incomplete(), resume=True, **options)


def _merge_analysis(results: list[AnalysisResult]) -> AnalysisResult:
    from dataclasses import fields

    return AnalysisResult(
        **{
            field.name: tuple(value for result in results for value in getattr(result, field.name))
            for field in fields(AnalysisResult)
        }
    )


def _safe_error(exc: Exception) -> str:
    from studynotes.ai.contracts import ProviderFailure

    if isinstance(exc, ProviderFailure):
        return f"Provider request failed ({exc.category.value})."
    return f"Provider discovery failed ({type(exc).__name__})."


def _paths_overlap(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def _error_category(exc: Exception) -> str:
    from studynotes.ai.contracts import ProviderFailure

    return exc.category.value if isinstance(exc, ProviderFailure) else type(exc).__name__
