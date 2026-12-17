"""Cube Architecture Planner building a rule-traceable CubeGenerationPlan."""

import re
import uuid
from typing import Any

from app.knowledge.annotations_registry import resolve_aggregation_annotation_name
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.analysis import GapAnalysisResult, StructuredRequirement
from app.models.cds import CDSViewMetadata, FieldSymbolTable
from app.models.common import (
    AggregationBehavior,
    AnalyticalRole,
    CDSEntityType,
    FieldSemanticClass,
    MappingType,
    VerificationStatus,
)
from app.models.planning import (
    CubeGenerationPlan,
    MultiLayerArchitecturePlan,
    PlannedAnnotation,
    PlannedAssociation,
    PlannedDimension,
    PlannedJoin,
    PlannedMeasure,
    PlannedParameter,
)
from app.planning.association_closure import AssociationDependencyResolver


class ProjectedSymbolTable:
    """Centralized, case-insensitive symbol table for all projected Cube elements.

    - Reuses an existing entry when the identical semantic source/expression is requested again.
    - Records a blocking conflict (without silently discarding conflicting business fields)
      when the same alias maps to a different source field or expression.
    """

    def __init__(self) -> None:
        self._entries: dict[str, tuple[str, str, str]] = {}
        self.conflicts: list[str] = []

    def register(self, alias: str, role: str, signature: str) -> bool:
        """Register an alias with its canonical role and expression/source signature.

        Returns True if newly added (caller should append to target section),
        False if safely reused or recorded as a blocking conflict.
        """
        key = alias.strip().lower()
        norm_sig = re.sub(r"\s+", " ", signature.strip().lower())
        if key not in self._entries:
            self._entries[key] = (alias, role, norm_sig)
            return True

        existing_alias, existing_role, existing_sig = self._entries[key]
        if existing_sig == norm_sig:
            return False

        self.conflicts.append(
            f"Projected alias collision on '{alias}' ({role}: '{signature}') conflicts with "
            f"existing '{existing_alias}' ({existing_role}: '{existing_sig}')."
        )
        return False

    def has_alias(self, alias: str) -> bool:
        return alias.strip().lower() in self._entries


