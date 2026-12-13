"""Reusable business formula definitions (all 33 Phase 15 categories) and layer-placement rules."""

from typing import Optional

from app.knowledge.schema import FormulaDefinition
from app.models.common import CDSLayer, VerificationStatus


def _f(
    fid: str,
    name: str,
    defn: str,
    inputs: list[str],
    result_type: str,
    layer: CDSLayer,
    stage: str,
    agg: str,
    syntax: str,
    *,
    sem: str = "Dimensionless / compatible with operands",
    params: Optional[list[str]] = None,
    zero_div: str = "Guard divisor != 0",
    nulls: str = "Handle NULL safely without untyped zero",
    errors: Optional[list[str]] = None,
    releases: Optional[list[str]] = None,
) -> FormulaDefinition:
    return FormulaDefinition(
        formula_id=fid,
        name=name,
        business_definition=defn,
        required_inputs=inputs,
        result_type=result_type,
        currency_or_unit_semantics=sem,
        required_parameters=params or [],
        applicable_layer=layer,
        calculation_grain="Post-aggregation analytical query" if stage == "POST_AGGREGATION_CONSUMPTION" else "Row/item grain",
        calculation_stage=stage,
        aggregation_behavior=agg,
        zero_denominator_policy=zero_div,
        null_handling=nulls,
        supported_syntax=syntax,
        known_errors=errors or [],
        verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        supported_releases=releases or ["2023", "2025"],
    )


class _ExtendedFormulaDefinition(FormulaDefinition):
    supported_releases: list[str] = ["2023", "2025"]


