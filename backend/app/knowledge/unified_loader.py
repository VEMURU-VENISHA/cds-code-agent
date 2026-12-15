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
        graph_extras = {
            "node_mapping": self._read_json(self.graph_root / "node_mapping.json", []),
            "compatibility_rules": self._read_json(self.graph_root / "compatibility_rules.json", {}),
            "error_rule_mapping": self._read_json(self.graph_root / "error_rule_mapping.json", []),
            "input_contract": self._read_json(self.graph_root / "input_contract.json", {}),
            "generation_checklist": self._read_json(self.graph_root / "generation_checklist.json", []),
        }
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
                "parameters": {"2023": [], "2025": []},
                "templates": {"2023": [], "2025": []},
                "expression_rules": {"2023": [], "2025": []},
                "aggregation_rules": {"2023": [], "2025": []},
                "formula_rules": {"2023": [], "2025": []},
                "join_association_rules": {"2023": [], "2025": []},
                "currency_quantity_rules": {"2023": [], "2025": []},
                "by_category": {},
                "graph": {
                    "nodes": master.get("graph_nodes", []),
                    "edges": master.get("graph_edges", []),
                    "conflicts": master.get("conflicts", []),
                    **graph_extras,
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
                "PARAMETER": "parameters",
                "CODE_TEMPLATE": "templates",
                "ARITHMETIC_RULE": "expression_rules",
                "CASE_RULE": "expression_rules",
                "TYPED_LITERAL": "expression_rules",
                "SESSION_FIELD": "expression_rules",
                "CURRENCY_RULE": "currency_quantity_rules",
                "QUANTITY_RULE": "currency_quantity_rules",
                "CALCULATED_UNIT_RULE": "currency_quantity_rules",
                "SQL_AGGREGATION": "aggregation_rules",
                "ANALYTICAL_AGGREGATION": "aggregation_rules",
                "EXCEPTION_AGGREGATION": "aggregation_rules",
                "CLASSIC_QUERY_FORMULA": "formula_rules",
                "PROJECTION_FORMULA": "formula_rules",
                "FORMULA_FUNCTION": "formula_rules",
                "RESTRICTED_MEASURE": "formula_rules",
                "CALCULATED_MEASURE": "formula_rules",
                "JOIN_RULE": "join_association_rules",
                "ASSOCIATION_RULE": "join_association_rules",
                "CARDINALITY_RULE": "join_association_rules",
            }
            for r in recs:
                raw_cat = str(r.get("category") or "OTHER").upper()
                bucket = cat_map.get(raw_cat)
                payload = dict(r.get("payload") or {})
                payload["canonical_id"] = r.get("canonical_id")
                payload["category"] = raw_cat
                payload["trust_status"] = self.classify_trust(payload)
                if raw_cat not in self._cache["by_category"]:
                    self._cache["by_category"][raw_cat] = {"2023": [], "2025": []}
                for rel in r.get("applicable_releases", []):
                    if rel in self._cache["by_category"][raw_cat]:
                        self._cache["by_category"][raw_cat][rel].append(payload)
                    if bucket and rel in self._cache[bucket]:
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
            "parameters": {"2023": [], "2025": []},
            "templates": {"2023": [], "2025": []},
            "expression_rules": {"2023": [], "2025": []},
            "aggregation_rules": {"2023": [], "2025": []},
            "formula_rules": {"2023": [], "2025": []},
            "join_association_rules": {"2023": [], "2025": []},
            "currency_quantity_rules": {"2023": [], "2025": []},
            "by_category": {},
            "graph": {
                "nodes": self._read_json(self.graph_root / "nodes.json", []),
                "edges": self._read_json(self.graph_root / "edges.json", []),
                **graph_extras,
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

    def get_data_types(self, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache["data_types"].get(release, [])

    def get_kpis(self, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache["kpis"].get(release, [])

    def get_casting_rules(self, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache["casting"].get(release, [])

    def get_semantic_rules(self, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache["semantic_rules"].get(release, [])

    def get_activation_errors(self, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache["activation_errors"].get(release, [])

    def get_parameters(self, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache.get("parameters", {}).get(release, [])

    def get_templates(self, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache.get("templates", {}).get(release, [])

    def get_by_category(self, category: str, release: str = "2023") -> list[dict[str, Any]]:
        return self._cache.get("by_category", {}).get(category.upper(), {}).get(release, [])

    def get_graph(self) -> dict[str, Any]:
        return self._cache["graph"]

    def load_bundle(self, release: str = "2023") -> dict[str, Any]:
        """Return consolidated/release bundle across all categories and graph rules."""
        by_cat = self._cache.get("by_category", {})
        total_records = sum(len(rels.get(release, [])) for rels in by_cat.values())
        return {
            "source_mode": self.source_mode,
            "release": release,
            "total_records": total_records or (len(self.get_annotations(release)) + len(self.get_functions(release))),
            "by_category": by_cat,
            "annotations": self.get_annotations(release),
            "functions": self.get_functions(release),
            "data_types": self.get_data_types(release),
            "casting": self.get_casting_rules(release),
            "kpis": self.get_kpis(release),
            "semantic_rules": self.get_semantic_rules(release),
            "activation_errors": self.get_activation_errors(release),
            "parameters": self.get_parameters(release),
            "templates": self.get_templates(release),
            "compatibility_rules": self._cache.get("graph", {}).get("compatibility_rules", {}),
            "graph": self._cache.get("graph", {}),
        }

    def summary(self) -> dict[str, Any]:
        by_cat = {
            cat: {r: len(v) for r, v in rels.items()}
            for cat, rels in self._cache.get("by_category", {}).items()
        }
        return {
            "source_mode": self.source_mode,
            "categories_loaded": len(by_cat) or 7,
            "annotations": {r: len(v) for r, v in self._cache["annotations"].items()},
            "functions": {r: len(v) for r, v in self._cache["functions"].items()},
            "data_types": {r: len(v) for r, v in self._cache["data_types"].items()},
            "casting": {r: len(v) for r, v in self._cache["casting"].items()},
            "kpis": {r: len(v) for r, v in self._cache["kpis"].items()},
            "semantic_rules": {r: len(v) for r, v in self._cache["semantic_rules"].items()},
            "activation_errors": {r: len(v) for r, v in self._cache["activation_errors"].items()},
            "parameters": {r: len(v) for r, v in self._cache.get("parameters", {}).items()},
            "templates": {r: len(v) for r, v in self._cache.get("templates", {}).items()},
            "by_category": by_cat,
            "graph_nodes": len(self._cache["graph"]["nodes"]),
            "graph_edges": len(self._cache["graph"]["edges"]),
        }

    def select_annotations_for_context(
        self,
        *,
        release: str = "2023",
        layer: str = "CUBE",
        syntax_type: str = "VIEW_ENTITY",
        has_currency: bool = False,
        has_quantity: bool = False,
        has_text_assoc: bool = False,
        has_fk_assoc: bool = False,
        has_formula: bool = False,
    ) -> dict[str, Any]:
        """Select mandatory, conditional, optional, and forbidden annotations for a CDS object."""
        lyr = layer.strip().upper()
        syn = syntax_type.strip().upper()
        mandatory: list[str] = ["@EndUserText.label", "@AccessControl.authorizationCheck"]
        conditional: list[str] = []
        optional: list[str] = ["@EndUserText.quickInfo", "@Metadata.allowExtensions", "@Metadata.ignorePropagatedAnnotations"]
        forbidden: list[str] = []

        if syn != "CLASSIC_VIEW":
            forbidden.extend(["@AbapCatalog.sqlViewName", "@AbapCatalog.compiler.compareFilter", "@AbapCatalog.preserveKey"])
        if lyr in ("BASIC", "COMPOSITE", "CUBE"):
            forbidden.extend([
                "@AnalyticsDetails.query.axis",
                "@AnalyticsDetails.query.sortDirection",
                "@AnalyticsDetails.query.totals",
                "@AnalyticsDetails.query.display",
                "@AnalyticsDetails.query.hidden",
                "@AnalyticsDetails.query.formula",
                "@AnalyticsDetails.query.decimals",
                "@AnalyticsDetails.query.scaling",
                "@AnalyticsDetails.query.variableSequence",
            ])

        if lyr == "BASIC":
            mandatory.append("@VDM.viewType: #BASIC")
        elif lyr == "TEXT":
            mandatory.extend(["@VDM.viewType: #BASIC", "@ObjectModel.dataCategory: #TEXT", "@Semantics.text", "@Semantics.language"])
        elif lyr == "DIMENSION":
            mandatory.extend(["@VDM.viewType: #BASIC", "@Analytics.dataCategory: #DIMENSION", "@ObjectModel.representativeKey"])
            optional.append("@ObjectModel.semanticKey")
        elif lyr == "COMPOSITE":
            mandatory.append("@VDM.viewType: #COMPOSITE")
        elif lyr == "CUBE":
            mandatory.extend(["@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE"])
            optional.extend(["@ObjectModel.usageType.serviceQuality", "@ObjectModel.usageType.sizeCategory", "@ObjectModel.usageType.dataClass", "@ObjectModel.supportedCapabilities", "@ObjectModel.modelingPattern"])
        elif lyr == "CONSUMPTION":
            mandatory.append("@VDM.viewType: #CONSUMPTION")
            if syn == "CLASSIC_VIEW":
                mandatory.append("@Analytics.query: true")
            mandatory.append("@AnalyticsDetails.query.axis")
            optional.extend(["@AnalyticsDetails.query.sortDirection", "@AnalyticsDetails.query.totals", "@AnalyticsDetails.query.display", "@AnalyticsDetails.query.hidden", "@AnalyticsDetails.query.decimals", "@AnalyticsDetails.query.scaling", "@AnalyticsDetails.query.variableSequence"])

        if has_currency:
            conditional.extend(["@Semantics.amount.currencyCode", "@Semantics.currencyCode", "@DefaultAggregation: #SUM"])
        if has_quantity:
            conditional.extend(["@Semantics.quantity.unitOfMeasure", "@Semantics.unitOfMeasure", "@DefaultAggregation: #SUM"])
        if has_text_assoc:
            conditional.extend(["@ObjectModel.text.association", "@ObjectModel.text.element"])
        if has_fk_assoc:
            conditional.append("@ObjectModel.foreignKey.association")
        if has_formula and lyr == "CONSUMPTION":
            conditional.extend(["@DefaultAggregation: #FORMULA", "@AnalyticsDetails.query.formula"])

        reg_records = self.get_annotations(release=release, layer=lyr)
        if not reg_records:
            # Some release bundles (e.g. s4hana_2025) omit applicable_layers on records;
            # match actual release records against this layer's applicable annotation names.
            wanted_prefixes = {
                a.split(":")[0].strip().lower()
                for a in (mandatory + conditional + optional)
                if a
            }
            forbidden_prefixes = {a.split(":")[0].strip().lower() for a in forbidden if a}
            reg_records = [
                r
                for r in self.get_annotations(release=release)
                if str(r.get("annotation_name") or "").strip().lower() in wanted_prefixes
                and str(r.get("annotation_name") or "").strip().lower() not in forbidden_prefixes
            ]
        def _derive_syntax(rec: dict[str, Any]) -> str:
            if rec.get("syntax") or rec.get("syntax_example"):
                return str(rec.get("syntax") or rec.get("syntax_example"))
            aname = str(rec.get("annotation_name") or "")
            vals = rec.get("allowed_values") or []
            if aname == "@VDM.viewType":
                val = "#COMPOSITE" if lyr in ("COMPOSITE", "CUBE") else ("#CONSUMPTION" if lyr == "CONSUMPTION" else "#BASIC")
                return f"{aname}: {val}"
            if aname == "@Analytics.dataCategory":
                val = "#CUBE" if lyr == "CUBE" else ("#DIMENSION" if lyr == "DIMENSION" else (vals[0] if vals else "<value>"))
                return f"{aname}: {val}"
            if aname == "@ObjectModel.dataCategory" and lyr == "TEXT":
                return f"{aname}: #TEXT"
            if isinstance(vals, list) and vals:
                v0 = vals[0]
                if isinstance(v0, bool):
                    return f"{aname}: {'true' if v0 else 'false'}"
                return f"{aname}: {v0}"
            return f"{aname}: <value>"

        return {
            "release": release,
            "layer": lyr,
            "syntax_type": syn,
            "mandatory": list(dict.fromkeys(mandatory)),
            "conditional": list(dict.fromkeys(conditional)),
            "optional": list(dict.fromkeys(optional)),
            "forbidden": list(dict.fromkeys(forbidden)),
            "annotation_records": [
                {
                    "annotation_name": r.get("annotation_name"),
                    "syntax": _derive_syntax(r),
                    "syntax_verified": bool(r.get("syntax") or r.get("syntax_example")),
                    "syntax_source": "DOCUMENTATION" if (r.get("syntax") or r.get("syntax_example")) else "DERIVED_FROM_ALLOWED_VALUES",
                    "allowed_values": r.get("allowed_values") or [],
                    "scope": r.get("supported_scopes") or [],
                    "dependencies": r.get("dependencies") or r.get("required_with") or [],
                    "conflicts": r.get("conflicts") or r.get("forbidden_with") or [],
                    "trust_status": r.get("trust_status") or "UNKNOWN",
                    "verification_status": r.get("verification_status") or "NOT_VERIFIED",
                    "source_evidence_ids": r.get("source_evidence_ids") or [],
                    "release": r.get("release") or release,
                    "release_compatibility": r.get("release_compatibility") or {},
                }
                for r in reg_records[:25]
            ],
            "registry_records_count": len(reg_records),
        }
