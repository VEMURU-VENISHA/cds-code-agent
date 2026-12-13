"""Parameter knowledge registry (16 categories) and ParameterDependencyPlanner (Phase 16)."""

from typing import Any, Optional

from pydantic import BaseModel, Field

from app.knowledge.schema import KnowledgeRule
from app.models.common import CDSEntityType, CDSLayer, VerificationStatus


class ParameterCatalogEntry(BaseModel):
    """Canonical specification for a CDS analytical parameter."""

    parameter_name: str
    category: str
    business_purpose: str
    data_type: str
    ddic_data_element: Optional[str] = None
    default_value: Optional[str] = None
    required: bool = False
    applicable_layers: list[str] = Field(default_factory=lambda: ["CUBE", "CONSUMPTION"])
    system_field_annotation: Optional[str] = None
    consumption_annotation: Optional[str] = None
    derivation_logic: str = ""
    supported_releases: list[str] = Field(default_factory=lambda: ["2023", "2025"])


PARAMETER_CATALOG: list[ParameterCatalogEntry] = [
    ParameterCatalogEntry(parameter_name="P_DisplayCurrency", category="DISPLAY_CURRENCY", business_purpose="Target reporting currency for currency_conversion", data_type="vdm_v_display_currency", ddic_data_element="VDM_V_DISPLAY_CURRENCY", default_value="'USD'", applicable_layers=["CUBE", "CONSUMPTION"], consumption_annotation="@Consumption.defaultValue: 'USD'"),
    ParameterCatalogEntry(parameter_name="P_ExchangeRateType", category="EXCHANGE_RATE_TYPE", business_purpose="Exchange rate type for currency_conversion", data_type="kurst", ddic_data_element="KURST", default_value="'M'", applicable_layers=["CUBE", "CONSUMPTION"], consumption_annotation="@Consumption.defaultValue: 'M'"),
    ParameterCatalogEntry(parameter_name="P_ExchangeRateDate", category="EXCHANGE_RATE_DATE", business_purpose="Key date used for exchange rate lookup", data_type="abap.dats", default_value="$session.system_date", applicable_layers=["CUBE", "CONSUMPTION"], system_field_annotation="@Environment.systemField: #SYSTEM_DATE"),
    ParameterCatalogEntry(parameter_name="P_KeyDate", category="KEY_DATE", business_purpose="As-of key date for open items, snapshots, and aging", data_type="abap.dats", default_value="$session.system_date", applicable_layers=["BASIC", "COMPOSITE", "CUBE", "CONSUMPTION"], system_field_annotation="@Environment.systemField: #SYSTEM_DATE"),
    ParameterCatalogEntry(parameter_name="P_Date", category="DATE", business_purpose="Single business date parameter", data_type="abap.dats", applicable_layers=["BASIC", "COMPOSITE", "CUBE", "CONSUMPTION"]),
    ParameterCatalogEntry(parameter_name="P_StartDate", category="START_DATE", business_purpose="Inclusive start date for reporting window", data_type="abap.dats", applicable_layers=["COMPOSITE", "CUBE", "CONSUMPTION"]),
    ParameterCatalogEntry(parameter_name="P_EndDate", category="END_DATE", business_purpose="Inclusive end date for reporting window", data_type="abap.dats", applicable_layers=["COMPOSITE", "CUBE", "CONSUMPTION"], system_field_annotation="@Environment.systemField: #SYSTEM_DATE"),
    ParameterCatalogEntry(parameter_name="P_CurrentYear", category="CURRENT_YEAR", business_purpose="Current reporting year for YoY/YTD comparisons", data_type="abap.numc(4)", applicable_layers=["CONSUMPTION"], derivation_logic="Compare against FiscalYear/CalendarYear"),
    ParameterCatalogEntry(parameter_name="P_PreviousYear", category="PREVIOUS_YEAR", business_purpose="Prior reporting year for YoY comparisons", data_type="abap.numc(4)", applicable_layers=["CONSUMPTION"], derivation_logic="P_CurrentYear - 1"),
    ParameterCatalogEntry(parameter_name="P_FiscalYear", category="FISCAL_YEAR", business_purpose="Fiscal year filter parameter", data_type="gjahr", ddic_data_element="GJAHR", applicable_layers=["COMPOSITE", "CUBE", "CONSUMPTION"]),
    ParameterCatalogEntry(parameter_name="P_FiscalPeriod", category="FISCAL_PERIOD", business_purpose="Fiscal period filter parameter", data_type="poper", ddic_data_element="POPER", applicable_layers=["COMPOSITE", "CUBE", "CONSUMPTION"]),
    ParameterCatalogEntry(parameter_name="P_ReportingMonth", category="REPORTING_MONTH", business_purpose="Reporting calendar month (MM)", data_type="abap.numc(2)", applicable_layers=["CONSUMPTION"]),
    ParameterCatalogEntry(parameter_name="P_ComparisonPeriod", category="COMPARISON_PERIOD", business_purpose="Comparison period identifier", data_type="abap.numc(6)", applicable_layers=["CONSUMPTION"]),
    ParameterCatalogEntry(parameter_name="P_BusinessThreshold", category="BUSINESS_THRESHOLD", business_purpose="Configurable business threshold value", data_type="abap.dec(15,2)", applicable_layers=["CUBE", "CONSUMPTION"]),
    ParameterCatalogEntry(parameter_name="P_AgingBucketDays", category="AGING_THRESHOLD", business_purpose="Aging bucket boundary in days", data_type="abap.int4", default_value="30", applicable_layers=["CUBE", "CONSUMPTION"]),
    ParameterCatalogEntry(parameter_name="P_TargetUnit", category="USER_DEFINED", business_purpose="Target unit of measure for unit_conversion", data_type="meins", ddic_data_element="MEINS", applicable_layers=["CUBE", "CONSUMPTION"]),
]


