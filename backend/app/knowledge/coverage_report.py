"""Phase 2 Knowledge Coverage Reporting (technical completeness, provenance, and retrieval coverage)."""

from __future__ import annotations

from typing import Any, Optional

from app.knowledge.compatibility_engine import CDS_OBJECT_TYPE_MATRIX, CompatibilityEngine
from app.knowledge.datatypes_casts_registry import ABAP_DATA_TYPES, CAST_MATRIX
from app.knowledge.formulas_registry import FormulaRegistry
from app.knowledge.functions_expressions_registry import CDS_FUNCTION_SIGNATURES
from app.knowledge.parameters_registry import PARAMETER_CATALOG
from app.knowledge.registry_service import KnowledgeBaseService
from app.knowledge.template_registry import TemplateRegistry
from app.knowledge.unified_loader import UnifiedKnowledgeLoader


def generate_knowledge_coverage_report(
    *,
    release: Optional[str] = None,
    kb: Optional[KnowledgeBaseService] = None,
    loader: Optional[UnifiedKnowledgeLoader] = None,
    treg: Optional[TemplateRegistry] = None,
    used_knowledge_ids: Optional[set[str]] = None,
) -> dict[str, Any]:
    """Compute technical completeness & provenance report across all KB layers and registries."""
    kb = kb or KnowledgeBaseService()
    loader = loader or UnifiedKnowledgeLoader()
    treg = treg or TemplateRegistry()
    used = used_knowledge_ids or set()

    total_rules = len(kb.rules)
    doc_verified_rules = sum(1 for r in kb.rules if r.verification_status.value in ("DOCUMENTATION_VERIFIED", "REFERENCE_VERIFIED", "SAP_VERIFIED"))
    unverified_rules = sum(1 for r in kb.rules if r.verification_status.value in ("PROPOSED", "UNKNOWN"))
    rules_with_syntax = sum(1 for r in kb.rules if bool(r.syntax_template.strip()))
    rules_with_examples = sum(1 for r in kb.rules if bool(r.correct_examples))

    t_audit = treg.audit_readiness()
    freg = FormulaRegistry()
    formulas_with_syntax = sum(1 for f in freg.formulas if bool(f.supported_syntax.strip()))
    funcs_with_ctx = sum(1 for f in CDS_FUNCTION_SIGNATURES.values() if f.get("return_type") or f.get("syntax"))
    errors_with_examples = sum(1 for e in kb.known_errors if bool(e.invalid_code_example and e.verified_corrected_code))

    loader_summary = loader.summary()
    graph = loader.get_graph()
    conflicts = graph.get("conflicts", [])

    compat = CompatibilityEngine(loader)
    ann_2023 = compat.get_compatible_annotations("2023")
    ann_2025 = compat.get_compatible_annotations("2025")

    by_cat = loader_summary.get("by_category", {})
    total_canonical = sum(cnt for rels in by_cat.values() for cnt in rels.values())

    return {
        "release_filter": release or "ALL",
        "total_knowledge_records": total_canonical or total_rules,
        "total_consolidated_categories": loader_summary.get("categories_loaded", 0),
        "consolidated_counts_by_category": by_cat,
        "python_rules": {
            "total": total_rules,
            "documentation_or_reference_verified": doc_verified_rules,
            "unverified_or_proposed": unverified_rules,
            "with_syntax_template": rules_with_syntax,
            "with_correct_examples": rules_with_examples,
        },
        "templates": {
            "total": t_audit["total"],
            "generation_ready": t_audit["generation_ready_count"],
            "definition_complete_count": t_audit["generation_ready_count"],
            "sap_syntax_verified_count": 0,
            "sap_activated_count": 0,
            "activated_source_verified_count": 0,
            "sac_status": "OUT_OF_SCOPE",
            "incomplete": t_audit["incomplete_count"],
            "incomplete_details": t_audit["incomplete_details"],
            "by_layer": treg.summary(),
        },
        "object_types": {
            "total": len(CDS_OBJECT_TYPE_MATRIX),
            "supported_2023": sum(1 for v in CDS_OBJECT_TYPE_MATRIX.values() if v["release_support"].get("2023") in ("SUPPORTED", "CONDITIONAL")),
            "supported_2025": sum(1 for v in CDS_OBJECT_TYPE_MATRIX.values() if v["release_support"].get("2025") == "SUPPORTED"),
        },
        "annotations": {
            "compatible_2023": len(ann_2023),
            "compatible_2025": len(ann_2025),
            "python_annotation_rules": len([r for r in kb.rules if r.registry == "annotations"]),
        },
        "formulas": {
            "total": len(freg.formulas),
            "with_syntax": formulas_with_syntax,
            "release_2023": len(freg.list_for_release("2023")),
            "release_2025": len(freg.list_for_release("2025")),
        },
        "parameters": {
            "total": len(PARAMETER_CATALOG),
            "with_ddic_element": sum(1 for p in PARAMETER_CATALOG if p.ddic_data_element),
        },
        "functions": {
            "total": len(CDS_FUNCTION_SIGNATURES),
            "with_return_or_syntax": funcs_with_ctx,
            "unsupported_in_sql": [k for k, v in CDS_FUNCTION_SIGNATURES.items() if not v.get("supported")],
        },
        "datatypes_and_casts": {
            "data_types": len(ABAP_DATA_TYPES),
            "cast_matrix_sources": len(CAST_MATRIX),
            "direct_curr_to_decfloat34_blocked": "DECFLOAT34" not in CAST_MATRIX.get("CURR", set()),
        },
        "errors": {
            "total_known_errors": len(kb.known_errors),
            "with_invalid_and_corrected_code": errors_with_examples,
            "auto_fix_eligible": sum(1 for e in kb.known_errors if e.auto_fix_eligible),
        },
        "conflicts": {
            "consolidated_conflict_count": len(conflicts),
            "unresolved_conflict_count": sum(1 for c in conflicts if c.get("classification") == "CONFLICTING_KNOWLEDGE"),
            "resolved_conflict_count": sum(1 for c in conflicts if c.get("classification") != "CONFLICTING_KNOWLEDGE"),
            "details": conflicts,
        },
        "retrieval_coverage": {
            "used_knowledge_ids_count": len(used),
            "unused_python_rule_ids": [r.rule_id for r in kb.rules if r.rule_id not in used],
        },
        "live_activation_status": "OFFLINE_ONLY_NO_LIVE_SAP_ACTIVATION",
    }
