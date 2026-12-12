"""Architecture, association, JOIN, grain, authorization, naming, and compatibility rules."""

from app.knowledge.schema import KnowledgeRule
from app.models.common import CDSEntityType, CDSLayer, VerificationStatus


def get_architecture_governance_rules() -> list[KnowledgeRule]:
    return [
        KnowledgeRule(
            rule_id="ARCH_CUBE_ENTITY_PREFERENCE",
            registry="architecture",
            description="Prefer 'define view entity' for new S/4HANA Cubes unless S3D release check requires DDIC-based 'define view'.",
            applicable_layers=[CDSLayer.CUBE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="ASSOC_VERIFY_TARGET_AND_KEYS",
            registry="associations",
            description="Every association must reference an existing target CDS view, map the complete target key, declare accurate cardinality, and be exposed if used in foreignKey/text annotations.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE, CDSLayer.DIMENSION],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="JOIN_PREVENT_ROW_MULTIPLICATION",
            registry="joins",
            description="Never join a 1:N child table onto an item-grain Cube without explicit aggregation or cardinality proof; never join header amounts onto item rows without deduplication.",
            applicable_layers=[CDSLayer.CUBE, CDSLayer.COMPOSITE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="GRAIN_EXPLICIT_DECLARATION",
            registry="grain",
            description="Cube grain must be explicitly stated (e.g., Billing Document Item) and aligned with projected key fields.",
            applicable_layers=[CDSLayer.CUBE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="AUTH_NO_SILENT_DISABLE",
            registry="authorization",
            description="Preserve source authorization posture; never switch @AccessControl.authorizationCheck from #CHECK to #NOT_REQUIRED without explicit security approval.",
            applicable_layers=[CDSLayer.CUBE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="NAMING_CUSTOMER_CUBE_CONVENTION",
            registry="naming",
            description="Custom Cube CDS names must start with Z or Y (e.g. ZI_..._CUBE or ZC_... or Z_I_..._CUBE), stay <= 30 characters, and use only [A-Z0-9_].",
            applicable_layers=[CDSLayer.CUBE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            validation_logic=r"^[ZY][A-Z0-9_]{2,29}$",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        KnowledgeRule(
            rule_id="COMPAT_NO_DATASPHERE_OR_CONSUMPTION",
            registry="sap_release_compatibility",
            description="Scope excludes SAP Datasphere annotations and Consumption query views in the current Cube-only generation phase.",
            applicable_layers=[CDSLayer.CUBE],
            applicable_entity_types=[CDSEntityType.VIEW_ENTITY, CDSEntityType.DDIC_BASED_VIEW],
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
    ]