class ParameterDependencyPlanner:
    """Plans parameter requirements and validates cross-layer parameter propagation."""

    @staticmethod
    def select_required_parameters(
        *,
        currency_conversion_required: bool = False,
        quantity_conversion_required: bool = False,
        requires_key_date: bool = False,
        requires_yoy: bool = False,
        requires_date_range: bool = False,
        explicit_parameters: Optional[list[str]] = None,
    ) -> list[ParameterCatalogEntry]:
        """Select only parameters genuinely needed by the business requirement."""
        by_name = {p.parameter_name.lower(): p for p in PARAMETER_CATALOG}
        chosen: list[ParameterCatalogEntry] = []
        seen: set[str] = set()

        def _add(name: str) -> None:
            key = name.lower()
            if key in seen:
                return
            seen.add(key)
            if key in by_name:
                chosen.append(by_name[key])
            else:
                chosen.append(
                    ParameterCatalogEntry(
                        parameter_name=name,
                        category="USER_DEFINED",
                        business_purpose="Requirement-driven user parameter",
                        data_type="abap.char(40)",
                        applicable_layers=["CUBE", "CONSUMPTION"],
                    )
                )

        if currency_conversion_required:
            _add("P_DisplayCurrency")
            _add("P_ExchangeRateType")
        if quantity_conversion_required:
            _add("P_TargetUnit")
        if requires_key_date:
            _add("P_KeyDate")
        if requires_yoy:
            _add("P_CurrentYear")
            _add("P_PreviousYear")
        if requires_date_range:
            _add("P_StartDate")
            _add("P_EndDate")
        for p in explicit_parameters or []:
            if p.strip():
                _add(p.strip())
        return chosen

    @staticmethod
    def validate_propagation(objects: list[dict[str, Any]]) -> list[str]:
        """Verify every parameter consumed by an upstream source is forwarded or bound by dependents."""
        graph = ParameterDependencyPlanner.build_dependency_graph(objects)
        return list(graph["errors"])

    @staticmethod
    def build_dependency_graph(objects: list[dict[str, Any]], known_ddic_types: Optional[set[str]] = None) -> dict[str, Any]:
        """Build complete cross-layer parameter dependency graph detecting missing/duplicate/untyped/unforwarded params."""
        errors: list[str] = []
        warnings: list[str] = []
        nodes: dict[str, dict[str, Any]] = {}
        edges: list[dict[str, str]] = []
        catalog_types = {p.data_type.lower() for p in PARAMETER_CATALOG}
        if known_ddic_types:
            catalog_types.update(t.lower() for t in known_ddic_types)

        params_by_obj: dict[str, dict[str, str]] = {}
        for obj in objects:
            name = str(obj.get("object_name", "")).upper()
            pmap: dict[str, str] = {}
            seen_lower: set[str] = set()
            for p in obj.get("parameters") or []:
                pname = str(p.get("name") or p.get("parameter_name") or "").strip()
                ptype = str(p.get("data_type") or p.get("type") or "").strip()
                if not pname:
                    continue
                pl = pname.lower()
                if pl in seen_lower:
                    errors.append(f"Object '{name}' declares duplicate parameter '{pname}'.")
                seen_lower.add(pl)
                if ptype.lower() == "displaycurrency":
                    errors.append(
                        f"Object '{name}' parameter '{pname}' uses invalid DDIC element 'displaycurrency'; use 'vdm_v_display_currency'."
                    )
                if ptype and not ptype.lower().startswith("abap.") and ptype.lower() not in catalog_types:
                    warnings.append(f"Parameter '{pname}' in '{name}' uses unverified DDIC type '{ptype}'.")
                pmap[pl] = ptype.lower()
            params_by_obj[name] = pmap
            nodes[name] = {"object_name": name, "layer": str(obj.get("cds_layer", "")), "parameters": list(pmap.keys())}

        for obj in objects:
            if str(obj.get("cds_layer", "")).upper() == "DCL" or str(obj.get("object_type", "")).upper() == "DCL":
                continue
            name = str(obj.get("object_name", "")).upper()
            own_params = params_by_obj.get(name, {})
            forwarding = {k.lower(): str(v) for k, v in (obj.get("parameter_forwarding") or {}).items()}
            for src in obj.get("source_objects") or []:
                src_u = str(src).upper()
                src_params = params_by_obj.get(src_u, {})
                for sp, s_type in src_params.items():
                    if sp not in own_params and sp not in forwarding:
                        errors.append(
                            f"Object '{name}' depends on parameterized source '{src_u}' (param '{sp}') "
                            "without declaring or forwarding it."
                        )
                    else:
                        edges.append({"from": name, "to": src_u, "parameter": sp})
                        if sp in own_params and s_type and own_params[sp] and own_params[sp] != s_type:
                            errors.append(
                                f"Parameter type mismatch for '{sp}': '{name}' has '{own_params[sp]}', '{src_u}' expects '{s_type}'."
                            )

        return {"nodes": nodes, "edges": edges, "errors": errors, "warnings": warnings}