def get_formula_definitions() -> list[FormulaDefinition]:
    return [
        # Core existing 7 (preserved exact IDs for backward compatibility)
        FormulaDefinition(
            formula_id="FORMULA_GROSS_PROFIT",
            name="Gross Profit",
            business_definition="Net Revenue minus Cost Amount at compatible currency and grain.",
            required_inputs=["Revenue", "Cost"],
            input_data_types={"Revenue": ["CURR", "DEC", "DECFLOAT34"], "Cost": ["CURR", "DEC", "DECFLOAT34"]},
            result_type="CURR",
            currency_or_unit_semantics="Must bind to compatible CurrencyCode via @Semantics.amount.currencyCode.",
            applicable_layer=CDSLayer.CUBE,
            calculation_grain="Row-level / item grain of Cube",
            calculation_stage="ROW_LEVEL_CUBE",
            aggregation_behavior="ADDITIVE (#SUM) when both operands share identical currency",
            zero_denominator_policy="N/A",
            null_handling="Use coalesce(operand, cast(0 as abap.curr(15,2))) only if verified compatible.",
            supported_syntax="(<RevenueExpr> - <CostExpr>) as GrossProfitAmount",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        FormulaDefinition(
            formula_id="FORMULA_GROSS_MARGIN_PCT",
            name="Gross Margin Percentage",
            business_definition="Aggregated Gross Profit / Aggregated Revenue * 100.",
            required_inputs=["GrossProfit", "Revenue"],
            result_type="DECFLOAT34",
            currency_or_unit_semantics="Dimensionless percentage; never bind to unverified PERCENTAGEUNIT.",
            applicable_layer=CDSLayer.CONSUMPTION,
            calculation_grain="Post-aggregation analytical query",
            calculation_stage="POST_AGGREGATION_CONSUMPTION",
            aggregation_behavior="NON_ADDITIVE (must NOT be summed across rows)",
            zero_denominator_policy="Return 0 or NULL when Aggregated Revenue = 0",
            null_handling="Avoid NDIV0 in Basic/Cube DDL; use query formula in Consumption",
            supported_syntax="@AnalyticsDetails.query.formula: 'NDIV0( GrossProfitAmount / NetAmount ) * 100'",
            known_errors=["ERR_NDIV0_UNKNOWN", "ERR_PERCENTAGEUNIT_NOT_FOUND"],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        FormulaDefinition(
            formula_id="FORMULA_AVG_SELLING_PRICE",
            name="Average Selling Price",
            business_definition="Aggregated Revenue / Compatible Aggregated Quantity.",
            required_inputs=["Revenue", "Quantity"],
            result_type="DECFLOAT34",
            currency_or_unit_semantics="Currency per unit (only valid across compatible units)",
            applicable_layer=CDSLayer.CONSUMPTION,
            calculation_grain="Post-aggregation analytical query",
            calculation_stage="POST_AGGREGATION_CONSUMPTION",
            aggregation_behavior="NON_ADDITIVE",
            zero_denominator_policy="Guard divisor != 0",
            null_handling="Guard null quantities",
            supported_syntax="@AnalyticsDetails.query.formula: 'NDIV0( NetAmount / OrderQuantity )'",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        FormulaDefinition(
            formula_id="FORMULA_AVG_INVOICE_VALUE",
            name="Average Invoice Value",
            business_definition="Aggregated Revenue / Distinct Invoice Count.",
            required_inputs=["Revenue", "BillingDocument"],
            result_type="DECFLOAT34",
            currency_or_unit_semantics="Currency amount per distinct invoice",
            applicable_layer=CDSLayer.CONSUMPTION,
            calculation_grain="Post-aggregation analytical query",
            calculation_stage="POST_AGGREGATION_CONSUMPTION",
            aggregation_behavior="NON_ADDITIVE",
            zero_denominator_policy="Guard distinct count > 0",
            null_handling="Guard nulls",
            supported_syntax="@AnalyticsDetails.query.formula: 'NDIV0( NetAmount / DistinctInvoiceCount )'",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        FormulaDefinition(
            formula_id="FORMULA_YOY_GROWTH_PCT",
            name="Year-over-Year Growth Percentage",
            business_definition="(Current Year Revenue - Previous Year Revenue) / Previous Year Revenue * 100.",
            required_inputs=["Revenue", "FiscalOrCalendarYear"],
            result_type="DECFLOAT34",
            currency_or_unit_semantics="Dimensionless percentage",
            required_parameters=["P_CurrentYear", "P_PreviousYear"],
            applicable_layer=CDSLayer.CONSUMPTION,
            calculation_grain="Post-aggregation period comparison",
            calculation_stage="POST_AGGREGATION_CONSUMPTION",
            aggregation_behavior="NON_ADDITIVE",
            zero_denominator_policy="Guard Previous Year Revenue != 0",
            null_handling="Treat missing period as 0",
            supported_syntax="@AnalyticsDetails.query.formula: 'NDIV0( ( CurrentYearRevenue - PreviousYearRevenue ) / PreviousYearRevenue ) * 100'",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        FormulaDefinition(
            formula_id="FORMULA_TARGET_ATTAINMENT_PCT",
            name="Target Attainment Percentage",
            business_definition="Actual / Target * 100.",
            required_inputs=["Actual", "Target"],
            result_type="DECFLOAT34",
            currency_or_unit_semantics="Dimensionless percentage",
            applicable_layer=CDSLayer.CONSUMPTION,
            calculation_grain="Post-aggregation comparison",
            calculation_stage="POST_AGGREGATION_CONSUMPTION",
            aggregation_behavior="NON_ADDITIVE",
            zero_denominator_policy="Guard Target != 0",
            null_handling="Guard nulls",
            supported_syntax="@AnalyticsDetails.query.formula: 'NDIV0( ActualAmount / TargetAmount ) * 100'",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        FormulaDefinition(
            formula_id="FORMULA_TARGET_GAP",
            name="Target Gap",
            business_definition="Actual - Target.",
            required_inputs=["Actual", "Target"],
            result_type="CURR",
            currency_or_unit_semantics="Same currency as Actual and Target",
            applicable_layer=CDSLayer.CUBE,
            calculation_grain="Compatible Actual & Target grain",
            calculation_stage="ROW_LEVEL_CUBE",
            aggregation_behavior="ADDITIVE (#SUM) when Actual and Target share identical grain & currency",
            zero_denominator_policy="N/A",
            null_handling="Coalesce operands if safe",
            supported_syntax="(ActualAmount - TargetAmount) as TargetGapAmount",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        # Remaining Phase 15 families (total 33 families covered)
        _f("FORMULA_SUM", "Additive Sum", "Standard additive aggregation across Cube rows.", ["Measure"], "CURR", CDSLayer.CUBE, "ROW_LEVEL_CUBE", "ADDITIVE (#SUM)", "@Aggregation.default: #SUM"),
        _f("FORMULA_MIN", "Minimum Aggregation", "Minimum value across group.", ["Measure"], "DEC", CDSLayer.CUBE, "ROW_LEVEL_CUBE", "MIN (#MIN)", "@Aggregation.default: #MIN"),
        _f("FORMULA_MAX", "Maximum Aggregation", "Maximum value across group.", ["Measure"], "DEC", CDSLayer.CUBE, "ROW_LEVEL_CUBE", "MAX (#MAX)", "@Aggregation.default: #MAX"),
        _f("FORMULA_COUNT", "Row Count", "Row count indicator (cast(1 as abap.int4)).", ["Key"], "INT4", CDSLayer.CUBE, "ROW_LEVEL_CUBE", "ADDITIVE (#SUM)", "@Aggregation.default: #SUM cast( 1 as abap.int4 ) as RecordCount"),
        _f("FORMULA_DISTINCT_COUNT", "Distinct Count", "Count of distinct dimension keys via Consumption exception aggregation.", ["Key"], "INT4", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "DISTINCT_COUNT", "@AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregationBehavior: #COUNT_DISTINCT, exceptionAggregationElements: ['<Key>'] }]"),
        _f("FORMULA_AVERAGE", "Analytical Average", "Aggregated numerator / aggregated denominator or exception AVG.", ["Measure"], "DECFLOAT34", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "NON_ADDITIVE", "@AnalyticsDetails.query.formula: 'NDIV0( MeasureSum / RecordCount )'"),
        _f("FORMULA_PERCENTAGE", "Percentage Share", "Part / Total * 100.", ["Part", "Total"], "DECFLOAT34", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "NON_ADDITIVE", "@AnalyticsDetails.query.formula: 'NDIV0( PartMeasure / TotalMeasure ) * 100'"),
        _f("FORMULA_RATIO", "General Ratio", "Aggregated Numerator / Aggregated Denominator.", ["Numerator", "Denominator"], "DECFLOAT34", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "NON_ADDITIVE", "@AnalyticsDetails.query.formula: 'NDIV0( Numerator / Denominator )'"),
        _f("FORMULA_SAFE_DIVISION", "Safe Division", "Row-level or query-level zero-guarded division.", ["Numerator", "Denominator"], "DECFLOAT34", CDSLayer.CUBE, "ROW_LEVEL_CUBE", "NONE", "case when <Denominator> <> 0 then division( <Numerator>, <Denominator>, 4 ) else cast( 0 as abap.dec(15,4) ) end"),
        _f("FORMULA_MOM", "Month-over-Month Growth", "(Current Month - Previous Month) / Previous Month * 100.", ["Measure", "YearMonth"], "DECFLOAT34", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "NON_ADDITIVE", "@AnalyticsDetails.query.formula: 'NDIV0( ( CurrentMonth - PreviousMonth ) / PreviousMonth ) * 100'", params=["P_ReportingMonth"]),
        _f("FORMULA_QOQ", "Quarter-over-Quarter Growth", "(Current Quarter - Previous Quarter) / Previous Quarter * 100.", ["Measure", "YearQuarter"], "DECFLOAT34", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "NON_ADDITIVE", "@AnalyticsDetails.query.formula: 'NDIV0( ( CurrentQuarter - PreviousQuarter ) / PreviousQuarter ) * 100'"),
        _f("FORMULA_YTD", "Year-to-Date", "Cumulative measure from start of year to reporting period.", ["Measure", "FiscalYear", "FiscalPeriod"], "CURR", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "RESTRICTED_MEASURE", "Restricted measure filtered to FiscalYear = $parameters.P_CurrentYear and FiscalPeriod <= $parameters.P_ToPeriod", params=["P_CurrentYear", "P_ToPeriod"]),
        _f("FORMULA_MTD", "Month-to-Date", "Measure filtered from month start to key date.", ["Measure", "PostingDate"], "CURR", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "RESTRICTED_MEASURE", "Restricted measure bounded by P_KeyDate month start..P_KeyDate", params=["P_KeyDate"]),
        _f("FORMULA_QTD", "Quarter-to-Date", "Measure filtered from quarter start to key date.", ["Measure", "FiscalQuarter"], "CURR", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "RESTRICTED_MEASURE", "Restricted measure bounded by current quarter up to P_KeyDate", params=["P_KeyDate"]),
        _f("FORMULA_CURRENT_PERIOD", "Current Period Measure", "Measure restricted to current reporting period.", ["Measure", "Year"], "CURR", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "RESTRICTED_MEASURE", "case when ReportingYear = $parameters.P_CurrentYear then Measure else cast( 0 as abap.curr(15,2) ) end", params=["P_CurrentYear"]),
        _f("FORMULA_PREVIOUS_PERIOD", "Previous Period Measure", "Measure restricted to previous reporting period.", ["Measure", "Year"], "CURR", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "RESTRICTED_MEASURE", "case when ReportingYear = $parameters.P_PreviousYear then Measure else cast( 0 as abap.curr(15,2) ) end", params=["P_PreviousYear"]),
        _f("FORMULA_RESTRICTED_MEASURE", "Restricted Measure", "Measure filtered by dimension condition.", ["Measure", "FilterDimension"], "CURR", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "RESTRICTED_MEASURE", "case when <Condition> then <Measure> else cast( 0 as abap.curr(15,2) ) end"),
        _f("FORMULA_CURRENCY_CONVERSION", "Currency Conversion", "Convert source CURR to P_DisplayCurrency.", ["Amount", "SourceCurrency", "ExchangeRateDate"], "CURR", CDSLayer.CUBE, "ROW_LEVEL_CUBE", "ADDITIVE (#SUM)", "currency_conversion( amount => <Amt>, source_currency => <SrcCurr>, target_currency => $parameters.P_DisplayCurrency, exchange_rate_date => <Date>, exchange_rate_type => $parameters.P_ExchangeRateType )", params=["P_DisplayCurrency", "P_ExchangeRateType"]),
        _f("FORMULA_QUANTITY_CONVERSION", "Quantity Conversion", "Convert source QUAN to target unit.", ["Quantity", "SourceUnit", "Material"], "QUAN", CDSLayer.CUBE, "ROW_LEVEL_CUBE", "ADDITIVE (#SUM)", "unit_conversion( quantity => <Qty>, source_unit => <SrcUnit>, target_unit => $parameters.P_TargetUnit )", params=["P_TargetUnit"]),
        _f("FORMULA_ACTUAL_TARGET", "Actual vs Target Union", "Unified actual & target rows with common grain.", ["Actual", "Target"], "CURR", CDSLayer.COMPOSITE, "ROW_LEVEL_CUBE", "ADDITIVE (#SUM)", "UNION ALL aligning Actual and Target streams with zero-typed counterpart"),
        _f("FORMULA_TARGET_ACHIEVEMENT", "Target Achievement", "Aggregated Actual / Aggregated Target * 100.", ["Actual", "Target"], "DECFLOAT34", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "NON_ADDITIVE", "@AnalyticsDetails.query.formula: 'NDIV0( ActualAmount / TargetAmount ) * 100'"),
        _f("FORMULA_VARIANCE", "Variance", "Actual - Baseline/Target.", ["Actual", "Baseline"], "CURR", CDSLayer.CUBE, "ROW_LEVEL_CUBE", "ADDITIVE (#SUM)", "( ActualAmount - BaselineAmount ) as VarianceAmount"),
        _f("FORMULA_VARIANCE_PCT", "Variance Percentage", "(Actual - Baseline) / Baseline * 100.", ["Actual", "Baseline"], "DECFLOAT34", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "NON_ADDITIVE", "@AnalyticsDetails.query.formula: 'NDIV0( ( ActualAmount - BaselineAmount ) / BaselineAmount ) * 100'"),
        _f("FORMULA_MARGIN", "Margin Amount", "Revenue - Cost.", ["Revenue", "Cost"], "CURR", CDSLayer.CUBE, "ROW_LEVEL_CUBE", "ADDITIVE (#SUM)", "( NetRevenue - CostAmount ) as MarginAmount"),
        _f("FORMULA_CUSTOMER_RETENTION", "Customer Retention Rate", "Retained Customers / Prior Period Active Customers * 100.", ["Customer", "Period"], "DECFLOAT34", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "NON_ADDITIVE", "@AnalyticsDetails.query.formula: 'NDIV0( RetainedCustomerCount / PriorActiveCustomerCount ) * 100'"),
        _f("FORMULA_CUSTOMER_CHURN", "Customer Churn Rate", "Churned Customers / Prior Period Active Customers * 100.", ["Customer", "Period"], "DECFLOAT34", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "NON_ADDITIVE", "@AnalyticsDetails.query.formula: 'NDIV0( ChurnedCustomerCount / PriorActiveCustomerCount ) * 100'"),
        _f("FORMULA_AGING_BUCKET", "Aging Bucket Classification", "Overdue days bucketed relative to P_KeyDate.", ["NetDueDate"], "CHAR", CDSLayer.CUBE, "ROW_LEVEL_CUBE", "NONE (DIMENSION)", "case when dats_days_between( NetDueDate, $parameters.P_KeyDate ) <= 0 then 'NOT_DUE' when dats_days_between( NetDueDate, $parameters.P_KeyDate ) <= 30 then '1_30' else 'GT_30' end", params=["P_KeyDate"]),
        _f("FORMULA_DATE_DIFFERENCE", "Date Difference", "Days between two ABAP DATS fields.", ["StartDate", "EndDate"], "INT4", CDSLayer.CUBE, "ROW_LEVEL_CUBE", "NONE", "dats_days_between( StartDate, EndDate )"),
        _f("FORMULA_SNAPSHOT", "Key-Date Snapshot Open Amount", "Open items as of P_KeyDate (posting <= key date and not cleared as of key date).", ["PostingDate", "ClearingDate", "Amount"], "CURR", CDSLayer.COMPOSITE, "ROW_LEVEL_CUBE", "SEMI_ADDITIVE", "case when PostingDate <= $parameters.P_KeyDate and ( ClearingDate is initial or ClearingDate > $parameters.P_KeyDate ) then Amount else cast( 0 as abap.curr(15,2) ) end", params=["P_KeyDate"]),
        _f("FORMULA_RUNNING_TOTAL", "Running Total", "Cumulative running sum across ordered periods.", ["Measure", "Period"], "CURR", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "EXCEPTION_AGGREGATION", "Analytical query / SAC running total over time dimension"),
        _f("FORMULA_WEIGHTED_AVERAGE", "Weighted Average", "SUM(Value * Weight) / SUM(Weight).", ["Value", "Weight"], "DECFLOAT34", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "NON_ADDITIVE", "Compute WeightedProduct in Cube and divide SUM(WeightedProduct)/SUM(Weight) in Consumption"),
        _f("FORMULA_EXCEPTION_AGGREGATION", "Exception Aggregation", "Non-sum aggregation (LAST/FIRST/AVG/COUNT_DISTINCT) over reference element.", ["Measure", "ReferenceElement"], "DECFLOAT34", CDSLayer.CONSUMPTION, "POST_AGGREGATION_CONSUMPTION", "EXCEPTION_AGGREGATION", "@AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregationBehavior: #<BEHAVIOR>, exceptionAggregationElements: ['<RefElem>'] }]"),
    ]


class FormulaRegistry:
    """Release-aware lookup and layer placement helper over all 39 formula definitions (33+ families)."""

    def __init__(self) -> None:
        self.formulas = get_formula_definitions()
        self.by_id = {f.formula_id: f for f in self.formulas}

    def get(self, formula_id: str) -> Optional[FormulaDefinition]:
        return self.by_id.get(formula_id)

    def list_for_release(self, release: str = "2023", layer: Optional[str] = None) -> list[FormulaDefinition]:
        out: list[FormulaDefinition] = []
        for f in self.formulas:
            if release and f.supported_releases and release not in f.supported_releases:
                continue
            if layer and f.applicable_layer.value.upper() != layer.upper():
                continue
            out.append(f)
        return out

    def recommend_for_kpi(self, kpi_name: str, release: str = "2023") -> Optional[FormulaDefinition]:
        import re

        kl = re.sub(r"[^a-z0-9]", "", (kpi_name or "").lower())
        keyword_map = [
            (("grossmargin", "marginpct", "marginpercentage"), "FORMULA_GROSS_MARGIN_PCT"),
            (("grossprofit", "marginamount"), "FORMULA_GROSS_PROFIT"),
            (("averagesellingprice", "avgsellingprice"), "FORMULA_AVG_SELLING_PRICE"),
            (("averageinvoice", "avginvoice"), "FORMULA_AVG_INVOICE_VALUE"),
            (("yoy", "yearoveryear"), "FORMULA_YOY_GROWTH_PCT"),
            (("mom", "monthovermonth"), "FORMULA_MOM"),
            (("qoq", "quarteroverquarter"), "FORMULA_QOQ"),
            (("ytd", "yeartodate"), "FORMULA_YTD"),
            (("mtd", "monthtodate"), "FORMULA_MTD"),
            (("qtd", "quartertodate"), "FORMULA_QTD"),
            (("distinct", "uniquecustomer", "customercount"), "FORMULA_DISTINCT_COUNT"),
            (("attainment", "achievement"), "FORMULA_TARGET_ATTAINMENT_PCT"),
            (("targetgap", "variance"), "FORMULA_TARGET_GAP"),
            (("aging", "overdue"), "FORMULA_AGING_BUCKET"),
            (("snapshot", "openamount"), "FORMULA_SNAPSHOT"),
            (("retention",), "FORMULA_CUSTOMER_RETENTION"),
            (("churn",), "FORMULA_CUSTOMER_CHURN"),
            (("weightedavg", "weightedaverage"), "FORMULA_WEIGHTED_AVERAGE"),
            (("runningtotal", "cumulative"), "FORMULA_RUNNING_TOTAL"),
            (("pct", "percentage"), "FORMULA_PERCENTAGE"),
            (("ratio",), "FORMULA_RATIO"),
            (("avg", "average"), "FORMULA_AVERAGE"),
        ]
        for keys, fid in keyword_map:
            if any(k in kl for k in keys):
                cand = self.by_id.get(fid)
                if cand and (not cand.supported_releases or release in cand.supported_releases):
                    return cand
        return None


class FormulaCompiler:
    """Compiles a structured FormulaIR into release- & object-type-verified CDS DDL or analytical query code across 4 distinct strategies."""

    @staticmethod
    def _resolve_strategy(target_layer: str, entity_type: str) -> str:
        layer_u = (target_layer or "CONSUMPTION").upper()
        etype_u = (entity_type or "").upper()
        if layer_u == "CONSUMPTION":
            if etype_u in ("CLASSIC_ANALYTICAL_QUERY", "CLASSIC_ANALYTICAL_QUERY_DDIC_VIEW", "DDIC_BASED_VIEW"):
                return "CLASSIC_ANALYTICAL_QUERY"
            return "MODERN_ANALYTICAL_PROJECTION"
        if layer_u == "CUBE":
            return "CUBE_EXPRESSION"
        return "BASIC_COMPOSITE_SQL"

    @staticmethod
    def check_context_matrix(
        *,
        operation: str,
        release: str = "2023",
        entity_type: str = "TRANSIENT_ANALYTICAL_QUERY",
        expression_context: str = "INLINE_PROJECTION_FORMULA",
    ) -> tuple[bool, str]:
        op_u = (operation or "").upper()
        et_u = (entity_type or "").upper()
        ctx_u = (expression_context or "").upper()
        is_modern = et_u in ("TRANSIENT_ANALYTICAL_QUERY", "ANALYTICAL_PROJECTION_VIEW", "PROJECTION_VIEW", "TRANSIENT_VIEW_ENTITY")
        if is_modern and ctx_u == "ANALYTICAL_FORMULA_ANNOTATION" and op_u != "DISTINCT_COUNT":
            return False, (
                f"In modern {et_u} (provider contract analytical_query), use inline expression-based "
                "@Aggregation.default: #FORMULA (ratio_of / curr_to_decfloat_amount / arithmetic), NOT classic @AnalyticsDetails.query.formula + constant carrier."
            )
        if op_u in ("PERCENTAGE", "RATIO", "SAFE_DIVIDE") and ctx_u == "ANALYTICAL_FORMULA_ANNOTATION":
            if et_u in ("BASIC_VIEW", "CUBE_VIEW", "COMPOSITE_VIEW", "DIMENSION_VIEW", "TEXT_VIEW"):
                return False, f"NDIV0/@AnalyticsDetails.query.formula is unsupported in SQL select list / {et_u}."
        if op_u == "DISTINCT_COUNT" and et_u not in (
            "TRANSIENT_ANALYTICAL_QUERY",
            "ANALYTICAL_PROJECTION_VIEW",
            "CLASSIC_ANALYTICAL_QUERY",
            "CLASSIC_ANALYTICAL_QUERY_DDIC_VIEW",
            "PROJECTION_VIEW",
            "DDIC_BASED_VIEW",
        ):
            return False, f"#COUNT_DISTINCT exception aggregation is supported only in Consumption Analytical Queries, not '{et_u}'."
        return True, ""

    @staticmethod
    def compile(
        ir: dict[str, object],
        *,
        release: str = "2023",
        target_layer: str = "CONSUMPTION",
        entity_type: str = "TRANSIENT_ANALYTICAL_QUERY",
    ) -> dict[str, object]:
        fid = str(ir.get("formula_id") or "").upper()
        op = str(ir.get("operation") or "SAFE_DIVIDE").upper()
        num = str(ir.get("numerator") or "").strip()
        den = str(ir.get("denominator") or "").strip()
        phase = str(ir.get("calculation_phase") or "POST_AGGREGATION").upper()
        sem = str(ir.get("result_semantics") or "DIMENSIONLESS").upper()
        curr_ref = str(ir.get("currency_reference") or "").strip()
        unit_ref = str(ir.get("unit_reference") or "").strip()
        alias = str(ir.get("alias") or fid or "CalculatedKPI").strip()
        num_is_curr = bool(ir.get("numerator_is_currency", False))
        den_is_curr = bool(ir.get("denominator_is_currency", False))
        layer_u = target_layer.upper()
        etype_u = entity_type.upper()
        strategy = FormulaCompiler._resolve_strategy(layer_u, etype_u)

        errors: list[str] = []
        warnings: list[str] = []
        annotations: list[str] = []
        helper_elements: list[str] = []

        if op in ("SAFE_DIVIDE", "RATIO", "PERCENTAGE", "SUBTRACT", "VARIANCE") and (not num or not den):
            errors.append(f"Formula '{fid}' ({op}) requires both non-empty numerator and denominator operands.")
        if op == "DISTINCT_COUNT" and not num:
            errors.append(f"Formula '{fid}' (DISTINCT_COUNT) requires target exceptionAggregationElement in 'numerator'.")
        if sem == "AMOUNT" and not curr_ref:
            errors.append(f"Formula '{fid}' has AMOUNT semantics but missing currency_reference.")
        if sem == "AMOUNT" and op == "PERCENTAGE":
            errors.append(f"Percentage formula '{fid}' ('{alias}') must be DIMENSIONLESS/PERCENTAGE, not AMOUNT with currency '{curr_ref}'.")
        if sem == "QUANTITY" and not unit_ref and strategy != "MODERN_ANALYTICAL_PROJECTION":
            errors.append(f"Formula '{fid}' has QUANTITY semantics but missing unit_reference.")

        if strategy == "CLASSIC_ANALYTICAL_QUERY":
            expr_ctx = "EXCEPTION_AGGREGATION" if op == "DISTINCT_COUNT" else "ANALYTICAL_FORMULA_ANNOTATION"
            if release == "2025":
                warnings.append("Classic DDIC analytical query (@Analytics.query: true) is deprecated in S/4HANA 2025; prefer TRANSIENT_ANALYTICAL_QUERY.")
        elif strategy == "MODERN_ANALYTICAL_PROJECTION":
            expr_ctx = "EXCEPTION_AGGREGATION" if op == "DISTINCT_COUNT" else "INLINE_PROJECTION_FORMULA"
        else:
            expr_ctx = "ABAP_CDS_SELECT_LIST"

        ok_ctx, ctx_err = FormulaCompiler.check_context_matrix(
            operation=op, release=release, entity_type=etype_u, expression_context=expr_ctx
        )
        if not ok_ctx:
            errors.append(ctx_err)

        if phase == "POST_AGGREGATION" and layer_u in ("BASIC", "CUBE", "COMPOSITE"):
            errors.append(
                f"Post-aggregation formula '{fid}' cannot execute in {layer_u}; place in CONSUMPTION analytical query."
            )

        if errors:
            return {
                "compiled": False,
                "strategy": strategy,
                "formula_id": fid,
                "alias": alias,
                "layer": layer_u,
                "release": release,
                "errors": errors,
                "warnings": warnings,
                "annotations": [],
                "helper_elements": [],
                "expression": "",
            }

        def _decfloat_wrap(operand: str, wrap: bool) -> str:
            op_s = operand.strip()
            if not wrap or "curr_to_decfloat_amount(" in op_s.lower():
                return op_s
            if any(ch in op_s for ch in ("-", "+", "*", "/")) and " " in op_s:
                return op_s
            return f"curr_to_decfloat_amount( {op_s} )"

        # Strategy 4: Modern Transient Analytical Projection View (provider contract analytical_query)
        if strategy == "MODERN_ANALYTICAL_PROJECTION":
            annotations.append(f"@EndUserText.label: '{alias}'")
            if op == "DISTINCT_COUNT":
                elem = num
                annotations.append("@Aggregation.default: #FORMULA")
                annotations.append(
                    "@AnalyticsDetails.exceptionAggregationSteps: "
                    f"[{{ exceptionAggregationBehavior: #COUNT_DISTINCT, exceptionAggregationElements: ['{elem}'] }}]"
                )
                return {
                    "compiled": True,
                    "strategy": strategy,
                    "formula_id": fid,
                    "alias": alias,
                    "layer": layer_u,
                    "release": release,
                    "errors": [],
                    "warnings": warnings,
                    "annotations": annotations,
                    "helper_elements": [],
                    "expression": f"cast( 1 as abap.int4 ) as {alias}",
                    "context": "EXCEPTION_AGGREGATION",
                }

            if op == "PERCENTAGE":
                pct_unit = unit_ref or "PercentUnit"
                helper_elements.append(f"  @EndUserText.label: 'Percent Unit'\n  cast( '%' as abap.unit( 3 ) ) as {pct_unit}")
                annotations.append("@Aggregation.default: #FORMULA")
                annotations.append(f"@Semantics.quantity.unitOfMeasure: '{pct_unit}'")
                num_expr = _decfloat_wrap(num, num_is_curr)
                den_expr = _decfloat_wrap(den, den_is_curr)
                return {
                    "compiled": True,
                    "strategy": strategy,
                    "formula_id": fid,
                    "alias": alias,
                    "layer": layer_u,
                    "release": release,
                    "errors": [],
                    "warnings": warnings,
                    "annotations": annotations,
                    "helper_elements": helper_elements,
                    "expression": f"ratio_of( portion => {num_expr}, total => {den_expr} ) * 100 as {alias}",
                    "context": "INLINE_PROJECTION_FORMULA",
                }

            if op in ("SAFE_DIVIDE", "RATIO"):
                annotations.append("@Aggregation.default: #FORMULA")
                if sem == "QUANTITY":
                    calc_unit = unit_ref or "CalcPriceUnit"
                    helper_elements.append(f"  @EndUserText.label: 'Calculated Price Unit'\n  virtual {calc_unit} : dd_cds_calculated_unit")
                    annotations.append(f"@Semantics.quantity.unitOfMeasure: '{calc_unit}'")
                elif sem == "AMOUNT" and curr_ref:
                    annotations.append(f"@Semantics.amount.currencyCode: '{curr_ref}'")
                num_expr = _decfloat_wrap(num, num_is_curr)
                den_expr = _decfloat_wrap(den, den_is_curr)
                return {
                    "compiled": True,
                    "strategy": strategy,
                    "formula_id": fid,
                    "alias": alias,
                    "layer": layer_u,
                    "release": release,
                    "errors": [],
                    "warnings": warnings,
                    "annotations": annotations,
                    "helper_elements": helper_elements,
                    "expression": f"ratio_of( portion => {num_expr}, total => {den_expr} ) as {alias}",
                    "context": "INLINE_PROJECTION_FORMULA",
                }

            if op in ("SUBTRACT", "VARIANCE"):
                annotations.append("@Aggregation.default: #FORMULA")
                if sem == "AMOUNT" and curr_ref:
                    annotations.append(f"@Semantics.amount.currencyCode: '{curr_ref}'")
                elif sem == "QUANTITY" and unit_ref:
                    annotations.append(f"@Semantics.quantity.unitOfMeasure: '{unit_ref}'")
                num_expr = _decfloat_wrap(num, num_is_curr)
                den_expr = _decfloat_wrap(den, den_is_curr)
                return {
                    "compiled": True,
                    "strategy": strategy,
                    "formula_id": fid,
                    "alias": alias,
                    "layer": layer_u,
                    "release": release,
                    "errors": [],
                    "warnings": warnings,
                    "annotations": annotations,
                    "helper_elements": [],
                    "expression": f"( {num_expr} - {den_expr} ) as {alias}",
                    "context": "INLINE_PROJECTION_FORMULA",
                }

        # Strategy 3: Classic DDIC Analytical Query (@Analytics.query: true + @AnalyticsDetails.query.formula)
        if strategy == "CLASSIC_ANALYTICAL_QUERY":
            agg_formula_ann = "@DefaultAggregation: #FORMULA"
            annotations.append(f"@EndUserText.label: '{alias}'")
            if sem == "AMOUNT" and curr_ref:
                annotations.append(f"@Semantics.amount.currencyCode: '{curr_ref}'")
            elif sem == "QUANTITY" and unit_ref:
                annotations.append(f"@Semantics.quantity.unitOfMeasure: '{unit_ref}'")

            if op == "DISTINCT_COUNT":
                elem = num
                annotations.append(agg_formula_ann)
                annotations.append(
                    "@AnalyticsDetails.exceptionAggregationSteps: "
                    f"[{{ exceptionAggregationBehavior: #COUNT_DISTINCT, exceptionAggregationElements: ['{elem}'] }}]"
                )
                annotations.append("@AnalyticsDetails.query.formula: '1'")
                return {
                    "compiled": True,
                    "strategy": strategy,
                    "formula_id": fid,
                    "alias": alias,
                    "layer": layer_u,
                    "release": release,
                    "errors": [],
                    "warnings": warnings,
                    "annotations": annotations,
                    "helper_elements": [],
                    "expression": f"cast( 1 as abap.int4 ) as {alias}",
                    "context": "EXCEPTION_AGGREGATION",
                }
            if op == "PERCENTAGE":
                annotations.append(agg_formula_ann)
                annotations.append(f"@AnalyticsDetails.query.formula: 'NDIV0( ( {num} ) / ( {den} ) ) * 100'")
                return {
                    "compiled": True,
                    "strategy": strategy,
                    "formula_id": fid,
                    "alias": alias,
                    "layer": layer_u,
                    "release": release,
                    "errors": [],
                    "warnings": warnings,
                    "annotations": annotations,
                    "helper_elements": [],
                    "expression": f"cast( 0 as abap.decfloat34 ) as {alias}",
                    "context": "ANALYTICAL_FORMULA_ANNOTATION",
                }
            if op in ("SAFE_DIVIDE", "RATIO"):
                annotations.append(agg_formula_ann)
                annotations.append(f"@AnalyticsDetails.query.formula: 'NDIV0( ( {num} ) / ( {den} ) )'")
                return {
                    "compiled": True,
                    "strategy": strategy,
                    "formula_id": fid,
                    "alias": alias,
                    "layer": layer_u,
                    "release": release,
                    "errors": [],
                    "warnings": warnings,
                    "annotations": annotations,
                    "helper_elements": [],
                    "expression": f"cast( 0 as abap.decfloat34 ) as {alias}",
                    "context": "ANALYTICAL_FORMULA_ANNOTATION",
                }
            if op in ("SUBTRACT", "VARIANCE"):
                annotations.append(agg_formula_ann)
                annotations.append(f"@AnalyticsDetails.query.formula: '( {num} ) - ( {den} )'")
                return {
                    "compiled": True,
                    "strategy": strategy,
                    "formula_id": fid,
                    "alias": alias,
                    "layer": layer_u,
                    "release": release,
                    "errors": [],
                    "warnings": warnings,
                    "annotations": annotations,
                    "helper_elements": [],
                    "expression": f"cast( 0 as abap.decfloat34 ) as {alias}",
                    "context": "ANALYTICAL_FORMULA_ANNOTATION",
                }

        # Strategies 1 & 2: BASIC_COMPOSITE_SQL and CUBE_EXPRESSION (NEVER emit NDIV0 or ratio_of here!)
        if op in ("SAFE_DIVIDE", "RATIO"):
            expr = f"case when {den} <> 0 then division( {num}, {den}, 4 ) else cast( 0 as abap.dec(15,4) ) end as {alias}"
        elif op == "PERCENTAGE":
            expr = f"case when {den} <> 0 then division( {num} * 100, {den}, 2 ) else cast( 0 as abap.dec(15,2) ) end as {alias}"
        elif op == "SUBTRACT":
            annotations.append("@Aggregation.default: #SUM")
            if curr_ref:
                annotations.append(f"@Semantics.amount.currencyCode: '{curr_ref}'")
            expr = f"( {num} - {den} ) as {alias}"
        elif op == "SNAPSHOT":
            annotations.append("@Aggregation.default: #NONE")
            if curr_ref:
                annotations.append(f"@Semantics.amount.currencyCode: '{curr_ref}'")
            expr = (
                f"case when PostingDate <= $parameters.P_KeyDate and "
                f"( ClearingDate is initial or ClearingDate > $parameters.P_KeyDate ) "
                f"then {num} else cast( 0 as abap.curr(15,2) ) end as {alias}"
            )
        else:
            expr = f"{num} as {alias}"

        return {
            "compiled": True,
            "strategy": strategy,
            "formula_id": fid,
            "alias": alias,
            "layer": layer_u,
            "release": release,
            "errors": [],
            "warnings": warnings,
            "annotations": annotations,
            "helper_elements": [],
            "expression": expr,
            "context": "ABAP_CDS_SELECT_LIST",
        }


def get_formula_documentation_audit() -> list[dict[str, object]]:
    """Structured SAP S/4HANA 2023 & 2025 analytical formula audit without claiming SAP compiler execution."""
    return [
        {
            "feature": "ratio_of( portion => ..., total => ... )",
            "releases": ["2023", "2025"],
            "supported_context": "TRANSIENT_ANALYTICAL_QUERY (define transient view entity ... provider contract analytical_query)",
            "unsupported_context": ["BASIC_VIEW", "COMPOSITE_VIEW", "CUBE_VIEW", "CLASSIC_ANALYTICAL_QUERY"],
            "argument_and_result_types": "Accepts numeric/decfloat34 operands (CURR must be wrapped via curr_to_decfloat_amount); returns abap.decfloat34.",
            "zero_denominator_and_null_behavior": "Post-aggregation analytical runtime evaluation guards zero total cleanly without division dump.",
            "sap_documentation_reference": "ABAP CDS Analytical Projection Views — ratio_of Built-In Analytical Scalar Function",
            "verification_status": "DOCUMENTATION_VERIFIED",
            "requires_sap_syntax_verification": True,
        },
        {
            "feature": "NDIV0( expr )",
            "releases": ["2023"],
            "deprecated_in": ["2025"],
            "supported_context": "Classic @AnalyticsDetails.query.formula annotation string on DDIC-based @Analytics.query: true view",
            "unsupported_context": ["ABAP_CDS_SELECT_LIST", "VIEW_ENTITY", "TRANSIENT_ANALYTICAL_QUERY"],
            "argument_and_result_types": "BW analytical formula string operator returning decfloat34 inside Analytical Engine.",
            "zero_denominator_and_null_behavior": "Returns 0 on zero denominator when evaluated inside classic Analytical Engine.",
            "sap_documentation_reference": "SAP BW / Classic CDS Analytical Query @AnalyticsDetails.query.formula Operators",
            "verification_status": "DOCUMENTATION_VERIFIED",
            "requires_sap_syntax_verification": True,
        },
        {
            "feature": "CURR_TO_DECFLOAT_AMOUNT( curr )",
            "releases": ["2023", "2025"],
            "supported_context": ["ABAP_CDS_SELECT_LIST", "TRANSIENT_ANALYTICAL_QUERY"],
            "unsupported_context": ["QUAN operands (accepts CURR only)"],
            "argument_and_result_types": "Input ABAP CURR -> Output abap.decfloat34.",
            "zero_denominator_and_null_behavior": "Preserves NULL.",
            "sap_documentation_reference": "ABAP CDS Amount Conversion Function curr_to_decfloat_amount",
            "verification_status": "DOCUMENTATION_VERIFIED",
            "requires_sap_syntax_verification": True,
        },
        {
            "feature": "GET_NUMERIC_VALUE( curr_or_quan )",
            "releases": ["2023", "2025"],
            "supported_context": ["ABAP_CDS_SELECT_LIST", "TRANSIENT_ANALYTICAL_QUERY"],
            "argument_and_result_types": "Strips CUKY/UNIT reference returning packed DEC; prefer curr_to_decfloat_amount for CURR in ratio_of.",
            "zero_denominator_and_null_behavior": "Preserves NULL; sensitive to operand decimal scaling across S/4HANA SP levels.",
            "sap_documentation_reference": "ABAP CDS Numeric Conversion Function get_numeric_value (Reference & DDIC check advised)",
            "verification_status": "REQUIRES_SAP_SYNTAX_VERIFICATION",
            "requires_sap_syntax_verification": True,
        },
        {
            "feature": "@AnalyticsDetails.exceptionAggregationSteps (#COUNT_DISTINCT)",
            "releases": ["2023", "2025"],
            "supported_context": ["TRANSIENT_ANALYTICAL_QUERY", "CLASSIC_ANALYTICAL_QUERY"],
            "argument_and_result_types": "Properties: exceptionAggregationBehavior (#COUNT_DISTINCT/#SUM/#AVG/#MIN/#MAX/#COUNT/#FIRST/#LAST) & exceptionAggregationElements (['Elem']); carrier cast( 1 as abap.int4 ) + @Aggregation.default: #FORMULA.",
            "zero_denominator_and_null_behavior": "Distinct count evaluates over non-null projected key values; NULL elements omitted from distinct set.",
            "sap_documentation_reference": "SAP AnalyticsDetails Exception Aggregation Annotation Contract",
            "verification_status": "DOCUMENTATION_VERIFIED",
            "requires_sap_syntax_verification": True,
        },
        {
            "feature": "virtual <Unit> : dd_cds_calculated_unit & % unit",
            "releases": ["2023", "2025"],
            "supported_context": ["TRANSIENT_ANALYTICAL_QUERY"],
            "argument_and_result_types": "Bind ratio/price fields via @Semantics.quantity.unitOfMeasure: 'CalcPriceUnit' (never @Semantics.amount.currencyCode); percentages use cast('%' as abap.unit(3)) as PercentUnit.",
            "zero_denominator_and_null_behavior": "Derived dynamically by Analytical Engine from numerator/denominator currencies/units.",
            "sap_documentation_reference": "SAP CDS Analytical Query Calculated Unit Element (dd_cds_calculated_unit)",
            "verification_status": "REQUIRES_SAP_SYNTAX_VERIFICATION",
            "requires_sap_syntax_verification": True,
        },
        {
            "feature": "$projection.<Element> & Parameterized Projection",
            "releases": ["2023", "2025"],
            "supported_context": ["VIEW_ENTITY", "TRANSIENT_ANALYTICAL_QUERY"],
            "argument_and_result_types": "References sibling projected element (e.g. $projection.DistinctBillingDocumentCount); parameter forwarding P_X : $parameters.P_X.",
            "zero_denominator_and_null_behavior": "Acyclic sibling evaluation.",
            "sap_documentation_reference": "ABAP CDS Projection View $projection Path & Parameters",
            "verification_status": "DOCUMENTATION_VERIFIED",
            "requires_sap_syntax_verification": True,
        },
    ]

