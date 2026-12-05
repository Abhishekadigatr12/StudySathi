from studynotes.ingestion import IngestionService


def test_directory_ingestion_continues_after_unsupported_and_malformed_files(tmp_path):
    (tmp_path / "documents").mkdir()
    good = tmp_path / "documents" / "notes.txt"
    good.write_text("Synthetic plain text", encoding="utf-8")
    unsupported = tmp_path / "documents" / "archive.bin"
    unsupported.write_bytes(b"not supported")
    malformed = tmp_path / "documents" / "broken.json"
    malformed.write_text("{", encoding="utf-8")

    report = IngestionService(tmp_path).ingest_directory()

    assert len(report.documents) == 1
    assert report.documents[0].segments[0].text == "Synthetic plain text"
    assert {issue.code for issue in report.issues} == {"unsupported_format", "malformed_json"}
    assert report.summary["files_seen"] == 3
    assert report.summary["files_ingested"] == 1
    assert report.summary["files_with_issues"] == 2


def test_report_keeps_source_metadata_and_original_file_intact(tmp_path):
    path = tmp_path / "source.txt"
    original = b"Synthetic source text\n"
    path.write_bytes(original)

    report = IngestionService(tmp_path).ingest_paths([path])
    source = report.documents[0].source

    assert source.name == "source.txt"
    assert source.size_bytes == len(original)
    assert source.sha256 == "sha256:" + __import__("hashlib").sha256(original).hexdigest()
    assert path.read_bytes() == original
    assert report.to_dict()["documents"][0]["source"]["sha256"] == source.sha256


def test_empty_scanned_pdf_is_reported_as_partial_extraction(tmp_path):
    from pypdf import PdfWriter

    path = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with path.open("wb") as stream:
        writer.write(stream)

    report = IngestionService(tmp_path).ingest_paths([path])

    assert report.documents[0].segments == ()
    assert any(issue.code == "no_extractable_text" for issue in report.issues)
