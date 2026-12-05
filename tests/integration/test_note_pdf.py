import pytest

from studynotes.notes.pdf import PdfExporter, PdfRendererUnavailable


def test_pdf_export_reports_missing_optional_runtime(tmp_path, monkeypatch):
    import builtins

    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name == "weasyprint" or name.startswith("weasyprint."):
            raise ImportError("synthetic missing extra")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    with pytest.raises(PdfRendererUnavailable, match="optional PDF extra"):
        PdfExporter(tmp_path).export("Title", "# Title")


def test_pdf_export_contains_unicode_and_table_text(tmp_path):
    from pypdf import PdfReader

    try:
        path = PdfExporter(tmp_path).export(
            "Synthetic Study Notes",
            "# Synthetic Study Notes\n\nCafé and λ remain readable.\n\n"
            "| Term | Meaning |\n| --- | --- |\n| Cell | Basic unit |\n",
        )
    except PdfRendererUnavailable as exc:
        pytest.skip(str(exc))
    reader = PdfReader(path)
    assert len(reader.pages) >= 1
    assert (reader.pages[-1].extract_text() or "").strip()
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Synthetic Study Notes" in text
    assert "Cell" in text
    assert "Caf" in text


def test_pdf_export_paginates_large_table_without_blank_final_page(tmp_path):
    from pypdf import PdfReader

    rows = "\n".join(f"| Concept {index} | Explanation for item {index} |" for index in range(80))
    markdown = f"# Large table\n\n| Concept | Explanation |\n| --- | --- |\n{rows}\n"
    try:
        path = PdfExporter(tmp_path).export("Large Table", markdown)
    except PdfRendererUnavailable as exc:
        pytest.skip(str(exc))
    pages = PdfReader(path).pages
    assert len(pages) > 1
    assert (pages[-1].extract_text() or "").strip()
