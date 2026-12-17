"""Knowledge-driven Semantic Decision Engine backed by UnifiedKnowledgeLoader."""

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.knowledge.unified_loader import UnifiedKnowledgeLoader


class SemanticDecision(BaseModel):
    """Normalized, traceable semantic decision for a requested measure or KPI."""

    requested_kpi: str = ""
    operation: str = ""
    technical_compatibility: Literal[
        "SUPPORTED", "CONDITIONALLY_SUPPORTED", "UNSUPPORTED", "UNKNOWN"
    ] = "UNKNOWN"
    implementation_disposition: Literal["IMPLEMENT", "DEFER", "BLOCK", "CLARIFY"] = "CLARIFY"
    verification_status: Literal[
        "ADT_VERIFIED",
        "DOCUMENTATION_VERIFIED",
        "SOURCE_LINKED",
        "EXTERNAL_UNVERIFIED",
        "NOT_VERIFIED",
        "CONFLICTING",
        "UNKNOWN",
    ] = "UNKNOWN"
    decision_origin: Literal[
        "CONSOLIDATED_KNOWLEDGE",
        "SOURCE_METADATA",
        "HARDCODED_GUARDRAIL",
        "VALIDATOR",
        "UNVERIFIED_ASSUMPTION",
    ] = "CONSOLIDATED_KNOWLEDGE"
    source_fields: list[str] = Field(default_factory=list)
    operand_data_types: list[str] = Field(default_factory=list)
    operand_semantic_categories: list[str] = Field(default_factory=list)
    currency_references: list[str] = Field(default_factory=list)
    unit_references: list[str] = Field(default_factory=list)
    result_data_type: str = "UNKNOWN"
    result_semantic_category: str = "UNKNOWN"
    required_functions: list[str] = Field(default_factory=list)
    required_casts: list[str] = Field(default_factory=list)
    required_annotations: list[str] = Field(default_factory=list)
    required_parameters: list[str] = Field(default_factory=list)
    aggregation_behavior: str = "NONE"
    expression_context: str = "ABAP_CDS_SELECT_LIST"
    target_cds_layer: str = "CUBE"
    target_cds_entity_type: str = "VIEW_ENTITY"
    target_sap_release: str = "2023"
    canonical_knowledge_ids: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    verification_limitations: list[str] = Field(default_factory=list)


