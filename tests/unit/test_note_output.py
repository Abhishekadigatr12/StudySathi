import hashlib
import json

from studynotes.analysis.models import AnalysisResult, SourceAnalysis, SourceReference
from studynotes.notes.evidence import EvidenceCatalog
from studynotes.notes.markdown import render_markdown
from studynotes.notes.models import StudyNote
from studynotes.notes.output import OutputManager


def test_markdown_cites_resolved_source_and_marks_inference(tmp_path):
    original = tmp_path / "input.pdf"
    original.write_bytes(b"synthetic source file")
    original_hash = hashlib.sha256(original.read_bytes()).digest()
    ref = SourceReference("s", 0, {"page": 2})
    catalog = EvidenceCatalog.from_analysis(
        AnalysisResult(
            source_analyses=(SourceAnalysis("s", "Summary", "pdf", (ref,), "lesson.pdf"),)
        )
    )
    evidence = catalog.records[0].id
    note = StudyNote.from_json(
        json.dumps(
            {
                "title": "Heat & Motion",
                "overview": claim(evidence, "supported"),
                "learning_objectives": [],
                "sections": [
                    {
                        "title": "Heat",
                        "claims": [claim(evidence, "inferred")],
                        "tables": [
                            {
                                "headers": ["Term", "Meaning"],
                                "rows": [["a|b", "thermal energy"]],
                                "evidence_ids": [evidence],
                            }
                        ],
                    }
                ],
                "takeaways": [],
                "revision_notes": [],
                "questions": [],
            }
        ),
        catalog,
    )
    markdown = render_markdown(note, catalog)
    assert "lesson.pdf, page 2" in markdown
    assert "**Inferred:**" in markdown
    assert "| a\\|b | thermal energy |" in markdown
    from markdown_it import MarkdownIt

    assert "<table>" in MarkdownIt("commonmark").enable("table").render(markdown)
    manager = OutputManager(tmp_path)
    first = manager.write_markdown(note.title, markdown, run_id="r1", detail_level="standard")
    second = manager.write_markdown(note.title, markdown, run_id="r2", detail_level="standard")
    assert first.markdown_path.exists() and second.markdown_path.name == "heat-motion-2.md"
    assert hashlib.sha256(original.read_bytes()).digest() == original_hash
    assert json.loads(first.metadata_path.read_text(encoding="utf-8"))["run_id"] == "r1"


def claim(evidence, status):
    return {
        "text": "A supported statement.",
        "evidence_ids": [evidence],
        "status": status,
        "explanation": "",
    }
