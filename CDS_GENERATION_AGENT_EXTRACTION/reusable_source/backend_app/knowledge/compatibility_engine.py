"""Release-aware compatibility engine filtering knowledge records by release, layer, and entity type."""

from typing import Any, Optional

from app.knowledge.unified_loader import UnifiedKnowledgeLoader
from app.models.common import CompatibilityStatus


# Complete 12-CDS-Object-Type Compatibility Matrix (Phase 2 Section 4)
CDS_OBJECT_TYPE_MATRIX: dict[str, dict[str, Any]] = {
    "BASIC_VIEW": {
        "object_type": "BASIC_VIEW",
        "cds_layer": "BASIC",
        "supported_definition_syntax": "define view entity <NAME> [with parameters ...] as select from <SAP_TABLE> [association ...]",
        "supported_source_types": ["SAP_DDIC_TABLE", "SAP_DDIC_VIEW"],
        "allowed_annotations": [
            "@EndUserText.label", "@VDM.viewType: #BASIC", "@AccessControl.authorizationCheck",
            "@Metadata.ignorePropagatedAnnotations", "@AbapCatalog.viewEnhancementCategory",
            "@ObjectModel.usageType", "@Semantics.amount.currencyCode", "@Semantics.currencyCode",
            "@Semantics.quantity.unitOfMeasure", "@Semantics.unitOfMeasure", "@ObjectModel.foreignKey.association",
            "@ObjectModel.text.association", "@AnalyticsDetails.query",
        ],
        "forbidden_annotations": ["@Analytics.dataCategory: #CUBE", "@Analytics.query: true", "@OData.publish", "@Datasphere.*"],
        "parameter_support": True,
        "association_support": True,
        "join_support": True,
        "union_support": False,
        "expression_support": ["FIELD_PROJECTION", "ALIAS", "CASE", "SAFE_CAST", "DATE_FUNC", "STRING_FUNC"],
        "aggregation_support": False,
        "formula_support": ["SQL_EXPRESSION_ONLY"],
        "authorization_behavior": "@AccessControl.authorizationCheck: #CHECK with source DCL where applicable.",
        "analytical_consumption_behavior": "Not directly consumed in SAC; feeds Cube/Composite/Dimension.",
        "release_support": {"2023": "SUPPORTED", "2025": "SUPPORTED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
    },
    "TEXT_VIEW": {
        "object_type": "TEXT_VIEW",
        "cds_layer": "TEXT",
        "supported_definition_syntax": "define view entity <NAME> as select from <TEXT_TABLE>",
        "supported_source_types": ["SAP_TEXT_TABLE", "BASIC_VIEW"],
        "allowed_annotations": [
            "@EndUserText.label", "@VDM.viewType: #BASIC", "@ObjectModel.dataCategory: #TEXT",
            "@ObjectModel.representativeKey", "@AccessControl.authorizationCheck",
            "@Metadata.ignorePropagatedAnnotations", "@Semantics.language", "@Semantics.text",
        ],
        "forbidden_annotations": ["@Analytics.dataCategory: #CUBE", "@Analytics.query: true", "@Aggregation.default"],
        "parameter_support": True,
        "association_support": True,
        "join_support": False,
        "union_support": False,
        "expression_support": ["FIELD_PROJECTION", "ALIAS"],
        "aggregation_support": False,
        "formula_support": [],
        "authorization_behavior": "Standard #CHECK or #NOT_REQUIRED if non-sensitive text lookup.",
        "analytical_consumption_behavior": "Linked via @ObjectModel.text.association from Dimension/Cube.",
        "release_support": {"2023": "SUPPORTED", "2025": "SUPPORTED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
    },
    "DIMENSION_VIEW": {
        "object_type": "DIMENSION_VIEW",
        "cds_layer": "DIMENSION",
        "supported_definition_syntax": "define view entity <NAME> as select from <MASTER_TABLE_OR_BASIC> [association [0..*] to <TEXT_VIEW> ...]",
        "supported_source_types": ["SAP_MASTER_TABLE", "BASIC_VIEW"],
        "allowed_annotations": [
            "@EndUserText.label", "@VDM.viewType: #BASIC", "@Analytics.dataCategory: #DIMENSION",
            "@ObjectModel.representativeKey", "@AccessControl.authorizationCheck",
            "@ObjectModel.text.association", "@ObjectModel.foreignKey.association",
            "@Metadata.ignorePropagatedAnnotations", "@ObjectModel.usageType",
        ],
        "forbidden_annotations": ["@Analytics.dataCategory: #CUBE", "@Analytics.query: true", "@Aggregation.default: #SUM"],
        "parameter_support": True,
        "association_support": True,
        "join_support": True,
        "union_support": False,
        "expression_support": ["FIELD_PROJECTION", "ALIAS", "TEXT_ASSOCIATION", "HIERARCHY"],
        "aggregation_support": False,
        "formula_support": [],
        "authorization_behavior": "@AccessControl.authorizationCheck: #CHECK.",
        "analytical_consumption_behavior": "Target of @ObjectModel.foreignKey.association on Cube/Basic dimensions.",
        "release_support": {"2023": "SUPPORTED", "2025": "SUPPORTED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
    },
    "COMPOSITE_VIEW": {
        "object_type": "COMPOSITE_VIEW",
        "cds_layer": "COMPOSITE",
        "supported_definition_syntax": "define view entity <NAME> [with parameters ...] as select from <BASIC_OR_COMPOSITE> [inner|left outer join ... / union all ...]",
        "supported_source_types": ["BASIC_VIEW", "COMPOSITE_VIEW", "DIMENSION_VIEW", "SAP_DDIC_TABLE"],
        "allowed_annotations": [
            "@EndUserText.label", "@VDM.viewType: #COMPOSITE", "@AccessControl.authorizationCheck",
            "@Metadata.ignorePropagatedAnnotations", "@AbapCatalog.viewEnhancementCategory",
            "@ObjectModel.usageType", "@Semantics.*", "@ObjectModel.foreignKey.association",
        ],
        "forbidden_annotations": ["@Analytics.query: true", "@OData.publish"],
        "parameter_support": True,
        "association_support": True,
        "join_support": True,
        "union_support": True,
        "expression_support": ["FIELD_PROJECTION", "JOIN", "UNION_ALL", "GROUP_BY", "ARITHMETIC", "CASE", "SAFE_CAST", "CONVERSION"],
        "aggregation_support": True,
        "formula_support": ["SQL_EXPRESSION_ONLY"],
        "authorization_behavior": "Propagates or enforces #CHECK DCL.",
        "analytical_consumption_behavior": "Intermediate reuse/helper/union/pre-aggregation feeding Analytical Cube.",
        "release_support": {"2023": "SUPPORTED", "2025": "SUPPORTED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
    },
    "CUBE_VIEW": {
        "object_type": "CUBE_VIEW",
        "cds_layer": "CUBE",
        "supported_definition_syntax": "@VDM.viewType: #COMPOSITE @Analytics.dataCategory: #CUBE define view entity <NAME> [with parameters ...] as select from <BASIC_OR_COMPOSITE>",
        "supported_source_types": ["BASIC_VIEW", "COMPOSITE_VIEW"],
        "allowed_annotations": [
            "@EndUserText.label", "@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE",
            "@Analytics.internalName: #LOCAL", "@AccessControl.authorizationCheck",
            "@Metadata.ignorePropagatedAnnotations", "@AbapCatalog.viewEnhancementCategory",
            "@ObjectModel.usageType", "@Aggregation.default", "@Semantics.*",
            "@ObjectModel.foreignKey.association",
        ],
        "forbidden_annotations": ["@Analytics.query: true", "@AnalyticsDetails.query.formula", "@OData.publish", "@Datasphere.*"],
        "parameter_support": True,
        "association_support": True,
        "join_support": True,
        "union_support": True,
        "expression_support": ["FIELD_PROJECTION", "ARITHMETIC", "CASE", "SAFE_CAST", "CURRENCY_CONVERSION", "UNIT_CONVERSION", "GET_NUMERIC_VALUE", "CURR_TO_DECFLOAT_AMOUNT"],
        "aggregation_support": True,
        "formula_support": ["SQL_EXPRESSION_ONLY", "ROW_LEVEL_ARITHMETIC"],
        "authorization_behavior": "Mandatory @AccessControl.authorizationCheck: #CHECK + DCL inheritance.",
        "analytical_consumption_behavior": "InA/Transient Analytical Provider consumed by Consumption Analytical Query.",
        "release_support": {"2023": "SUPPORTED", "2025": "SUPPORTED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
    },
    "CLASSIC_VIEW": {
        "object_type": "CLASSIC_VIEW",
        "cds_layer": "ALL_CLASSIC",
        "supported_definition_syntax": "@AbapCatalog.sqlViewName: '<SQLNAME>' define view <NAME> as select from <SOURCE>",
        "supported_source_types": ["SAP_DDIC_TABLE", "CLASSIC_VIEW", "VIEW_ENTITY"],
        "allowed_annotations": ["@AbapCatalog.sqlViewName", "@AbapCatalog.compiler.compareFilter", "@DefaultAggregation", "@Semantics.*", "@VDM.viewType"],
        "forbidden_annotations": ["provider contract analytical_query", "define transient view entity"],
        "parameter_support": True,
        "association_support": True,
        "join_support": True,
        "union_support": True,
        "expression_support": ["SQL_EXPRESSION_ONLY", "LEGACY_DDIC_COMPAT"],
        "aggregation_support": True,
        "formula_support": ["SQL_EXPRESSION_ONLY"],
        "authorization_behavior": "DCL access control via define role.",
        "analytical_consumption_behavior": "Legacy DDIC-backed view; superseded by CDS View Entities in 2023/2025.",
        "release_support": {"2023": "CONDITIONAL", "2025": "DEPRECATED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
    },
    "VIEW_ENTITY": {
        "object_type": "VIEW_ENTITY",
        "cds_layer": "ALL_ENTITY",
        "supported_definition_syntax": "define view entity <NAME> as select from <SOURCE>",
        "supported_source_types": ["SAP_DDIC_TABLE", "VIEW_ENTITY", "COMPOSITE_VIEW", "CUBE_VIEW"],
        "allowed_annotations": ["@EndUserText.*", "@VDM.viewType", "@Analytics.dataCategory", "@Aggregation.default", "@Semantics.*", "@AccessControl.authorizationCheck", "@Metadata.ignorePropagatedAnnotations", "@AbapCatalog.viewEnhancementCategory"],
        "forbidden_annotations": ["@AbapCatalog.sqlViewName", "@DefaultAggregation"],
        "parameter_support": True,
        "association_support": True,
        "join_support": True,
        "union_support": True,
        "expression_support": ["SQL_EXPRESSION_ONLY", "TYPED_LITERALS", "STRICT_CAST", "CASE", "CURRENCY_CONVERSION", "UNIT_CONVERSION"],
        "aggregation_support": True,
        "formula_support": ["SQL_EXPRESSION_ONLY"],
        "authorization_behavior": "@AccessControl.authorizationCheck mandatory.",
        "analytical_consumption_behavior": "Recommended ABAP CDS object type across S/4HANA 2023 and 2025.",
        "release_support": {"2023": "SUPPORTED", "2025": "SUPPORTED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
    },
    "CLASSIC_ANALYTICAL_QUERY": {
        "object_type": "CLASSIC_ANALYTICAL_QUERY",
        "cds_layer": "CONSUMPTION",
        "supported_definition_syntax": "@AbapCatalog.sqlViewName: '<SQL>' @Analytics.query: true define view <NAME> as select from <CUBE>",
        "supported_source_types": ["CUBE_VIEW"],
        "mandatory_header_annotations": ["@AbapCatalog.sqlViewName", "@Analytics.query: true", "@VDM.viewType: #CONSUMPTION"],
        "recommended_header_annotations": ["@AccessControl.authorizationCheck: #CHECK", "@EndUserText.label"],
        "allowed_annotations": ["@AbapCatalog.sqlViewName", "@Analytics.query: true", "@VDM.viewType: #CONSUMPTION", "@AnalyticsDetails.query.*", "@AnalyticsDetails.exceptionAggregationSteps", "@DefaultAggregation", "@Aggregation.default", "@Consumption.*", "@EndUserText.*"],
        "forbidden_annotations": ["provider contract analytical_query", "define transient view entity", "@Datasphere.*"],
        "parameter_support": True,
        "association_support": False,
        "join_support": False,
        "union_support": False,
        "expression_support": ["ANALYTICAL_QUERY_FORMULA_ANNOTATION", "NDIV0_IN_QUERY_FORMULA", "CASE"],
        "aggregation_support": True,
        "formula_support": ["ANNOTATION_FORMULA", "RESTRICTED_MEASURE", "EXCEPTION_AGGREGATION"],
        "authorization_behavior": "Inherited via Cube + @AccessControl.authorizationCheck (#CHECK supports DCL).",
        "analytical_consumption_behavior": "Legacy classic DDIC analytical query (deprecated for new dev in 2023/2025, backward-compatible; prefer provider contract analytical_query).",
        "release_support": {"2023": "SUPPORTED", "2025": "DEPRECATED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
        "source_urls": [
            "https://help.sap.com/docs/PRODUCT_ID/b5670aaaa2364a29935f40b16499972d/d3f8dc9bdcf1405a84f33e2a92228e61.html?version=202310.000",
        ],
    },
    "ANALYTICAL_PROJECTION_VIEW": {
        "object_type": "ANALYTICAL_PROJECTION_VIEW",
        "cds_layer": "CONSUMPTION",
        "supported_definition_syntax": "@AccessControl.authorizationCheck: #NOT_ALLOWED define transient view entity <NAME> provider contract analytical_query as projection on <CUBE>",
        "supported_source_types": ["CUBE_VIEW"],
        "mandatory_header_annotations": ["@AccessControl.authorizationCheck: #NOT_ALLOWED"],
        "recommended_header_annotations": ["@EndUserText.label", "@VDM.viewType: #CONSUMPTION", "@ObjectModel.modelingPattern: #ANALYTICAL_QUERY", "@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]"],
        "allowed_annotations": [
            "@EndUserText.*", "@AccessControl.authorizationCheck: #NOT_ALLOWED",
            "@VDM.viewType: #CONSUMPTION", "@ObjectModel.modelingPattern: #ANALYTICAL_QUERY",
            "@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]",
            "@AnalyticsDetails.query.axis", "@AnalyticsDetails.query.display", "@AnalyticsDetails.query.decimals",
            "@AnalyticsDetails.exceptionAggregationSteps",
            "@Aggregation.default: #FORMULA", "@Semantics.*", "@Consumption.*", "@Metadata.ignorePropagatedAnnotations",
        ],
        "forbidden_annotations": ["@AbapCatalog.sqlViewName", "@Analytics.dataCategory: #CUBE", "@Analytics.query: true", "@AnalyticsDetails.query.formula", "@Datasphere.*"],
        "parameter_support": True,
        "association_support": True,
        "join_support": False,
        "union_support": False,
        "expression_support": ["INLINE_PROJECTION_FORMULA", "RATIO_OF", "CURR_TO_DECFLOAT_AMOUNT", "GET_NUMERIC_VALUE", "VIRTUAL_CALCULATED_UNIT", "EXCEPTION_AGGREGATION", "RESTRICTED_MEASURE", "TYPED_LITERALS"],
        "aggregation_support": True,
        "formula_support": ["INLINE_PROJECTION_FORMULA", "RATIO_OF", "CALCULATED_QUANTITY", "EXCEPTION_AGGREGATION"],
        "authorization_behavior": "Mandatory @AccessControl.authorizationCheck: #NOT_ALLOWED; DCL on transient analytical projection views is disallowed (authorization inherited from underlying #CUBE DCL).",
        "analytical_consumption_behavior": "Designed for direct SAC Live InA analytical consumption via S/4HANA Analytical Engine for 2023 & 2025.",
        "release_support": {"2023": "SUPPORTED", "2025": "SUPPORTED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
        "source_urls": [
            "https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html",
            "https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract",
        ],
    },
    "TRANSIENT_ANALYTICAL_QUERY": {
        "object_type": "TRANSIENT_ANALYTICAL_QUERY",
        "cds_layer": "CONSUMPTION",
        "supported_definition_syntax": "@AccessControl.authorizationCheck: #NOT_ALLOWED define transient view entity <NAME> provider contract analytical_query as projection on <CUBE>",
        "supported_source_types": ["CUBE_VIEW"],
        "mandatory_header_annotations": ["@AccessControl.authorizationCheck: #NOT_ALLOWED"],
        "recommended_header_annotations": ["@EndUserText.label", "@VDM.viewType: #CONSUMPTION", "@ObjectModel.modelingPattern: #ANALYTICAL_QUERY", "@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]"],
        "allowed_annotations": [
            "@EndUserText.*", "@AccessControl.authorizationCheck: #NOT_ALLOWED",
            "@VDM.viewType: #CONSUMPTION", "@ObjectModel.modelingPattern: #ANALYTICAL_QUERY",
            "@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]",
            "@AnalyticsDetails.query.axis", "@AnalyticsDetails.query.display", "@AnalyticsDetails.query.decimals",
            "@AnalyticsDetails.exceptionAggregationSteps",
            "@Aggregation.default: #FORMULA", "@Semantics.*", "@Consumption.*",
            "@Metadata.ignorePropagatedAnnotations",
        ],
        "forbidden_annotations": ["@AbapCatalog.sqlViewName", "@DefaultAggregation", "@Analytics.dataCategory: #CUBE", "@Analytics.query: true", "@AnalyticsDetails.query.formula", "@Datasphere.*"],
        "parameter_support": True,
        "association_support": True,
        "join_support": False,
        "union_support": False,
        "expression_support": ["INLINE_PROJECTION_FORMULA", "RATIO_OF", "CURR_TO_DECFLOAT_AMOUNT", "GET_NUMERIC_VALUE", "VIRTUAL_CALCULATED_UNIT", "EXCEPTION_AGGREGATION", "RESTRICTED_MEASURE", "TYPED_LITERALS"],
        "aggregation_support": True,
        "formula_support": ["INLINE_PROJECTION_FORMULA", "RATIO_OF", "CALCULATED_QUANTITY", "DISTINCT_COUNT", "TIME_COMPARISON"],
        "authorization_behavior": "Mandatory @AccessControl.authorizationCheck: #NOT_ALLOWED on provider contract analytical_query; row-level DCL comes from the underlying Cube.",
        "analytical_consumption_behavior": "Preferred modern transient analytical projection view designed for S/4HANA Analytical Engine and direct SAC live consumption (no SQL view, no key elements).",
        "release_support": {"2023": "SUPPORTED", "2025": "SUPPORTED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
        "source_urls": [
            "https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html",
            "https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract",
            "https://help.sap.com/docs/SAP_ANALYTICS_CLOUD/00f68c2e08b941f081002fd3691d86a7/d2a1edf7cda74315a2c5052de8a3a4eb.html",
        ],
    },
    "CDS_EXTENSION": {
        "object_type": "CDS_EXTENSION",
        "cds_layer": "EXTENSION",
        "supported_definition_syntax": "extend view entity <TARGET_ENTITY> with { ... }",
        "supported_source_types": ["VIEW_ENTITY", "CLASSIC_VIEW"],
        "allowed_annotations": ["@EndUserText.*", "@Semantics.*", "@AnalyticsDetails.*", "@UI.*"],
        "forbidden_annotations": ["@VDM.viewType", "@Analytics.query: true"],
        "parameter_support": False,
        "association_support": True,
        "join_support": False,
        "union_support": False,
        "expression_support": ["EXTENSION_FIELDS", "SAFE_ASSOCIATION_PATH"],
        "aggregation_support": False,
        "formula_support": [],
        "authorization_behavior": "Follows extended base entity DCL.",
        "analytical_consumption_behavior": "Extends customer fields when permitted by @AbapCatalog.viewEnhancementCategory.",
        "release_support": {"2023": "SUPPORTED", "2025": "SUPPORTED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
    },
    "DCL_ACCESS_CONTROL": {
        "object_type": "DCL_ACCESS_CONTROL",
        "cds_layer": "DCL",
        "supported_definition_syntax": "@EndUserText.label: '...' @MappingRole: true define role <ROLE_NAME> { grant select on <ENTITY> where ...; }",
        "supported_source_types": ["BASIC_VIEW", "DIMENSION_VIEW", "COMPOSITE_VIEW", "CUBE_VIEW", "CLASSIC_ANALYTICAL_QUERY"],
        "allowed_annotations": ["@EndUserText.label", "@MappingRole: true"],
        "forbidden_annotations": ["@VDM.*", "@Analytics.*", "@Aggregation.*"],
        "parameter_support": False,
        "association_support": False,
        "join_support": False,
        "union_support": False,
        "expression_support": ["INHERITING_CONDITIONS", "PFCG_ASPECT", "LITERAL_FILTER"],
        "aggregation_support": False,
        "formula_support": [],
        "authorization_behavior": "Enforces PFCG / inherited authorization on BASIC/DIMENSION/COMPOSITE/CUBE (not directly on TRANSIENT_ANALYTICAL_QUERY); never replace #CHECK with #NOT_REQUIRED.",
        "analytical_consumption_behavior": "Enforced automatically at runtime via underlying Cube DCL inheritance.",
        "release_support": {"2023": "SUPPORTED", "2025": "SUPPORTED"},
        "evidence_status": "DOCUMENTATION_VERIFIED",
    },
}


# Explicit Release x Object Type x Expression Context Matrix (Phase 3.1 verified)
EXPRESSION_CONTEXT_MATRIX: dict[str, dict[str, Any]] = {
    "NDIV0": {
        "ANALYTICAL_FORMULA_ANNOTATION": {"2023": "SUPPORTED", "2025": "CONDITIONAL", "note": "Valid ONLY inside classic @Analytics.query: true query @AnalyticsDetails.query.formula string (deprecated in 2025)."},
        "ABAP_CDS_SELECT_LIST": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "NDIV0 is NOT an ABAP SQL scalar function (causes 'Function NDIV0 is unknown')."},
        "ANALYTICAL_PROJECTION_EXPRESSION": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "In provider contract analytical_query, use ratio_of( portion => ..., total => ... ) instead of NDIV0."},
        "documentation_url": "https://help.sap.com/docs/PRODUCT_ID/b5670aaaa2364a29935f40b16499972d/d3f8dc9bdcf1405a84f33e2a92228e61.html?version=202310.000",
    },
    "INLINE_PROJECTION_FORMULA": {
        "TRANSIENT_ANALYTICAL_QUERY": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Inline analytical expression (ratio_of, curr_to_decfloat_amount, arithmetic, $projection) paired directly with @Aggregation.default: #FORMULA."},
        "ANALYTICAL_PROJECTION_VIEW": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "No dummy 'cast(0 as abap.decfloat34)' and no @AnalyticsDetails.query.formula."},
        "CUBE_VIEW": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "Post-aggregation analytical formulas belong in Consumption queries, not Cubes."},
        "documentation_url": "https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html",
    },
    "RATIO_OF": {
        "TRANSIENT_ANALYTICAL_QUERY": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "ratio_of( portion => ..., total => ... ) computes safe post-aggregation ratio with native zero-denominator guard."},
        "ANALYTICAL_PROJECTION_VIEW": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Preferred percentage/ratio operator for provider contract analytical_query."},
        "CLASSIC_ANALYTICAL_QUERY": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "Use NDIV0(...) inside @AnalyticsDetails.query.formula for classic DDIC queries."},
        "ABAP_CDS_SELECT_LIST": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "Use CASE WHEN denom <> 0 THEN division( ... ) in SQL view entities."},
        "documentation_url": "https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract",
    },
    "ANNOTATION_FORMULA_WITH_AGG_DEFAULT": {
        "CLASSIC_ANALYTICAL_QUERY": {"2023": "SUPPORTED", "2025": "DEPRECATED", "note": "Classic query syntax: @DefaultAggregation/@Aggregation.default: #FORMULA + @AnalyticsDetails.query.formula with typed carrier cast( 0 as abap.decfloat34 )."},
        "TRANSIENT_ANALYTICAL_QUERY": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "Do NOT emit classic @AnalyticsDetails.query.formula + constant carrier in modern analytical projection; use INLINE_PROJECTION_FORMULA."},
        "ANALYTICAL_PROJECTION_VIEW": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "Use INLINE_PROJECTION_FORMULA with @Aggregation.default: #FORMULA."},
        "CUBE_VIEW": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "Analytical query formulas belong in Consumption queries, not Cubes."},
        "documentation_url": "https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html",
    },
    "EXCEPTION_AGGREGATION_COUNT_DISTINCT": {
        "TRANSIENT_ANALYTICAL_QUERY": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Supported via @Aggregation.default: #FORMULA + @AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregationBehavior: #COUNT_DISTINCT, exceptionAggregationElements: ['...'] }] (cast( 1 as abap.int4 ) carrier; validate against SAP analytical engine after activation)."},
        "ANALYTICAL_PROJECTION_VIEW": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Requires exceptionAggregationElements dimension projected in query."},
        "CLASSIC_ANALYTICAL_QUERY": {"2023": "SUPPORTED", "2025": "DEPRECATED", "note": "Classic query combines @AnalyticsDetails.query.formula: '1' with exceptionAggregationSteps."},
        "CUBE_VIEW": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "Exception aggregation belongs in Consumption query layer."},
        "documentation_url": "https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html",
    },
    "GET_NUMERIC_VALUE": {
        "ABAP_CDS_SELECT_LIST": {"2023": "CONDITIONAL", "2025": "CONDITIONAL", "note": "Valid ONLY for CURR/QUAN inputs (fails on CHAR/DEC/INT)."},
        "ANALYTICAL_PROJECTION_EXPRESSION": {"2023": "CONDITIONAL", "2025": "CONDITIONAL", "note": "Valid in analytical projection over CURR/QUAN fields to strip currency/unit semantics."},
        "ANALYTICAL_FORMULA_ANNOTATION": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "Use NODIM inside classic @AnalyticsDetails.query.formula string if needed."},
    },
    "CURR_TO_DECFLOAT_AMOUNT": {
        "ABAP_CDS_SELECT_LIST": {"2023": "CONDITIONAL", "2025": "SUPPORTED", "note": "Input must be CURR bound to CUKY via @Semantics.amount.currencyCode."},
        "ANALYTICAL_PROJECTION_EXPRESSION": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Converts CURR amount to decoupled DECFLOAT34 for arithmetic/ratios inside provider contract analytical_query."},
        "ANALYTICAL_FORMULA_ANNOTATION": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "Not used inside classic formula strings."},
    },
    "CASE_EXPRESSION": {
        "ABAP_CDS_SELECT_LIST": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Requires compatible typed branches (e.g. else cast( 0 as abap.dec(15,2) ), never untyped 0)."},
        "TRANSIENT_ANALYTICAL_QUERY": {"2023": "CONDITIONAL", "2025": "CONDITIONAL", "note": "Conditional expressions require matching typed branches; prefer Cube-level restricted measures for year filters."},
    },
    "TYPED_LITERALS": {
        "ABAP_CDS_SELECT_LIST": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Syntax: abap.decfloat34'0.90' or cast( 0 as abap.dec(15,2) )."},
        "TRANSIENT_ANALYTICAL_QUERY": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Typed literals (abap.decfloat34 / abap.int4 / abap.unit) supported in projection expressions."},
    },
    "CALCULATED_UNIT": {
        "CUBE_VIEW": {"2023": "UNSUPPORTED", "2025": "UNSUPPORTED", "note": "Do not invent synthetic CALCULATEDCURRENCYUNIT/PERCENTAGEUNIT in Cubes."},
        "TRANSIENT_ANALYTICAL_QUERY": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Declare 'virtual <Unit> : dd_cds_calculated_unit' for Amount/Quantity ratios or cast( '%' as abap.unit( 3 ) ) for percentages; never invent synthetic unit names."},
    },
    "SAFE_DIVIDE": {
        "ABAP_CDS_SELECT_LIST": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Use CASE WHEN denom <> 0 THEN division( num, denom, scale ) ELSE cast( 0 as abap.dec(15,4) ) END."},
        "ANALYTICAL_PROJECTION_EXPRESSION": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Use @Aggregation.default: #FORMULA with ratio_of( portion => ..., total => ... ) or curr_to_decfloat_amount($projection.A) / curr_to_decfloat_amount($projection.B)."},
        "ANALYTICAL_FORMULA_ANNOTATION": {"2023": "SUPPORTED", "2025": "CONDITIONAL", "note": "Classic DDIC query ONLY: @AnalyticsDetails.query.formula: 'NDIV0( num / denom )'."},
        "reference_evidence": "ZC_COL_CollectionsTQ.asddls, ZC_SalesProductMarginQuery.txt",
    },
    "CUBE_COUNT_DISTINCT_REFERENCE_ELEMENT": {
        "CUBE_VIEW": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Cube-level distinct count measure using @Aggregation.default: #COUNT_DISTINCT + @Aggregation.referenceElement: ['<Dim>'] on cast( 1 as abap.int4 )."},
        "reference_evidence": "ZI_SalesPerformanceCube.txt (NumberOfBillingDocuments, NumberOfCustomers)",
        "documentation_url": "https://help.sap.com/docs/PRODUCT_ID/b5670aaaa2364a29935f40b16499972d/d3f8dc9bdcf1405a84f33e2a92228e61.html?version=202310.000",
    },
    "DATS_YEAR_HELPER_SUBSTRING": {
        "ABAP_CDS_SELECT_LIST": {"2023": "SUPPORTED", "2025": "SUPPORTED", "note": "Compute previous year cleanly without INT->NUMC cast via cast( substring( dats_add_months( CalendarDate, -12, 'NULL' ), 1, 4 ) as abap.numc( 4 ) )."},
        "reference_evidence": "42_ZI_SP_YearHelper.asddls",
    },
}


