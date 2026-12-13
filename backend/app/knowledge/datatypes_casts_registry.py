"""ABAP CDS data type and CAST compatibility matrix."""

from app.knowledge.schema import KnowledgeRule
from app.models.common import CDSEntityType, CDSLayer, VerificationStatus

# Verified ABAP CDS type catalog (aligned with data_types.json & SAP ABAP CDS documentation)
ABAP_DATA_TYPES: dict[str, dict[str, object]] = {
    "CHAR": {"numeric": False, "additive": False, "requires_semantic": None, "arithmetic": False},
    "NUMC": {"numeric": False, "additive": False, "requires_semantic": None, "arithmetic": False},
    "CLNT": {"numeric": False, "additive": False, "requires_semantic": None, "arithmetic": False},
    "LANG": {"numeric": False, "additive": False, "requires_semantic": "Semantics.language", "arithmetic": False},
    "DATS": {"numeric": False, "additive": False, "requires_semantic": None, "arithmetic": False},
    "DATN": {"numeric": False, "additive": False, "requires_semantic": None, "arithmetic": False},
    "TIMS": {"numeric": False, "additive": False, "requires_semantic": None, "arithmetic": False},
    "INT1": {"numeric": True, "additive": True, "requires_semantic": None, "arithmetic": True},
    "INT2": {"numeric": True, "additive": True, "requires_semantic": None, "arithmetic": True},
    "INT4": {"numeric": True, "additive": True, "requires_semantic": None, "arithmetic": True},
    "INT8": {"numeric": True, "additive": True, "requires_semantic": None, "arithmetic": True},
    "DEC": {"numeric": True, "additive": True, "requires_semantic": None, "arithmetic": True},
    "DECFLOAT16": {"numeric": True, "additive": True, "requires_semantic": None, "arithmetic": True},
    "DECFLOAT34": {"numeric": True, "additive": True, "requires_semantic": None, "arithmetic": True},
    "FLTP": {"numeric": True, "additive": True, "requires_semantic": None, "arithmetic": True},
    "CURR": {"numeric": True, "additive": True, "requires_semantic": "Semantics.amount.currencyCode", "arithmetic": True},
    "CUKY": {"numeric": False, "additive": False, "requires_semantic": "Semantics.currencyCode", "arithmetic": False},
    "QUAN": {"numeric": True, "additive": True, "requires_semantic": "Semantics.quantity.unitOfMeasure", "arithmetic": True},
    "UNIT": {"numeric": False, "additive": False, "requires_semantic": "Semantics.unitOfMeasure", "arithmetic": False},
    "STRING": {"numeric": False, "additive": False, "requires_semantic": None, "arithmetic": False},
    "SSTRING": {"numeric": False, "additive": False, "requires_semantic": None, "arithmetic": False},
}

# Context-aware ABAP CDS CAST compatibility matrix (SAP S/4HANA View Entity & DDIC View)
# Note: Direct CURR/QUAN -> DECFLOAT34 is UNSUPPORTED; use two-step CURR -> DEC -> DECFLOAT34
# or curr_to_decfloat_amount() / get_numeric_value().
CAST_MATRIX: dict[str, set[str]] = {
    "CHAR": {"CHAR", "SSTRING", "NUMC", "DATS", "TIMS", "CUKY", "UNIT", "LANG"},
    "SSTRING": {"CHAR", "SSTRING"},
    "CLNT": {"CLNT", "CHAR"},
    "LANG": {"LANG", "CHAR"},
    "NUMC": {"NUMC", "CHAR", "INT4", "INT8", "DEC"},
    "DATS": {"DATS", "CHAR", "NUMC", "DATN"},
    "DATN": {"DATN", "DATS", "CHAR"},
    "TIMS": {"TIMS", "CHAR", "NUMC"},
    "INT1": {"INT1", "INT2", "INT4", "INT8", "DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"},
    "INT2": {"INT2", "INT4", "INT8", "DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"},
    "INT4": {"INT4", "INT8", "DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"},
    "INT8": {"INT8", "DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"},
    "DEC": {"DEC", "DECFLOAT16", "DECFLOAT34", "FLTP", "CURR", "QUAN"},
    "DECFLOAT16": {"DECFLOAT16", "DECFLOAT34", "FLTP"},
    "DECFLOAT34": {"DECFLOAT34", "FLTP"},
    "FLTP": {"FLTP", "DECFLOAT34"},
    "CURR": {"CURR", "DEC"},
    "QUAN": {"QUAN", "DEC"},
    # In ABAP CDS View Entities, casting CUKY/UNIT to CHAR or numeric is restricted.
    "CUKY": {"CUKY"},
    "UNIT": {"UNIT"},
}


