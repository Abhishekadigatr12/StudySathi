"""Checks for the repository's Phase 2 configuration."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_document_dependencies_keep_pdf_renderer_optional() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    dependencies = project["project"]["dependencies"]
    optional_dependencies = project["project"]["optional-dependencies"]

    assert not any(dependency.lower().startswith("pymupdf") for dependency in dependencies)
    assert not any(dependency.lower().startswith("weasyprint") for dependency in dependencies)
    assert any(
        dependency.lower().startswith("weasyprint") for dependency in optional_dependencies["pdf"]
    )


def test_quality_tools_are_configured() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    dev_dependencies = project["dependency-groups"]["dev"]
    assert any(dependency.startswith("pytest") for dependency in dev_dependencies)
    assert any(dependency.startswith("ruff") for dependency in dev_dependencies)
    assert project["tool"]["pytest"]["ini_options"]["testpaths"] == ["tests"]