class SemanticDecisionEngine:
    """Evaluates arithmetic/KPI operations against consolidated SAP CDS semantic rules."""

    def __init__(self, loader: Optional[UnifiedKnowledgeLoader] = None) -> None:
        self.loader = loader or UnifiedKnowledgeLoader()

    def decide_operation(self, operation_query: str, release: str = "2023") -> dict[str, Any]:
        rules = self.loader.get_semantic_rules(release)
        q = operation_query.strip().lower()
        for r in rules:
            op = str(r.get("operation", "")).lower()
            if q == op or q in op:
                return {
                    "operation": r.get("operation"),
                    "compatibility_status": r.get("compatibility_status", "UNKNOWN"),
                    "result_data_type": r.get("result_data_type", "UNKNOWN"),
                    "required_annotations": r.get("required_annotations", []),
                    "required_functions": r.get("required_functions", []),
                    "applicable_cds_layers": r.get("applicable_cds_layers", []),
                    "canonical_id": r.get("canonical_id"),
                    "trust_status": r.get("trust_status", "UNKNOWN"),
                    "release": release,
                }
        return {
            "operation": operation_query,
            "compatibility_status": "UNKNOWN",
            "result_data_type": "UNKNOWN",
            "required_annotations": [],
            "required_functions": [],
            "applicable_cds_layers": [],
            "canonical_id": None,
            "trust_status": "UNKNOWN",
            "release": release,
        }

    def retrieve_for_requirement(
        self,
        release: str = "2023",
        layer: str = "CUBE",
        measures: Optional[list[str]] = None,
        kpis: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        anns = self.loader.get_annotations(release=release, layer=layer)
        kpi_recs = self.loader.get_kpis(release=release)
        decisions: list[dict[str, Any]] = []
        if measures:
            decisions.append(self.decide_operation("SUM(CURR)", release=release))
        for k in kpis or []:
            kl = k.lower()
            if "margin" in kl or "pct" in kl or "percentage" in kl:
                decisions.append(self.decide_operation("Amount / Amount (%)", release=release))
            elif "selling price" in kl:
                decisions.append(self.decide_operation("Amount / Quantity", release=release))
            elif "distinct" in kl or "invoice count" in kl:
                decisions.append(self.decide_operation("COUNT_DISTINCT", release=release))

        return {
            "source_mode": self.loader.source_mode,
            "release": release,
            "layer": layer,
            "annotation_ids": [a.get("canonical_id") for a in anns[:15] if a.get("canonical_id")],
            "kpi_ids": [k.get("canonical_id") for k in kpi_recs[:10] if k.get("canonical_id")],
            "semantic_decisions": decisions,
        }

    def evaluate_calculation(
        self,
        operation: str,
        left_type: str,
        right_type: Optional[str] = None,
        left_sem: Optional[str] = None,
        right_sem: Optional[str] = None,
        release: str = "2023",
        entity_type: str = "VIEW_ENTITY",
        layer: str = "CUBE",
    ) -> dict[str, Any]:
        """Evaluate a calculation, cast, or analytical function against consolidated rules."""
        op_upper = operation.strip().upper()
        lt = left_type.strip().upper()
        rt = (right_type or "").strip().upper()

        # 1. Direct cast check: CURR -> DECFLOAT34 is not directly castable in ABAP CDS
        if op_upper == "CAST" and lt == "CURR" and rt == "DECFLOAT34":
            return {
                "operation": operation,
                "compatibility_status": "BLOCKED",
                "result_data_type": "DECFLOAT34",
                "required_functions": ["CURR_TO_DECFLOAT_AMOUNT"],
                "required_casts": [],
                "required_annotations": ["@Semantics.amount.currencyCode"],
                "implementation_layer": layer,
                "canonical_id": "CAST_CURR_DECFLOAT34_BLOCKED",
                "trust_status": "DOCUMENTATION_VERIFIED",
                "blocking_reason": "Direct CAST from CURR to DECFLOAT34 is unsupported; use CURR_TO_DECFLOAT_AMOUNT.",
                "release": release,
                "entity_type": entity_type,
            }

        # 2. Analytical formula function check: NDIV0 is unsupported in ABAP_CDS_SELECT_LIST
        if op_upper == "NDIV0" and layer.upper() in {"ABAP_CDS_SELECT_LIST", "CUBE", "BASIC"}:
            return {
                "operation": operation,
                "compatibility_status": "UNSUPPORTED",
                "result_data_type": "UNKNOWN",
                "required_functions": [],
                "required_casts": [],
                "required_annotations": [],
                "implementation_layer": "CONSUMPTION_QUERY",
                "canonical_id": "FUNC_NDIV0_SELECT_LIST_UNSUPPORTED",
                "trust_status": "DOCUMENTATION_VERIFIED",
                "blocking_reason": "NDIV0 is an analytical query formula function and is unsupported in ABAP_CDS_SELECT_LIST.",
                "release": release,
                "entity_type": entity_type,
            }

        # 3. Delegate to consolidated semantic rules
        base = self.decide_operation(operation, release=release)
        status = base.get("compatibility_status", "UNKNOWN")
        blocking_reason = None
        if status in {"UNKNOWN", "BLOCKED", "UNSUPPORTED"}:
            blocking_reason = f"Operation '{operation}' has status {status} for release {release}."

        return {
            "operation": base.get("operation", operation),
            "compatibility_status": status,
            "result_data_type": base.get("result_data_type", "UNKNOWN"),
            "required_functions": base.get("required_functions", []),
            "required_casts": [],
            "required_annotations": base.get("required_annotations", []),
            "implementation_layer": (base.get("applicable_cds_layers") or [layer])[0],
            "canonical_id": base.get("canonical_id"),
            "trust_status": base.get("trust_status", "UNKNOWN"),
            "blocking_reason": blocking_reason,
            "release": release,
            "entity_type": entity_type,
        }

    def evaluate_requirement_calculations(
        self,
        req: Any,
        basic_view: Any,
        symbol_table: Any = None,
        release: str = "2023",
        entity_type: str = "VIEW_ENTITY",
        layer: str = "CUBE",
    ) -> list[dict[str, Any]]:
        """Evaluate all requested measures and KPIs against actual source metadata."""
        decisions: list[dict[str, Any]] = []
        fields_by_name: dict[str, Any] = {}
        for f in getattr(basic_view, "fields", []) or []:
            alias = getattr(f, "projected_alias", None) or getattr(f, "technical_name", "")
            tech = getattr(f, "technical_name", None) or alias
            if alias:
                fields_by_name[alias.lower()] = f
            if tech:
                fields_by_name[tech.lower()] = f

        for m in getattr(req, "measures", []) or []:
            f = fields_by_name.get(m.lower())
            dtype = getattr(f, "abap_data_type", "UNKNOWN") if f else "UNKNOWN"
            curr_ref = getattr(f, "currency_reference", None) if f else None
            unit_ref = getattr(f, "quantity_unit_reference", None) if f else None
            field_label = (getattr(f, "projected_alias", None) or getattr(f, "technical_name", "")) if f else ""
            sem_cat = "AMOUNT" if curr_ref else ("QUANTITY" if unit_ref else "NUMERIC")
            op_name = "SUM(CURR)" if curr_ref else ("SUM(QUAN)" if unit_ref else "SUM(NUM)")
            base = self.decide_operation(op_name, release=release)
            compat = base.get("compatibility_status", "SUPPORTED" if f else "UNKNOWN")
            if compat not in {"SUPPORTED", "CONDITIONALLY_SUPPORTED", "UNSUPPORTED", "UNKNOWN"}:
                compat = "UNKNOWN"
            disp = "IMPLEMENT" if f else "CLARIFY"
            anns = list(base.get("required_annotations", []))
            if curr_ref and "@Semantics.amount.currencyCode" not in anns:
                anns.append("@Semantics.amount.currencyCode")
            if unit_ref and "@Semantics.quantity.unitOfMeasure" not in anns:
                anns.append("@Semantics.quantity.unitOfMeasure")
            decisions.append(
                SemanticDecision(
                    requested_kpi=m,
                    operation=op_name,
                    technical_compatibility=compat,  # type: ignore[arg-type]
                    implementation_disposition=disp,  # type: ignore[arg-type]
                    verification_status=base.get("trust_status", "UNKNOWN"),  # type: ignore[arg-type]
                    decision_origin="SOURCE_METADATA" if f else "CONSOLIDATED_KNOWLEDGE",
                    source_fields=[field_label] if field_label else [],
                    operand_data_types=[dtype],
                    operand_semantic_categories=[sem_cat],
                    currency_references=[curr_ref] if curr_ref else [],
                    unit_references=[unit_ref] if unit_ref else [],
                    result_data_type=dtype,
                    result_semantic_category=sem_cat,
                    required_functions=base.get("required_functions", []),
                    required_annotations=anns,
                    aggregation_behavior="SUM",
                    expression_context="ABAP_CDS_SELECT_LIST",
                    target_cds_layer=layer,
                    target_cds_entity_type=entity_type,
                    target_sap_release=release,
                    canonical_knowledge_ids=[base["canonical_id"]] if base.get("canonical_id") else [],
                ).model_dump()
            )

        seen_kpis: set[str] = set()
        for kpi in getattr(req, "kpis", []) or []:
            kl = kpi.lower()
            canon_key = (
                "yoy_growth_pct"
                if ("yoy" in kl and ("growth" in kl or "pct" in kl or "percent" in kl))
                else kl.strip()
            )
            if canon_key in seen_kpis:
                continue
            seen_kpis.add(canon_key)
            if any(tok in kl for tok in ("margin", "pct", "percentage", "percent", "ratio", "yoy", "mom", "average", "avg")):
                op = "Amount / Amount (%)" if any(t in kl for t in ("margin", "pct", "percentage")) else "Amount / Quantity"
                base = self.decide_operation(op, release=release)
                decisions.append(
                    SemanticDecision(
                        requested_kpi=kpi,
                        operation=op,
                        technical_compatibility=base.get("compatibility_status", "CONDITIONALLY_SUPPORTED"),  # type: ignore[arg-type]
                        implementation_disposition="DEFER",
                        verification_status=base.get("trust_status", "UNKNOWN"),  # type: ignore[arg-type]
                        decision_origin="CONSOLIDATED_KNOWLEDGE",
                        result_data_type=base.get("result_data_type", "DECFLOAT34"),
                        result_semantic_category="RATIO",
                        required_functions=base.get("required_functions", []),
                        required_annotations=base.get("required_annotations", []),
                        aggregation_behavior="FORMULA",
                        expression_context="CONSUMPTION_QUERY",
                        target_cds_layer="CONSUMPTION_QUERY",
                        target_cds_entity_type=entity_type,
                        target_sap_release=release,
                        canonical_knowledge_ids=[base["canonical_id"]] if base.get("canonical_id") else [],
                        warnings=[f"KPI '{kpi}' requires post-aggregation formula evaluation; deferred to Consumption."],
                    ).model_dump()
                )
            elif "distinct" in kl or "count" in kl:
                base = self.decide_operation("COUNT_DISTINCT", release=release)
                decisions.append(
                    SemanticDecision(
                        requested_kpi=kpi,
                        operation="COUNT_DISTINCT",
                        technical_compatibility=base.get("compatibility_status", "CONDITIONALLY_SUPPORTED"),  # type: ignore[arg-type]
                        implementation_disposition="DEFER",
                        verification_status=base.get("trust_status", "UNKNOWN"),  # type: ignore[arg-type]
                        decision_origin="CONSOLIDATED_KNOWLEDGE",
                        result_data_type="INT4",
                        result_semantic_category="COUNT",
                        required_functions=base.get("required_functions", []),
                        aggregation_behavior="COUNT_DISTINCT",
                        expression_context="CONSUMPTION_QUERY",
                        target_cds_layer="CONSUMPTION_QUERY",
                        target_cds_entity_type=entity_type,
                        target_sap_release=release,
                        canonical_knowledge_ids=[base["canonical_id"]] if base.get("canonical_id") else [],
                        warnings=[f"Distinct count KPI '{kpi}' deferred to Consumption/Analytical Query."],
                    ).model_dump()
                )
        return decisions
