"""Currency, quantity, calculated-unit, and aggregation rules."""

from app.knowledge.schema import KnowledgeRule
from app.models.common import CDSEntityType, CDSLayer, VerificationStatus


def get_currency_quantity_aggregation_rules() -> list[KnowledgeRule]:
    return [
        KnowledgeRule(
            rule_id="CURR_CONVERTED_TARGET_REF",
            registry="currency",
            description="Every currency-converted amount must reference the target currency parameter/field via @Semantics.amount.currencyCode.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            validation_logic="Ensure @Semantics.amount.currencyCode points to the target currency projection field, not source currency.",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="CURR_NO_MIXED_SUM_WITHOUT_KEY",
            registry="currency",
            description="Do not aggregate mixed currencies into a single untagged total; project the currency code field or perform verified currency conversion.",
            applicable_layers=[CDSLayer.CUBE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="QUAN_UNIT_COMPATIBILITY",
            registry="quantity",
            description="Every QUAN measure must preserve its unit reference (@Semantics.quantity.unitOfMeasure) so analytical engines never sum incompatible units (KG, PC, L).",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            known_errors=["ERR_MISSING_UNIT_REF"],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="CALC_UNIT_NO_UNVERIFIED_SYNTHETIC",
            registry="calculated_units",
            description="Do not invent synthetic DDIC elements such as PERCENTAGEUNIT or CALCULATEDCURRENCYUNIT; verify calculated unit elements or keep ratios dimensionless in Consumption.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.CONSUMPTION],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY],
            known_errors=[
                "ERR_PERCENTAGEUNIT_NOT_FOUND",
                "ERR_CALCULATEDCURRENCYUNIT_NOT_FOUND",
                "ERR_CALC_UNIT_REF_ONCE",
            ],
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="AGG_NO_SUM_ON_RATIOS_OR_IDS",
            registry="aggregation",
            description="Never apply @Aggregation.default: #SUM to percentages, margins, averages, exchange rates, keys, or numeric identifiers.",
            applicable_layers=[CDSLayer.CUBE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            validation_logic="Ratios belong post-aggregation in Consumption or use #NONE/#FORMULA where supported.",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
    ]
