"""Parameter knowledge registry for ABAP CDS Cubes and source parameter forwarding."""

from app.knowledge.schema import KnowledgeRule
from app.models.common import CDSEntityType, CDSLayer, VerificationStatus


def get_parameter_rules() -> list[KnowledgeRule]:
    return [
        KnowledgeRule(
            rule_id="PARAM_DISPLAY_CURRENCY",
            registry="parameters",
            description="Reporting display currency parameter used only when Cube currency conversion is explicitly required.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.CONSUMPTION],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            required_conditions=["currency_conversion_required == True"],
            syntax_template="P_DisplayCurrency : vdm_v_display_currency",
            validation_logic="Verify DDIC data element vdm_v_display_currency exists in S3D; avoid unverified DISPLAYCURRENCY element.",
            known_errors=["ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY"],
            correct_examples=["P_DisplayCurrency : vdm_v_display_currency"],
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
            metadata={"default_name": "P_DisplayCurrency", "ddic_type": "vdm_v_display_currency", "fallback_abap_type": "abap.cuky"},
        ),
        KnowledgeRule(
            rule_id="PARAM_EXCHANGE_RATE_TYPE",
            registry="parameters",
            description="Exchange rate type parameter (e.g. 'M') used with currency conversion.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.CONSUMPTION],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            required_conditions=["currency_conversion_required == True"],
            syntax_template="P_ExchangeRateType : kurst",
            validation_logic="Verify DDIC element kurst in S3D; default typically 'M' when requested.",
            correct_examples=["P_ExchangeRateType : kurst"],
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
            metadata={"default_name": "P_ExchangeRateType", "ddic_type": "kurst", "default_value": "'M'"},
        ),
        KnowledgeRule(
            rule_id="PARAM_REPORTING_PERIOD_DEFERRAL",
            registry="parameters",
            description="Reporting-specific parameters (P_CurrentYear, P_PreviousYear, P_ToMonth, P_AtRiskFromMonth) belong to Consumption/Query views unless reusable Cube filtering explicitly requires them.",
            applicable_layers=[CDSLayer.CONSUMPTION],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.PROJECTION_VIEW],
            required_conditions=["Explicitly needed by reusable Cube logic, otherwise defer to Consumption"],
            syntax_template="P_CurrentYear : abap.numc(4)",
            validation_logic="Do not inject reporting-specific parameters into non-parameterized Cubes automatically.",
            verification_status=VerificationStatus.REFERENCE_VERIFIED,
            metadata={
                "known_patterns": {
                    "P_CurrentYear": "abap.numc(4)",
                    "P_PreviousYear": "abap.numc(4)",
                    "P_ToMonth": "abap.numc(2)",
                    "P_AtRiskFromMonth": "abap.numc(2)",
                }
            },
        ),
        KnowledgeRule(
            rule_id="PARAM_SOURCE_FORWARDING",
            registry="parameters",
            description="Every mandatory parameter of the source Basic CDS View must be satisfied or forwarded via Cube parameters.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            syntax_template="as select from <BasicView>( P_Param : $parameters.P_Param )",
            validation_logic="Ensure 100% of source parameters without system defaults are bound in the select from (...) parameter list.",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
    ]
