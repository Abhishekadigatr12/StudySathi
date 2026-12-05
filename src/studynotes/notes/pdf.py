"""Optional Markdown-to-PDF export through WeasyPrint."""

from __future__ import annotations

import tempfile
from pathlib import Path
from urllib.parse import urlparse

from studynotes.notes.output import _unique_path


class PdfRendererUnavailable(RuntimeError):
    """The optional WeasyPrint/Pango runtime is unavailable."""


class PdfExporter:
    def __init__(self, root: Path | str = "output", css_path: Path | str | None = None) -> None:
        self.root = Path(root).resolve()
        self.css_path = (
            Path(css_path)
            if css_path
            else Path(__file__).parents[3] / "templates" / "study-notes.css"
        )

    def export(self, title: str, markdown: str) -> Path:
        try:
            from markdown_it import MarkdownIt
            from weasyprint import CSS, HTML
        except (ImportError, OSError) as exc:
            raise PdfRendererUnavailable(
                "PDF export needs the optional PDF extra and WeasyPrint's native Pango runtime."
            ) from exc

        def safe_fetcher(url: str):
            raise ValueError(
                f"PDF resource loading is disabled: {urlparse(url).scheme or 'unknown'} URL."
            )

        body = MarkdownIt("commonmark", {"html": False}).enable("table").render(markdown)
        document = (
            "<!doctype html><html><head><meta charset='utf-8'><title>"
            f"{_html_escape(title)}</title></head><body><main>{body}</main></body></html>"
        )
        folder = self.root / "pdf"
        folder.mkdir(parents=True, exist_ok=True)
        target = _unique_path(folder, _safe_slug(title), ".pdf")
        try:
            renderer = HTML(string=document, url_fetcher=safe_fetcher)
            css = CSS(filename=str(self.css_path))
            with tempfile.NamedTemporaryFile(
                dir=folder, prefix=".studynotes-", suffix=".pdf", delete=False
            ) as handle:
                temporary = Path(handle.name)
            renderer.write_pdf(temporary, stylesheets=[css])
            temporary.replace(target)
        except Exception as exc:
            if isinstance(exc, PdfRendererUnavailable):
                raise
            raise PdfRendererUnavailable(f"PDF rendering failed: {type(exc).__name__}.") from exc
        finally:
            if "temporary" in locals():
                temporary.unlink(missing_ok=True)
        return target


def _safe_slug(title: str) -> str:
    import re

    return re.sub(r"[^a-zA-Z0-9]+", "-", title.lower()).strip("-")[:72] or "study-notes"


def _html_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )
