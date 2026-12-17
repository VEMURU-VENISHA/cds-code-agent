"""Function, expression, and typed-literal knowledge registries."""

from app.knowledge.schema import KnowledgeRule
from app.models.common import CDSEntityType, CDSLayer, VerificationStatus

CDS_FUNCTION_SIGNATURES: dict[str, dict[str, object]] = {
    "SUM": {
        "supported": True,
        "min_args": 1,
        "max_args": 1,
        "arg_types": ["CURR", "QUAN", "DEC", "DECFLOAT16", "DECFLOAT34", "INT4", "INT8", "FLTP"],
        "requires_group_by": True,
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "MIN": {
        "supported": True,
        "min_args": 1,
        "max_args": 1,
        "requires_group_by": True,
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "MAX": {
        "supported": True,
        "min_args": 1,
        "max_args": 1,
        "requires_group_by": True,
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "COUNT": {
        "supported": True,
        "min_args": 1,
        "max_args": 1,
        "requires_group_by": True,
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "CAST": {
        "supported": True,
        "min_args": 1,
        "max_args": 1,
        "syntax": "cast( <expr> as <abap_type> [preserving type] )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "COALESCE": {
        "supported": True,
        "min_args": 2,
        "max_args": 2,
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "CONCAT": {
        "supported": True,
        "min_args": 2,
        "max_args": 2,
        "arg_types": ["CHAR", "SSTRING"],
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "SUBSTRING": {
        "supported": True,
        "min_args": 3,
        "max_args": 3,
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "ROUND": {
        "supported": True,
        "min_args": 2,
        "max_args": 2,
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "DIVISION": {
        "supported": True,
        "min_args": 3,
        "max_args": 3,
        "syntax": "division( dividend, divisor, decimals )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "CURRENCY_CONVERSION": {
        "supported": True,
        "named_args": True,
        "required_params": ["amount", "source_currency", "target_currency", "exchange_rate_date"],
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "UNIT_CONVERSION": {
        "supported": True,
        "named_args": True,
        "required_params": ["quantity", "source_unit", "target_unit"],
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "CURR_TO_DECFLOAT_AMOUNT": {
        "supported": True,
        "min_args": 1,
        "max_args": 1,
        "arg_types": ["CURR"],
        "return_type": "DECFLOAT34",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "GET_NUMERIC_VALUE": {
        "supported": True,
        "min_args": 1,
        "max_args": 1,
        "arg_types": ["CURR", "QUAN"],
        "known_errors": ["ERR_GET_NUMERIC_VALUE_PARAM"],
        "verification_status": VerificationStatus.REFERENCE_VERIFIED,
    },
    "NDIV0": {
        "supported": False,
        "supported_releases": ["2023", "2025"],
        "supported_expression_contexts": ["ANALYTICAL_FORMULA_ANNOTATION"],
        "unsupported_expression_contexts": ["ABAP_CDS_SELECT_LIST", "VIEW_ENTITY"],
        "return_type": "DECFLOAT34",
        "reason": "NDIV0 is an Analytical Query / BW formula operator inside @AnalyticsDetails.query.formula ONLY, NOT a valid ABAP CDS DDL SQL scalar function.",
        "known_errors": ["ERR_NDIV0_UNKNOWN"],
        "verification_status": VerificationStatus.UNSUPPORTED,
    },
    "DATS_DAYS_BETWEEN": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "supported_expression_contexts": ["ABAP_CDS_SELECT_LIST", "VIEW_ENTITY"],
        "min_args": 2,
        "max_args": 2,
        "arg_types": ["DATS", "DATS"],
        "return_type": "INT4",
        "syntax": "dats_days_between( date1, date2 )",
        "null_behavior": "Returns NULL if either date is NULL/invalid.",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "DATS_ADD_DAYS": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "supported_expression_contexts": ["ABAP_CDS_SELECT_LIST", "VIEW_ENTITY"],
        "min_args": 3,
        "max_args": 3,
        "arg_types": ["DATS", "INT4", "CHAR"],
        "return_type": "DATS",
        "syntax": "dats_add_days( date, days, 'INITIAL' )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "DATS_ADD_MONTHS": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "supported_expression_contexts": ["ABAP_CDS_SELECT_LIST", "VIEW_ENTITY"],
        "min_args": 3,
        "max_args": 3,
        "arg_types": ["DATS", "INT4", "CHAR"],
        "return_type": "DATS",
        "syntax": "dats_add_months( date, months, 'INITIAL' )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "DATS_IS_VALID": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "supported_expression_contexts": ["ABAP_CDS_SELECT_LIST", "VIEW_ENTITY"],
        "min_args": 1,
        "max_args": 1,
        "arg_types": ["DATS"],
        "return_type": "INT4",
        "syntax": "dats_is_valid( date )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "ABS": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "min_args": 1,
        "max_args": 1,
        "arg_types": ["CURR", "QUAN", "DEC", "DECFLOAT16", "DECFLOAT34", "INT1", "INT2", "INT4", "INT8", "FLTP"],
        "return_type": "PRESERVES_INPUT",
        "syntax": "abs( expr )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "CEIL": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "min_args": 1,
        "max_args": 1,
        "arg_types": ["DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"],
        "return_type": "DEC",
        "syntax": "ceil( expr )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "FLOOR": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "min_args": 1,
        "max_args": 1,
        "arg_types": ["DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"],
        "return_type": "DEC",
        "syntax": "floor( expr )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "MOD": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "min_args": 2,
        "max_args": 2,
        "arg_types": ["INT1", "INT2", "INT4", "INT8"],
        "return_type": "INT4",
        "syntax": "mod( expr1, expr2 )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "DIV": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "min_args": 2,
        "max_args": 2,
        "arg_types": ["INT1", "INT2", "INT4", "INT8", "DEC"],
        "return_type": "INT4",
        "syntax": "div( expr1, expr2 )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "LENGTH": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "min_args": 1,
        "max_args": 1,
        "arg_types": ["CHAR", "SSTRING", "STRING", "NUMC"],
        "return_type": "INT4",
        "syntax": "length( expr )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "UPPER": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "min_args": 1,
        "max_args": 1,
        "arg_types": ["CHAR", "SSTRING"],
        "return_type": "CHAR",
        "syntax": "upper( expr )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "LOWER": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "min_args": 1,
        "max_args": 1,
        "arg_types": ["CHAR", "SSTRING"],
        "return_type": "CHAR",
        "syntax": "lower( expr )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
    "CONCAT_WITH_SPACE": {
        "supported": True,
        "supported_releases": ["2023", "2025"],
        "min_args": 3,
        "max_args": 3,
        "arg_types": ["CHAR", "CHAR", "INT4"],
        "return_type": "CHAR",
        "syntax": "concat_with_space( arg1, arg2, 1 )",
        "verification_status": VerificationStatus.DOCUMENTATION_VERIFIED,
    },
}


def check_function_usage(
    function_name: str,
    *,
    release: str = "2023",
    expression_context: str = "ABAP_CDS_SELECT_LIST",
) -> dict[str, object]:
    """Validate whether a CDS function is supported for a given release and expression context."""
    fn = function_name.strip().upper()
    sig = CDS_FUNCTION_SIGNATURES.get(fn)
    if not sig:
        return {"function_name": fn, "supported": False, "status": "UNKNOWN", "reason": f"Function '{fn}' is not registered."}
    unsup = [str(c).upper() for c in (sig.get("unsupported_expression_contexts") or [])]  # type: ignore[union-attr]
    if expression_context.upper() in unsup:
        return {
            "function_name": fn,
            "supported": False,
            "status": "UNSUPPORTED",
            "reason": str(sig.get("reason") or f"{fn} unsupported in {expression_context}."),
        }
    sup_ctx = [str(c).upper() for c in (sig.get("supported_expression_contexts") or [])]  # type: ignore[union-attr]
    if sup_ctx and expression_context.upper() not in sup_ctx:
        return {
            "function_name": fn,
            "supported": False,
            "status": "UNSUPPORTED",
            "reason": f"{fn} is only verified in {sup_ctx}, not {expression_context}.",
        }
    if not bool(sig.get("supported")) and expression_context.upper() != "ANALYTICAL_FORMULA_ANNOTATION":
        return {"function_name": fn, "supported": False, "status": "UNSUPPORTED", "reason": str(sig.get("reason") or "Unsupported.")}
    rels = sig.get("supported_releases") or ["2023", "2025"]
    if release not in rels:  # type: ignore[operator]
        return {"function_name": fn, "supported": False, "status": "UNSUPPORTED", "reason": f"{fn} unsupported in release {release}."}
    return {"function_name": fn, "supported": True, "status": "SUPPORTED", "signature": sig}


def get_function_and_expression_rules() -> list[KnowledgeRule]:
    return [
        KnowledgeRule(
            rule_id="FUNC_NO_NDIV0_IN_DDL",
            registry="functions",
            description="NDIV0 is invalid in ABAP CDS DDL SQL expressions. Use CASE WHEN denominator <> 0 THEN division(...) ELSE cast( 0 as abap.dec(15,2) ) END; only use NDIV0 inside Consumption @AnalyticsDetails.query.formula annotations.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE, CDSLayer.BASIC],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            syntax_template="case when <Denom> <> 0 then division(<Num>, <Denom>, 4) else cast( 0 as abap.dec(15,4) ) end",
            validation_logic="Reject ndiv0( inside ABAP_CDS_SELECT_LIST for BASIC/COMPOSITE/CUBE/VIEW_ENTITY.",
            known_errors=["ERR_NDIV0_UNKNOWN"],
            correct_examples=["case when Revenue <> 0 then division( GrossProfit, Revenue, 4 ) else cast( 0 as abap.dec(15,4) ) end"],
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="FUNC_CURRENCY_CONVERSION",
            registry="functions",
            description="Use standard CDS currency_conversion() with verified amount, source_currency, target_currency, exchange_rate_date, and optional exchange_rate_type.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            syntax_template=(
                "currency_conversion( amount => <Amount>, source_currency => <SrcCurr>, "
                "target_currency => $parameters.P_DisplayCurrency, "
                "exchange_rate_date => <DateField>, "
                "exchange_rate_type => $parameters.P_ExchangeRateType, "
                "error_handling => 'SET_TO_NULL' )"
            ),
            validation_logic="Ensure amount is CURR, source_currency/target_currency are CUKY, and output carries @Semantics.amount.currencyCode.",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="EXPR_TYPED_LITERALS_REQUIRED",
            registry="typed_literals",
            description="In ABAP CDS view entity expressions (especially CASE branches and arithmetic with CURR/DEC), use typed literals like cast( 0 as abap.dec(15,2) ) or abap.dec'0.00' instead of bare 0 where type inference conflicts.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY],
            syntax_template="cast( 0 as abap.dec(15,2) )",
            known_errors=["ERR_TYPED_LITERAL_ZERO"],
            correct_examples=["cast( 0 as abap.curr(15,2) )", "abap.int4'1'"],
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="EXPR_CASE_MEASURE_BRANCHES",
            registry="expressions",
            description="In measure-related CASE expressions, all THEN/ELSE branches must return compatible numeric/formula types and not mix incompatible units or untyped literals.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            known_errors=["ERR_CASE_MEASURE_BRANCH"],
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
        ),
    ]
