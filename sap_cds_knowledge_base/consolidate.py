"""Deterministic consolidator building sap_cds_knowledge_base/ from the 3 source libraries."""

import json
from pathlib import Path
from typing import Any


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    kb_root = Path(__file__).resolve().parent
    proj_root = kb_root.parent
    ann_root = proj_root / "sap_cds_annotation_knowledge"
    tech_root = proj_root / "sap_cds_technical_knowledge"
    graph_root = proj_root / "sap_cds_graph_knowledge"

    canonical_records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    duplicates_removed = 0

    for rel in ("2023", "2025"):
        rel_dir = f"s4hana_{rel}"
        anns = _read_json(ann_root / rel_dir / "all_annotations.json", [])
        for a in anns:
            cid = f"{rel}:ANN:{a.get('annotation_id')}"
            if cid in seen_ids:
                duplicates_removed += 1
                continue
            seen_ids.add(cid)
            canonical_records.append({
                "canonical_id": cid,
                "original_record_ids": [a.get("annotation_id")],
                "name": a.get("annotation_name"),
                "category": "ANNOTATION",
                "source_library": "sap_cds_annotation_knowledge",
                "applicable_releases": [rel],
                "applicable_cds_layers": a.get("applicable_layers", []),
                "applicable_entity_types": a.get("supported_entity_types", []),
                "verification_status": a.get("verification_status", "DOCUMENTATION_VERIFIED" if a.get("documentation_verified") else "NOT_VERIFIED"),
                "evidence_ids": a.get("source_evidence_ids", []),
                "payload": a,
            })

        tech_sources = [
            ("FUNCTION", "functions/functions.json", "function_id", "function_name"),
            ("DATA_TYPE", "data_types/data_types.json", "type_id", "type_name"),
            ("CASTING_RULE", "casting/casting_matrix.json", "rule_id", "rule_id"),
            ("KPI", "kpi_patterns/kpi_patterns.json", "kpi_id", "kpi_name"),
            ("SEMANTIC_RULE", "calculated_units/semantic_decision_matrix.json", "rule_id", "operation"),
            ("ACTIVATION_ERROR", "validation_rules/activation_errors.json", "error_id", "error_text"),
            ("PARAMETER", "parameters/parameters.json", "pattern_id", "pattern_id"),
            ("ARITHMETIC_RULE", "expressions/arithmetic_rules.json", "rule_id", "rule_id"),
            ("CASE_RULE", "expressions/case_rules.json", "rule_id", "rule_id"),
            ("TYPED_LITERAL", "expressions/typed_literals.json", "literal_id", "syntax"),
            ("SESSION_FIELD", "system_fields/session_fields.json", "session_var", "session_var"),
            ("CURRENCY_RULE", "currency_quantity/currency_rules.json", "rule_id", "rule_id"),
            ("QUANTITY_RULE", "currency_quantity/quantity_rules.json", "rule_id", "rule_id"),
            ("CALCULATED_UNIT_RULE", "calculated_units/calculated_unit_rules.json", "rule_id", "rule_id"),
            ("SQL_AGGREGATION", "aggregation/sql_aggregation.json", "fn", "fn"),
            ("ANALYTICAL_AGGREGATION", "aggregation/analytical_aggregation.json", "rule_id", "rule_id"),
            ("EXCEPTION_AGGREGATION", "aggregation/exception_aggregation.json", "annotation", "annotation"),
            ("CLASSIC_QUERY_FORMULA", "analytical_formulas/classic_query_formulas.json", "rule_id", "rule_id"),
            ("PROJECTION_FORMULA", "analytical_formulas/projection_formulas.json", "rule_id", "rule_id"),
            ("FORMULA_FUNCTION", "analytical_formulas/formula_functions.json", "function_name", "function_name"),
            ("RESTRICTED_MEASURE", "analytical_formulas/restricted_measures.json", "pattern_id", "pattern_id"),
            ("CALCULATED_MEASURE", "analytical_formulas/calculated_measures.json", "pattern_id", "pattern_id"),
            ("JOIN_RULE", "joins_associations/join_rules.json", "join_type", "join_type"),
            ("ASSOCIATION_RULE", "joins_associations/association_rules.json", "rule_id", "rule_id"),
            ("CARDINALITY_RULE", "joins_associations/cardinality_rules.json", "cardinality", "cardinality"),
        ]
        for cat, sub, id_key, name_key in tech_sources:
            items = _read_json(tech_root / rel_dir / sub, [])
            for item in items:
                orig_id = item.get(id_key) or item.get(name_key)
                cid = f"{rel}:{cat}:{orig_id}"
                if cid in seen_ids:
                    duplicates_removed += 1
                    continue
                seen_ids.add(cid)
                canonical_records.append({
                    "canonical_id": cid,
                    "original_record_ids": [orig_id],
                    "name": item.get(name_key) or orig_id,
                    "category": cat,
                    "source_library": "sap_cds_technical_knowledge",
                    "applicable_releases": [rel],
                    "verification_status": "DOCUMENTATION_VERIFIED" if item.get("documentation_verified") else "NOT_VERIFIED",
                    "evidence_ids": item.get("source_evidence_ids", []),
                    "payload": item,
                })

        tpl_dir = tech_root / rel_dir / "templates"
        if tpl_dir.exists():
            for tf in tpl_dir.glob("*.json"):
                t_item = _read_json(tf, {})
                tid = t_item.get("template_id") or tf.stem
                cid = f"{rel}:TEMPLATE:{tid}"
                if cid not in seen_ids:
                    seen_ids.add(cid)
                    canonical_records.append({
                        "canonical_id": cid,
                        "original_record_ids": [tid],
                        "name": tid,
                        "category": "CODE_TEMPLATE",
                        "source_library": "sap_cds_technical_knowledge",
                        "applicable_releases": [rel],
                        "verification_status": "DOCUMENTATION_VERIFIED" if t_item.get("documentation_verified") else "NOT_VERIFIED",
                        "evidence_ids": t_item.get("source_evidence_ids", []),
                        "payload": t_item,
                    })

    graph_nodes = _read_json(graph_root / "nodes.json", [])
    graph_edges = _read_json(graph_root / "edges.json", [])
    node_mapping = _read_json(graph_root / "node_mapping.json", [])
    conflicts = [m for m in node_mapping if m.get("classification") == "CONFLICTING_KNOWLEDGE"]

    (kb_root / "reports").mkdir(parents=True, exist_ok=True)
    (kb_root / "reports" / "conflicting_knowledge.json").write_text(json.dumps(conflicts, indent=2), encoding="utf-8")
    (kb_root / "reports" / "deduplication_report.json").write_text(
        json.dumps({"canonical_count": len(canonical_records), "duplicates_removed": duplicates_removed}, indent=2),
        encoding="utf-8",
    )

    master = {
        "releases": ["2023", "2025"],
        "canonical_records": canonical_records,
        "graph_nodes": graph_nodes,
        "graph_edges": graph_edges,
        "conflicts": conflicts,
    }
    (kb_root / "master_knowledge.json").write_text(json.dumps(master, indent=2), encoding="utf-8")

    manifest = {
        "version": "1.0.0",
        "source_libraries": ["sap_cds_annotation_knowledge", "sap_cds_technical_knowledge", "sap_cds_graph_knowledge"],
        "canonical_record_count": len(canonical_records),
        "duplicates_removed": duplicates_removed,
        "graph_node_count": len(graph_nodes),
        "graph_edge_count": len(graph_edges),
        "conflict_count": len(conflicts),
    }
    (kb_root / "knowledge_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    index = {
        "by_release": {
            "2023": [r["canonical_id"] for r in canonical_records if "2023" in r["applicable_releases"]],
            "2025": [r["canonical_id"] for r in canonical_records if "2025" in r["applicable_releases"]],
        },
        "by_category": {},
    }
    for r in canonical_records:
        index["by_category"].setdefault(r["category"], []).append(r["canonical_id"])
    (kb_root / "knowledge_index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    print(f"Consolidated {len(canonical_records)} canonical records, {len(graph_nodes)} nodes, {len(graph_edges)} edges, {len(conflicts)} conflicts.")


if __name__ == "__main__":
    main()
