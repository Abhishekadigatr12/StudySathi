import json

import pytest

from studynotes.analysis.models import AnalysisResult, SourceReference, parse_stage


def test_analysis_result_parses_and_validates_known_source_locators():
    reference = SourceReference("source-1", 0, {"page": 1})
    payload = {
        "source_analyses": [
            {
                "source_id": "source-1",
                "summary": "Algebra",
                "kind": "text",
                "source_refs": [reference.to_dict()],
            }
        ],
        "understood_claims": [],
        "topics": [
            {
                "name": "Equations",
                "description": "Linear equations.",
                "subtopics": [],
                "terminology": [],
                "examples": [],
                "source_refs": [reference.to_dict()],
            }
        ],
        "explanations": [],
        "comparisons": [],
        "uncertainties": [],
        "unsupported": [],
    }

    result = AnalysisResult.from_json(json.dumps(payload), (reference,))

    assert result.topics[0].name == "Equations"
    assert result.topics[0].source_refs == (reference,)
    assert json.loads(json.dumps(result.to_dict()))["topics"][0]["name"] == "Equations"


def test_analysis_result_rejects_fabricated_source_reference():
    payload = {
        "source_analyses": [],
        "understood_claims": [],
        "topics": [
            {
                "name": "Equations",
                "description": "x",
                "subtopics": [],
                "terminology": [],
                "examples": [],
                "source_refs": [
                    {"source_id": "unknown", "segment_ordinal": 2, "locator": {"page": 9}}
                ],
            }
        ],
        "explanations": [],
        "comparisons": [],
        "uncertainties": [],
        "unsupported": [],
    }

    with pytest.raises(ValueError, match="unknown source reference"):
        AnalysisResult.from_json(json.dumps(payload), set())


def test_analysis_result_rejects_malformed_or_missing_fields():
    with pytest.raises(ValueError, match="valid JSON"):
        AnalysisResult.from_json("not json", set())
    with pytest.raises(ValueError, match="topics"):
        AnalysisResult.from_json('{"source_analyses": []}', set())


def test_cross_source_contradiction_keeps_both_source_locators():
    first = SourceReference("source-1", 3, {"page": 4})
    second = SourceReference("source-2", 8, {"slide": 9})
    result = {
        "comparisons": [
            {
                "topic": "example",
                "agreements": [],
                "differences": [],
                "contradictions": [
                    {
                        "text": "The sources state different values.",
                        "source_refs": [first.to_dict(), second.to_dict()],
                    }
                ],
                "missing_context": [],
                "source_refs": [first.to_dict(), second.to_dict()],
            }
        ],
        "uncertainties": [],
        "unsupported": [],
    }

    parsed = parse_stage("cross_source_synthesis", json.dumps(result), (first, second))

    contradiction = parsed["comparisons"][0].contradictions[0]
    assert contradiction.text == "The sources state different values."
    assert contradiction.source_refs == (first, second)
