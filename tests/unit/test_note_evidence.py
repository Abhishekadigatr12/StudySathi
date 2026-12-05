from studynotes.analysis.models import AnalysisResult, SourceAnalysis, SourceReference, Term, Topic
from studynotes.notes.evidence import EvidenceCatalog


def test_catalog_resolves_stable_ids_to_original_locators():
    ref = SourceReference("s1", 2, {"page": 3})
    analysis = AnalysisResult(
        source_analyses=(SourceAnalysis("s1", "Overview", "pdf", (ref,), "chapter.pdf"),),
        topics=(
            Topic("Cells", "Basic unit", (), (Term("cell", "unit of life", (ref,)),), (), (ref,)),
        ),
    )
    catalog = EvidenceCatalog.from_analysis(analysis)
    evidence = catalog.records[0]
    assert catalog.resolve(evidence.id) == evidence
    assert evidence.source_id == "s1"
    assert evidence.locator == {"page": 3}


def test_unknown_evidence_id_is_not_resolved():
    catalog = EvidenceCatalog.from_analysis(AnalysisResult())
    assert catalog.resolve("forged") is None
