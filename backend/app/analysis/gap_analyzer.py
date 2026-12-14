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
        "distinct",
        "count",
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
        "salesorganizationname": ("salesorganizationname", "vtext", "salesorgname"),
        "salesorganizationdescription": ("salesorganizationdescription", "vtext", "salesorgname"),
        "distributionchannel": ("distributionchannel", "vtweg"),
        "division": ("division", "spart"),
        "organizationdivision": ("organizationdivision", "spart"),
        "soldtoparty": ("soldtoparty", "kunag"),
        "soldtopartyname": ("soldtopartyname", "name1", "customername"),
        "payerparty": ("payerparty", "kunrg"),
        "materialname": ("materialname", "maktx", "productname"),
        "itemnetamount": ("itemnetamount", "netwr"),
    }

    @staticmethod
    def _normalize(name: str) -> str:
        return re.sub(r"[^a-z0-9]", "", name.lower())

    @staticmethod
    def verify_selected_fields_against_index(
        selected_pairs: list[tuple[str, str]],
        tables: list[Any],
    ) -> dict[str, Any]:
        """Exact-name verification of selected (table_name, field_name) pairs against retrieved metadata."""
        field_index = {
            str(getattr(t, "table_name", "")).upper(): {
                str(getattr(f, "field_name", "")).upper(): f
                for f in getattr(t, "fields", [])
            }
            for t in tables
        }
        verified: list[dict[str, str]] = []
        rejected: list[dict[str, str]] = []
        for tbl, fld in selected_pairs:
            t_up = str(tbl).strip().upper()
            f_up = str(fld).strip().upper()
            if t_up not in field_index:
                rejected.append({"table": t_up, "field": f_up, "reason": "TABLE_NOT_IN_RETRIEVED_METADATA"})
            elif f_up not in field_index[t_up]:
                rejected.append({"table": t_up, "field": f_up, "reason": "FIELD_NOT_IN_TABLE_METADATA"})
            else:
                verified.append({"table": t_up, "field": f_up})
        return {"verified": verified, "rejected": rejected, "passed": len(rejected) == 0}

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
            for cand_norm in cls._candidate_normalized_names(concept):
                if cand_norm in norm_to_entry:
                    entry = norm_to_entry[cand_norm]
                    mtype = (
                        MappingType.DIRECT
                        if entry.field_name.lower() == concept.lower()
                        else MappingType.ALIAS_MAPPING
                    )
                    conf = 1.0 if cand_norm == norm else 0.92
                    return entry.field_name, mtype, conf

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

        total_req = len(mappings)
        verified_cnt = sum(
            1 for m in mappings
            if m.mapping_type in (MappingType.DIRECT, MappingType.ALIAS_MAPPING, MappingType.ASSOCIATION)
        )
        derived_cnt = sum(1 for m in mappings if m.mapping_type == MappingType.DERIVED)
        cond_cnt = sum(1 for m in mappings if m.mapping_type in (MappingType.ASSOCIATION, MappingType.ADDITIONAL_SOURCE_REQUIRED))
        unres_cnt = len(unresolved)

        dim_items = [m for m in mappings if m.role in ("DIMENSION", "IDENTIFIER")]
        meas_items = [m for m in mappings if m.role in ("MEASURE", "CALCULATED_MEASURE", "KPI")]
        field_cov = round((verified_cnt + derived_cnt) / total_req, 3) if total_req else 1.0
        dim_cov = round(sum(1 for m in dim_items if m.mapping_type != MappingType.UNRESOLVED) / len(dim_items), 3) if dim_items else 1.0
        kpi_cov = round(sum(1 for m in meas_items if m.mapping_type != MappingType.UNRESOLVED) / len(meas_items), 3) if meas_items else 1.0

        return GapAnalysisResult(
            basic_view_name=basic_view.cds_name,
            selected_release=req.selected_release,
            can_generate_from_basic_view_alone=(len(unresolved) == 0 and len(additional_sources) == 0),
            recommended_architecture=arch,
            detected_grain=detected_grain,
            mappings=mappings,
            unresolved_mandatory_fields=unresolved,
            additional_sources_needed=additional_sources,
            deferred_consumption_kpis=list(dict.fromkeys(deferred_kpis)),
            selected_field_ddic_warnings=selected_ddic_warnings,
            unrelated_source_ddic_warnings=unrelated_ddic_warnings,
            total_required_fields=total_req,
            verified_mapped_fields=verified_cnt,
            derived_fields_count=derived_cnt,
            conditional_mappings_count=cond_cnt,
            unresolved_fields_count=unres_cnt,
            field_coverage=field_cov,
            kpi_coverage=kpi_cov,
            dimension_coverage=dim_cov,
            blockers=blockers,
            warnings=warnings,
        )

    @classmethod
    def analyze_multi_table(
        cls,
        table_records: list[Any],
        selected_tables: list[str],
        req: StructuredRequirement,
        release: str = "2023",
    ) -> GapAnalysisResult:
        """Map business fields, KPIs, and technical dependencies across multiple verified SAP tables."""
        selected_set = {t.upper() for t in selected_tables}
        active_tables = [r for r in table_records if r.table_name.upper() in selected_set]
        if not active_tables:
            active_tables = list(table_records)

        # Build prioritized lookup index over all active tables
        table_priority = {t.upper(): idx for idx, t in enumerate(selected_tables)}
        candidates: list[tuple[int, Any, Any]] = []
        for rec in active_tables:
            prio = table_priority.get(rec.table_name.upper(), 999)
            for f in rec.fields:
                candidates.append((prio, rec, f))

        synonym_map: dict[str, tuple[str, ...]] = {
            "netrevenue": ("netwr", "netamount", "dmbtr", "wrbtr"),
            "totalnetrevenue": ("netwr", "netamount", "dmbtr", "wrbtr"),
            "netamount": ("netwr", "dmbtr", "wrbtr", "netamount"),
            "netsalesamount": ("netwr", "netamount", "wrbtr"),
            "revenue": ("netwr", "netamount", "dmbtr", "wrbtr"),
            "cost": ("wavwr", "costamount", "stprs", "verpr"),
            "billedquantity": ("fkimg", "billingquantity", "menge"),
            "totalbilledquantity": ("fkimg", "billingquantity", "menge"),
            "billingquantity": ("fkimg", "billingquantity", "menge"),
            "billingquantityunit": ("vrkme", "meins"),
            "transactioncurrency": ("waerk", "waers"),
            "orderquantity": ("menge", "kwmeng", "orderquantity"),
            "stockquantity": ("labst", "insme", "speme", "stockquantity"),
            "quantity": ("fkimg", "kwmeng", "menge", "labst", "quantity"),
            "purchaseordervalue": ("netwr", "netamount", "effwr"),
            "openamount": ("wrbtr", "dmbtr", "openamount"),
            "customer": ("kunnr", "kunag", "customer", "soldtoparty", "customerid"),
            "customerid": ("kunnr", "kunag"),
            "customername": ("name1", "customername"),
            "supplier": ("lifnr", "supplier", "vendor"),
            "material": ("matnr", "material", "product", "productid"),
            "product": ("matnr", "product", "material", "productid"),
            "productid": ("matnr",),
            "productdescription": ("maktx", "productdescription"),
            "plant": ("werks", "plant"),
            "storagelocation": ("lgort", "storagelocation"),
            "companycode": ("bukrs", "companycode"),
            "salesorganization": ("vkorg", "salesorganization"),
            "salesorganizationdescription": ("vtext", "salesorgdescription"),
            "salesorganizationname": ("vtext", "salesorgdescription", "salesorganizationdescription"),
            "distributionchannel": ("vtweg", "distributionchannel"),
            "division": ("spart", "division"),
            "organizationdivision": ("spart", "division"),
            "soldtoparty": ("kunag", "soldtoparty"),
            "soldtopartyname": ("name1", "customername"),
            "payerparty": ("kunrg", "payerparty"),
            "materialname": ("maktx", "productdescription"),
            "materialdescription": ("maktx", "productdescription", "materialdescription"),
            "itemnetamount": ("netwr", "netamount"),
            "purchasingorganization": ("ekorg", "purchasingorganization"),
            "billingdocument": ("vbeln",),
            "billingdocumentitem": ("posnr",),
            "billingdate": ("fkdat", "billingdate"),
            "billingdocumentdate": ("fkdat", "billingdate", "billingdocumentdate"),
            "postingdate": ("budat", "postingdate"),
            "duedate": ("netdt", "zfbdt", "duedate"),
            "clearingdate": ("augdt", "clearingdate"),
            "baseunit": ("vrkme", "meins", "unit"),
            "totalcancelledflag": ("fksto", "abgru", "loekz", "billingdocumentiscancelled", "iscancelled"),
            "cancelledflag": ("fksto", "abgru", "loekz", "billingdocumentiscancelled", "iscancelled"),
            "iscancelled": ("fksto", "abgru", "loekz", "billingdocumentiscancelled", "iscancelled"),
        }

        _qualified_suffixes = (
            "item", "description", "desc", "name", "text", "date", "year", "month",
            "count", "pct", "percentage", "price", "value", "amount", "quantity", "qty",
            "revenue", "cost", "flag",
        )

        def _match_field(concept: str, expected_role: str = "") -> tuple[Any, Any, MappingType, float, list[str]]:
            cn = cls._normalize(concept)
            c_tokens = set(re.findall(r"[a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", concept).lower()))
            alts: list[str] = []
            exact_hits: list[tuple[int, Any, Any]] = []
            exact_desc_hits: list[tuple[int, Any, Any]] = []
            syn_hits: list[tuple[int, Any, Any]] = []
            desc_hits: list[tuple[int, Any, Any]] = []
            syns = synonym_map.get(cn, ())
            numeric_types = ("CURR", "QUAN", "DEC", "FLTP", "DECFLOAT34", "INT4", "INT8")

            for prio, rec, f in candidates:
                fn = cls._normalize(f.field_name)
                dn = cls._normalize(f.description)
                de = cls._normalize(f.data_element)
                d_tokens = set(re.findall(r"[a-z0-9]+", (f.description or "").lower()))
                is_numeric_meas = (
                    f.abap_data_type in numeric_types or f.abap_data_type == "UNKNOWN"
                ) and not f.is_key
                if fn == cn:
                    exact_hits.append((prio, rec, f))
                elif dn == cn and (expected_role != "MEASURE" or is_numeric_meas):
                    exact_desc_hits.append((prio, rec, f))
                elif (fn in syns or de == cn) and (expected_role != "MEASURE" or is_numeric_meas):
                    syn_hits.append((prio, rec, f))
                elif expected_role == "MEASURE":
                    if is_numeric_meas and (
                        (len(cn) >= 4 and dn and (cn in dn or dn in cn))
                        or (d_tokens and d_tokens.issubset(c_tokens))
                    ):
                        desc_hits.append((prio, rec, f))
                elif len(cn) >= 4 and dn and (
                    cn in dn or (dn in cn and not cn.endswith(_qualified_suffixes))
                ):
                    desc_hits.append((prio, rec, f))

            ordered_hits = (
                sorted(exact_hits, key=lambda x: x[0])
                or sorted(exact_desc_hits, key=lambda x: x[0])
                or sorted(syn_hits, key=lambda x: x[0])
                or sorted(desc_hits, key=lambda x: x[0])
            )
            if not ordered_hits:
                return None, None, MappingType.UNRESOLVED, 0.0, []
            best_prio, best_rec, best_f = ordered_hits[0]
            for _, r, f in ordered_hits[1:5]:
                alts.append(f"{r.table_name}.{f.field_name} ({f.abap_data_type})")
            if exact_hits:
                mtype, conf = MappingType.DIRECT, 1.0
            elif exact_desc_hits or desc_hits:
                mtype, conf = MappingType.ALIAS_MAPPING, 0.92
            else:
                mtype, conf = MappingType.ALIAS_MAPPING, 0.88
            return best_rec, best_f, mtype, conf, alts

        mappings: list[FieldMappingItem] = []
        unresolved: list[str] = []
        deferred_kpis: list[str] = list(req.kpis)
        warnings: list[str] = []
        blockers: list[str] = []
        mapped_tech_deps: set[tuple[str, str]] = set()
        mapped_phys: dict[tuple[str, str], str] = {}

        # Deduplicate concepts prioritizing KPI > CALCULATED_MEASURE > MEASURE > DIMENSION > required_fields
        concept_role_by_norm: dict[str, tuple[str, str]] = {}
        for k in req.kpis:
            concept_role_by_norm[cls._normalize(k)] = (k, "KPI")
        for c in req.calculated_measures:
            cn_k = cls._normalize(c)
            if cn_k not in concept_role_by_norm:
                r_c = "KPI" if any(k in cn_k for k in cls._POST_AGGREGATION_KPIS) else "CALCULATED_MEASURE"
                concept_role_by_norm[cn_k] = (c, r_c)
        for m in req.measures:
            cn_m = cls._normalize(m)
            if cn_m not in concept_role_by_norm:
                if any(k in cn_m for k in cls._POST_AGGREGATION_KPIS):
                    r_m = "KPI"
                elif any(tok in cn_m for tok in ("currentyear", "previousyear", "prioryear", "ytd")):
                    r_m = "CALCULATED_MEASURE"
                else:
                    r_m = "MEASURE"
                concept_role_by_norm[cn_m] = (m, r_m)
        for d in list(req.dimensions) + list(req.identifiers) + list(req.date_fields):
            cn_d = cls._normalize(d)
            if cn_d not in concept_role_by_norm:
                concept_role_by_norm[cn_d] = (d, "DIMENSION")
        for rf in req.required_fields:
            cn_r = cls._normalize(rf)
            if cn_r not in concept_role_by_norm:
                role_rf = "KPI" if any(k in cn_r for k in cls._POST_AGGREGATION_KPIS) else "REQUIRED_FIELD"
                concept_role_by_norm[cn_r] = (rf, role_rf)

        ordered_concepts: list[tuple[str, str]] = list(concept_role_by_norm.values())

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
                        resolution="Post-aggregation KPI computed in Consumption Analytical Query over Cube base measures.",
                        confidence=0.95,
                    )
                )
                continue

            if role == "CALCULATED_MEASURE" or any(tok in cls._normalize(concept) for tok in ("currentyear", "previousyear", "prioryear", "ytd")):
                cn = cls._normalize(concept)
                if any(tok in cn for tok in ("currentyear", "previousyear", "prioryear", "ytd")):
                    b_rec, b_fld, _, _, _ = _match_field("NetRevenue")
                    d_rec, d_fld, _, _, _ = _match_field("BillingDate")
                    if b_rec and b_fld:
                        param_ref = "$parameters.P_PreviousYear" if any(t in cn for t in ("previousyear", "prioryear")) else "$parameters.P_CurrentYear"
                        d_name = d_fld.field_name if d_fld else "FKDAT"
                        mappings.append(
                            FieldMappingItem(
                                required_business_field=concept,
                                role="CALCULATED_MEASURE",
                                actual_source_field=b_fld.field_name,
                                source_table=b_rec.table_name,
                                data_type=b_fld.abap_data_type or "CURR",
                                currency_reference=b_fld.currency_ref_field,
                                mapping_type=MappingType.DERIVED,
                                aggregation_behavior=AggregationBehavior.ADDITIVE,
                                verification_status="DERIVED_RESTRICTED_MEASURE",
                                required_transformation=f"case when substring( cast( {d_name} as abap.char(8) ), 1, 4 ) = {param_ref} then {b_fld.field_name} else cast( 0 as abap.curr(15,2) ) end",
                                resolution=f"Period-restricted measure derived in Cube from {b_rec.table_name}.{b_fld.field_name} and {param_ref}.",
                                confidence=0.92,
                            )
                        )
                        continue
                if cn in ("agingbucket", "daysoverdue"):
                    rec, fld, _, _, _ = _match_field("DueDate")
                    if rec and fld and (fld.field_name.upper() in ("NETDT", "FAEDT") or "due" in (fld.description or "").lower()):
                        mapped_tech_deps.add((rec.table_name, fld.field_name))
                        if cn == "daysoverdue":
                            expr_t = f"dats_days_between( {fld.field_name}, $parameters.P_KeyDate )"
                            dt_t = "INT4"
                            res_t = f"Derived days overdue from {rec.table_name}.{fld.field_name}."
                        else:
                            expr_t = (
                                f"case when dats_days_between( {fld.field_name}, $parameters.P_KeyDate ) <= 0 then 'Current' "
                                f"when dats_days_between( {fld.field_name}, $parameters.P_KeyDate ) <= 30 then '1-30 Days' "
                                f"when dats_days_between( {fld.field_name}, $parameters.P_KeyDate ) <= 60 then '31-60 Days' "
                                f"when dats_days_between( {fld.field_name}, $parameters.P_KeyDate ) <= 90 then '61-90 Days' "
                                f"else '90+ Days' end"
                            )
                            dt_t = "CHAR"
                            res_t = f"Derived approved AgingBucket intervals from {rec.table_name}.{fld.field_name}."
                        mappings.append(
                            FieldMappingItem(
                                required_business_field=concept,
                                role="CALCULATED_MEASURE",
                                actual_source_field=fld.field_name,
                                source_table=rec.table_name,
                                data_type=dt_t,
                                mapping_type=MappingType.DERIVED,
                                verification_status="DERIVED_FROM_VERIFIED_DATE",
                                required_transformation=expr_t,
                                resolution=res_t,
                                confidence=0.92,
                            )
                        )
                        continue
                    b_rec, b_fld, _, _, _ = _match_field("BaselineDate")
                    pt_rec, pt_fld, _, _, _ = _match_field("PaymentTermsDays")
                    if b_rec and b_fld and pt_rec and pt_fld:
                        mapped_tech_deps.add((b_rec.table_name, b_fld.field_name))
                        mapped_tech_deps.add((pt_rec.table_name, pt_fld.field_name))
                        due_deriv = f"dats_add_days( {b_fld.field_name}, cast( {pt_fld.field_name} as abap.int4 ), 'FAIL' )"
                        expr_t = (
                            f"dats_days_between( {due_deriv}, $parameters.P_KeyDate )"
                            if cn == "daysoverdue"
                            else f"case when dats_days_between( {due_deriv}, $parameters.P_KeyDate ) <= 0 then 'Current' "
                                 f"when dats_days_between( {due_deriv}, $parameters.P_KeyDate ) <= 30 then '1-30 Days' "
                                 f"when dats_days_between( {due_deriv}, $parameters.P_KeyDate ) <= 60 then '31-60 Days' "
                                 f"when dats_days_between( {due_deriv}, $parameters.P_KeyDate ) <= 90 then '61-90 Days' else '90+ Days' end"
                        )
                        mappings.append(
                            FieldMappingItem(
                                required_business_field=concept,
                                role="CALCULATED_MEASURE",
                                actual_source_field=b_fld.field_name,
                                source_table=b_rec.table_name,
                                data_type="INT4" if cn == "daysoverdue" else "CHAR",
                                mapping_type=MappingType.DERIVED,
                                verification_status="DERIVED_FROM_PAYMENT_TERMS",
                                required_transformation=expr_t,
                                resolution=f"Derived due date from {b_fld.field_name} + {pt_fld.field_name}.",
                                confidence=0.88,
                            )
                        )
                        continue
                if cn == "revenuevariance":
                    a_rec, a_fld, _, _, _ = _match_field("ActualRevenue", expected_role="MEASURE")
                    t_rec, t_fld, _, _, _ = _match_field("TargetRevenue", expected_role="MEASURE")
                    if a_rec and a_fld and t_rec and t_fld:
                        if a_fld.currency_ref_field:
                            mapped_tech_deps.add((a_rec.table_name, a_fld.currency_ref_field))
                        mappings.append(
                            FieldMappingItem(
                                required_business_field=concept,
                                role="CALCULATED_MEASURE",
                                actual_source_field=a_fld.field_name,
                                source_table=a_rec.table_name,
                                data_type=a_fld.abap_data_type or "CURR",
                                currency_reference=a_fld.currency_ref_field,
                                mapping_type=MappingType.DERIVED,
                                aggregation_behavior=AggregationBehavior.ADDITIVE,
                                verification_status="VERIFIED_FORMULA_INPUTS",
                                required_transformation=f"{a_fld.field_name} - {t_fld.field_name}",
                                resolution=f"Derived RevenueVariance in Cube as ({a_fld.field_name} - {t_fld.field_name}).",
                                confidence=0.95,
                            )
                        )
                        continue
                if cn == "openamount":
                    rec, fld, _, _, _ = _match_field("OpenAmount", expected_role="MEASURE")
                    if rec and fld:
                        if fld.currency_ref_field:
                            mapped_tech_deps.add((rec.table_name, fld.currency_ref_field))
                        if fld.quantity_ref_field:
                            mapped_tech_deps.add((rec.table_name, fld.quantity_ref_field))
                        for pk in rec.primary_keys:
                            if pk not in ("MANDT", "CLIENT"):
                                mapped_tech_deps.add((rec.table_name, pk))
                        mapped_phys[(rec.table_name, fld.field_name)] = concept
                        mappings.append(
                            FieldMappingItem(
                                required_business_field=concept,
                                role="MEASURE",
                                actual_source_field=fld.field_name,
                                source_table=rec.table_name,
                                field_description=fld.description,
                                data_type=fld.abap_data_type,
                                length=fld.length,
                                decimal_precision=fld.decimal_precision,
                                mapping_type=MappingType.DIRECT,
                                aggregation_behavior=AggregationBehavior.ADDITIVE,
                                currency_reference=fld.currency_ref_field,
                                verification_status="SAP_VERIFIED",
                                resolution=f"Mapped OpenAmount to {rec.table_name}.{fld.field_name}.",
                                confidence=0.92,
                            )
                        )
                        continue

            if cls._normalize(concept) == "customeropenamount" and "openamount" in concept_role_by_norm:
                continue
            cn_norm = cls._normalize(concept)
            if cn_norm == "displaycurrency":
                any_cuky = next((f for _, _, f in candidates if f.abap_data_type == "CUKY"), None)
                if req.currency_conversion_required or any_cuky is not None:
                    mappings.append(
                        FieldMappingItem(
                            required_business_field=concept,
                            role="CURRENCY_CODE",
                            actual_source_field=None,
                            source_table=None,
                            data_type="CUKY",
                            mapping_type=MappingType.DERIVED,
                            aggregation_behavior=AggregationBehavior.NONE,
                            verification_status="DERIVED_FROM_PARAMETER",
                            required_transformation="$parameters.P_DisplayCurrency",
                            resolution="Derived display currency parameter ($parameters.P_DisplayCurrency) in Analytical Cube.",
                            confidence=0.95,
                        )
                    )
                    continue
            if cn_norm.endswith("indisplaycurrency") or ("indisplaycurrency" in cn_norm):
                base_concept = re.sub(r"InDisplayCurrency$", "", concept, flags=re.IGNORECASE).strip() or "NetRevenue"
                b_rec, b_fld, _, _, _ = _match_field(base_concept, expected_role="MEASURE")
                if not b_rec:
                    curr_cands = [(r, f) for _, r, f in candidates if f.abap_data_type == "CURR" and not f.is_key]
                    if curr_cands:
                        b_rec, b_fld = curr_cands[0]
                if b_rec and b_fld:
                    mapped_tech_deps.add((b_rec.table_name, b_fld.field_name))
                    if b_fld.currency_ref_field:
                        mapped_tech_deps.add((b_rec.table_name, b_fld.currency_ref_field))
                    mappings.append(
                        FieldMappingItem(
                            required_business_field=concept,
                            role="CALCULATED_MEASURE",
                            actual_source_field=None,
                            source_table=b_rec.table_name,
                            data_type="CURR",
                            currency_reference="DisplayCurrency",
                            mapping_type=MappingType.DERIVED,
                            aggregation_behavior=AggregationBehavior.ADDITIVE,
                            verification_status="DERIVED_CURRENCY_CONVERSION",
                            required_transformation=f"currency_conversion( amount => {b_fld.field_name}, source_currency => {b_fld.currency_ref_field or 'WAERK'}, target_currency => $parameters.P_DisplayCurrency )",
                            resolution=f"Derived display currency conversion in Cube from {b_rec.table_name}.{b_fld.field_name}.",
                            confidence=0.94,
                        )
                    )
                    continue
            rec, fld, mtype, conf, alts = _match_field(concept, expected_role=role)
            if not rec and cls._normalize(concept) in ("calendaryear", "calendarmonth"):
                d_rec, d_fld, _, _, _ = _match_field("BillingDate")
                if not d_rec:
                    d_rec, d_fld, _, _, _ = _match_field("PostingDate")
                if not d_rec:
                    date_cands = [(r, f) for _, r, f in candidates if f.abap_data_type == "DATS"]
                    if date_cands:
                        d_rec, d_fld = date_cands[0]
                if d_rec and d_fld:
                    is_yr = cls._normalize(concept) == "calendaryear"
                    mappings.append(
                        FieldMappingItem(
                            required_business_field=concept,
                            role="DIMENSION",
                            actual_source_field=d_fld.field_name,
                            source_table=d_rec.table_name,
                            data_type="NUMC",
                            mapping_type=MappingType.DERIVED,
                            verification_status="DERIVED_FROM_VERIFIED_DATE",
                            required_transformation=(
                                f"substring( cast( {d_fld.field_name} as abap.char(8) ), 1, 4 )"
                                if is_yr
                                else f"substring( cast( {d_fld.field_name} as abap.char(8) ), 5, 2 )"
                            ),
                            resolution=f"Derived {concept} from {d_rec.table_name}.{d_fld.field_name}.",
                            confidence=0.9,
                        )
                    )
                    continue
            if rec and fld:
                phys_key = (rec.table_name, fld.field_name)
                if role == "REQUIRED_FIELD" and phys_key in mapped_phys:
                    # Physical column already mapped via approved business dimension/measure
                    continue
                if role == "REQUIRED_FIELD" and fld.abap_data_type in ("CUKY", "UNIT"):
                    # Keep canonical DDIC CUKY/UNIT technical field name (e.g. WAERK, VRKME) so semantics references match
                    mapped_tech_deps.add(phys_key)
                    continue
                eff_role = "DIMENSION" if role == "REQUIRED_FIELD" else role
                if fld.abap_data_type in ("CURR", "QUAN") and not fld.is_key and eff_role == "DIMENSION":
                    eff_role = "MEASURE"
                mapped_phys[phys_key] = concept
                agg = AggregationBehavior.ADDITIVE if fld.abap_data_type in ("CURR", "QUAN") and not fld.is_key else AggregationBehavior.NONE
                fclass = "KEY" if fld.is_key else ("MONETARY_AMOUNT" if fld.abap_data_type == "CURR" else ("QUANTITY" if fld.abap_data_type == "QUAN" else "DIMENSION"))
                mappings.append(
                    FieldMappingItem(
                        required_business_field=concept,
                        role="IDENTIFIER" if fld.is_key else eff_role,
                        actual_source_field=fld.field_name,
                        source_table=rec.table_name,
                        field_description=fld.description,
                        data_type=fld.abap_data_type,
                        length=fld.length,
                        decimal_precision=fld.decimal_precision,
                        is_key=fld.is_key,
                        field_classification=fclass,
                        mapping_type=mtype,
                        aggregation_behavior=agg,
                        currency_reference=fld.currency_ref_field,
                        quantity_reference=fld.quantity_ref_field,
                        verification_status=fld.provenance.value,
                        alternative_candidates=alts,
                        mapping_evidence=[f"Matched {rec.table_name}.{fld.field_name} ({fld.abap_data_type}, {fld.provenance.value})"],
                        resolution=f"Mapped to {rec.table_name}.{fld.field_name}.",
                        confidence=conf,
                    )
                )
                # Auto-include technical dependencies (currency/unit/keys)
                if fld.currency_ref_field:
                    mapped_tech_deps.add((rec.table_name, fld.currency_ref_field))
                if fld.quantity_ref_field:
                    mapped_tech_deps.add((rec.table_name, fld.quantity_ref_field))
                for pk in rec.primary_keys:
                    if pk not in ("MANDT", "CLIENT"):
                        mapped_tech_deps.add((rec.table_name, pk))
            else:
                unresolved.append(concept)
                mappings.append(
                    FieldMappingItem(
                        required_business_field=concept,
                        role=role,
                        mapping_type=MappingType.UNRESOLVED,
                        verification_status="UNRESOLVED",
                        missing_dependency=f"No verified field across selected tables ({', '.join(selected_tables)}) matches '{concept}'.",
                        resolution="Provide an additional SAP table containing this field or refine requirement.",
                        confidence=0.0,
                    )
                )

        # Ensure currency/unit/key/date calculation dependencies appear cleanly in DIRECT mappings if not already mapped directly
        already_mapped = {
            (m.source_table, m.actual_source_field)
            for m in mappings
            if m.source_table and m.actual_source_field and m.mapping_type != MappingType.DERIVED
        }
        for tbl_name, fld_name in sorted(mapped_tech_deps):
            if (tbl_name, fld_name) in already_mapped:
                continue
            rec_obj = next((r for r in active_tables if r.table_name == tbl_name), None)
            fld_obj = next((f for f in (rec_obj.fields if rec_obj else []) if f.field_name == fld_name), None)
            if rec_obj and fld_obj:
                if fld_obj.is_key:
                    role_dep = "IDENTIFIER"
                    req_bf = fld_obj.field_name
                elif fld_obj.abap_data_type == "CUKY":
                    role_dep = "CURRENCY_CODE"
                    req_bf = fld_obj.field_name
                elif fld_obj.abap_data_type == "UNIT":
                    role_dep = "UNIT_OF_MEASURE"
                    req_bf = fld_obj.field_name
                elif fld_obj.abap_data_type == "DATS":
                    role_dep = "DIMENSION"
                    req_bf = "DueDate" if fld_obj.field_name.upper() in ("NETDT", "FAEDT") else ("BaselineDate" if fld_obj.field_name.upper() == "ZFBDT" else fld_obj.field_name)
                else:
                    role_dep = "TECHNICAL_DEP"
                    req_bf = fld_obj.field_name
                mappings.append(
                    FieldMappingItem(
                        required_business_field=req_bf,
                        role=role_dep,
                        actual_source_field=fld_obj.field_name,
                        source_table=rec_obj.table_name,
                        field_description=fld_obj.description,
                        data_type=fld_obj.abap_data_type,
                        length=fld_obj.length,
                        decimal_precision=fld_obj.decimal_precision,
                        is_key=fld_obj.is_key,
                        field_classification="DIMENSION" if role_dep == "DIMENSION" else role_dep,
                        mapping_type=MappingType.DIRECT,
                        aggregation_behavior=AggregationBehavior.NONE,
                        verification_status=fld_obj.provenance.value,
                        mapping_evidence=[f"Auto-included technical dependency for {rec_obj.table_name}"],
                        resolution=f"Required technical dependency from {rec_obj.table_name}.{fld_obj.field_name}.",
                        confidence=1.0,
                    )
                )

        total_req = len(mappings)
        verified_cnt = sum(1 for m in mappings if m.mapping_type in (MappingType.DIRECT, MappingType.ALIAS_MAPPING))
        derived_cnt = sum(1 for m in mappings if m.mapping_type == MappingType.DERIVED)
        unres_cnt = len(unresolved)
        dim_items = [m for m in mappings if m.role in ("DIMENSION", "IDENTIFIER")]
        meas_items = [m for m in mappings if m.role in ("MEASURE", "CALCULATED_MEASURE", "KPI")]
        field_cov = round((verified_cnt + derived_cnt) / total_req, 3) if total_req else 1.0
        dim_cov = round(sum(1 for m in dim_items if m.mapping_type != MappingType.UNRESOLVED) / len(dim_items), 3) if dim_items else 1.0
        kpi_cov = round(sum(1 for m in meas_items if m.mapping_type != MappingType.UNRESOLVED) / len(meas_items), 3) if meas_items else 1.0

        if unresolved:
            arch = "BLOCKED"
            blockers.append(f"Unresolved mandatory business concepts: {', '.join(unresolved)}.")
        else:
            arch = "MULTI_LAYER_FROM_TABLES"

        grain_parts = [f"{r.table_name}({', '.join(r.primary_keys)})" for r in active_tables if r.primary_keys]
        return GapAnalysisResult(
            basic_view_name=active_tables[0].table_name if active_tables else "MULTI_TABLE",
            selected_release=release,
            can_generate_from_basic_view_alone=(len(active_tables) == 1 and not unresolved),
            recommended_architecture=arch,
            detected_grain="; ".join(grain_parts) if grain_parts else "Multi-table grain",
            mappings=mappings,
            unresolved_mandatory_fields=unresolved,
            additional_sources_needed=[],
            deferred_consumption_kpis=list(dict.fromkeys(deferred_kpis)),
            total_required_fields=total_req,
            verified_mapped_fields=verified_cnt,
            derived_fields_count=derived_cnt,
            conditional_mappings_count=0,
            unresolved_fields_count=unres_cnt,
            field_coverage=field_cov,
            kpi_coverage=kpi_cov,
            dimension_coverage=dim_cov,
            blockers=blockers,
            warnings=warnings,
        )