class CompatibilityEngine:
    """Enforces explicit S/4HANA 2023 vs 2025 compatibility and blocks UNKNOWN/UNSUPPORTED constructs."""

    def __init__(self, loader: Optional[UnifiedKnowledgeLoader] = None) -> None:
        self.loader = loader or UnifiedKnowledgeLoader()

    @staticmethod
    def _normalize_status(raw_status: Any, trust_status: str = "UNKNOWN") -> CompatibilityStatus:
        if trust_status == "CONFLICTING":
            return CompatibilityStatus.CONFLICTING_EVIDENCE
        s = str(raw_status or "").strip().upper()
        if s in ("SUPPORTED", "ACTIVE", "DOCUMENTATION_VERIFIED", "SAP_VERIFIED"):
            return CompatibilityStatus.SUPPORTED
        if s in ("CONDITIONAL", "CONDITIONALLY_SUPPORTED"):
            return CompatibilityStatus.CONDITIONAL
        if s in ("DEPRECATED", "OBSOLETE"):
            return CompatibilityStatus.DEPRECATED
        if s in ("UNSUPPORTED", "BLOCKED", "FORBIDDEN"):
            return CompatibilityStatus.UNSUPPORTED
        if s == "CONFLICTING_EVIDENCE":
            return CompatibilityStatus.CONFLICTING_EVIDENCE
        return CompatibilityStatus.UNKNOWN

    @staticmethod
    def list_object_types() -> list[dict[str, Any]]:
        return list(CDS_OBJECT_TYPE_MATRIX.values())

    @staticmethod
    def get_object_type_spec(object_type: str) -> Optional[dict[str, Any]]:
        key = object_type.strip().upper()
        alias_map = {
            "BASIC": "BASIC_VIEW",
            "TEXT": "TEXT_VIEW",
            "DIMENSION": "DIMENSION_VIEW",
            "COMPOSITE": "COMPOSITE_VIEW",
            "HELPER": "COMPOSITE_VIEW",
            "CUBE": "CUBE_VIEW",
            "ANALYTICAL_CUBE": "CUBE_VIEW",
            "CONSUMPTION": "TRANSIENT_ANALYTICAL_QUERY",
            "CONSUMPTION_QUERY": "TRANSIENT_ANALYTICAL_QUERY",
            "TRANSIENT_VIEW_ENTITY": "TRANSIENT_ANALYTICAL_QUERY",
            "PROJECTION_VIEW": "ANALYTICAL_PROJECTION_VIEW",
            "DDIC_BASED_VIEW": "CLASSIC_VIEW",
            "DCL": "DCL_ACCESS_CONTROL",
        }
        resolved = alias_map.get(key, key)
        return CDS_OBJECT_TYPE_MATRIX.get(resolved)

    @classmethod
    def check_object_type_compatibility(cls, object_type: str, release: str = "2023") -> dict[str, Any]:
        spec = cls.get_object_type_spec(object_type)
        if not spec:
            return {
                "object_type": object_type,
                "release": release,
                "status": CompatibilityStatus.UNKNOWN.value,
                "compatible": False,
                "reason": f"Object type '{object_type}' is not in verified CDS_OBJECT_TYPE_MATRIX.",
            }
        rel_status = spec.get("release_support", {}).get(release, "UNKNOWN")
        is_compat = rel_status in ("SUPPORTED", "CONDITIONAL", "DEPRECATED")
        return {
            "object_type": spec["object_type"],
            "release": release,
            "status": rel_status,
            "compatible": is_compat,
            "warning": f"{spec['object_type']} is DEPRECATED on S/4HANA {release}; prefer modern view entity / analytical projection." if rel_status == "DEPRECATED" else "",
            "reason": f"{spec['object_type']} is {rel_status} on SAP S/4HANA {release}." if not is_compat else "",
            "spec": spec,
        }

    def get_compatible_annotations(
        self,
        release: str = "2023",
        layer: Optional[str] = None,
        entity_type: Optional[str] = None,
        include_conditional: bool = True,
    ) -> list[dict[str, Any]]:
        items = self.loader.get_annotations(release=release, layer=layer)
        out: list[dict[str, Any]] = []
        for item in items:
            if entity_type:
                etypes = [str(e).upper() for e in item.get("supported_entity_types", [])]
                if etypes and entity_type.upper() not in etypes and "ALL" not in etypes:
                    continue
            rel_compat = item.get("release_compatibility") or {}
            rel_entry = rel_compat.get(release) or rel_compat.get(f"s4hana_{release}") or {}
            raw_status = (
                rel_entry.get("status")
                if isinstance(rel_entry, dict) and rel_entry.get("status")
                else item.get("compatibility_status") or item.get("verification_status")
            )
            status = self._normalize_status(raw_status, item.get("trust_status", "UNKNOWN"))
            if status == CompatibilityStatus.SUPPORTED or (include_conditional and status == CompatibilityStatus.CONDITIONAL):
                enriched = dict(item)
                enriched["resolved_compatibility_status"] = status.value
                out.append(enriched)
        return out

    def check_annotation_compatibility(
        self,
        annotation_name: str,
        release: str = "2023",
        layer: Optional[str] = None,
        entity_type: Optional[str] = None,
    ) -> dict[str, Any]:
        target = annotation_name.strip().lstrip("@").lower()
        for item in self.loader.get_annotations(release=release):
            name = str(item.get("annotation_name") or item.get("name") or "").strip().lstrip("@").lower()
            if name == target:
                layers = [str(x).upper() for x in item.get("applicable_layers", [])]
                if layer and layers and layer.upper() not in layers:
                    return {
                        "annotation_name": annotation_name,
                        "release": release,
                        "status": CompatibilityStatus.UNSUPPORTED.value,
                        "reason": f"Annotation @{name} is not valid in layer {layer}.",
                    }
                etypes = [str(e).upper() for e in item.get("supported_entity_types", [])]
                if entity_type and etypes and entity_type.upper() not in etypes and "ALL" not in etypes:
                    return {
                        "annotation_name": annotation_name,
                        "release": release,
                        "status": CompatibilityStatus.UNSUPPORTED.value,
                        "reason": f"Annotation @{name} is not valid for entity type {entity_type}.",
                    }
                rel_compat = item.get("release_compatibility") or {}
                rel_entry = rel_compat.get(release) or {}
                raw_status = rel_entry.get("status") if isinstance(rel_entry, dict) else item.get("verification_status")
                status = self._normalize_status(raw_status, item.get("trust_status", "UNKNOWN"))
                return {
                    "annotation_name": annotation_name,
                    "release": release,
                    "status": status.value,
                    "canonical_id": item.get("canonical_id"),
                    "evidence_ids": item.get("source_evidence_ids", []),
                }
        return {
            "annotation_name": annotation_name,
            "release": release,
            "status": CompatibilityStatus.UNKNOWN.value,
            "reason": f"Annotation @{target} has no verified entry for release {release}; not treated as SUPPORTED.",
        }

    def check_function_compatibility(
        self,
        function_name: str,
        release: str = "2023",
        layer: str = "CUBE",
        expression_context: str = "ABAP_CDS_SELECT_LIST",
        entity_type: str = "VIEW_ENTITY",
    ) -> dict[str, Any]:
        target = function_name.strip().upper()
        for item in self.loader.get_functions(release=release):
            fname = str(item.get("function_name") or item.get("name") or "").strip().upper()
            if fname == target:
                # 1. Check explicit unsupported expression contexts (e.g. NDIV0 in ABAP_CDS_SELECT_LIST)
                unsup_ctx = [str(x).upper() for x in item.get("unsupported_expression_contexts", [])]
                if expression_context.upper() in unsup_ctx:
                    return {
                        "function_name": target,
                        "release": release,
                        "status": CompatibilityStatus.UNSUPPORTED.value,
                        "reason": (
                            f"Function {target} is UNSUPPORTED in expression context '{expression_context}' "
                            f"(unsupported: {unsup_ctx})."
                        ),
                        "canonical_id": item.get("canonical_id"),
                    }
                # 2. Check supported_entity_types if explicitly defined as empty list or non-matching
                if "supported_entity_types" in item:
                    sup_entities = [str(e).upper() for e in item.get("supported_entity_types") or []]
                    if len(sup_entities) == 0 or (entity_type.upper() not in sup_entities and "ALL" not in sup_entities):
                        return {
                            "function_name": target,
                            "release": release,
                            "status": CompatibilityStatus.UNSUPPORTED.value,
                            "reason": (
                                f"Function {target} is not supported for CDS entity type '{entity_type}' "
                                f"(supported_entity_types={sup_entities})."
                            ),
                            "canonical_id": item.get("canonical_id"),
                        }
                # 3. Check layer restriction
                layers = [str(x).upper() for x in item.get("applicable_layers", [])]
                if layers and layer.upper() not in layers and "ALL" not in layers:
                    return {
                        "function_name": target,
                        "release": release,
                        "status": CompatibilityStatus.UNSUPPORTED.value,
                        "reason": f"Function {target} is not allowed in layer {layer} (allowed: {layers}).",
                        "canonical_id": item.get("canonical_id"),
                    }
                raw_status = item.get("compatibility_status") or item.get("status") or item.get("verification_status")
                status = self._normalize_status(raw_status, item.get("trust_status", "UNKNOWN"))
                return {
                    "function_name": target,
                    "release": release,
                    "status": status.value,
                    "canonical_id": item.get("canonical_id"),
                    "syntax": item.get("syntax"),
                }
        return {
            "function_name": target,
            "release": release,
            "status": CompatibilityStatus.UNKNOWN.value,
            "reason": f"Function {target} is unverified for release {release}.",
        }

    def check_query_type_compatibility(self, query_type: str, release: str = "2023") -> dict[str, Any]:
        qt = query_type.strip().upper()
        if qt in ("TRANSIENT_ANALYTICAL_QUERY_PROJECTION", "TRANSIENT_ANALYTICAL_QUERY", "ANALYTICAL_PROJECTION_VIEW"):
            return {
                "query_type": qt,
                "release": release,
                "status": CompatibilityStatus.SUPPORTED.value,
                "reason": "Transient analytical query projection views (provider contract analytical_query) are supported in 2023 and 2025.",
            }
        if qt in ("CLASSIC_ANALYTICAL_QUERY_DDIC_VIEW", "CLASSIC_ANALYTICAL_QUERY"):
            status = CompatibilityStatus.DEPRECATED if release == "2025" else CompatibilityStatus.CONDITIONAL
            return {
                "query_type": qt,
                "release": release,
                "status": status.value,
                "reason": "Classic DDIC-based analytical queries are deprecated in favor of transient view entities.",
            }
        return {
            "query_type": qt,
            "release": release,
            "status": CompatibilityStatus.UNKNOWN.value,
            "reason": f"Unknown query type '{qt}'.",
        }

    def filter_knowledge_bundle(
        self,
        release: str = "2023",
        layer: str = "CUBE",
        entity_type: str = "VIEW_ENTITY",
    ) -> dict[str, Any]:
        supported_funcs: list[dict[str, Any]] = []
        unsupported_funcs: list[dict[str, Any]] = []
        for f in self.loader.get_functions(release=release):
            fname = str(f.get("function_name") or f.get("name") or "").strip().upper()
            check = self.check_function_compatibility(
                fname,
                release=release,
                layer=layer,
                entity_type=entity_type,
                expression_context="ANALYTICAL_FORMULA_ANNOTATION" if layer.upper() == "CONSUMPTION" else "ABAP_CDS_SELECT_LIST",
            )
            item = dict(f)
            item["resolved_compatibility_status"] = check["status"]
            if check["status"] in ("SUPPORTED", "CONDITIONAL"):
                supported_funcs.append(item)
            else:
                unsupported_funcs.append(item)

        casting_supported: list[dict[str, Any]] = []
        casting_blocked: list[dict[str, Any]] = []
        for cr in self.loader.get_casting_rules(release=release):
            st = str(cr.get("compatibility_status") or cr.get("status") or "UNKNOWN").upper()
            etypes = [str(e).upper() for e in cr.get("supported_entity_types", [])]
            if etypes and entity_type.upper() not in etypes and "ALL" not in etypes:
                continue
            if st in ("UNSUPPORTED", "FORBIDDEN", "BLOCKED"):
                casting_blocked.append(cr)
            else:
                casting_supported.append(cr)

        graph = self.loader.get_graph()
        return {
            "release": release,
            "layer": layer,
            "entity_type": entity_type,
            "object_type_spec": self.get_object_type_spec(layer) or self.get_object_type_spec(entity_type),
            "annotations": self.get_compatible_annotations(release=release, layer=layer, entity_type=entity_type),
            "functions": supported_funcs,
            "unsupported_functions": unsupported_funcs,
            "casting_rules": casting_supported,
            "blocked_casting_rules": casting_blocked,
            "semantic_rules": [
                sr for sr in self.loader.get_semantic_rules(release=release)
                if str(sr.get("compatibility_status", "")).upper() not in ("UNSUPPORTED", "FORBIDDEN")
            ],
            "kpis": self.loader.get_kpis(release=release),
            "parameters": self.loader.get_parameters(release=release),
            "activation_errors": self.loader.get_activation_errors(release=release),
            "graph_compatibility_rules": graph.get("compatibility_rules", {}),
            "graph_error_rule_mapping": graph.get("error_rule_mapping", []),
            "graph_conflicts": graph.get("conflicts", []),
        }
