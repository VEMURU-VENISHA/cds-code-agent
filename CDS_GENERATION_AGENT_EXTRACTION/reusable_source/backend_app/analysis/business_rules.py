"""Structured Business Rule Extraction & Independent Parsed Coverage Verification (Phase 3.3 Section 7)."""

from __future__ import annotations

import re
from typing import Any

from app.models.contracts import ActualCDSOutputSchema, RuleImplementationSpec


class BusinessRuleExtractor:
    """Extracts mandatory executable business rules and verifies actual parsed CDS/DCL schemas."""

    @staticmethod
    def extract_rules(
        *,
        req: Any,
        arch_plan: Any,
        table_records: list[Any],
    ) -> list[RuleImplementationSpec]:
        rules: list[RuleImplementationSpec] = []
        req_low = (getattr(req, "business_objective", "") or "").lower()
        objs = getattr(arch_plan, "objects", []) or []
        by_tbl = {str(getattr(r, "table_name", "")).upper(): r for r in table_records}

        # 1. Cancellation exclusion (e.g. FKSTO <> 'X' on VBRK, LOEKZ <> 'X' on EKPO)
        has_cancel_req = "cancel" in req_low or any("cancel" in s.lower() for s in (getattr(req, "exclusion_conditions", []) or []))
        if has_cancel_req:
            for obj in objs:
                if obj.cds_layer.upper() == "BASIC" and obj.filters:
                    for flt in obj.filters:
                        fld = flt.split()[0].strip().upper()
                        rules.append(
                            RuleImplementationSpec(
                                rule_id=f"RULE_CANCEL_{obj.object_name}_{fld}",
                                business_meaning=f"Exclude cancelled/deleted documents via {flt}",
                                rule_category="CANCELLATION",
                                required_source_fields=[fld],
                                required_transformation=f"where {flt}",
                                applicable_cds_layer="BASIC",
                                expected_expression_pattern=flt,
                                functional_test_expectation="Cancelled indicator rows excluded from revenue and quantity totals.",
                            )
                        )
            if not any(r.rule_category == "CANCELLATION" for r in rules):
                rules.append(
                    RuleImplementationSpec(
                        rule_id="RULE_CANCEL_EXCLUSION_MISSING_FILTER",
                        business_meaning="Requirement excludes cancelled records but no cancellation flag filter was planned.",
                        rule_category="CANCELLATION",
                        required_source_fields=["FKSTO", "LOEKZ", "ABGRU"],
                        applicable_cds_layer="BASIC",
                        expected_expression_pattern="FKSTO <> 'X'",
                        implementation_status="MISSING",
                        functional_test_expectation="Cancelled documents must be excluded cleanly via WHERE clause.",
                    )
                )

        # 2. Returns / Credit Memo handling when requested
        if any(tok in req_low for tok in ("exclude return", "without return", "exclude credit memo")):
            has_ret_flt = any(
                any(k in flt.lower() for k in ("shkzg", "ret", "vbtyp", "credit", "abgru"))
                for obj in objs
                for flt in (obj.filters or [])
            )
            ret_fields = [
                flt.split()[0].strip().upper()
                for obj in objs
                for flt in (obj.filters or [])
                if any(k in flt.lower() for k in ("shkzg", "ret", "vbtyp", "credit", "abgru"))
            ] or ["SHKZG", "VBTYP", "ABGRU"]
            rules.append(
                RuleImplementationSpec(
                    rule_id="RULE_RETURNS_CREDIT_HANDLING",
                    business_meaning="Exclude returns or credit memos per requirement.",
                    rule_category="RETURNS_CREDIT",
                    required_source_fields=ret_fields,
                    applicable_cds_layer="BASIC",
                    implementation_status="PLANNED" if has_ret_flt else "MISSING",
                    expected_expression_pattern="VBTYP <> 'O' / SHKZG filter",
                    functional_test_expectation="Return/credit documents excluded from totals.",
                )
            )

        # 3. Currency Conversion consistency
        if getattr(req, "currency_conversion_required", False):
            rules.append(
                RuleImplementationSpec(
                    rule_id="RULE_DISPLAY_CURRENCY_CONVERSION",
                    business_meaning="Convert monetary amounts consistently into P_DisplayCurrency via currency_conversion().",
                    rule_category="CURRENCY_CONVERSION",
                    required_source_fields=["P_DisplayCurrency", "P_ExchangeRateType"],
                    required_transformation="currency_conversion(...) in Cube + DisplayCurrency semantics in Query only on converted measures",
                    applicable_cds_layer="CUBE",
                    expected_expression_pattern="currency_conversion(",
                    functional_test_expectation="Multi-currency billing totals convert accurately using exchange rate type and document date.",
                )
            )

        # 4. Reporting-period / YoY restriction
        kpis_low = [k.lower() for k in (getattr(req, "kpis", []) or [])]
        if any("yoy" in k or "growth" in k for k in kpis_low):
            rules.append(
                RuleImplementationSpec(
                    rule_id="RULE_PERIOD_YOY_RESTRICTION",
                    business_meaning="Separate Current Year and Previous Year restricted measures via $parameters.P_CurrentYear and P_PreviousYear.",
                    rule_category="PERIOD_RESTRICTION",
                    required_source_fields=["P_CurrentYear", "P_PreviousYear"],
                    applicable_cds_layer="CUBE",
                    expected_expression_pattern="P_CurrentYear",
                    functional_test_expectation="YoY Growth compares aggregated CurrentYear vs PreviousYear measures.",
                )
            )

        # 5. Aging Bucket classification (not DaysOverdue alone)
        if "aging" in req_low or "overdue" in req_low:
            rules.append(
                RuleImplementationSpec(
                    rule_id="RULE_AGING_BUCKET_BOUNDARIES",
                    business_meaning="Compute AgingBucket using approved day-overdue CASE boundaries as a categorical dimension alongside DaysOverdue.",
                    rule_category="AGING_BUCKET",
                    required_source_fields=["DueDate", "P_KeyDate"],
                    applicable_cds_layer="CUBE",
                    expected_expression_pattern="case when dats_days_between(",
                    functional_test_expectation="AgingBucket maps overdue days into approved intervals ('Current', '1-30 Days', '31-60 Days', '61-90 Days', '90+ Days').",
                )
            )

        # 5b. Collections Historical Open-Item Snapshot vs Current Open Items (BSID vs BSAD/ACDOCA + AUGDT)
        asks_historical_ar = any(
            tok in req_low
            for tok in (
                "historical open item",
                "historical receivable",
                "historical outstanding",
                "outstanding balance as of",
                "historical balance",
                "clearing date",
                "cleared items",
            )
        )
        if asks_historical_ar:
            has_clearing_src = any(
                str(getattr(r, "table_name", "")).upper() in ("BSAD", "ACDOCA", "BSEG")
                or any(
                    str(getattr(f, "field_name", "")).upper() in ("AUGDT", "CLEARINGDATE")
                    for f in (getattr(r, "fields", []) or [])
                )
                for r in table_records
            )
            if has_clearing_src:
                rules.append(
                    RuleImplementationSpec(
                        rule_id="RULE_COLLECTIONS_HISTORICAL_SNAPSHOT",
                        business_meaning="Filter historical open items as of P_KeyDate via PostingDate <= P_KeyDate and (ClearingDate is initial or ClearingDate > P_KeyDate).",
                        rule_category="HISTORICAL_SNAPSHOT",
                        required_source_fields=["PostingDate", "ClearingDate", "P_KeyDate"],
                        required_transformation="PostingDate <= $parameters.P_KeyDate and ( ClearingDate is initial or ClearingDate > $parameters.P_KeyDate )",
                        applicable_cds_layer="COMPOSITE",
                        expected_expression_pattern="ClearingDate",
                        functional_test_expectation="Cleared documents cleared after P_KeyDate remain open in historical snapshot.",
                    )
                )
            else:
                rules.append(
                    RuleImplementationSpec(
                        rule_id="RULE_COLLECTIONS_HISTORICAL_SOURCE_UNAVAILABLE",
                        business_meaning="Historical open-item / outstanding balance reporting requires cleared-item history (BSAD/ACDOCA/BSEG with AUGDT clearing date); BSID holds current open items only.",
                        rule_category="HISTORICAL_SNAPSHOT",
                        required_source_fields=["AUGDT", "BSAD"],
                        applicable_cds_layer="COMPOSITE",
                        expected_expression_pattern="AUGDT / BSAD",
                        implementation_status="BLOCKED",
                        evidence="BSID stores only currently open items; clearing-date metadata (AUGDT) and cleared-item table (BSAD/ACDOCA) are missing.",
                        functional_test_expectation="Block misleading historical claims when only BSID current open items are available.",
                    )
                )

        # 6. Snapshot Honesty when KeyDate / Snapshot Date requested on MARD
        if "snapshot" in req_low and "MARD" in by_tbl and "MATDOC" not in by_tbl and "MARDH" not in by_tbl:
            rules.append(
                RuleImplementationSpec(
                    rule_id="RULE_SNAPSHOT_SOURCE_HONESTY",
                    business_meaning="MARD contains current unrestricted stock only; do not claim historical snapshot time-travel via P_KeyDate without MATDOC/MARDH.",
                    rule_category="SNAPSHOT_HONESTY",
                    required_source_fields=["MARD"],
                    applicable_cds_layer="COMPOSITE",
                    expected_expression_pattern="CURRENT_STOCK_ONLY",
                    functional_test_expectation="MARD composite must not declare/forward fake P_KeyDate parameter.",
                )
            )

        # 7. Required KPI definitions in Consumption Query
        for kd in (getattr(req, "kpi_definitions", []) or []):
            rules.append(
                RuleImplementationSpec(
                    rule_id=f"RULE_KPI_{kd.kpi_name.upper()}",
                    business_meaning=kd.business_description or f"Analytical KPI {kd.kpi_name}",
                    rule_category="KPI_DEFINITION",
                    required_source_fields=list(kd.required_input_fields or []),
                    applicable_cds_layer="CONSUMPTION",
                    expected_expression_pattern=kd.kpi_name,
                    functional_test_expectation=f"KPI '{kd.kpi_name}' implemented via verified analytical formula in Query.",
                )
            )

        return rules

    @staticmethod
    def _find_outer_join_neutralization(
        filtered_views: list[str],
        filter_tokens: list[str],
        all_schemas: list[ActualCDSOutputSchema],
    ) -> list[str]:
        """Return downstream objects where a filtered Basic view's WHERE clause is neutralized by LEFT/RIGHT OUTER JOIN."""
        fv_upper = {v.upper() for v in filtered_views}
        neutralized: list[str] = []
        tok_lows = [t.lower() for t in filter_tokens if t] + ["iscancelled", "is not null"]
        for s in all_schemas:
            if s.cds_layer in ("DCL", "CONSUMPTION", "BASIC", "TEXT", "DIMENSION"):
                continue
            if (s.primary_source or "").upper() in fv_upper:
                continue
            outer_targets = [
                str(j.get("target_entity") or "")
                for j in (s.joins or [])
                if str(j.get("target_entity") or "").upper() in fv_upper
                and any(w in str(j.get("join_type") or "").upper() for w in ("LEFT", "OUTER", "RIGHT"))
            ]
            if not outer_targets:
                continue
            w_low = (s.where_clause or "").lower()
            has_comp_guard = bool(w_low and any(tok in w_low for tok in tok_lows))
            if not has_comp_guard:
                neutralized.append(f"{s.object_name}(LEFT OUTER JOIN {outer_targets[0]})")
        return neutralized

    @staticmethod
    def evaluate_rule_coverage(
        rules: list[RuleImplementationSpec],
        schemas_by_name: dict[str, ActualCDSOutputSchema],
    ) -> dict[str, Any]:
        """Verify each extracted business rule against independently parsed ActualCDSOutputSchema objects."""
        all_schemas = list(schemas_by_name.values())
        evaluated: list[RuleImplementationSpec] = []
        missing_rules: list[RuleImplementationSpec] = []

        for rule in rules:
            r_copy = rule.model_copy()
            cat = rule.rule_category

            if cat in ("CANCELLATION", "RETURNS_CREDIT"):
                if rule.implementation_status == "MISSING":
                    r_copy.implementation_status = "MISSING"
                    r_copy.evidence = f"No {cat.lower()} exclusion filter found in plan or DDL."
                else:
                    matched_views = [
                        s.object_name
                        for s in all_schemas
                        if s.where_clause and any(f.lower() in s.where_clause.lower() for f in rule.required_source_fields)
                    ]
                    if matched_views:
                        neutralized = BusinessRuleExtractor._find_outer_join_neutralization(
                            matched_views, rule.required_source_fields, all_schemas
                        )
                        if neutralized:
                            r_copy.implementation_status = "MISSING"
                            r_copy.evidence = (
                                f"Filter in {matched_views} is neutralized downstream by outer join in {neutralized}: "
                                f"excluded parent rows still survive with NULL attributes and contribute to sums. Use INNER JOIN or enforce WHERE in Composite."
                            )
                        else:
                            r_copy.implementation_status = "IMPLEMENTED"
                            r_copy.evidence = f"Verified effective exclusion predicate in {matched_views} (no outer-join neutralization)."
                    else:
                        r_copy.implementation_status = "MISSING"
                        r_copy.evidence = f"Expected WHERE filter ({rule.expected_expression_pattern}) missing from parsed CDS schemas."

            elif cat == "CURRENCY_CONVERSION":
                conv_cubes = [
                    s.object_name
                    for s in all_schemas
                    if s.cds_layer == "CUBE"
                    and any("currency_conversion" in f.source_expression.lower() for f in s.fields)
                ]
                if conv_cubes:
                    r_copy.implementation_status = "IMPLEMENTED"
                    r_copy.evidence = f"currency_conversion() verified in Cube {conv_cubes}."
                else:
                    r_copy.implementation_status = "MISSING"
                    r_copy.evidence = "No currency_conversion() expression parsed in any Cube CDS."

            elif cat == "PERIOD_RESTRICTION":
                period_cubes = [
                    s.object_name
                    for s in all_schemas
                    if s.cds_layer == "CUBE"
                    and any("$parameters.p_currentyear" in f.source_expression.lower() for f in s.fields)
                    and any("$parameters.p_previousyear" in f.source_expression.lower() for f in s.fields)
                ]
                if period_cubes:
                    r_copy.implementation_status = "IMPLEMENTED"
                    r_copy.evidence = f"P_CurrentYear and P_PreviousYear period restrictions verified in {period_cubes}."
                else:
                    r_copy.implementation_status = "MISSING"
                    r_copy.evidence = "Missing P_CurrentYear or P_PreviousYear restriction expression in Cube."

            elif cat == "AGING_BUCKET":
                bucket_cubes = [
                    s.object_name
                    for s in all_schemas
                    if s.cds_layer == "CUBE"
                    and (f_b := s.field_by_alias("AgingBucket")) is not None
                    and "case" in f_b.source_expression.lower()
                    and "dats_days_between" in f_b.source_expression.lower()
                ]
                if bucket_cubes:
                    r_copy.implementation_status = "IMPLEMENTED"
                    r_copy.evidence = f"CASE-based AgingBucket boundaries verified in {bucket_cubes}."
                else:
                    r_copy.implementation_status = "MISSING"
                    r_copy.evidence = "AgingBucket must use CASE boundaries over dats_days_between(), not raw integer diff alone."

            elif cat == "HISTORICAL_SNAPSHOT":
                if rule.implementation_status == "BLOCKED":
                    r_copy.implementation_status = "BLOCKED"
                    r_copy.evidence = rule.evidence or "Required clearing-date source metadata (AUGDT / BSAD / ACDOCA) unavailable."
                else:
                    hist_views = [
                        s.object_name
                        for s in all_schemas
                        if ("p_keydate" in (s.where_clause or "").lower() or any("p_keydate" in f.source_expression.lower() for f in s.fields))
                        and ("clearingdate" in ((s.where_clause or "") + " " + " ".join(f.source_expression for f in s.fields)).lower()
                             or "augdt" in ((s.where_clause or "") + " " + " ".join(f.source_expression for f in s.fields)).lower())
                    ]
                    if hist_views:
                        r_copy.implementation_status = "IMPLEMENTED"
                        r_copy.evidence = f"Clearing-date historical as-of logic verified in {hist_views}."
                    else:
                        r_copy.implementation_status = "MISSING"
                        r_copy.evidence = "Missing ClearingDate > $parameters.P_KeyDate / PostingDate <= $parameters.P_KeyDate historical filter."

            elif cat == "SNAPSHOT_HONESTY":
                fake_snap = [
                    s.object_name
                    for s in all_schemas
                    if "mard" in s.primary_source.lower() and any("keydate" in p.lower() for p in s.parameters)
                ]
                if not fake_snap:
                    r_copy.implementation_status = "IMPLEMENTED"
                    r_copy.evidence = "MARD views do not fabricate unsupported historical P_KeyDate time-travel."
                else:
                    r_copy.implementation_status = "MISSING"
                    r_copy.evidence = f"View(s) {fake_snap} declare historical P_KeyDate over current-only MARD stock."

            elif cat == "KPI_DEFINITION":
                kpi_name = rule.expected_expression_pattern
                cons_hits = [
                    s.object_name
                    for s in all_schemas
                    if s.cds_layer == "CONSUMPTION" and s.field_by_alias(kpi_name) is not None
                ]
                if cons_hits:
                    r_copy.implementation_status = "IMPLEMENTED"
                    r_copy.evidence = f"KPI '{kpi_name}' verified in parsed Consumption query {cons_hits}."
                else:
                    r_copy.implementation_status = "MISSING"
                    r_copy.evidence = f"Required KPI '{kpi_name}' missing from Consumption query projection."

            elif rule.implementation_status == "MISSING":
                r_copy.implementation_status = "MISSING"
            elif rule.implementation_status == "BLOCKED":
                r_copy.implementation_status = "BLOCKED"
            else:
                r_copy.implementation_status = "IMPLEMENTED"

            evaluated.append(r_copy)
            if r_copy.implementation_status in ("MISSING", "BLOCKED"):
                missing_rules.append(r_copy)

        return {
            "total_rules": len(evaluated),
            "implemented_count": sum(1 for r in evaluated if r.implementation_status == "IMPLEMENTED"),
            "missing_count": len(missing_rules),
            "passed": len(missing_rules) == 0,
            "missing_rules": [r.model_dump() for r in missing_rules],
            "rules": [r.model_dump() for r in evaluated],
        }