def normalize_abap_type(raw_type: str) -> str:
    """Normalize abap.char(5) / CURR / vdm_v_display_currency -> canonical base type."""
    t = raw_type.strip().upper()
    if t in ("VDM_V_DISPLAY_CURRENCY", "WAERS", "WAERK"):
        return "CUKY"
    if t in ("KURST",):
        return "CHAR"
    if t in ("MEINS", "VRKME"):
        return "UNIT"
    if t.startswith("ABAP."):
        t = t[5:]
    t = t.split("(")[0].strip()
    return t


def evaluate_cast_compatibility(
    source_type: str,
    target_type: str,
    entity_type: CDSEntityType = CDSEntityType.VIEW_ENTITY,
    sap_release: str = "",
) -> tuple[bool, str, str]:
    """Evaluate CAST compatibility with context & release awareness.

    Returns (allowed, status, reason) where status is 'ALLOWED', 'FORBIDDEN', or 'UNKNOWN'.
    """
    src = normalize_abap_type(source_type)
    tgt = normalize_abap_type(target_type)
    if src == "UNKNOWN" or tgt == "UNKNOWN":
        return (
            False,
            "UNKNOWN",
            f"Cannot verify CAST compatibility: source='{src}', target='{tgt}' (DDIC metadata required).",
        )
    if src == tgt:
        return True, "ALLOWED", f"Identity cast {src} -> {tgt} is compatible."

    if src in ("CURR", "QUAN") and tgt in ("DECFLOAT16", "DECFLOAT34", "FLTP"):
        alt = "curr_to_decfloat_amount() or cast(cast(x as abap.dec(15,2)) as abap.decfloat34)" if src == "CURR" else "get_numeric_value() or cast(cast(x as abap.dec(13,3)) as abap.decfloat34)"
        return (
            False,
            "FORBIDDEN",
            f"Direct CAST from {src} to {tgt} is UNSUPPORTED in {entity_type.value}; use {alt}.",
        )

    allowed_targets = CAST_MATRIX.get(src)
    if allowed_targets is None:
        return (
            False,
            "UNKNOWN",
            f"Source type '{src}' is not in verified ABAP CDS CAST matrix (release '{sap_release or 'UNSPECIFIED'}').",
        )
    if tgt in allowed_targets:
        return True, "ALLOWED", f"CAST {src} -> {tgt} is compatible in {entity_type.value}."

    return (
        False,
        "FORBIDDEN",
        f"CAST from {src} to {tgt} is not supported in {entity_type.value}"
        + (f" (SAP release {sap_release})" if sap_release else "")
        + ".",
    )


def is_cast_compatible(source_type: str, target_type: str) -> bool:
    allowed, _, _ = evaluate_cast_compatibility(source_type, target_type)
    return allowed


