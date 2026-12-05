"""Standard-library command-line adapter for the local StudySathi workflow."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import httpx

from studynotes.ai.config import load_provider_config
from studynotes.application import LocalApplication, RunStore


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="studysathi", description="Create source-grounded study notes locally."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser(
        "check", help="Validate local configuration and scan inputs without API calls."
    )
    _common(check)
    run = sub.add_parser("run", help="Analyze inputs and generate study notes.")
    _common(run)
    _run_options(run, defaults=True)
    resume = sub.add_parser("resume", help="Resume the latest incomplete run or a selected run ID.")
    resume.add_argument("run_id", nargs="?")
    _common(resume, optional_paths=True)
    _run_options(resume, defaults=False)
    models = sub.add_parser("models", help="List configured models or discover provider catalogs.")
    models.add_argument("--config", type=Path, default=Path("studynotes.local.toml"))
    models.add_argument("--env-file", type=Path, default=Path(".env"))
    models.add_argument(
        "--configured-only", action="store_true", help="Do not contact model catalog endpoints."
    )
    return parser


def _common(parser: argparse.ArgumentParser, *, optional_paths: bool = False) -> None:
    parser.add_argument("--input-dir", type=Path, default=None if optional_paths else Path("input"))
    parser.add_argument(
        "--output-dir", type=Path, default=None if optional_paths else Path("output")
    )
    parser.add_argument("--config", type=Path, default=Path("studynotes.local.toml"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))


def _run_options(parser: argparse.ArgumentParser, *, defaults: bool) -> None:
    parser.add_argument(
        "--detail",
        choices=("concise", "standard", "detailed"),
        default="standard" if defaults else None,
    )
    parser.add_argument(
        "--pdf",
        action="store_true",
        default=False if defaults else None,
        help="Export a PDF (requires optional renderer and native dependencies).",
    )
    parser.add_argument("--max-tokens", type=_positive_int, default=None)
    parser.add_argument("--max-cost-usd", type=_nonnegative_float, default=None)
    parser.add_argument("--batch-files", type=_positive_int, default=25 if defaults else None)
    parser.add_argument(
        "--batch-bytes", type=_positive_int, default=32 * 1024 * 1024 if defaults else None
    )


def main(argv: list[str] | None = None) -> int:
    parser = create_parser()
    args = parser.parse_args(argv)
    if args.command == "models":
        return _models(args)
    try:
        if args.command == "resume":
            selected_output = args.output_dir or Path("output")
            store = RunStore(selected_output / "reports" / "runs")
            resume_id = args.run_id or store.newest_incomplete()
            saved = store.load(resume_id)
            options = saved["options"]
            args.input_dir = args.input_dir or Path(options["input_dir"])
            args.output_dir = args.output_dir or Path(options["output_dir"])
        config = load_provider_config(
            args.config, env_file=args.env_file if args.env_file.is_file() else None
        )
        app = LocalApplication(config, input_dir=args.input_dir, output_dir=args.output_dir)
        if args.command == "check":
            result = app.check()
            print(json.dumps(result, indent=2, default=_json_default))
            return 0 if result["ready"] else 1
        if args.command == "run":
            result = app.run(
                run_id=None,
                detail=args.detail,
                export_pdf=args.pdf,
                max_tokens=args.max_tokens,
                max_cost_usd=args.max_cost_usd,
                batch_files=args.batch_files,
                batch_bytes=args.batch_bytes,
            )
        else:
            store = RunStore(args.output_dir / "reports" / "runs")
            run_id = resume_id
            saved = store.load(run_id)
            options = saved["options"]
            selected = {
                "detail": args.detail if args.detail is not None else options["detail"],
                "export_pdf": args.pdf if args.pdf is not None else options["export_pdf"],
                "max_tokens": args.max_tokens
                if args.max_tokens is not None
                else options["max_tokens"],
                "max_cost_usd": args.max_cost_usd
                if args.max_cost_usd is not None
                else options["max_cost_usd"],
                "batch_files": args.batch_files
                if args.batch_files is not None
                else options["batch_files"],
                "batch_bytes": args.batch_bytes
                if args.batch_bytes is not None
                else options["batch_bytes"],
            }
            result = app.resume(run_id, **selected)
        print(
            json.dumps(
                {
                    "run_id": result.run_id,
                    "status": result.status,
                    "markdown": str(result.markdown_path) if result.markdown_path else None,
                    "pdf": str(result.pdf_path) if result.pdf_path else None,
                    "issues": [issue.__dict__ for issue in result.issues],
                    "usage": result.usage["summary"],
                    "cost_note": result.estimated_cost_warning,
                },
                indent=2,
                default=_json_default,
            )
        )
        return 0
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"StudySathi: {exc}", file=sys.stderr)
        return 1


def _models(args) -> int:
    try:
        config = load_provider_config(
            args.config, env_file=args.env_file if args.env_file.is_file() else None
        )
        with httpx.Client(timeout=20) as client:
            app = LocalApplication(config, http_client=client)
            print(json.dumps(app.models(configured_only=args.configured_only), indent=2))
        return 0
    except (ValueError, OSError) as exc:
        print(f"StudySathi: {exc}", file=sys.stderr)
        return 1


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("value must be greater than zero")
    return number


def _nonnegative_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("value must be finite and zero or greater")
    return number


def _json_default(value):
    if isinstance(value, Path):
        return value.as_posix()
    if hasattr(value, "__dict__"):
        return value.__dict__
    return str(value)


if __name__ == "__main__":
    raise SystemExit(main())
