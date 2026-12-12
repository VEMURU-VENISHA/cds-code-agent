"""ABAP CDS data type and CAST compatibility matrix."""

from app.knowledge.schema import KnowledgeRule
from app.models.common import CDSEntityType, CDSLayer, VerificationStatus

# Verified ABAP CDS type catalog
ABAP_DATA_TYPES: dict[str, dict[str, object]] = {
    "CHAR": {"numeric": False, "additive": False, "requires_semantic": None},
    "NUMC": {"numeric": False, "additive": False, "requires_semantic": None},
    "DATS": {"numeric": False, "additive": False, "requires_semantic": None},
    "TIMS": {"numeric": False, "additive": False, "requires_semantic": None},
    "INT1": {"numeric": True, "additive": True, "requires_semantic": None},
    "INT2": {"numeric": True, "additive": True, "requires_semantic": None},
    "INT4": {"numeric": True, "additive": True, "requires_semantic": None},
    "INT8": {"numeric": True, "additive": True, "requires_semantic": None},
    "DEC": {"numeric": True, "additive": True, "requires_semantic": None},
    "DECFLOAT16": {"numeric": True, "additive": True, "requires_semantic": None},
    "DECFLOAT34": {"numeric": True, "additive": True, "requires_semantic": None},
    "FLTP": {"numeric": True, "additive": True, "requires_semantic": None},
    "CURR": {"numeric": True, "additive": True, "requires_semantic": "Semantics.amount.currencyCode"},
    "CUKY": {"numeric": False, "additive": False, "requires_semantic": "Semantics.currencyCode"},
    "QUAN": {"numeric": True, "additive": True, "requires_semantic": "Semantics.quantity.unitOfMeasure"},
    "UNIT": {"numeric": False, "additive": False, "requires_semantic": "Semantics.unitOfMeasure"},
    "STRING": {"numeric": False, "additive": False, "requires_semantic": None},
    "SSTRING": {"numeric": False, "additive": False, "requires_semantic": None},
}

# Context-aware ABAP CDS CAST compatibility matrix (SAP S/4HANA View Entity & DDIC View)
CAST_MATRIX: dict[str, set[str]] = {
    "CHAR": {"CHAR", "SSTRING", "NUMC", "DATS", "TIMS", "CUKY", "UNIT"},
    "SSTRING": {"CHAR", "SSTRING"},
    "NUMC": {"NUMC", "CHAR", "INT4", "INT8", "DEC"},
    "DATS": {"DATS", "CHAR", "NUMC"},
    "TIMS": {"TIMS", "CHAR", "NUMC"},
    "INT1": {"INT1", "INT2", "INT4", "INT8", "DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"},
    "INT2": {"INT2", "INT4", "INT8", "DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"},
    "INT4": {"INT4", "INT8", "DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"},
    "INT8": {"INT8", "DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"},
    "DEC": {"DEC", "DECFLOAT16", "DECFLOAT34", "FLTP", "CURR", "QUAN"},
    "DECFLOAT16": {"DECFLOAT16", "DECFLOAT34", "FLTP"},
    "DECFLOAT34": {"DECFLOAT34", "FLTP"},
    "FLTP": {"FLTP", "DECFLOAT34"},
    "CURR": {"CURR", "DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"},
    "QUAN": {"QUAN", "DEC", "DECFLOAT16", "DECFLOAT34", "FLTP"},
    # Note: In ABAP CDS View Entities, casting CUKY/UNIT to CHAR or numeric is restricted.
    "CUKY": {"CUKY"},
    "UNIT": {"UNIT"},
}


def normalize_abap_type(raw_type: str) -> str:
    """Normalize abap.char(5) / CURR / vdm_v_display_currency -> canonical base type."""
    t = raw_type.strip().upper()
    if t in ("VDM_V_DISPLAY_CURRENCY", "WAERS"):
        return "CUKY"
    if t == "KURST":
        return "CHAR"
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


def get_datatype_and_cast_rules() -> list[KnowledgeRule]:
    return [
        KnowledgeRule(
            rule_id="DT_CURR_REQUIRES_CUKY_REF",
            registry="data_types",
            description="CURR fields in Cube projections require @Semantics.amount.currencyCode referencing a CUKY field.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE, CDSLayer.BASIC],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            data_type_restrictions=["CURR"],
            validation_logic="Check currency_reference points to a projected field of type CUKY.",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="DT_QUAN_REQUIRES_UNIT_REF",
            registry="data_types",
            description="QUAN fields in Cube projections require @Semantics.quantity.unitOfMeasure referencing a UNIT field.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE, CDSLayer.BASIC],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            data_type_restrictions=["QUAN"],
            validation_logic="Check quantity_reference points to a projected field of type UNIT.",
            known_errors=["ERR_MISSING_UNIT_REF"],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="CAST_NO_CUKY_ARBITRARY",
            registry="cast_compatibility",
            description="Do not CAST CUKY or UNIT fields into numeric or arbitrary character types in CDS View Entities.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            data_type_restrictions=["CUKY", "UNIT"],
            known_errors=["ERR_CAST_CUKY_NOT_SUPPORTED"],
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
        ),
    ]
