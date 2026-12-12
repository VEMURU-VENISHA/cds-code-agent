"""Unified loader, trust classifier, and release-aware retrieval for all 3 SAP CDS knowledge libraries."""

import json
from pathlib import Path
from typing import Any, Optional


class UnifiedKnowledgeLoader:
    """Loads sap_cds_annotation_knowledge/, sap_cds_technical_knowledge/, and sap_cds_graph_knowledge/."""

    def __init__(self, project_root: Optional[Path] = None) -> None:
        self.project_root = project_root or Path(__file__).resolve().parents[3]
        self.consolidated_root = self.project_root / "sap_cds_knowledge_base"
        self.ann_root = self.project_root / "sap_cds_annotation_knowledge"
        self.tech_root = self.project_root / "sap_cds_technical_knowledge"
        self.graph_root = self.project_root / "sap_cds_graph_knowledge"
        self._cache: dict[str, Any] = {}
        self.source_mode: str = "ARCHIVE_FALLBACK"
        self.reload()

    def _read_json(self, path: Path, default: Any) -> Any:
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default

    @staticmethod
    def classify_trust(record: dict[str, Any], is_external: bool = False) -> str:
        if record.get("classification") == "CONFLICTING_KNOWLEDGE":
            return "CONFLICTING"
        if record.get("adt_verified"):
            return "ADT_VERIFIED"
        if is_external:
            return "EXTERNAL_UNVERIFIED"
        status = str(record.get("verification_status") or "").upper()
        if status in ("SOURCE_LINKED", "NOT_VERIFIED", "CONFLICTING", "UNKNOWN"):
            return status
        if record.get("documentation_verified") and record.get("source_evidence_ids"):
            return "DOCUMENTATION_VERIFIED"
        if record.get("source_evidence_ids"):
            return "SOURCE_LINKED"
        return "NOT_VERIFIED"

    def reload(self) -> None:
        master_path = self.consolidated_root / "master_knowledge.json"
        if master_path.exists():
            master = self._read_json(master_path, {})
            recs = master.get("canonical_records", [])
            self.source_mode = "CONSOLIDATED"
            self._cache = {
                "annotations": {"2023": [], "2025": []},
                "functions": {"2023": [], "2025": []},
                "data_types": {"2023": [], "2025": []},
                "casting": {"2023": [], "2025": []},
                "kpis": {"2023": [], "2025": []},
                "semantic_rules": {"2023": [], "2025": []},
                "activation_errors": {"2023": [], "2025": []},
                "graph": {
                    "nodes": master.get("graph_nodes", []),
                    "edges": master.get("graph_edges", []),
                    "conflicts": master.get("conflicts", []),
                },
            }
            cat_map = {
                "ANNOTATION": "annotations",
                "FUNCTION": "functions",
                "DATA_TYPE": "data_types",
                "CASTING_RULE": "casting",
                "KPI": "kpis",
                "SEMANTIC_RULE": "semantic_rules",
                "ACTIVATION_ERROR": "activation_errors",
            }
            for r in recs:
                bucket = cat_map.get(r.get("category"))
                if not bucket:
                    continue
                payload = dict(r.get("payload") or {})
                payload["canonical_id"] = r.get("canonical_id")
                payload["trust_status"] = self.classify_trust(payload)
                for rel in r.get("applicable_releases", []):
                    if rel in self._cache[bucket]:
                        self._cache[bucket][rel].append(payload)
            return

        self.source_mode = "ARCHIVE_FALLBACK"
        self._cache = {
            "annotations": {},
            "functions": {},
            "data_types": {},
            "casting": {},
            "kpis": {},
            "semantic_rules": {},
            "activation_errors": {},
            "graph": {
                "nodes": self._read_json(self.graph_root / "nodes.json", []),
                "edges": self._read_json(self.graph_root / "edges.json", []),
                "node_mapping": self._read_json(self.graph_root / "node_mapping.json", []),
                "compatibility_rules": self._read_json(self.graph_root / "compatibility_rules.json", {}),
                "error_rule_mapping": self._read_json(self.graph_root / "error_rule_mapping.json", []),
                "input_contract": self._read_json(self.graph_root / "input_contract.json", {}),
                "generation_checklist": self._read_json(self.graph_root / "generation_checklist.json", []),
            },
        }
        for rel in ("2023", "2025"):
            rel_dir = f"s4hana_{rel}"
            anns = self._read_json(self.ann_root / rel_dir / "all_annotations.json", [])
            for a in anns:
                a["trust_status"] = self.classify_trust(a)
                a["release"] = rel
            self._cache["annotations"][rel] = anns

            for key, sub in (
                ("functions", "functions/functions.json"),
                ("data_types", "data_types/data_types.json"),
                ("casting", "casting/casting_matrix.json"),
                ("kpis", "kpi_patterns/kpi_patterns.json"),
                ("semantic_rules", "calculated_units/semantic_decision_matrix.json"),
                ("activation_errors", "validation_rules/activation_errors.json"),
            ):
                recs = self._read_json(self.tech_root / rel_dir / sub, [])
                for r in recs:
                    r["trust_status"] = self.classify_trust(r)
                    r["release"] = rel
                self._cache[key][rel] = recs

    def get_annotations(self, release: str = "2023", layer: Optional[str] = None) -> list[dict[str, Any]]:
        items = self._cache["annotations"].get(release, [])
        if layer:
            lu = layer.upper()
            return [i for i in items if lu in [x.upper() for x in i.get("applicable_layers", [])]]
        return items

    def get_functions(self, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache["functions"].get(release, [])

    def get_kpis(self, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache["kpis"].get(release, [])

    def get_casting_rules(self, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache["casting"].get(release, [])

    def get_semantic_rules(self, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache["semantic_rules"].get(release, [])

    def get_graph(self) -> dict[str, Any]:
        return self._cache["graph"]

    def summary(self) -> dict[str, Any]:
        return {
            "annotations": {r: len(v) for r, v in self._cache["annotations"].items()},
            "functions": {r: len(v) for r, v in self._cache["functions"].items()},
            "data_types": {r: len(v) for r, v in self._cache["data_types"].items()},
            "casting": {r: len(v) for r, v in self._cache["casting"].items()},
            "kpis": {r: len(v) for r, v in self._cache["kpis"].items()},
            "semantic_rules": {r: len(v) for r, v in self._cache["semantic_rules"].items()},
            "graph_nodes": len(self._cache["graph"]["nodes"]),
            "graph_edges": len(self._cache["graph"]["edges"]),
        }
