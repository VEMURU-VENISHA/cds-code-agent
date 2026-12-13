"""Strict CDS Object Contracts & Independently Parsed Actual Output Schemas (Phase 3.3)."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class RuleImplementationSpec(BaseModel):
    """Structured executable business rule extracted from requirement & metadata."""

    rule_id: str
    business_meaning: str
    rule_category: str  # CANCELLATION | RETURNS_CREDIT | CURRENCY_CONVERSION | PERIOD_RESTRICTION | MANDATORY_FILTER | AGING_BUCKET | KPI_DEFINITION | SNAPSHOT_HONESTY | AUTHORIZATION
    required_source_fields: list[str] = Field(default_factory=list)
    required_transformation: str = ""
    applicable_cds_layer: str
    expected_expression_pattern: str = ""
    functional_test_expectation: str = ""
    implementation_status: str = "PLANNED"  # PLANNED | IMPLEMENTED | MISSING | BLOCKED
    evidence: str = ""


class CurrencyBindingSpec(BaseModel):
    """Tracks currency semantics for a monetary measure or calculated amount."""

    measure_alias: str
    currency_field: str
    currency_role: str = "TRANSACTION"  # TRANSACTION | COMPANY_CODE | DISPLAY_CONVERTED | PARAMETER_CURRENCY
    source_currency_field: Optional[str] = None
    target_currency_param: Optional[str] = None
    is_converted: bool = False
    conversion_date_field: Optional[str] = None


class JoinRequirementSpec(BaseModel):
    """Required join integrity & grain compatibility contract."""

    target_entity: str
    alias: str
    join_type: str = "LEFT OUTER"
    required_join_fields: list[str] = Field(default_factory=list)
    grain_strategy: str = "PRESERVED"  # PRESERVED | PRE_AGGREGATED | SEPARATE_FACT_UNION | ALLOCATED


class CDSObjectContract(BaseModel):
    """Strict approved output contract that every generated CDS/DCL artifact must satisfy."""

    object_name: str
    cds_layer: str
    object_type: str
    entity_type: str = "VIEW_ENTITY"
    sap_release: str = "2023"
    business_domain: str = "Sales"
    source_objects: list[str] = Field(default_factory=list)
    required_source_fields: dict[str, list[str]] = Field(default_factory=dict)
    required_output_aliases: list[str] = Field(default_factory=list)
    strict_aliases_only: bool = True
    output_data_types: dict[str, str] = Field(default_factory=dict)
    keys: list[str] = Field(default_factory=list)
    grain: str = ""
    currency_references: list[str] = Field(default_factory=list)
    unit_references: list[str] = Field(default_factory=list)
    currency_bindings: list[CurrencyBindingSpec] = Field(default_factory=list)
    quantity_bindings: dict[str, str] = Field(default_factory=dict)
    parameters: dict[str, str] = Field(default_factory=dict)
    parameter_forwarding: dict[str, str] = Field(default_factory=dict)
    joins: list[JoinRequirementSpec] = Field(default_factory=list)
    associations: list[str] = Field(default_factory=list)
    measures: list[str] = Field(default_factory=list)
    formula_dependencies: dict[str, list[str]] = Field(default_factory=dict)
    business_filters: list[str] = Field(default_factory=list)
    business_rules: list[RuleImplementationSpec] = Field(default_factory=list)
    authorization_requirements: dict[str, Any] = Field(default_factory=dict)


class ActualFieldSchema(BaseModel):
    """Independently parsed schema of one field in generated CDS DDL."""

    alias: str
    source_entity: str = ""
    source_field: str = ""
    source_expression: str = ""
    referenced_qualified: list[tuple[str, str]] = Field(default_factory=list)
    referenced_unqualified: list[str] = Field(default_factory=list)
    referenced_projection_fields: list[str] = Field(default_factory=list)
    inferred_data_type: str = "UNKNOWN"
    is_key: bool = False
    is_calculated: bool = False
    currency_reference: Optional[str] = None
    quantity_reference: Optional[str] = None
    currency_role: str = "UNKNOWN"  # TRANSACTION | DISPLAY_CONVERTED | PARAMETER_LITERAL | RELATIONAL | UNKNOWN
    is_converted_currency: bool = False
    is_currency_code_col: bool = False
    is_unit_code_col: bool = False
    aggregation_default: str = ""
    exception_aggregation_steps: list[dict[str, Any]] = Field(default_factory=list)


class ActualCDSOutputSchema(BaseModel):
    """Independently parsed output schema derived strictly from actual CDS/DCL source code."""

    object_name: str
    cds_layer: str = ""
    entity_type: str = "VIEW_ENTITY"
    primary_source: str = ""
    primary_alias: str = ""
    source_dependencies: list[str] = Field(default_factory=list)
    parameters: dict[str, str] = Field(default_factory=dict)
    parameter_forwarding_calls: dict[str, dict[str, str]] = Field(default_factory=dict)
    joins: list[dict[str, Any]] = Field(default_factory=list)
    associations: list[dict[str, Any]] = Field(default_factory=list)
    where_clause: str = ""
    where_referenced_identifiers: list[tuple[str, str]] = Field(default_factory=list)
    group_by_fields: list[str] = Field(default_factory=list)
    fields: list[ActualFieldSchema] = Field(default_factory=list)
    exposed_fields: list[str] = Field(default_factory=list)
    keys: list[str] = Field(default_factory=list)
    currency_references: list[str] = Field(default_factory=list)
    unit_references: list[str] = Field(default_factory=list)
    authorization_check: str = "UNKNOWN"
    dcl_role_name: str = ""
    dcl_grant_target: str = ""
    dcl_inheriting_from: Optional[str] = None
    dcl_incomplete_inheritance: bool = False
    dcl_pfcg_object: str = ""
    dcl_pfcg_fields: list[str] = Field(default_factory=list)
    dcl_auth_fields: list[str] = Field(default_factory=list)
    union_branches_count: int = 1
    union_branches: list[dict[str, Any]] = Field(default_factory=list)
    parse_warnings: list[str] = Field(default_factory=list)
    sap_verified: bool = False

    def field_by_alias(self, alias: str) -> Optional[ActualFieldSchema]:
        low = alias.strip().lower()
        return next((f for f in self.fields if f.alias.lower() == low), None)


class ContractBuilder:
    """Deterministically compiles strict CDSObjectContract records from an approved plan."""

    @staticmethod
    def build_contracts(
        arch_plan: Any,
        *,
        business_domain: str = "Sales",
        business_rules: Optional[list[RuleImplementationSpec]] = None,
    ) -> dict[str, CDSObjectContract]:
        contracts: dict[str, CDSObjectContract] = {}
        rules = business_rules or []
        rel = getattr(arch_plan, "selected_release", "2023")
        cube_plan = getattr(arch_plan, "primary_cube_plan", None)
        grain_str = getattr(cube_plan, "grain", "") if cube_plan else ""

        for obj in getattr(arch_plan, "objects", []) or []:
            layer = obj.cds_layer.upper()
            req_aliases: list[str] = []
            dtypes: dict[str, str] = {}
            keys: list[str] = []
            currs: list[str] = []
            units: list[str] = []
            curr_bindings: list[CurrencyBindingSpec] = []
            qty_bindings: dict[str, str] = {}
            measures: list[str] = []
            req_src_fields: dict[str, list[str]] = {}

            for k in obj.keys:
                req_aliases.append(k.target_alias)
                keys.append(k.target_alias)
                dtypes[k.target_alias] = k.data_type
                if k.source_field and "." not in k.source_field and obj.source_objects:
                    req_src_fields.setdefault(obj.source_objects[0], []).append(k.source_field)
            for d in obj.dimensions:
                req_aliases.append(d.target_alias)
                dtypes[d.target_alias] = d.data_type
                if d.source_field and "." not in d.source_field and "(" not in d.source_field and obj.source_objects:
                    req_src_fields.setdefault(obj.source_objects[0], []).append(d.source_field)
            for c in obj.currency_references:
                req_aliases.append(c.target_alias)
                currs.append(c.target_alias)
                dtypes[c.target_alias] = "CUKY"
            for u in obj.quantity_references:
                req_aliases.append(u.target_alias)
                units.append(u.target_alias)
                dtypes[u.target_alias] = "UNIT"
            for m in obj.measures:
                req_aliases.append(m.target_alias)
                measures.append(m.target_alias)
                dtypes[m.target_alias] = m.data_type
                if m.currency_reference:
                    is_conv = "display" in m.currency_reference.lower() or "currency_conversion" in (m.expression or "").lower()
                    curr_bindings.append(
                        CurrencyBindingSpec(
                            measure_alias=m.target_alias,
                            currency_field=m.currency_reference,
                            currency_role="DISPLAY_CONVERTED" if is_conv else "TRANSACTION",
                            is_converted=is_conv,
                        )
                    )
                if m.quantity_reference:
                    qty_bindings[m.target_alias] = m.quantity_reference
            for c in obj.calculations:
                req_aliases.append(c.target_alias)
                measures.append(c.target_alias)
                dtypes[c.target_alias] = c.data_type
                if c.currency_reference:
                    is_conv = "display" in c.currency_reference.lower() or "currency_conversion" in (c.expression or "").lower()
                    curr_bindings.append(
                        CurrencyBindingSpec(
                            measure_alias=c.target_alias,
                            currency_field=c.currency_reference,
                            currency_role="DISPLAY_CONVERTED" if is_conv else "TRANSACTION",
                            is_converted=is_conv,
                        )
                    )
                if c.quantity_reference:
                    qty_bindings[c.target_alias] = c.quantity_reference

            formula_deps: dict[str, list[str]] = {}
            if layer == "CONSUMPTION":
                for fspec in obj.formulas or []:
                    kname = str(fspec.get("kpi_name") or "").strip()
                    if not kname:
                        continue
                    req_aliases.append(kname)
                    measures.append(kname)
                    inp = [str(x) for x in (fspec.get("required_inputs") or fspec.get("required_input_fields") or []) if x]
                    formula_deps[kname] = inp
                if any("percent" in f.lower() or "margin" in f.lower() or "growth" in f.lower() or "attainment" in f.lower() for f in formula_deps):
                    if "PercentUnit" not in req_aliases:
                        req_aliases.append("PercentUnit")
                if any("price" in f.lower() or "valuationratio" in f.lower() or "ratio" in f.lower() for f in formula_deps):
                    if "CalcPriceUnit" not in req_aliases:
                        req_aliases.append("CalcPriceUnit")

            join_specs = [
                JoinRequirementSpec(
                    target_entity=j.target_entity,
                    alias=j.alias,
                    join_type=j.join_type,
                )
                for j in (obj.joins or [])
            ]

            obj_rules = [
                r for r in rules
                if r.applicable_cds_layer.upper() == layer
                or (layer in ("BASIC", "COMPOSITE", "CUBE") and r.applicable_cds_layer.upper() == layer)
            ]

            dedup_aliases = list(dict.fromkeys(req_aliases))
            contracts[obj.object_name] = CDSObjectContract(
                object_name=obj.object_name,
                cds_layer=layer,
                object_type=obj.object_type,
                entity_type=obj.entity_type.value if hasattr(obj.entity_type, "value") else str(obj.entity_type),
                sap_release=rel,
                business_domain=business_domain,
                source_objects=list(obj.source_objects),
                required_source_fields=req_src_fields,
                required_output_aliases=dedup_aliases,
                strict_aliases_only=(layer != "DCL"),
                output_data_types=dtypes,
                keys=list(dict.fromkeys(keys)),
                grain=grain_str,
                currency_references=list(dict.fromkeys(currs)),
                unit_references=list(dict.fromkeys(units)),
                currency_bindings=curr_bindings,
                quantity_bindings=qty_bindings,
                parameters={p.name: p.data_type for p in (obj.parameters or [])},
                parameter_forwarding=dict(obj.parameter_forwarding or {}),
                joins=join_specs,
                associations=[a.name for a in (obj.associations or [])],
                measures=list(dict.fromkeys(measures)),
                formula_dependencies=formula_deps,
                business_filters=list(obj.filters or []),
                business_rules=obj_rules,
                authorization_requirements=dict(obj.authorization_policy or {}),
            )

        return contracts