def infer_expression_type(expr: str, field_types: dict[str, str]) -> str:
    """Infer canonical ABAP CDS result type for literals, CAST, functions, CASE, and arithmetic."""
    import re

    e = (expr or "").strip()
    if not e:
        return "UNKNOWN"
    tl_m = re.match(r"(?is)^abap\.([a-z0-9_]+)(?:\([^)]*\))?\s*'", e)
    if tl_m:
        return normalize_abap_type(tl_m.group(1))
    if e.startswith("'") and e.endswith("'"):
        return "CHAR"
    if re.fullmatch(r"[+-]?\d+", e):
        return "INT4"
    if re.fullmatch(r"[+-]?\d+\.\d+", e):
        return "DEC"
    low = e.lower()
    if low.startswith("cast(") and " as " in low:
        as_m = re.search(r"(?is)\bas\s+(abap\.[a-z0-9_]+(?:\([^)]*\))?|[a-z0-9_]+)\s*\)$", e)
        if as_m:
            return normalize_abap_type(as_m.group(1))
    if "curr_to_decfloat_amount(" in low or "get_numeric_value(" in low or "division(" in low:
        return "DECFLOAT34"
    if "currency_conversion(" in low:
        return "CURR"
    if "unit_conversion(" in low:
        return "QUAN"
    if "dats_days_between(" in low or low.startswith("count(") or low.startswith("count("):
        return "INT4"
    if re.match(r"(?is)^[A-Za-z_][A-Za-z0-9_\.]*$", e):
        key = e.split(".")[-1].upper()
        for k, v in field_types.items():
            if k.upper() == key:
                return normalize_abap_type(v)
    if "/" in e:
        return "DECFLOAT34"
    if any(op in e for op in ("+", "-", "*")):
        for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", e):
            t = field_types.get(tok.upper()) or field_types.get(tok)
            if t:
                nt = normalize_abap_type(t)
                if nt in ("DECFLOAT34", "CURR", "QUAN", "DEC", "INT4", "INT8"):
                    return nt
    return "UNKNOWN"


def get_datatype_and_cast_rules() -> list[KnowledgeRule]:
    return [
        KnowledgeRule(
            rule_id="DT_CURR_REQUIRES_CUKY_REF",
            registry="data_types",
            description="CURR fields in Cube projections require @Semantics.amount.currencyCode referencing a CUKY field.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE, CDSLayer.BASIC],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            data_type_restrictions=["CURR"],
            syntax_template="@Semantics.amount.currencyCode: '<CurrencyField>'",
            validation_logic="Check currency_reference points to a projected field of type CUKY.",
            known_errors=["ERR_MISSING_CURRENCY_REF"],
            correct_examples=["@Semantics.amount.currencyCode: 'TransactionCurrency'\nNetAmount"],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="DT_QUAN_REQUIRES_UNIT_REF",
            registry="data_types",
            description="QUAN fields in Cube projections require @Semantics.quantity.unitOfMeasure referencing a UNIT field.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE, CDSLayer.BASIC],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            data_type_restrictions=["QUAN"],
            syntax_template="@Semantics.quantity.unitOfMeasure: '<UnitField>'",
            validation_logic="Check quantity_reference points to a projected field of type UNIT.",
            known_errors=["ERR_MISSING_UNIT_REF"],
            correct_examples=["@Semantics.quantity.unitOfMeasure: 'BillingQuantityUnit'\nBillingQuantity"],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="CAST_NO_CUKY_ARBITRARY",
            registry="cast_compatibility",
            description="Do not CAST CUKY or UNIT fields into numeric or arbitrary character types in CDS View Entities.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            data_type_restrictions=["CUKY", "UNIT"],
            validation_logic="Evaluate cast compatibility via evaluate_cast_compatibility().",
            known_errors=["ERR_CAST_CUKY_NOT_SUPPORTED"],
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="CAST_NO_DIRECT_CURR_TO_DECFLOAT34",
            registry="cast_compatibility",
            description="Direct cast(CURR as abap.decfloat34) is unsupported; use curr_to_decfloat_amount() or two-step cast via abap.dec.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE, CDSLayer.BASIC],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            data_type_restrictions=["CURR", "QUAN", "DECFLOAT34"],
            syntax_template="curr_to_decfloat_amount( NetAmount )",
            correct_examples=["cast( cast( NetAmount as abap.dec(15,2) ) as abap.decfloat34 )", "curr_to_decfloat_amount( NetAmount )"],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
    ]