class ArchitecturePlanner:
    """Translates verified metadata, requirement analysis, and gap analysis into a CubeGenerationPlan."""

    def __init__(self, kb: KnowledgeBaseService) -> None:
        self.kb = kb

    @staticmethod
    def default_cube_name(
        basic_view_name: str,
        business_domain: str = "",
        business_requirement: str = "",
        connector: object | None = None,
    ) -> str:
        """Build SAP-compliant (<=30 chars, no trailing '_') Cube name without overwriting existing objects."""
        dom = re.sub(r"[^A-Za-z0-9]+", "_", (business_domain or "").strip().upper()).strip("_")
        req_low = (business_requirement or "").lower()
        clean_src = re.sub(r"[^A-Za-z0-9_]", "_", basic_view_name.strip().upper()).strip("_")

        stem = clean_src
        for prefix in ("ZI_", "Z_", "I_", "P_", "R_", "C_"):
            if stem.startswith(prefix):
                stem = stem[len(prefix) :]
                break

        dom_aliases = {
            "ACTUALTARGET": "ACTUAL_TGT",
            "COLLECTIONS": "COLLECTIONS",
            "SALES_PERFORMANCE": "SALES_PERF",
        }
        dom_norm = dom_aliases.get(dom, dom)
        use_business_naming = (
            "performance" in req_low
            or "analytical" in req_low
            or len(f"ZI_{stem}_CUBE") > 30
            or clean_src.startswith("P_")
            or dom_norm in ("COLLECTIONS", "ACTUAL_TGT", "PROCUREMENT", "INVENTORY")
        )
        if use_business_naming and dom_norm and dom_norm not in ("GENERAL", "UNKNOWN"):
            if dom_norm in ("SALES", "BILLING") and "performance" in req_low:
                base = "ZI_SALES_PERFORMANCE_CUBE"
            elif dom_norm == "PROCUREMENT":
                base = "ZI_PROCUREMENT_PERF_CUBE"
            elif dom_norm in ("COLLECTIONS", "ACTUAL_TGT"):
                base = f"ZI_{dom_norm}_CUBE"
            else:
                base = f"ZI_{dom_norm}_ANALYTICS_CUBE"
            if len(base) > 30:
                base = f"ZI_{dom_norm[:18]}_CUBE"
        else:
            trimmed_stem = stem.rstrip("_")[: 30 - len("ZI__CUBE")].rstrip("_") or clean_src[:20]
            base = f"ZI_{trimmed_stem}_CUBE"

        candidate = base[:30].rstrip("_")
        if connector is not None and hasattr(connector, "check_object_exists"):
            try:
                if connector.check_object_exists(candidate):
                    for idx in range(2, 20):
                        suffix = f"_{idx:02d}"
                        alt = f"{candidate[: 30 - len(suffix)].rstrip('_')}{suffix}"
                        if not connector.check_object_exists(alt):
                            return alt
            except Exception:
                pass
        return candidate

    def build_plan(
        self,
        basic_view: CDSViewMetadata,
        symbol_table: FieldSymbolTable,
        req: StructuredRequirement,
        gap: GapAnalysisResult,
        cube_name: str | None = None,
        target_system: str = "S3D",
        connector: object | None = None,
        semantic_decisions: list[dict] | None = None,
    ) -> CubeGenerationPlan:
        """Construct a complete structured CubeGenerationPlan with centralized alias governance & association closure."""
        chosen_name = (
            cube_name
            or self.default_cube_name(
                basic_view.cds_name,
                business_domain=req.business_domain,
                business_requirement=req.business_objective,
                connector=connector,
            )
        ).strip().upper()[:30].rstrip("_")
        label = f"{req.business_domain} Analytical Cube"[:60]

        auth_val = (
            basic_view.authorization_behavior
            if basic_view.authorization_behavior in ("#CHECK", "#NOT_REQUIRED", "#PRIVILEGED_ONLY")
            else "#CHECK"
        )
        header_annotations = [
            PlannedAnnotation(
                name="EndUserText.label",
                value=label,
                scope="HEADER",
                reason="Business-readable Cube description.",
                rule_id="ANN_HEADER_ENDUSERTEXT_LABEL",
                mandatory=True,
                verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
            ),
            PlannedAnnotation(
                name="VDM.viewType",
                value="#COMPOSITE",
                scope="HEADER",
                reason="Analytical Cubes are modeled at the #COMPOSITE VDM layer.",
                rule_id="ANN_HEADER_VDM_VIEWTYPE",
                mandatory=True,
                verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
            ),
            PlannedAnnotation(
                name="Analytics.dataCategory",
                value="#CUBE",
                scope="HEADER",
                reason="Designates CDS view as an analytical star-schema Cube.",
                rule_id="ANN_HEADER_ANALYTICS_CUBE",
                mandatory=True,
                verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
            ),
            PlannedAnnotation(
                name="Analytics.internalName",
                value="#LOCAL",
                scope="HEADER",
                reason="Allows clean internal analytical element exposure.",
                rule_id="ANN_HEADER_ANALYTICS_INTERNAL_NAME",
                mandatory=False,
                verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
            ),
            PlannedAnnotation(
                name="AccessControl.authorizationCheck",
                value=auth_val,
                scope="HEADER",
                reason="Preserves source authorization posture without silently disabling DCL.",
                rule_id="ANN_HEADER_ACCESS_CONTROL",
                mandatory=True,
                verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
            ),
            PlannedAnnotation(
                name="Metadata.ignorePropagatedAnnotations",
                value=True,
                scope="HEADER",
                reason="Enforces explicit restatement of all semantic and aggregation annotations.",
                rule_id="ANN_HEADER_IGNORE_PROPAGATED",
                mandatory=True,
                verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
            ),
            PlannedAnnotation(
                name="AbapCatalog.viewEnhancementCategory",
                value=["#NONE"],
                scope="HEADER",
                reason="Protects Cube grain against unintended extension projections.",
                rule_id="ANN_HEADER_VIEW_ENHANCEMENT",
                mandatory=False,
                verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
            ),
            PlannedAnnotation(
                name="ObjectModel.usageType",
                value={"serviceQuality": "#C", "sizeCategory": "#XL", "dataClass": "#TRANSACTIONAL"},
                scope="HEADER",
                reason="Documents analytical transactional Cube usage profile.",
                rule_id="ANN_HEADER_USAGETYPE",
                mandatory=False,
                verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
            ),
        ]

        # Parameters: forward source parameters + currency conversion parameters only if required
        parameters: list[PlannedParameter] = []
        parameter_mappings: dict[str, str] = {}
        for sp in basic_view.parameters:
            parameters.append(
                PlannedParameter(
                    name=sp.name,
                    data_type=sp.data_type,
                    purpose=f"Forwarded mandatory parameter from {basic_view.cds_name}.",
                    default_value=sp.default_value,
                    source_mapping=sp.name,
                    verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
                )
            )
            parameter_mappings[sp.name] = f"$parameters.{sp.name}"

        if req.currency_conversion_required:
            if not any(p.name == "P_DisplayCurrency" for p in parameters):
                parameters.append(
                    PlannedParameter(
                        name="P_DisplayCurrency",
                        data_type="vdm_v_display_currency",
                        purpose="Target reporting currency for currency_conversion().",
                        default_value=req.target_currency,
                        verification_status=VerificationStatus.REFERENCE_VERIFIED,
                    )
                )
            if not any(p.name == "P_ExchangeRateType" for p in parameters):
                parameters.append(
                    PlannedParameter(
                        name="P_ExchangeRateType",
                        data_type="kurst",
                        purpose="Exchange rate type (e.g. 'M') for currency_conversion().",
                        default_value="'M'",
                        verification_status=VerificationStatus.REFERENCE_VERIFIED,
                    )
                )

        projected_symbols = ProjectedSymbolTable()
        keys: list[PlannedDimension] = []
        dimensions: list[PlannedDimension] = []
        currency_refs: list[PlannedDimension] = []
        quantity_refs: list[PlannedDimension] = []
        measures: list[PlannedMeasure] = []
        calculations: list[PlannedMeasure] = []
        needed_associations: set[str] = set()

        # 1. Always include source key fields to preserve declared grain
        for entry in symbol_table.entries.values():
            if entry.is_key:
                if projected_symbols.register(entry.field_name, "KEY", f"source:{entry.field_name}"):
                    keys.append(
                        PlannedDimension(
                            source_field=entry.field_name,
                            target_alias=entry.field_name,
                            data_type=entry.data_type,
                            is_key=True,
                            foreign_key_association=entry.foreign_key_association,
                            text_association=entry.text_reference,
                        )
                    )
                if entry.foreign_key_association:
                    needed_associations.add(entry.foreign_key_association)
                if entry.text_reference:
                    needed_associations.add(entry.text_reference)

        # Find a date field for currency conversion if required
        conv_date_field = next(
            (
                e.field_name
                for e in symbol_table.entries.values()
                if FieldSemanticClass.DATE in e.semantic_classes or e.data_type == "DATS"
            ),
            None,
        )

        # 2. Map dimensions, measures, currency/unit refs, and calculated measures via ProjectedSymbolTable
        for item in gap.mappings:
            if item.mapping_type in (MappingType.DIRECT, MappingType.ALIAS_MAPPING) and item.actual_source_field:
                entry = symbol_table.entries.get(item.actual_source_field)
                if not entry:
                    continue

                is_curr_or_unit = (
                    FieldSemanticClass.CURRENCY_CODE in entry.semantic_classes
                    or FieldSemanticClass.UNIT_OF_MEASURE in entry.semantic_classes
                    or entry.analytical_role in (AnalyticalRole.CURRENCY_CODE, AnalyticalRole.UNIT_OF_MEASURE)
                )
                is_categorical_or_key = (
                    entry.is_key
                    or entry.analytical_role in (
                        AnalyticalRole.KEY,
                        AnalyticalRole.DIMENSION,
                        AnalyticalRole.TIME_DIMENSION,
                        AnalyticalRole.TEXT,
                        AnalyticalRole.TECHNICAL_FIELD,
                    )
                )
                is_valid_measure = (
                    not is_curr_or_unit
                    and not is_categorical_or_key
                    and entry.analytical_role == AnalyticalRole.MEASURE
                    and entry.aggregation_behavior in (
                        AggregationBehavior.ADDITIVE,
                        AggregationBehavior.SEMI_ADDITIVE,
                        AggregationBehavior.NON_ADDITIVE,
                        AggregationBehavior.DISTINCT_COUNT,
                    )
                )
                agg_ann_name = resolve_aggregation_annotation_name(
                    CDSEntityType.VIEW_ENTITY, basic_view.sap_release
                )
                if is_valid_measure:
                    c_ref = entry.currency_reference
                    q_ref = entry.quantity_reference
                    expr = None
                    target_curr_ref = c_ref
                    is_additive = entry.aggregation_behavior == AggregationBehavior.ADDITIVE
                    agg_default_val = "#SUM" if is_additive else "#NONE"

                    if c_ref and req.currency_conversion_required and conv_date_field:
                        target_curr_ref = "DisplayCurrency"
                        if projected_symbols.register("DisplayCurrency", "CURRENCY_CODE", "param:$parameters.P_DisplayCurrency"):
                            currency_refs.append(
                                PlannedDimension(
                                    source_field="$parameters.P_DisplayCurrency",
                                    target_alias="DisplayCurrency",
                                    data_type="CUKY",
                                    annotations=[
                                        PlannedAnnotation(
                                            name="Semantics.currencyCode",
                                            value=True,
                                            scope="FIELD",
                                            target_field="DisplayCurrency",
                                            reason="Target currency code for converted monetary measures.",
                                            rule_id="ANN_FIELD_SEMANTICS_CURRENCY_CODE",
                                            mandatory=True,
                                        )
                                    ],
                                )
                            )
                        expr = (
                            f"currency_conversion( amount => Source.{entry.field_name}, "
                            f"source_currency => Source.{c_ref}, "
                            f"target_currency => $parameters.P_DisplayCurrency, "
                            f"exchange_rate_date => Source.{conv_date_field}, "
                            f"exchange_rate_type => $parameters.P_ExchangeRateType, "
                            f"error_handling => 'SET_TO_NULL' )"
                        )
                    elif c_ref and c_ref in symbol_table.entries:
                        if projected_symbols.register(c_ref, "CURRENCY_CODE", f"source:{c_ref}"):
                            currency_refs.append(
                                PlannedDimension(
                                    source_field=c_ref,
                                    target_alias=c_ref,
                                    data_type=symbol_table.entries[c_ref].data_type,
                                    annotations=[
                                        PlannedAnnotation(
                                            name="Semantics.currencyCode",
                                            value=True,
                                            scope="FIELD",
                                            target_field=c_ref,
                                            reason="Currency key referenced by monetary amount.",
                                            rule_id="ANN_FIELD_SEMANTICS_CURRENCY_CODE",
                                            mandatory=True,
                                        )
                                    ],
                                )
                            )

                    if q_ref and q_ref in symbol_table.entries:
                        if projected_symbols.register(q_ref, "UNIT_OF_MEASURE", f"source:{q_ref}"):
                            quantity_refs.append(
                                PlannedDimension(
                                    source_field=q_ref,
                                    target_alias=q_ref,
                                    data_type=symbol_table.entries[q_ref].data_type,
                                    annotations=[
                                        PlannedAnnotation(
                                            name="Semantics.unitOfMeasure",
                                            value=True,
                                            scope="FIELD",
                                            target_field=q_ref,
                                            reason="Unit of measure referenced by quantity field.",
                                            rule_id="ANN_FIELD_SEMANTICS_UNIT_CODE",
                                            mandatory=True,
                                        )
                                    ],
                                )
                            )

                    m_anns = [
                        PlannedAnnotation(
                            name=agg_ann_name,
                            value=agg_default_val,
                            scope="FIELD",
                            target_field=entry.field_name,
                            reason=(
                                "Additive measure in Cube."
                                if is_additive
                                else f"Non/semi-additive measure ({entry.measure_subtype}); #SUM prohibited."
                            ),
                            rule_id="ANN_FIELD_AGGREGATION_DEFAULT",
                            mandatory=True,
                        )
                    ]
                    if target_curr_ref:
                        m_anns.append(
                            PlannedAnnotation(
                                name="Semantics.amount.currencyCode",
                                value=target_curr_ref,
                                scope="FIELD",
                                target_field=entry.field_name,
                                reason="Explicit currency reference required when ignorePropagatedAnnotations is true.",
                                rule_id="ANN_FIELD_SEMANTICS_AMOUNT_CURR",
                                mandatory=True,
                            )
                        )
                    if q_ref:
                        m_anns.append(
                            PlannedAnnotation(
                                name="Semantics.quantity.unitOfMeasure",
                                value=q_ref,
                                scope="FIELD",
                                target_field=entry.field_name,
                                reason="Explicit unit of measure reference required for QUAN measure.",
                                rule_id="ANN_FIELD_SEMANTICS_QUAN_UNIT",
                                mandatory=True,
                            )
                        )

                    sig = f"expr:{expr}" if expr else f"source:{entry.field_name}"
                    if projected_symbols.register(entry.field_name, "MEASURE", sig):
                        measures.append(
                            PlannedMeasure(
                                source_field=entry.field_name,
                                target_alias=entry.field_name,
                                expression=expr,
                                data_type=entry.data_type,
                                aggregation_behavior=entry.aggregation_behavior,
                                aggregation_default=agg_default_val,
                                currency_reference=target_curr_ref,
                                quantity_reference=q_ref,
                                annotations=m_anns,
                            )
                        )
                elif FieldSemanticClass.CURRENCY_CODE in entry.semantic_classes:
                    if projected_symbols.register(entry.field_name, "CURRENCY_CODE", f"source:{entry.field_name}"):
                        currency_refs.append(
                            PlannedDimension(
                                source_field=entry.field_name,
                                target_alias=entry.field_name,
                                data_type=entry.data_type,
                                annotations=[
                                    PlannedAnnotation(
                                        name="Semantics.currencyCode",
                                        value=True,
                                        scope="FIELD",
                                        target_field=entry.field_name,
                                        reason="Currency code projected from verified Basic View.",
                                        rule_id="ANN_FIELD_SEMANTICS_CURRENCY_CODE",
                                        mandatory=True,
                                    )
                                ],
                            )
                        )
                elif FieldSemanticClass.UNIT_OF_MEASURE in entry.semantic_classes:
                    if projected_symbols.register(entry.field_name, "UNIT_OF_MEASURE", f"source:{entry.field_name}"):
                        quantity_refs.append(
                            PlannedDimension(
                                source_field=entry.field_name,
                                target_alias=entry.field_name,
                                data_type=entry.data_type,
                                annotations=[
                                    PlannedAnnotation(
                                        name="Semantics.unitOfMeasure",
                                        value=True,
                                        scope="FIELD",
                                        target_field=entry.field_name,
                                        reason="Unit of measure projected from verified Basic View.",
                                        rule_id="ANN_FIELD_SEMANTICS_UNIT_CODE",
                                        mandatory=True,
                                    )
                                ],
                            )
                        )
                else:
                    if projected_symbols.register(entry.field_name, "DIMENSION", f"source:{entry.field_name}"):
                        dim_anns: list[PlannedAnnotation] = []
                        if entry.foreign_key_association:
                            needed_associations.add(entry.foreign_key_association)
                            dim_anns.append(
                                PlannedAnnotation(
                                    name="ObjectModel.foreignKey.association",
                                    value=entry.foreign_key_association,
                                    scope="FIELD",
                                    target_field=entry.field_name,
                                    reason="Dimension association inherited from verified Basic View.",
                                    rule_id="ANN_FIELD_FOREIGN_KEY_ASSOC",
                                )
                            )
                        if entry.text_reference:
                            needed_associations.add(entry.text_reference)
                            dim_anns.append(
                                PlannedAnnotation(
                                    name="ObjectModel.text.association",
                                    value=entry.text_reference,
                                    scope="FIELD",
                                    target_field=entry.field_name,
                                    reason="Text association from verified Basic View.",
                                    rule_id="ANN_FIELD_TEXT_ASSOC",
                                )
                            )
                        dimensions.append(
                            PlannedDimension(
                                source_field=entry.field_name,
                                target_alias=entry.field_name,
                                data_type=entry.data_type,
                                foreign_key_association=entry.foreign_key_association,
                                text_association=entry.text_reference,
                                annotations=dim_anns,
                            )
                        )

            elif item.role == "CALCULATED_MEASURE" and item.mapping_type == MappingType.DERIVED and item.actual_source_field:
                parts = [p.strip() for p in item.actual_source_field.split("-")]
                if len(parts) == 2:
                    rev_field, cost_field = parts
                    rev_m = next((m for m in measures if m.target_alias == rev_field), None)
                    cost_m = next((m for m in measures if m.target_alias == cost_field), None)
                    rev_expr = rev_m.expression if (rev_m and rev_m.expression) else f"Source.{rev_field}"
                    cost_expr = cost_m.expression if (cost_m and cost_m.expression) else f"Source.{cost_field}"
                    calc_curr = rev_m.currency_reference if rev_m else item.currency_reference
                    calc_expr = f"({rev_expr}) - ({cost_expr})"

                    if projected_symbols.register("GrossProfitAmount", "CALCULATED_MEASURE", f"expr:{calc_expr}"):
                        c_anns = [
                            PlannedAnnotation(
                                name="EndUserText.label",
                                value="Gross Profit",
                                scope="FIELD",
                                target_field="GrossProfitAmount",
                                reason="Business label for derived Cube measure.",
                                rule_id="ANN_HEADER_ENDUSERTEXT_LABEL",
                            ),
                            PlannedAnnotation(
                                name="Aggregation.default",
                                value="#SUM",
                                scope="FIELD",
                                target_field="GrossProfitAmount",
                                reason="Gross profit at compatible currency and item grain is additive.",
                                rule_id="ANN_FIELD_AGGREGATION_DEFAULT",
                                mandatory=True,
                            ),
                        ]
                        if calc_curr:
                            c_anns.append(
                                PlannedAnnotation(
                                    name="Semantics.amount.currencyCode",
                                    value=calc_curr,
                                    scope="FIELD",
                                    target_field="GrossProfitAmount",
                                    reason="Currency reference for GrossProfitAmount.",
                                    rule_id="ANN_FIELD_SEMANTICS_AMOUNT_CURR",
                                    mandatory=True,
                                )
                            )
                        calculations.append(
                            PlannedMeasure(
                                target_alias="GrossProfitAmount",
                                expression=calc_expr,
                                data_type=item.data_type,
                                aggregation_behavior=AggregationBehavior.ADDITIVE,
                                aggregation_default="#SUM",
                                currency_reference=calc_curr,
                                is_calculated=True,
                                formula_id="FORMULA_GROSS_PROFIT",
                                annotations=c_anns,
                            )
                        )

        # Ensure conversion date dimension is projected if currency_conversion used it
        if req.currency_conversion_required and conv_date_field:
            d_entry = symbol_table.entries[conv_date_field]
            if projected_symbols.register(d_entry.field_name, "DIMENSION", f"source:{d_entry.field_name}"):
                dimensions.append(
                    PlannedDimension(
                        source_field=d_entry.field_name,
                        target_alias=d_entry.field_name,
                        data_type=d_entry.data_type,
                    )
                )

        # Include needed single-valued/exposed associations cleanly, then run full AssociationDependencyResolver closure
        associations: list[PlannedAssociation] = []
        mandatory_assocs: set[str] = set(req.required_associations)
        for m in gap.mappings:
            if m.mapping_type == MappingType.ASSOCIATION and m.actual_source_field:
                mandatory_assocs.add(m.actual_source_field)
                needed_associations.add(m.actual_source_field)
        for assoc in basic_view.associations:
            card_str = (assoc.cardinality or "").strip()
            is_to_many = "*" in card_str
            if assoc.name in needed_associations or (assoc.is_exposed and not is_to_many):
                expose = not projected_symbols.has_alias(assoc.name)
                if expose:
                    projected_symbols.register(assoc.name, "ASSOCIATION", f"assoc:{assoc.target_entity}")
                associations.append(
                    PlannedAssociation(
                        name=assoc.name,
                        target_entity=assoc.target_entity,
                        cardinality=assoc.cardinality,
                        on_condition=assoc.on_condition,
                        expose=expose,
                        verified_target=bool(assoc.target_exists),
                    )
                )

        dependencies = [basic_view.cds_name] + [a.target_entity for a in associations]
        unresolved = list(gap.unresolved_mandatory_fields) + projected_symbols.conflicts

        plan = CubeGenerationPlan(
            plan_id=f"plan-{uuid.uuid4().hex[:12]}",
            target_system=target_system,
            source_view=basic_view.cds_name,
            target_entity_type=CDSEntityType.VIEW_ENTITY,
            cube_name=chosen_name,
            business_requirement=req.business_objective,
            grain=gap.detected_grain,
            template_name="simple_cube",
            header_annotations=header_annotations,
            parameters=parameters,
            parameter_mappings=parameter_mappings,
            keys=keys,
            dimensions=dimensions,
            currency_references=currency_refs,
            quantity_references=quantity_refs,
            measures=measures,
            calculations=calculations,
            associations=associations,
            dependencies=list(dict.fromkeys(dependencies)),
            authorization_plan={
                "access_control_annotation": auth_val,
                "dcl_required": auth_val == "#CHECK",
                "note": "@AccessControl.authorizationCheck: #CHECK does not enforce row-level security without a matching DCL role.",
            },
            deferred_consumption_kpis=gap.deferred_consumption_kpis,
            unresolved_requirements=unresolved,
        )

        # Close all foreign-key, text, and path associations against Basic view & underlying dependencies
        closure = AssociationDependencyResolver.resolve_and_close(
            plan,
            basic_view,
            symbol_table,
            mandatory_associations=mandatory_assocs,
            connector=connector,
        )
        plan.closure_warnings = list(closure.warnings)
        plan.dependencies = list(dict.fromkeys([basic_view.cds_name] + [a.target_entity for a in plan.associations]))

        template_name = "simple_cube"
        if req.currency_conversion_required and calculations:
            template_name = "cube_currency_conversion_and_calculated_measures"
        elif req.currency_conversion_required:
            template_name = "cube_with_currency_conversion"
        elif parameters:
            template_name = "parameterized_cube"
        elif calculations:
            template_name = "cube_with_calculated_measures"
        elif plan.associations:
            template_name = "cube_with_associations"
        plan.template_name = template_name

        if semantic_decisions is None:
            from app.knowledge.semantic_decision_engine import SemanticDecisionEngine

            semantic_decisions = SemanticDecisionEngine().evaluate_requirement_calculations(
                req, basic_view, symbol_table
            )

        plan.semantic_decisions = list(semantic_decisions)
        sel_anns: list[str] = []
        sel_funcs: list[str] = []
        sel_casts: list[str] = []
        canon_ids: list[str] = []
        blockers: list[str] = []
        deferred_specs: list[dict] = []

        for dec in semantic_decisions:
            for a in dec.get("required_annotations", []):
                if a not in sel_anns:
                    sel_anns.append(a)
            for fn in dec.get("required_functions", []):
                if fn not in sel_funcs:
                    sel_funcs.append(fn)
            for c in dec.get("required_casts", []):
                if c not in sel_casts:
                    sel_casts.append(c)
            for cid in dec.get("canonical_knowledge_ids", []):
                if cid and cid not in canon_ids:
                    canon_ids.append(cid)

            disp = dec.get("implementation_disposition", "")
            compat = dec.get("technical_compatibility", "")
            kpi_name = dec.get("requested_kpi", "")
            if disp == "DEFER":
                if kpi_name and kpi_name not in plan.deferred_consumption_kpis:
                    plan.deferred_consumption_kpis.append(kpi_name)
                deferred_specs.append({
                    "kpi_name": kpi_name,
                    "operation": dec.get("operation", ""),
                    "required_measures": dec.get("source_fields", []),
                    "required_functions": dec.get("required_functions", []),
                    "required_annotations": dec.get("required_annotations", []),
                    "aggregation_behavior": dec.get("aggregation_behavior", "FORMULA"),
                    "intended_target_layer": dec.get("target_cds_layer", "CONSUMPTION_QUERY"),
                    "intended_entity_type": dec.get("target_cds_entity_type", "VIEW_ENTITY"),
                    "canonical_knowledge_ids": dec.get("canonical_knowledge_ids", []),
                    "compatibility_status": compat,
                    "reason": "; ".join(dec.get("warnings", [])) or "Post-aggregation calculation deferred to Consumption.",
                })
            elif disp == "BLOCK" or compat == "UNSUPPORTED":
                for br in dec.get("blocking_reasons", []):
                    if br not in blockers:
                        blockers.append(br)
                if kpi_name:
                    plan.calculations = [
                        c for c in plan.calculations if c.alias.lower() != kpi_name.lower()
                    ]

        plan.selected_annotations = sel_anns
        plan.selected_functions = sel_funcs
        plan.selected_casts = sel_casts
        plan.canonical_knowledge_ids = canon_ids
        plan.blocking_reasons = blockers
        plan.deferred_kpi_specs = deferred_specs
        return plan

    @staticmethod
    def resolve_cross_table_semantic_dependencies(
        plan: MultiLayerArchitecturePlan,
        tables: list[dict[str, Any]],
        relationships: list[dict[str, Any]],
    ) -> MultiLayerArchitecturePlan:
        """Resolve cross-table currency/quantity references before plan approval."""
        table_cols: dict[str, set[str]] = {}
        for t in tables:
            tname = str(t.get("table_name") or "").upper()
            if not tname:
                continue
            table_cols[tname] = {
                str(f.get("field_name") or "").upper()
                for f in (t.get("fields") or [])
                if isinstance(f, dict) and f.get("field_name")
            }

        rel_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
        for r in relationships:
            if not isinstance(r, dict):
                continue
            src = str(r.get("source_table") or "").upper()
            tgt = str(r.get("target_table") or "").upper()
            if src and tgt:
                rel_by_pair[(src, tgt)] = r
                rel_by_pair[(tgt, src)] = {
                    **r,
                    "source_table": tgt,
                    "target_table": src,
                    "source_fields": r.get("target_fields"),
                    "target_fields": r.get("source_fields"),
                }

        for obj in plan.objects:
            if obj.cds_layer.upper() != "BASIC" or not obj.source_objects:
                continue
            primary_src = str(obj.source_objects[0]).upper()
            local_cols: set[str] = set()
            for s in obj.source_objects:
                local_cols |= table_cols.get(str(s).upper(), set())

            for m in obj.measures + obj.calculations:
                ref = (m.currency_reference or m.quantity_reference or "").strip().upper()
                if not ref or ref in local_cols:
                    continue
                is_curr = bool(m.currency_reference)
                # Find a related table that owns the reference field
                resolved_tbl = None
                resolved_rel = None
                for cand_tbl, cols in table_cols.items():
                    if ref in cols and (primary_src, cand_tbl) in rel_by_pair:
                        resolved_tbl = cand_tbl
                        resolved_rel = rel_by_pair[(primary_src, cand_tbl)]
                        break
                if resolved_tbl and resolved_rel:
                    if resolved_tbl not in [s.upper() for s in obj.source_objects]:
                        obj.source_objects.append(resolved_tbl)
                        local_cols |= table_cols.get(resolved_tbl, set())
                    src_flds = resolved_rel.get("source_fields") or []
                    tgt_flds = resolved_rel.get("target_fields") or []
                    on_cond = " and ".join(
                        f"{primary_src}.{sf} = {resolved_tbl}.{tf}"
                        for sf, tf in zip(src_flds, tgt_flds)
                    ) or f"{primary_src}.EBELN = {resolved_tbl}.EBELN"
                    if not any(j.target_entity.upper() == resolved_tbl for j in obj.joins):
                        obj.joins.append(
                            PlannedJoin(
                                join_type="INNER",
                                target_entity=resolved_tbl,
                                alias=resolved_tbl,
                                on_condition=on_cond,
                                verified=True,
                            )
                        )
                    ref_dim = PlannedDimension(
                        source_alias=resolved_tbl,
                        source_field=ref,
                        target_alias=ref,
                        data_type="CUKY" if is_curr else "UNIT",
                    )
                    if is_curr and not any(d.target_alias.upper() == ref for d in obj.currency_references):
                        obj.currency_references.append(ref_dim)
                    elif not is_curr and not any(d.target_alias.upper() == ref for d in obj.quantity_references):
                        obj.quantity_references.append(ref_dim)
                else:
                    msg = (
                        f"UNRESOLVED_SEMANTIC_REFERENCE: {obj.object_name}.{m.source_field} "
                        f"requires {ref} which is absent from {obj.source_objects} and has no verified relationship."
                    )
                    if msg not in plan.blocking_reasons:
                        plan.blocking_reasons.append(msg)
        return plan

    @staticmethod
    def propagate_downstream_field_requirements(
        plan: MultiLayerArchitecturePlan,
    ) -> MultiLayerArchitecturePlan:
        """Propagate required downstream dimensions/measures to upstream planned CDS objects."""
        by_name = {o.object_name.upper(): o for o in plan.objects}
        order = list(plan.topological_order or [o.object_name for o in plan.objects])
        for obj_name in reversed(order):
            child = by_name.get(obj_name.upper())
            if not child:
                continue
            upstreams = [by_name[s.upper()] for s in child.source_objects if s.upper() in by_name]
            if len(upstreams) != 1:
                continue
            up = upstreams[0]
            if up.cds_layer.upper() == "BASIC":
                continue
            up_dim_aliases = {d.target_alias.upper() for d in (up.keys + up.dimensions)}
            for d in child.dimensions:
                if d.target_alias.upper() not in up_dim_aliases:
                    up.dimensions.append(
                        PlannedDimension(
                            source_field=d.source_field or d.target_alias,
                            target_alias=d.target_alias,
                            data_type=d.data_type,
                            is_key=False,
                        )
                    )
                    up_dim_aliases.add(d.target_alias.upper())
            up_meas_aliases = {m.target_alias.upper() for m in up.measures}
            for m in child.measures:
                is_calc = bool(m.is_calculated or m.expression or m.formula_id or (m.currency_reference or "").lower() == "displaycurrency")
                if is_calc:
                    continue
                if m.target_alias.upper() not in up_meas_aliases:
                    up.measures.append(
                        PlannedMeasure(
                            source_field=m.source_field or m.target_alias,
                            target_alias=m.target_alias,
                            data_type=m.data_type,
                            currency_reference=m.currency_reference,
                            quantity_reference=m.quantity_reference,
                            aggregation_default=m.aggregation_default,
                        )
                    )
                    up_meas_aliases.add(m.target_alias.upper())
        return plan
