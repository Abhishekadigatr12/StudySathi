"""Checkpointed structured note generation built on the Phase 4 workflow engine."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace

from studynotes.ai.contracts import GenerationRequest, Message, ProviderResponse
from studynotes.ai.workflow import StageSpec, WorkflowRunner
from studynotes.analysis.models import AnalysisResult
from studynotes.notes.evidence import EvidenceCatalog
from studynotes.notes.models import StudyNote
from studynotes.notes.verification import VerificationIssue, VerificationReport, verify_note

DETAIL_LEVELS = {"concise", "standard", "detailed"}


@dataclass(frozen=True)
class NoteGeneration:
    note: StudyNote
    verification: VerificationReport
    responses: tuple[ProviderResponse, ...]
    catalog: EvidenceCatalog
    corrections: int = 0

    def to_report(self) -> dict:
        stage_names = ["note_outline", "note_draft", "note_review"]
        if self.corrections:
            stage_names.extend(("note_correction", "note_correction_review"))
        return {
            "corrections": self.corrections,
            "verification": {
                "passed": self.verification.passed,
                "issues": [issue.__dict__ for issue in self.verification.issues],
            },
            "stages": [
                {
                    "stage": stage,
                    "provider": response.provider,
                    "model": response.model,
                    "input_tokens": response.usage.input_tokens,
                    "output_tokens": response.usage.output_tokens,
                }
                for stage, response in zip(stage_names, self.responses, strict=True)
            ],
        }


class StudyNotePipeline:
    def __init__(
        self, router, checkpoints=None, *, max_output_tokens: int = 3000, max_corrections: int = 1
    ) -> None:
        if max_corrections not in (0, 1):
            raise ValueError("At most one note correction is supported.")
        self.router = router
        self.checkpoints = checkpoints
        self.max_output_tokens = max_output_tokens
        self.max_corrections = max_corrections

    def generate(
        self, analysis: AnalysisResult, run_id: str, detail_level: str = "standard"
    ) -> NoteGeneration:
        if detail_level not in DETAIL_LEVELS:
            raise ValueError("detail_level must be concise, standard, or detailed.")
        catalog = EvidenceCatalog.from_analysis(analysis)
        evidence = json.dumps(catalog.prompt_data(), ensure_ascii=False)
        analysis_json = json.dumps(analysis.to_dict(), ensure_ascii=False, default=_json_default)
        system = (
            "Create grounded notes. Return JSON only. Cite only supplied evidence IDs. "
            "Use claim status supported, inferred, or unsupported. Do not invent source locators."
        )
        outline = _request(
            system,
            "Plan learning objectives and a teaching order. Include topic sections, subtopics, "
            "and prerequisite dependencies; preserve contradictions and uncertainty. "
            f"Detail={detail_level}. Analysis: {analysis_json}",
            self.max_output_tokens,
            _outline_schema(),
        )
        draft = _request(
            system,
            "Write note JSON to the schema with evidence-grounded learning objectives, "
            "topic and subtopic headings, definitions, examples, comparisons, and formulas only "
            "when supported by analysis. Preserve disagreements.\n"
            f"Evidence: {evidence}\nAnalysis: {analysis_json}\n"
            f"Outline: {{outline}}\nDetail: {detail_level}",
            self.max_output_tokens,
            _note_schema(),
        )
        review = _request(
            "Review note coverage and factual support. JSON only.",
            'Return {"issues":[{"code":string,"message":string}]}.\n'
            f"Note: {{draft}}\nEvidence: {evidence}",
            800,
            _review_schema(),
        )
        validating_router = _ValidatingRouter(self.router, catalog)
        responses = list(
            WorkflowRunner(validating_router, self.checkpoints).run(
                run_id,
                (
                    StageSpec("note_outline", outline, 2),
                    StageSpec("note_draft", lambda outputs: _replace(draft, outputs, "outline"), 2),
                    StageSpec("note_review", lambda outputs: _replace(review, outputs, "draft"), 2),
                ),
            )
        )
        note = StudyNote.from_json(responses[1].text, catalog)
        semantic = _parse_review(responses[2].text, catalog)
        report = verify_note(note, analysis, catalog, semantic)
        corrections = 0
        if report.issues and self.max_corrections:
            correction = _request(
                system,
                "Correct this note once using only the provided evidence IDs. "
                "Preserve uncertainty and return note JSON.\n"
                f"Note: {responses[1].text}\n"
                f"Issues: {json.dumps([i.__dict__ for i in report.issues])}\nEvidence: {evidence}",
                self.max_output_tokens,
                _note_schema(),
            )
            corrected = WorkflowRunner(validating_router, self.checkpoints).run(
                run_id, (StageSpec("note_correction", correction, 2),)
            )[0]
            responses.append(corrected)
            note = StudyNote.from_json(corrected.text, catalog)
            corrections = 1
            final_review = _request(
                "Review the corrected note for remaining factual or coverage issues. JSON only.",
                'Return {"issues":[{"code":string,"message":string}]}.\n'
                f"Note: {corrected.text}\nEvidence: {evidence}",
                800,
                _review_schema(),
            )
            reviewed = WorkflowRunner(validating_router, self.checkpoints).run(
                run_id, (StageSpec("note_correction_review", final_review, 2),)
            )[0]
            responses.append(reviewed)
            report = verify_note(note, analysis, catalog, _parse_review(reviewed.text, catalog))
        return NoteGeneration(note, report, tuple(responses), catalog, corrections)


def _request(system: str, user: str, tokens: int, schema=None) -> GenerationRequest:
    messages = (Message("system", system), Message("user", user))
    return GenerationRequest(
        None,
        messages,
        max_output_tokens=tokens,
        estimated_input_tokens=max(1, (len(system) + len(user) + 3) // 4),
        structured_schema=schema,
    )


def _replace(request, outputs, key):
    text = outputs["note_outline" if key == "outline" else "note_draft"].text
    content = tuple(
        Message(message.role, message.content.replace("{" + key + "}", text))
        for message in request.messages
    )
    return GenerationRequest(
        request.model,
        content,
        request.required_capabilities,
        request.max_output_tokens,
        request.estimated_input_tokens,
        request.temperature,
        request.structured_schema,
        request.stream,
    )


def _parse_review(text, catalog):
    try:
        value = json.loads(text)
        if (
            not isinstance(value, dict)
            or set(value) != {"issues"}
            or not isinstance(value["issues"], list)
        ):
            raise ValueError
        issues = []
        required = {"code", "message", "severity", "evidence_ids", "suggested_correction"}
        for row in value["issues"]:
            if not isinstance(row, dict) or set(row) != required:
                raise ValueError
            if any(
                not isinstance(row[key], str) or not row[key].strip()
                for key in ("code", "message", "severity", "suggested_correction")
            ) or row["severity"] not in {"info", "warning", "error"}:
                raise ValueError
            if not isinstance(row["evidence_ids"], list) or any(
                not isinstance(identifier, str) or catalog.resolve(identifier) is None
                for identifier in row["evidence_ids"]
            ):
                raise ValueError
            issues.append(
                VerificationIssue(
                    row["code"],
                    row["message"],
                    row["severity"],
                    tuple(row["evidence_ids"]),
                    row["suggested_correction"],
                )
            )
        return tuple(issues)
    except (ValueError, TypeError, json.JSONDecodeError):
        return (
            VerificationIssue("review_unavailable", "Model verification response was invalid."),
        )


class _ValidatingRouter:
    """Validate fresh structured outputs before WorkflowRunner checkpoints them."""

    def __init__(self, router, catalog):
        self.router = router
        self.catalog = catalog

    def routing_fingerprint(self):
        if hasattr(self.router, "routing_fingerprint"):
            return self.router.routing_fingerprint()
        return None

    def execute(self, request):
        response = self.router.execute(request)
        if getattr(response, "finish_reason", None) in {
            "length",
            "max_tokens",
            "max_output_tokens",
        }:
            raise ValueError(
                "Model output was truncated at its token limit; no checkpoint was saved."
            )
        if request.stage in {"note_draft", "note_correction"}:
            StudyNote.from_json(response.text, self.catalog)
        elif request.stage == "note_outline":
            _parse_outline(response.text)
        elif request.stage in {"note_review", "note_correction_review"}:
            issues = _parse_review(response.text, self.catalog)
            if any(issue.code == "review_unavailable" for issue in issues):
                response = replace(
                    response,
                    text=json.dumps(
                        {
                            "issues": [
                                {"code": issue.code, "message": issue.message} for issue in issues
                            ]
                        }
                    ),
                )
        return response


def _parse_outline(text):
    try:
        value = json.loads(text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Note outline must be valid JSON.") from exc
    if (
        not isinstance(value, dict)
        or set(value) != {"learning_objectives", "sections"}
        or not isinstance(value["learning_objectives"], list)
        or any(
            not isinstance(item, str) or not item.strip() for item in value["learning_objectives"]
        )
        or not isinstance(value["sections"], list)
        or any(
            not isinstance(section, dict)
            or set(section) != {"title", "subtopics", "dependencies"}
            or not isinstance(section["title"], str)
            or not section["title"].strip()
            or any(
                not isinstance(section[key], list)
                or any(not isinstance(item, str) or not item.strip() for item in section[key])
                for key in ("subtopics", "dependencies")
            )
            for section in value["sections"]
        )
    ):
        raise ValueError("Note outline must contain objectives and valid topic sections.")


def _outline_schema():
    return {
        "type": "object",
        "properties": {
            "learning_objectives": {"type": "array", "items": {"type": "string"}},
            "sections": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "subtopics": {"type": "array", "items": {"type": "string"}},
                        "dependencies": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["title", "subtopics", "dependencies"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["learning_objectives", "sections"],
        "additionalProperties": False,
    }


def _review_schema():
    issue = {
        "type": "object",
        "properties": {
            "code": {"type": "string"},
            "message": {"type": "string"},
            "severity": {"type": "string", "enum": ["info", "warning", "error"]},
            "evidence_ids": {"type": "array", "items": {"type": "string"}},
            "suggested_correction": {"type": "string"},
        },
        "required": ["code", "message", "severity", "evidence_ids", "suggested_correction"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"issues": {"type": "array", "items": issue}},
        "required": ["issues"],
        "additionalProperties": False,
    }


def _note_schema():
    claim = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "evidence_ids": {"type": "array", "items": {"type": "string"}},
            "status": {"type": "string", "enum": ["supported", "inferred", "unsupported"]},
            "explanation": {"type": "string"},
        },
        "required": ["text", "evidence_ids", "status", "explanation"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "overview": claim,
            "learning_objectives": {"type": "array", "items": claim},
            "sections": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "claims": {"type": "array", "items": claim},
                        "tables": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "headers": {"type": "array", "items": {"type": "string"}},
                                    "rows": {
                                        "type": "array",
                                        "items": {"type": "array", "items": {"type": "string"}},
                                    },
                                    "evidence_ids": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                },
                                "required": ["headers", "rows", "evidence_ids"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": ["title", "claims", "tables"],
                    "additionalProperties": False,
                },
            },
            "takeaways": {"type": "array", "items": claim},
            "revision_notes": {"type": "array", "items": claim},
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"question": {"type": "string"}, "answer": claim},
                    "required": ["question", "answer"],
                    "additionalProperties": False,
                },
            },
        },
        "required": [
            "title",
            "overview",
            "learning_objectives",
            "sections",
            "takeaways",
            "revision_notes",
            "questions",
        ],
        "additionalProperties": False,
    }


def _json_default(value):
    if hasattr(value, "__dict__"):
        return value.__dict__
    raise TypeError(f"Cannot serialize {type(value).__name__}")
