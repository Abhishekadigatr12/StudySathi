"""Canonical Markdown renderer for validated study notes."""

from __future__ import annotations

import re

from studynotes.notes.evidence import EvidenceCatalog
from studynotes.notes.models import NoteClaim, StudyNote
from studynotes.notes.verification import VerificationReport


def render_markdown(
    note: StudyNote, catalog: EvidenceCatalog, verification: VerificationReport | None = None
) -> str:
    lines = [
        f"# {_escape(note.title)}",
        "",
        "## Overview",
        "",
        *_render_claim(note.overview, catalog),
        "",
    ]
    if note.learning_objectives:
        lines.extend(("## Learning objectives", ""))
        for objective in note.learning_objectives:
            lines.extend(("- " + _claim_line(objective, catalog), ""))
    if note.sections:
        lines.extend(("## Topic notes", ""))
        for section in note.sections:
            lines.extend((f"### {_escape(section.title)}", ""))
            for claim in section.claims:
                lines.extend(_render_claim(claim, catalog))
                lines.append("")
            for table in section.tables:
                lines.append("| " + " | ".join(_table_cell(cell) for cell in table.headers) + " |")
                lines.append("| " + " | ".join("---" for _ in table.headers) + " |")
                for row in table.rows:
                    lines.append("| " + " | ".join(_table_cell(cell) for cell in row) + " |")
                references = _citations(table.evidence_ids, catalog)
                if references:
                    lines.append("\n" + references)
                lines.append("")
    if note.takeaways:
        lines.extend(("## Key takeaways", ""))
        for claim in note.takeaways:
            lines.extend(("- " + _claim_line(claim, catalog), ""))
    if note.revision_notes:
        lines.extend(("## Revision notes", ""))
        for claim in note.revision_notes:
            lines.extend(("- " + _claim_line(claim, catalog), ""))
    if note.questions:
        lines.extend(("## Questions and answers", ""))
        for question, answer in note.questions:
            lines.extend((f"**Q: {_escape(question)}**", "", *_render_claim(answer, catalog), ""))
    if verification:
        lines.extend(
            (
                "## Coverage and verification report",
                "",
                f"Verification: {'passed' if verification.passed else 'review required'}",
                "",
            )
        )
        if catalog.records:
            lines.extend(("### Sources covered", ""))
            for name in sorted({record.source_name for record in catalog.records}):
                lines.append(f"- {_escape(name)}")
            lines.append("")
        if verification.issues:
            lines.extend(("### Gaps, unreadable items, or uncertainty", ""))
            for issue in verification.issues:
                lines.append(f"- **{_escape(issue.code)}:** {_escape(issue.message)}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _render_claim(claim: NoteClaim, catalog: EvidenceCatalog) -> list[str]:
    return [_claim_line(claim, catalog)]


def _claim_line(claim: NoteClaim, catalog: EvidenceCatalog) -> str:
    label = f"**{claim.status.title()}:** " if claim.status != "supported" else ""
    explanation = f" ({_escape(claim.explanation)})" if claim.explanation else ""
    citations = _citations(claim.evidence_ids, catalog)
    suffix = " " + citations if citations else ""
    return label + _escape(claim.text) + explanation + suffix


def _citations(evidence_ids: tuple[str, ...], catalog: EvidenceCatalog) -> str:
    citations = []
    for evidence_id in evidence_ids:
        record = catalog.resolve(evidence_id)
        if record:
            citations.append(f"[Source: {_escape(record.source_name)}{_locator(record.locator)}]")
    return " ".join(dict.fromkeys(citations))


def _table_cell(value: str) -> str:
    return _escape(value.replace("\n", " ")).replace("|", "\\|")


def _locator(locator: dict) -> str:
    labels = (
        ("page", "page"),
        ("slide", "slide"),
        ("shape", "shape"),
        ("paragraph", "paragraph"),
        ("table", "table"),
        ("inline_shape", "inline shape"),
        ("message_id", "message"),
        ("order", "message order"),
        ("line_start", "line"),
    )
    parts = [f"{label} {locator[key]}" for key, label in labels if key in locator]
    if "char_start" in locator or "char_end" in locator:
        start = locator.get("char_start", "?")
        end = locator.get("char_end", "?")
        parts.append(f"characters {start}-{end}")
    return ", " + ", ".join(parts) if parts else ""


def _escape(value: str) -> str:
    return re.sub(r"([\\`*_{}\[\]<])", r"\\\1", value)
