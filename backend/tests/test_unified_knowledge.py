"""Tests for UnifiedKnowledgeLoader integrating annotation, technical, and graph knowledge."""

from app.knowledge.unified_loader import UnifiedKnowledgeLoader


def test_unified_loader_loads_all_three_libraries() -> None:
    loader = UnifiedKnowledgeLoader()
    s = loader.summary()
    assert s["annotations"]["2023"] >= 52
    assert s["annotations"]["2025"] >= 50
    assert s["functions"]["2023"] >= 23
    assert s["functions"]["2025"] >= 23
    assert s["kpis"]["2023"] >= 30
    assert s["kpis"]["2025"] >= 30
    assert s["graph_nodes"] >= 25
    assert s["graph_edges"] >= 10


def test_unified_loader_trust_classification_and_conflict_detection() -> None:
    assert UnifiedKnowledgeLoader.classify_trust({"classification": "CONFLICTING_KNOWLEDGE"}) == "CONFLICTING"
    assert UnifiedKnowledgeLoader.classify_trust({"name": "VT_CUBE"}, is_external=True) == "EXTERNAL_UNVERIFIED"
    assert UnifiedKnowledgeLoader.classify_trust({"adt_verified": True}) == "ADT_VERIFIED"
    assert UnifiedKnowledgeLoader.classify_trust({"documentation_verified": True, "source_evidence_ids": ["ev_1"]}) == "DOCUMENTATION_VERIFIED"
    assert UnifiedKnowledgeLoader.classify_trust({"documentation_verified": False, "source_evidence_ids": ["ev_1"]}) == "SOURCE_LINKED"
    assert UnifiedKnowledgeLoader.classify_trust({}) == "NOT_VERIFIED"