def get_parameter_rules() -> list[KnowledgeRule]:
    return [
        KnowledgeRule(
            rule_id="PARAM_DISPLAY_CURRENCY",
            registry="parameters",
            description="Reporting display currency parameter used only when Cube currency conversion is explicitly required.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.CONSUMPTION],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            required_conditions=["currency_conversion_required == True"],
            syntax_template="P_DisplayCurrency : vdm_v_display_currency",
            validation_logic="Verify DDIC data element vdm_v_display_currency exists in S3D; avoid unverified DISPLAYCURRENCY element.",
            known_errors=["ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY"],
            correct_examples=["P_DisplayCurrency : vdm_v_display_currency"],
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
            metadata={"default_name": "P_DisplayCurrency", "ddic_type": "vdm_v_display_currency", "fallback_abap_type": "abap.cuky"},
        ),
        KnowledgeRule(
            rule_id="PARAM_EXCHANGE_RATE_TYPE",
            registry="parameters",
            description="Exchange rate type parameter (e.g. 'M') used with currency conversion.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.CONSUMPTION],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            required_conditions=["currency_conversion_required == True"],
            syntax_template="P_ExchangeRateType : kurst",
            validation_logic="Verify DDIC element kurst in S3D; default typically 'M' when requested.",
            correct_examples=["P_ExchangeRateType : kurst"],
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
            metadata={"default_name": "P_ExchangeRateType", "ddic_type": "kurst", "default_value": "'M'"},
        ),
        KnowledgeRule(
            rule_id="PARAM_REPORTING_PERIOD_DEFERRAL",
            registry="parameters",
            description="Reporting-specific parameters (P_CurrentYear, P_PreviousYear, P_ToMonth, P_AtRiskFromMonth) belong to Consumption/Query views unless reusable Cube filtering explicitly requires them.",
            applicable_layers=[CDSLayer.CONSUMPTION],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.PROJECTION_VIEW],
            required_conditions=["Explicitly needed by reusable Cube logic, otherwise defer to Consumption"],
            syntax_template="P_CurrentYear : abap.numc(4)",
            validation_logic="Do not inject reporting-specific parameters into non-parameterized Cubes automatically.",
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
            metadata={
                "known_patterns": {
                    "P_CurrentYear": "abap.numc(4)",
                    "P_PreviousYear": "abap.numc(4)",
                    "P_ToMonth": "abap.numc(2)",
                    "P_AtRiskFromMonth": "abap.numc(2)",
                }
            },
        ),
        KnowledgeRule(
            rule_id="PARAM_SOURCE_FORWARDING",
            registry="parameters",
            description="Every mandatory parameter of the source Basic/Composite/Cube CDS View must be satisfied or forwarded via dependent parameters.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE, CDSLayer.CONSUMPTION],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW, CDSEntityType.PROJECTION_VIEW],
            syntax_template="as select from <BasicView>( P_Param : $parameters.P_Param )",
            validation_logic="Ensure 100% of source parameters without system defaults are bound in the select from (...) parameter list.",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
    ]
