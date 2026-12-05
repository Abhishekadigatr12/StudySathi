import hashlib
import struct
import zlib
from io import BytesIO

from docx import Document
from pptx import Presentation
from pptx.util import Inches
from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from studynotes.ingestion import IngestionService


def _synthetic_png() -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        checksum = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
        + chunk(b"IEND", b"")
    )


def test_extracts_pdf_text_with_page_locations(tmp_path):
    path = tmp_path / "notes.pdf"
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    writer.add_metadata({"/Title": "Synthetic PDF title", "/Author": "Synthetic PDF author"})
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 20 100 Td (Synthetic PDF text) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    with path.open("wb") as stream:
        writer.write(stream)

    report = IngestionService(tmp_path).ingest_paths([path])

    document = report.documents[0]
    assert document.kind == "pdf"
    assert "Synthetic PDF text" in document.segments[0].text
    assert document.segments[0].locator == {"page": 1}
    assert document.metadata["title"] == "Synthetic PDF title"
    assert document.metadata["author"] == "Synthetic PDF author"
    assert not report.issues


def test_extracts_docx_paragraphs_and_tables_in_document_order(tmp_path):
    path = tmp_path / "notes.docx"
    doc = Document()
    doc.add_paragraph("Before table")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Term"
    table.cell(0, 1).text = "Meaning"
    doc.add_paragraph("After table")
    doc.core_properties.author = "Synthetic Author"
    doc.save(path)

    document = IngestionService(tmp_path).ingest_paths([path]).documents[0]

    assert [segment.text for segment in document.segments] == [
        "Before table",
        "Term | Meaning",
        "After table",
    ]
    assert document.segments[1].locator["table"] == 1
    assert document.segments[0].locator["paragraph"] == 1
    assert document.metadata["author"] == "Synthetic Author"


def test_docx_embedded_image_has_traceable_multimodal_reference(tmp_path):
    path = tmp_path / "image-notes.docx"
    image_bytes = _synthetic_png()
    doc = Document()
    doc.add_picture(BytesIO(image_bytes))
    doc.save(path)

    report = IngestionService(tmp_path).ingest_paths([path])

    assert len(report.documents[0].images) == 1
    image = report.documents[0].images[0]
    assert image.media_type == "image/png"
    assert image.source_path == path.resolve().as_posix()
    assert image.read_bytes() == image_bytes
    assert image.locator["package_part"].startswith("word/media/")
    assert not report.issues


def test_extracts_pptx_slides_and_shape_locations(tmp_path):
    path = tmp_path / "slides.pptx"
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    shape = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    shape.text = "Synthetic slide text"
    presentation.core_properties.author = "Synthetic Presenter"
    presentation.slides.add_slide(presentation.slide_layouts[6])
    presentation.save(path)

    document = IngestionService(tmp_path).ingest_paths([path]).documents[0]

    assert document.kind == "pptx"
    assert document.segments[0].text == "Synthetic slide text"
    assert document.segments[0].locator["slide"] == 1
    assert document.segments[0].locator["shape"] == 1
    assert document.metadata["author"] == "Synthetic Presenter"


def test_pptx_embedded_image_has_traceable_multimodal_reference(tmp_path):
    path = tmp_path / "image-slides.pptx"
    image_bytes = _synthetic_png()
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.shapes.add_picture(BytesIO(image_bytes), Inches(1), Inches(1))
    presentation.save(path)

    report = IngestionService(tmp_path).ingest_paths([path])

    assert len(report.documents[0].images) == 1
    image = report.documents[0].images[0]
    assert image.media_type == "image/png"
    assert image.source_path == path.resolve().as_posix()
    assert image.read_bytes() == image_bytes
    assert image.locator["package_part"].startswith("ppt/media/")
    assert not report.issues


def test_image_ingestion_exposes_multimodal_reference_without_mutating_source(tmp_path):
    path = tmp_path / "diagram.png"
    image_bytes = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000b49444154789c636000020000050001a5f645400000000049454e44ae426082"
    )
    path.write_bytes(image_bytes)

    report = IngestionService(tmp_path).ingest_paths([path])

    image = report.documents[0].images[0]
    assert image.media_type == "image/png"
    assert image.source_path == path.resolve().as_posix()
    assert image.source_sha256 == hashlib.sha256(image_bytes).hexdigest()
    assert path.read_bytes() == image_bytes
    assert image.read_bytes() == image_bytes
    assert report.documents[0].segments == ()


def test_rejects_file_with_image_extension_but_non_image_content(tmp_path):
    path = tmp_path / "not-an-image.png"
    path.write_bytes(b"synthetic text, not a PNG")

    report = IngestionService(tmp_path).ingest_paths([path])

    assert report.documents == ()
    assert [issue.code for issue in report.issues] == ["invalid_image"]
