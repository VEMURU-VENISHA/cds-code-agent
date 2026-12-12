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
        "reason": "NDIV0 is an Analytical Query / BW formula operator, NOT a valid ABAP CDS DDL SQL scalar function.",
        "known_errors": ["ERR_NDIV0_UNKNOWN"],
        "verification_status": VerificationStatus.UNSUPPORTED,
    },
}


def get_function_and_expression_rules() -> list[KnowledgeRule]:
    return [
        KnowledgeRule(
            rule_id="FUNC_NO_NDIV0_IN_DDL",
            registry="functions",
            description="NDIV0 is invalid in ABAP CDS DDL. Use explicit CASE WHEN denominator <> 0 THEN ... ELSE cast( 0 as abap.dec(15,2) ) END.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE, CDSLayer.BASIC],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            known_errors=["ERR_NDIV0_UNKNOWN"],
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
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="EXPR_TYPED_LITERALS_REQUIRED",
            registry="typed_literals",
            description="In ABAP CDS view entity expressions (especially CASE branches and arithmetic with CURR/DEC), use typed literals like cast( 0 as abap.dec(15,2) ) or abap.dec'0.00' instead of bare 0 where type inference conflicts.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY],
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
