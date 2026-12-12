"""Field mapping, gap analysis, and grain/architecture determination."""

import re
from typing import Any

from app.models.analysis import FieldMappingItem, GapAnalysisResult, StructuredRequirement
from app.models.cds import CDSViewMetadata, FieldSymbolTable
from app.models.common import AggregationBehavior, AnalyticalRole, FieldSemanticClass, MappingType


class GapAnalyzer:
    """Maps structured business requirements onto verified SAP metadata and identifies gaps."""

    _POST_AGGREGATION_KPIS = (
        "margin",
        "percentage",
        "pct",
        "ratio",
        "average",
        "avg",
        "yoy",
        "growth",
        "attainment",
    )

    _AGG_PREFIXES = ("total", "sum", "average", "avg", "minimum", "min", "maximum", "max")
    _CONCEPT_SYNONYMS: dict[str, tuple[str, ...]] = {
        "netrevenue": ("netamount", "totalnetamount", "billingdocumentnetamount"),
        "revenue": ("netamount", "grossamount", "totalnetamount"),
        "billedquantity": ("billingquantity", "orderquantity", "confirmedquantity"),
        "salesquantity": ("billingquantity", "orderquantity", "requestedquantity"),
        "purchaseordervalue": ("netamount", "grossamount", "effectiveamount"),
        "orderedquantity": ("orderquantity", "purchaseorderquantity"),
        "journalentryamount": ("amountincompanycodecurrency", "amountintransactioncurrency"),
        "stockquantity": ("matlwrhsstkqtyinmatlbaseunit", "stockquantity", "quantity"),
        "stockvalue": ("stockvalue", "amountincompanycodecurrency"),
        "customer": ("customer", "soldtoparty", "billtoparty"),
        "product": ("product", "material"),
        "supplier": ("supplier", "vendor"),
    }

    @staticmethod
    def _normalize(name: str) -> str:
        return re.sub(r"[^a-z0-9]", "", name.lower())

    @classmethod
    def _candidate_normalized_names(cls, name: str) -> list[str]:
        norm = cls._normalize(name)
        keys = [norm]
        for pref in cls._AGG_PREFIXES:
            if norm.startswith(pref) and len(norm) > len(pref) + 2:
                stripped = norm[len(pref) :]
                keys.append(stripped)
                for syn in cls._CONCEPT_SYNONYMS.get(stripped, ()):
                    keys.append(syn)
        for syn in cls._CONCEPT_SYNONYMS.get(norm, ()):
            keys.append(syn)
        return list(dict.fromkeys(keys))

    @staticmethod
    def evaluate_business_logic_completeness(
        basic_view: CDSViewMetadata,
        req: StructuredRequirement,
        conditions: list[str] | None = None,
    ) -> dict[str, Any]:
        """Inspect source fields for cancellation/credit-memo/return/deletion semantics missed in raw projection."""
        field_names_low = {f.projected_alias.lower(): f.projected_alias for f in basic_view.fields}
        findings: list[str] = []
        indicator_fields_present: list[str] = []

        cond_text = " ".join(conditions or []).lower()
        req_low = (req.business_objective or "").lower()
        has_where_filter = bool(conditions)

        # Billing / Sales cancellation, credit memo & return handling
        sales_billing_indicators = (
            "billingdocumentiscancelled",
            "cancelledbillingdocument",
            "returnitemprocessingtype",
            "billingdocumentcategory",
            "salesdocumentitemcategory",
            "sddocumentcategory",
            "statisticalvaluecontrol",
        )
        for key in sales_billing_indicators:
            if key in field_names_low:
                indicator_fields_present.append(field_names_low[key])

        if indicator_fields_present and req.business_domain in ("Sales", "Billing"):
            if not has_where_filter and "cancel" not in req_low:
                findings.append(
                    f"Source '{basic_view.cds_name}' exposes cancellation/return/statistical fields "
                    f"({', '.join(indicator_fields_present[:4])}), which are unfiltered; raw NetAmount/BillingQuantity may include cancelled invoices, credit memos, or returns unless filtered or sign-adjusted."
                )

        # Procurement deletion / return / statistical handling
        proc_indicators = (
            "purchasingdocumentdeletioncode",
            "isreturnsitem",
            "isstatisticalitem",
            "itemisrejectedbysupplier",
        )
        proc_present = [field_names_low[k] for k in proc_indicators if k in field_names_low]
        if proc_present and req.business_domain == "Procurement" and not has_where_filter:
            findings.append(
                f"Source '{basic_view.cds_name}' exposes deletion/returns/statistical indicators "
                f"({', '.join(proc_present)}); verify WHERE filter or sign logic so cancelled/return/statistical PO items do not skew NetAmount."
            )

        status = "REVIEW_REQUIRED" if findings else "PASS"
        return {
            "status": status,
            "indicator_fields_detected": indicator_fields_present or proc_present,
            "warnings": findings,
        }

    @classmethod
    def analyze(
        cls,
        basic_view: CDSViewMetadata,
        symbol_table: FieldSymbolTable,
        req: StructuredRequirement,
        connector: Any = None,
    ) -> GapAnalysisResult:
        """Map every requested dimension/measure/KPI to verified source fields or identify gaps."""
        mappings: list[FieldMappingItem] = []
        unresolved: list[str] = []
        additional_sources: list[str] = list(req.required_additional_sources)
        deferred_kpis: list[str] = list(req.kpis)
        blockers: list[str] = []
        selected_ddic_warnings: list[str] = []
        unrelated_ddic_warnings: list[str] = list(symbol_table.warnings)
        warnings: list[str] = []

        # Index symbol table by normalized name & key tokens
        norm_to_entry = {cls._normalize(k): v for k, v in symbol_table.entries.items()}

        def find_best_match(concept: str) -> tuple[str | None, MappingType, float]:
            norm = cls._normalize(concept)
            if norm in norm_to_entry:
                entry = norm_to_entry[norm]
                mtype = (
                    MappingType.DIRECT
                    if entry.field_name.lower() == concept.lower()
                    else MappingType.ALIAS_MAPPING
                )
                return entry.field_name, mtype, 1.0

            # Fuzzy token overlap on verified field names (only if unambiguous)
            concept_tokens = set(re.findall(r"[a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", concept).lower()))
            # Map common business synonyms conservatively
            synonyms = {
                "netrevenue": {"netamount", "revenue", "salesamount"},
                "netsalesamount": {"netamount", "netsalesamount", "netvalue"},
                "purchaseordernetamount": {"netamount", "purchaseordernetamount"},
                "revenue": {"netamount", "netvalue", "revenueamount"},
                "cost": {"costamount", "totalcost"},
                "billingquantity": {"billingquantity", "quantity"},
                "orderquantity": {"orderquantity", "quantity"},
                "billingdate": {"billingdocumentdate", "billingdate", "creationdate"},
                "customer": {"customer", "soldtoparty"},
                "soldtoparty": {"soldtoparty", "customer"},
                "supplier": {"supplier", "vendor"},
                "material": {"material", "product"},
                "product": {"product", "material"},
            }
            for cand in synonyms.get(norm, set()):
                if cand in norm_to_entry:
                    return norm_to_entry[cand].field_name, MappingType.ALIAS_MAPPING, 0.9

            return None, MappingType.UNRESOLVED, 0.0

        # Process Dimensions, Measures, Calculated Measures, KPIs
        ordered_concepts: list[tuple[str, str]] = (
            [(d, "DIMENSION") for d in req.dimensions]
            + [(m, "MEASURE") for m in req.measures]
            + [(c, "CALCULATED_MEASURE") for c in req.calculated_measures]
            + [(k, "KPI") for k in req.kpis]
        )
        # Also include required_fields not already covered
        seen_norms = {cls._normalize(c) for c, _ in ordered_concepts}
        for rf in req.required_fields:
            if cls._normalize(rf) not in seen_norms:
                role = "KPI" if any(k in rf.lower() for k in cls._POST_AGGREGATION_KPIS) else "DIMENSION"
                ordered_concepts.append((rf, role))
                seen_norms.add(cls._normalize(rf))

        for concept, role in ordered_concepts:
            if role == "KPI" or any(k in concept.lower() for k in cls._POST_AGGREGATION_KPIS):
                if concept not in deferred_kpis:
                    deferred_kpis.append(concept)
                mappings.append(
                    FieldMappingItem(
                        required_business_field=concept,
                        role="KPI",
                        mapping_type=MappingType.DERIVED,
                        aggregation_behavior=AggregationBehavior.FORMULA,
                        verification_status="DEFERRED_TO_CONSUMPTION",
                        resolution="Post-aggregation KPI deferred to future Consumption Query; base measures exposed in Cube.",
                        confidence=0.95,
                    )
                )
                continue

            if role == "CALCULATED_MEASURE" or cls._normalize(concept) in ("grossprofit", "targetgap"):
                # Verify prerequisite base measures exist
                if cls._normalize(concept) == "grossprofit":
                    rev_match, _, _ = find_best_match("NetRevenue")
                    cost_match, _, _ = find_best_match("CostAmount")
                    if rev_match and cost_match:
                        mappings.append(
                            FieldMappingItem(
                                required_business_field=concept,
                                role="CALCULATED_MEASURE",
                                actual_source_field=f"{rev_match} - {cost_match}",
                                source_cds=basic_view.cds_name,
                                data_type=symbol_table.entries[rev_match].data_type,
                                mapping_type=MappingType.DERIVED,
                                aggregation_behavior=AggregationBehavior.ADDITIVE,
                                currency_reference=symbol_table.entries[rev_match].currency_reference,
                                verification_status="VERIFIED_FORMULA_INPUTS",
                                resolution=f"Derived in Cube as ({rev_match} - {cost_match}).",
                                confidence=0.95,
                            )
                        )
                        continue
                    unresolved.append(concept)
                    mappings.append(
                        FieldMappingItem(
                            required_business_field=concept,
                            role="CALCULATED_MEASURE",
                            mapping_type=MappingType.UNRESOLVED,
                            verification_status="UNRESOLVED",
                            missing_dependency="Requires both Revenue and Cost source fields",
                            resolution="Provide or map both Revenue and Cost measures before Cube generation.",
                        )
                    )
                    continue

            matched_field, mtype, conf = find_best_match(concept)
            if matched_field:
                entry = symbol_table.entries[matched_field]
                resolved_role = role
                if entry.analytical_role in (
                    AnalyticalRole.KEY,
                    AnalyticalRole.DIMENSION,
                    AnalyticalRole.TIME_DIMENSION,
                    AnalyticalRole.TEXT,
                    AnalyticalRole.CURRENCY_CODE,
                    AnalyticalRole.UNIT_OF_MEASURE,
                ):
                    resolved_role = (
                        "IDENTIFIER" if entry.analytical_role == AnalyticalRole.KEY else "DIMENSION"
                    )
                elif entry.analytical_role == AnalyticalRole.MEASURE:
                    resolved_role = "MEASURE"
                mappings.append(
                    FieldMappingItem(
                        required_business_field=concept,
                        role=resolved_role,
                        actual_source_field=entry.field_name,
                        source_cds=basic_view.cds_name,
                        data_type=entry.data_type,
                        mapping_type=mtype,
                        aggregation_behavior=entry.aggregation_behavior,
                        currency_reference=entry.currency_reference,
                        quantity_reference=entry.quantity_reference,
                        verification_status="SAP_VERIFIED" if entry.source_verified else "DDL_PARSED",
                        resolution=f"Mapped to {basic_view.cds_name}.{entry.field_name}.",
                        confidence=conf,
                    )
                )
            else:
                # Check if an association exposes a related master-data/header/dimension entity
                assoc_match = next(
                    (a for a in basic_view.associations if cls._normalize(concept) in cls._normalize(a.name)),
                    None,
                )
                header_assoc = next(
                    (
                        a
                        for a in basic_view.associations
                        if a.name.lower() in ("_purchaseorder", "_salesdocument", "_billingdocument", "_supplier", "_customer")
                        and cls._normalize(concept) in (
                            "purchasingorganization", "purchasinggroup", "supplier", "vendor",
                            "companycode", "salesorganization", "customer", "soldtoparty", "billingdate",
                        )
                    ),
                    None,
                )
                best_effort = "wherever supported" in (req.business_objective or "").lower()
                if assoc_match:
                    mappings.append(
                        FieldMappingItem(
                            required_business_field=concept,
                            role=role,
                            actual_source_field=assoc_match.name,
                            source_cds=assoc_match.target_entity,
                            mapping_type=MappingType.ASSOCIATION,
                            verification_status="ASSOCIATION_CANDIDATE",
                            resolution=f"Available via association {assoc_match.name} -> {assoc_match.target_entity} (verify target fields on demand).",
                            confidence=0.7,
                        )
                    )
                elif best_effort:
                    hint_msg = (
                        f"'{concept}' is not a direct column of {basic_view.cds_name}; verify header association "
                        f"{header_assoc.name} -> {header_assoc.target_entity} on demand."
                        if header_assoc
                        else f"'{concept}' is not supported by {basic_view.cds_name} source metadata (omitted under best-effort constraint)."
                    )
                    warnings.append(hint_msg)
                    mappings.append(
                        FieldMappingItem(
                            required_business_field=concept,
                            role=role,
                            mapping_type=MappingType.ADDITIONAL_SOURCE_REQUIRED if header_assoc else MappingType.UNRESOLVED,
                            source_cds=header_assoc.target_entity if header_assoc else None,
                            verification_status="NOT_IN_SOURCE_BEST_EFFORT",
                            missing_dependency=hint_msg,
                            resolution=hint_msg,
                            confidence=0.0,
                        )
                    )
                else:
                    unresolved.append(concept)
                    mappings.append(
                        FieldMappingItem(
                            required_business_field=concept,
                            role=role,
                            mapping_type=MappingType.UNRESOLVED,
                            verification_status="UNRESOLVED",
                            missing_dependency=f"No verified field in {basic_view.cds_name} matches '{concept}'",
                            resolution="Map to an existing field, add a verified additional source view, or remove from requirement.",
                            confidence=0.0,
                        )
                    )

        # Check currency conversion date prerequisite
        if req.currency_conversion_required:
            has_date = any(
                FieldSemanticClass.DATE in e.semantic_classes or e.data_type == "DATS"
                for e in symbol_table.entries.values()
            )
            if not has_date:
                warnings.append(
                    "Currency conversion requested, but no DATS / date field was detected in Basic View for exchange_rate_date."
                )

        # Determine grain and architecture recommendation
        key_names = [e.field_name for e in symbol_table.entries.values() if e.is_key]
        detected_grain = (
            f"{basic_view.cds_name} key grain ({', '.join(key_names)})"
            if key_names
            else f"{basic_view.cds_name} unkeyed grain (verify uniqueness in SAP)"
        )

        if unresolved:
            arch = "BLOCKED"
            blockers.append(
                f"Unresolved mandatory business concepts: {', '.join(unresolved)}."
            )
        elif additional_sources:
            arch = "COMPOSITE_HELPER_NEEDED"
        elif any(m.mapping_type == MappingType.ASSOCIATION for m in mappings):
            arch = "CUBE_WITH_ASSOCIATIONS"
        else:
            arch = "DIRECT_CUBE"

        return GapAnalysisResult(
            basic_view_name=basic_view.cds_name,
            can_generate_from_basic_view_alone=(len(unresolved) == 0 and len(additional_sources) == 0),
            recommended_architecture=arch,
            detected_grain=detected_grain,
            mappings=mappings,
            unresolved_mandatory_fields=unresolved,
            additional_sources_needed=additional_sources,
            deferred_consumption_kpis=list(dict.fromkeys(deferred_kpis)),
            selected_field_ddic_warnings=selected_ddic_warnings,
            unrelated_source_ddic_warnings=unrelated_ddic_warnings,
            blockers=blockers,
            warnings=warnings,
        )
