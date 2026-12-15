"""Comprehensive release-aware CDS TemplateRegistry and TemplateSelector (Phase 13)."""

import json
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.models.common import CDSEntityType, CDSLayer


class TemplateSpec(BaseModel):
    """Full mandatory schema for every CDS/DCL template family."""

    template_id: str
    template_name: str
    template_description: str
    applicable_cds_layer: str
    applicable_cds_definition_type: str = CDSEntityType.VIEW_ENTITY.value
    supported_sap_releases: list[str] = Field(default_factory=lambda: ["2023", "2025"])
    required_inputs: list[str] = Field(default_factory=list)
    optional_inputs: list[str] = Field(default_factory=list)
    selection_conditions: list[str] = Field(default_factory=list)
    required_source_types: list[str] = Field(default_factory=list)
    required_fields: list[str] = Field(default_factory=list)
    optional_fields: list[str] = Field(default_factory=list)
    supported_data_types: list[str] = Field(default_factory=lambda: ["CHAR", "NUMC", "DATS", "CURR", "CUKY", "QUAN", "UNIT", "DEC", "INT4", "DECFLOAT34"])
    mandatory_annotations: list[str] = Field(default_factory=list)
    conditional_annotations: list[str] = Field(default_factory=list)
    optional_annotations: list[str] = Field(default_factory=list)
    forbidden_annotations: list[str] = Field(default_factory=list)
    parameter_definitions: list[str] = Field(default_factory=list)
    parameter_forwarding_rules: list[str] = Field(default_factory=list)
    supported_joins: list[str] = Field(default_factory=list)
    supported_associations: list[str] = Field(default_factory=list)
    cardinality_rules: list[str] = Field(default_factory=list)
    formula_patterns: list[str] = Field(default_factory=list)
    supported_functions: list[str] = Field(default_factory=list)
    cast_rules: list[str] = Field(default_factory=list)
    currency_handling: str = "Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode"
    quantity_handling: str = "Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure"
    aggregation_behavior: str = "NONE"
    exception_aggregation_behavior: str = "NONE"
    authorization_rules: list[str] = Field(default_factory=lambda: ["@AccessControl.authorizationCheck: #CHECK"])
    code_skeleton: str
    generation_instructions: list[str] = Field(default_factory=list)
    pre_generation_validation_rules: list[str] = Field(default_factory=list)
    post_generation_validation_rules: list[str] = Field(default_factory=list)
    known_error_conditions: list[str] = Field(default_factory=list)
    verified_correction_patterns: list[str] = Field(default_factory=list)
    reference_source_examples: list[str] = Field(default_factory=list)
    invalid_examples: list[str] = Field(default_factory=list)
    documentation_evidence: list[str] = Field(default_factory=list)
    activation_evidence: str = "NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY"
    functional_test_cases: list[str] = Field(default_factory=list)
    sac_compatibility_requirements: list[str] = Field(default_factory=list)


_LAYER_DEFAULTS: dict[str, dict[str, Any]] = {
    "BASIC": {
        "required_inputs": ["object_name", "source_table", "keys", "projected_fields"],
        "optional_inputs": ["parameters", "associations", "filters"],
        "required_source_types": ["SAP_DDIC_TABLE", "SAP_DDIC_VIEW"],
        "required_fields": ["key fields matching source table primary key"],
        "optional_fields": ["currency_code", "unit_of_measure", "date_fields"],
        "forbidden_anns": ["@Analytics.dataCategory: #CUBE", "@Analytics.query: true", "@OData.publish", "@Datasphere.*"],
        "joins": ["Avoid multi-fact joins in Basic views; keep 1:1 source alignment"],
        "associations": ["[0..1] to Dimension/Master Data views"],
        "cardinalities": ["[0..1]", "[1..1]"],
        "functions": ["CAST", "COALESCE", "SUBSTRING", "DATS_DAYS_BETWEEN"],
        "cast_rules": ["Never cast CUKY/UNIT to numeric or direct CURR to DECFLOAT34"],
        "instructions": [
            "Project verified source fields cleanly without analytical aggregation.",
            "Preserve CURR->CUKY and QUAN->UNIT semantic bindings.",
            "Avoid Cube or Query annotations in Basic layer.",
        ],
        "pre_rules": ["Verify source table in DDIC", "Verify PK keys selected", "Verify currency/unit dependency columns included"],
        "post_rules": ["No @Analytics.query", "No NDIV0 in DDL", "All projected fields traced to source table"],
        "known_errors": ["ERR_MISSING_CURRENCY_REF", "ERR_MISSING_UNIT_REF", "ERR_INVALID_OBJECT_NAME"],
        "corrections": ["Add @Semantics.amount.currencyCode or @Semantics.quantity.unitOfMeasure and project ref column"],
        "invalid_examples": ["@Analytics.query: true on #BASIC view", "Projected CURR column without CUKY reference"],
        "tests": ["Verify key uniqueness matches source table PK", "Verify zero row duplication"],
        "refs": ["sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json"],
    },
    "TEXT": {
        "required_inputs": ["object_name", "source_table", "representative_key", "text_field"],
        "optional_inputs": ["language_field", "key_date"],
        "required_source_types": ["SAP_TEXT_TABLE"],
        "required_fields": ["representative key", "@Semantics.text: true field"],
        "optional_fields": ["@Semantics.language: true field"],
        "forbidden_anns": ["@Analytics.dataCategory: #CUBE", "@Analytics.query: true", "@Aggregation.default: #SUM"],
        "joins": ["Avoid joins in Text views; single text table source"],
        "associations": ["Optional [0..1] to Language or parent key"],
        "cardinalities": ["[0..1]"],
        "functions": ["COALESCE"],
        "cast_rules": ["Preserve LANG / CHAR types without lossy casts"],
        "instructions": ["Annotate text field with @Semantics.text: true and set @ObjectModel.dataCategory: #TEXT."],
        "pre_rules": ["Verify language key presence when language-dependent", "Verify text field type CHAR/SSTRING"],
        "post_rules": ["No #SUM measures in Text view", "No missing representativeKey"],
        "known_errors": ["ERR_DUPLICATE_KEY_GRAIN", "ERR_INVALID_OBJECT_NAME"],
        "corrections": ["Include language key for language-dependent text table to avoid duplicate rows"],
        "invalid_examples": ["Language-dependent text table projected without @Semantics.language: true key"],
        "tests": ["Verify 1 row per key + $session.system_language"],
        "refs": ["sap_cds_technical_knowledge/s4hana_2023/templates/text_view.json"],
    },
    "DIMENSION": {
        "required_inputs": ["object_name", "source_object", "representative_key"],
        "optional_inputs": ["text_association", "attribute_associations", "hierarchy_fields"],
        "required_source_types": ["SAP_MASTER_TABLE", "BASIC_VIEW"],
        "required_fields": ["representative_key"],
        "optional_fields": ["_Text association", "business attributes"],
        "forbidden_anns": ["@Analytics.dataCategory: #CUBE", "@Analytics.query: true", "@Aggregation.default: #SUM"],
        "joins": ["Optional [0..1] lookup without fan-out"],
        "associations": ["association [0..*] to <TEXT_VIEW> as _Text"],
        "cardinalities": ["[0..1]", "[0..*] for language-dependent text"],
        "functions": ["CAST", "CONCAT", "COALESCE"],
        "cast_rules": ["Preserve master-data key domain lengths"],
        "instructions": ["Mark @Analytics.dataCategory: #DIMENSION and @ObjectModel.representativeKey."],
        "pre_rules": ["Verify unique key at master-data grain", "Verify _Text association target if declared"],
        "post_rules": ["Verify no Cube measures inside Dimension", "Expose associations used in annotations"],
        "known_errors": ["ERR_INVALID_ASSOC_EXPOSURE", "ERR_DUPLICATE_KEY_GRAIN"],
        "corrections": ["Expose _Text association in projection list when @ObjectModel.text.association is present"],
        "invalid_examples": ["@ObjectModel.text.association: '_Text' without exposing _Text in select list"],
        "tests": ["Verify distinct master keys with zero fan-out"],
        "refs": ["sap_cds_technical_knowledge/s4hana_2023/templates/dimension_view.json"],
    },
    "COMPOSITE": {
        "required_inputs": ["object_name", "source_objects", "keys", "projected_fields"],
        "optional_inputs": ["joins", "associations", "parameters", "group_by", "union_sources"],
        "required_source_types": ["BASIC_VIEW", "COMPOSITE_VIEW", "DIMENSION_VIEW"],
        "required_fields": ["target grain keys", "projected measures/dimensions"],
        "optional_fields": ["currency_reference", "unit_reference"],
        "forbidden_anns": ["@Analytics.query: true", "@OData.publish", "@Datasphere.*"],
        "joins": ["INNER JOIN / LEFT OUTER TO ONE JOIN aligned with verified PK/FK cardinality"],
        "associations": ["[0..1] / [1..1] to Dimensions"],
        "cardinalities": ["[0..1]", "[1..1]"],
        "functions": ["SUM", "MIN", "MAX", "COUNT", "CASE", "CURRENCY_CONVERSION", "DATS_DAYS_BETWEEN"],
        "cast_rules": ["Union branches require compatible column order & compatible ABAP types"],
        "instructions": ["Preserve target business grain; pre-aggregate before joining 1:N child tables."],
        "pre_rules": ["Verify join cardinality avoids N:M fan-out", "Verify UNION branch column alignment"],
        "post_rules": ["Forward mandatory source parameters", "Preserve CURR/QUAN semantics"],
        "known_errors": ["ERR_DUPLICATE_KEY_GRAIN", "ERR_MISSING_PARAM_FORWARDING_RUNTIME"],
        "corrections": ["Pre-aggregate child stream by parent key before joining header/item stream"],
        "invalid_examples": ["Joining unaggregated child table (1:N) onto header amounts without GROUP BY"],
        "tests": ["Compare record count & sum totals before and after join"],
        "refs": ["sap_cds_technical_knowledge/s4hana_2023/templates/cube_view_entity.json"],
    },
    "HELPER": {
        "required_inputs": ["object_name", "source_objects", "keys", "projected_fields"],
        "optional_inputs": ["parameters", "group_by", "filters"],
        "required_source_types": ["BASIC_VIEW", "COMPOSITE_VIEW"],
        "required_fields": ["group_by keys"],
        "optional_fields": ["aggregated helper measure"],
        "forbidden_anns": ["@Analytics.query: true", "@Analytics.dataCategory: #CUBE"],
        "joins": ["Prefer single-stream aggregation or 1:1 join"],
        "associations": ["Optional [0..1]"],
        "cardinalities": ["[0..1]"],
        "functions": ["SUM", "MIN", "MAX", "COUNT", "CASE", "DATS_DAYS_BETWEEN"],
        "cast_rules": ["Use typed literals in conditional sums"],
        "instructions": ["Encapsulate pre-aggregation or snapshot derivation cleanly at helper grain."],
        "pre_rules": ["Verify GROUP BY covers all non-aggregated fields"],
        "post_rules": ["Verify unique grain on output keys"],
        "known_errors": ["ERR_DUPLICATE_KEY_GRAIN", "ERR_TYPED_LITERAL_ZERO"],
        "corrections": ["Align GROUP BY columns with all non-aggregated select items"],
        "invalid_examples": ["Helper view omitting non-aggregated dimension from GROUP BY"],
        "tests": ["Verify helper output has 1 row per target key"],
        "refs": ["sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json"],
    },
    "CUBE": {
        "required_inputs": ["object_name", "source_objects", "keys", "dimensions", "measures"],
        "optional_inputs": ["parameters", "associations", "calculations", "filters"],
        "required_source_types": ["BASIC_VIEW", "COMPOSITE_VIEW"],
        "required_fields": ["grain keys", "additive measures with @Aggregation.default", "dimensions"],
        "optional_fields": ["currency_code", "unit_of_measure", "conversion parameters"],
        "forbidden_anns": ["@Analytics.query", "@AnalyticsDetails.query.formula", "@OData.publish", "@Datasphere.*"],
        "joins": ["Only cardinality-safe 1:1 / N:1 lookups"],
        "associations": ["association [0..1] to Dimension CDS with @ObjectModel.foreignKey.association"],
        "cardinalities": ["[0..1]", "[1..1]"],
        "functions": ["CURRENCY_CONVERSION", "UNIT_CONVERSION", "CURR_TO_DECFLOAT_AMOUNT", "GET_NUMERIC_VALUE", "DIVISION", "DATS_DAYS_BETWEEN", "CASE"],
        "cast_rules": ["Never cast CUKY/UNIT; never direct-cast CURR->DECFLOAT34; use curr_to_decfloat_amount or two-step DEC cast"],
        "instructions": [
            "Mark @VDM.viewType: #COMPOSITE and @Analytics.dataCategory: #CUBE.",
            "Apply @Aggregation.default: #SUM ONLY on truly additive measures.",
            "Defer post-aggregation ratios, percentages, averages, and distinct counts to Consumption Analytical Query.",
        ],
        "pre_rules": ["No #SUM on dimensions/IDs/ratios", "Verify currency/unit refs on every CURR/QUAN measure", "Forward all source parameters"],
        "post_rules": ["No NDIV0 in Cube DDL", "No placeholder expressions", "All associations exposed if referenced"],
        "known_errors": ["ERR_NDIV0_UNKNOWN", "ERR_MISSING_CURRENCY_REF", "ERR_MISSING_UNIT_REF", "ERR_AGGREGATION_ON_RATIO", "ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY"],
        "corrections": ["Bind CUKY/UNIT refs, use vdm_v_display_currency, replace NDIV0 with CASE/defer to Consumption"],
        "invalid_examples": ["@Aggregation.default: #SUM on Ratio field", "NDIV0( A / B ) inside Cube select list", "P_DisplayCurrency : displaycurrency"],
        "tests": ["Verify additive sums reconcile to source Basic/Composite totals", "Verify zero fan-out across joins"],
        "refs": ["reference_examples/sales_cube_reference_pattern.asddls"],
    },
    "CONSUMPTION": {
        "required_inputs": ["object_name", "cube_source", "dimensions", "measures"],
        "optional_inputs": ["parameters", "kpis", "formulas", "exception_aggregation", "filters"],
        "required_source_types": ["CUBE_VIEW"],
        "required_fields": ["query axes dimensions", "cube measures", "derived KPI formulas"],
        "optional_fields": ["DisplayCurrency parameters", "KeyDate / Period parameters"],
        "forbidden_anns": ["@Analytics.dataCategory: #CUBE", "@Datasphere.*", "@AbapCatalog.sqlViewName", "@Analytics.query: true", "@AnalyticsDetails.query.formula"],
        "joins": ["Analytical Projection Queries do NOT add SQL joins; project from Cube"],
        "associations": ["Propagated via Cube or analytical projection"],
        "cardinalities": ["[0..1]"],
        "functions": ["RATIO_OF", "CURR_TO_DECFLOAT_AMOUNT", "GET_NUMERIC_VALUE", "EXCEPTION_AGGREGATION (COUNT_DISTINCT)"],
        "cast_rules": ["Use virtual <Unit> : dd_cds_calculated_unit for Amount/Quantity ratios, cast( '%' as abap.unit( 3 ) ) for percentages, and cast( 1 as abap.int4 ) ONLY with @AnalyticsDetails.exceptionAggregationSteps #COUNT_DISTINCT"],
        "instructions": [
            "Use `define transient view entity <NAME> provider contract analytical_query as projection on <CUBE>` with mandatory `@AccessControl.authorizationCheck: #NOT_ALLOWED` (plus recommended VDM/ObjectModel annotations) for 2023/2025.",
            "Do NOT mix `@AbapCatalog.sqlViewName`, `@Analytics.query: true`, or classic `@AnalyticsDetails.query.formula` / NDIV0 / dummy `cast(0 as ...)` into modern transient analytical projection views.",
            "Forward all Cube parameters with `$parameters.<ParamName>`.",
            "Compile ratios/percentages with `@Aggregation.default: #FORMULA` + `ratio_of( portion => ..., total => ... )`, currency arithmetic with `curr_to_decfloat_amount(...)`, and distinct counts with `@AnalyticsDetails.exceptionAggregationSteps` (#COUNT_DISTINCT).",
        ],
        "pre_rules": ["No dummy `1 as KPI` or `cast(0 as ...)` without verified semantics", "Forward all mandatory Cube parameters", "Distinguish AverageSellingPrice (Amount/Qty) from AverageInvoiceValue (Amount/DistinctDocs)"],
        "post_rules": ["Verify every query field exists in source Cube", "Verify @AccessControl.authorizationCheck: #NOT_ALLOWED on transient queries", "Intended SAC Live InA data source only (SAC connectivity is OUT_OF_SCOPE)"],
        "known_errors": ["ERR_CLASSIC_VS_TRANSIENT_QUERY", "ERR_MISSING_PARAM_FORWARDING_RUNTIME", "ERR_PERCENTAGEUNIT_NOT_FOUND", "ERR_UNKNOWN_FUNCTION_NDIV0"],
        "corrections": ["Remove sqlViewName/@Analytics.query: true/@AnalyticsDetails.query.formula on transient queries; use @Aggregation.default: #FORMULA + ratio_of / curr_to_decfloat_amount"],
        "invalid_examples": ["1 as GrossMarginPercentage without verified formula", "@AnalyticsDetails.query.formula: 'NDIV0(...)' inside transient analytical projection", "Classic sqlViewName + transient view entity together"],
        "tests": ["Verify post-aggregation ratio = SUM(Num)/SUM(Den)", "Verify zero-denominator handling via ratio_of returns 0 without dump"],
        "refs": ["https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html", "sap_cds_technical_knowledge/s4hana_2025/templates/analytical_projection.json"],
    },
    "DCL": {
        "required_inputs": ["role_name", "target_cds_entity", "authorization_rule"],
        "optional_inputs": ["pfcg_object", "inherited_entity"],
        "required_source_types": ["BASIC_VIEW", "DIMENSION_VIEW", "COMPOSITE_VIEW", "CUBE_VIEW", "CLASSIC_ANALYTICAL_QUERY"],
        "required_fields": ["target entity authorization field or inheriting conditions"],
        "optional_fields": [],
        "forbidden_anns": ["@VDM.*", "@Analytics.*", "@Aggregation.*"],
        "joins": ["Not applicable in DCL"],
        "associations": ["Not applicable in DCL"],
        "cardinalities": [],
        "functions": ["aspect pfcg_auth", "inheriting conditions from entity"],
        "cast_rules": ["Not applicable in DCL"],
        "instructions": ["Never invent PFCG authorization objects; use verified PFCG objects or inheriting conditions."],
        "pre_rules": ["Target entity matches exact CDS view name", "No #CHECK -> #NOT_REQUIRED downgrade"],
        "post_rules": ["Valid `define role ... { grant select on ... }` syntax"],
        "known_errors": ["ERR_INVALID_OBJECT_NAME"],
        "corrections": ["Align DCL target entity name with approved CDS entity"],
        "invalid_examples": ["grant select on NonExistentView", "Invented PFCG object Z_FAKE_AUTH"],
        "tests": ["Verify unauthorized company codes/orgs are filtered at runtime (pending S3D)"],
        "refs": ["sap_cds_annotation_knowledge/README.md", "reference_examples/imported/collections/.../05_dcl/ZI_COL_CollectionsCube.asdcls", "reference_examples/imported/collections/.../05_dcl/ZC_COL_Queries.asdcls"],
    },
}


def _t(
    tid: str,
    name: str,
    desc: str,
    layer: str,
    skeleton: str,
    *,
    def_type: str = "VIEW_ENTITY",
    releases: Optional[list[str]] = None,
    conditions: Optional[list[str]] = None,
    mandatory_anns: Optional[list[str]] = None,
    forbidden_anns: Optional[list[str]] = None,
    agg: str = "NONE",
    exc_agg: str = "NONE",
    formulas: Optional[list[str]] = None,
    sac_reqs: Optional[list[str]] = None,
    param_defs: Optional[list[str]] = None,
    param_fwd: Optional[list[str]] = None,
) -> TemplateSpec:
    d = _LAYER_DEFAULTS.get(layer.upper(), _LAYER_DEFAULTS["COMPOSITE"])
    default_params = list(param_defs or [])
    default_fwd = list(param_fwd or [])
    if "PARAMETER" in tid or "CURRENCY" in tid or "QUANTITY" in tid or "AGING" in tid or "SNAPSHOT" in tid or layer in ("CUBE", "CONSUMPTION"):
        if not default_params and ("PARAMETER" in tid or "CURRENCY" in tid or "AGING" in tid or "SNAPSHOT" in tid):
            default_params = ["Declare required parameters matching ParametersRegistry (vdm_v_display_currency, kurst, abap.dats, abap.numc(4))"]
        if not default_fwd and layer in ("COMPOSITE", "CUBE", "CONSUMPTION"):
            default_fwd = ["Forward every source parameter as ( P_Param : $parameters.P_Param )"]

    default_formula_pattern = ["Row-level safe expressions"]
    if layer == "CONSUMPTION":
        if def_type == "DDIC_BASED_VIEW":
            default_formula_pattern = ["Classic @DefaultAggregation: #FORMULA + @AnalyticsDetails.query.formula: 'NDIV0(...)' + exceptionAggregationSteps"]
        else:
            default_formula_pattern = ["Inline @Aggregation.default: #FORMULA (ratio_of / curr_to_decfloat_amount) + @AnalyticsDetails.exceptionAggregationSteps"]

    layer_refs_by_id = {
        "BASIC": ["reference_examples/imported/sales_performance/.../10_ZI_SPZ_BillingDocumentItem.asddls"],
        "TEXT": ["reference_examples/imported/sales_performance/.../20_ZI_SPZ_ProductText.asddls"],
        "DIMENSION": ["reference_examples/imported/sales_performance/.../30_ZI_SP_Customer.asddls"],
        "HELPER": ["reference_examples/imported/sales_performance/.../42_ZI_SP_YearHelper.asddls"],
        "COMPOSITE": ["reference_examples/imported/sales_performance/.../60_ZI_SP_BillingItemRecon.asddls", "reference_examples/imported/sales_performance/.../70_ZI_SP_SalesActualTargetUnion.asddls", "reference_examples/imported/collections/.../02_composite/ZI_COL_ArMonthlySnapshot.asddls"],
        "CUBE": ["reference_examples/imported/sales_performance/.../ZI_SalesPerformanceCube.txt", "reference_examples/imported/collections/.../03_cube/ZI_COL_CollectionsCube.asddls"],
        "CONSUMPTION": ["reference_examples/imported/sales_performance/.../ZC_SalesPerformanceQuery.txt", "reference_examples/imported/sales_performance/.../ZC_SalesProductMarginQuery.txt", "reference_examples/imported/collections/.../04_query/ZC_COL_CollectionsTQ.asddls"],
    }

    return TemplateSpec(
        template_id=tid,
        template_name=name,
        template_description=desc,
        applicable_cds_layer=layer,
        applicable_cds_definition_type=def_type,
        supported_sap_releases=releases or ["2023", "2025"],
        selection_conditions=conditions or [f"layer == {layer}"],
        required_inputs=list(d["required_inputs"]),
        optional_inputs=list(d["optional_inputs"]),
        required_source_types=list(d["required_source_types"]),
        required_fields=list(d["required_fields"]),
        optional_fields=list(d["optional_fields"]),
        mandatory_annotations=mandatory_anns or [],
        forbidden_annotations=forbidden_anns or list(d["forbidden_anns"]),
        parameter_definitions=default_params,
        parameter_forwarding_rules=default_fwd,
        supported_joins=list(d["joins"]),
        supported_associations=list(d["associations"]),
        cardinality_rules=list(d["cardinalities"]),
        formula_patterns=formulas or default_formula_pattern,
        supported_functions=list(d["functions"]),
        cast_rules=list(d["cast_rules"]),
        aggregation_behavior=agg,
        exception_aggregation_behavior=exc_agg,
        code_skeleton=skeleton,
        generation_instructions=list(d["instructions"]),
        pre_generation_validation_rules=list(d["pre_rules"]),
        post_generation_validation_rules=list(d["post_rules"]),
        known_error_conditions=list(d["known_errors"]),
        verified_correction_patterns=list(d["corrections"]),
        invalid_examples=list(d["invalid_examples"]),
        functional_test_cases=list(d["tests"]),
        sac_compatibility_requirements=sac_reqs or (["Direct S/4HANA live InA consumption (pending S3D syntax/activation verification)"] if layer in ("CUBE", "CONSUMPTION") else []),
        documentation_evidence=["sap_cds_technical_knowledge", "sap_cds_annotation_knowledge", "https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html", "https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract"],
        reference_source_examples=list(dict.fromkeys(list(d["refs"]) + layer_refs_by_id.get(layer.upper(), []))),
        activation_evidence="NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY",
    )


_BASIC_SKELETON = (
    "@AbapCatalog.viewEnhancementCategory: [#NONE]\n"
    "@AccessControl.authorizationCheck: #CHECK\n"
    "@EndUserText.label: '<LABEL>'\n"
    "@VDM.viewType: #BASIC\n"
    "define view entity <OBJECT_NAME>\n"
    "  <PARAMETERS>\n"
    "  as select from <SOURCE_TABLE>\n"
    "{\n  <KEYS_AND_FIELDS>\n}"
)

_TEXT_SKELETON = (
    "@AccessControl.authorizationCheck: #NOT_REQUIRED\n"
    "@EndUserText.label: '<LABEL>'\n"
    "@ObjectModel.dataCategory: #TEXT\n"
    "@ObjectModel.representativeKey: '<REP_KEY>'\n"
    "@VDM.viewType: #BASIC\n"
    "define view entity <OBJECT_NAME>\n"
    "  as select from <TEXT_TABLE>\n"
    "{\n  @Semantics.language: true\n  key <LANG_FIELD> as Language,\n  key <KEY_FIELD>,\n  @Semantics.text: true\n  <TEXT_FIELD>\n}"
)

_TEXT_LANG_INDEP_SKELETON = (
    "@AccessControl.authorizationCheck: #NOT_REQUIRED\n"
    "@EndUserText.label: '<LABEL>'\n"
    "@ObjectModel.dataCategory: #TEXT\n"
    "@ObjectModel.representativeKey: '<REP_KEY>'\n"
    "@VDM.viewType: #BASIC\n"
    "define view entity <OBJECT_NAME>\n"
    "  as select from <TEXT_TABLE>\n"
    "{\n  key <KEY_FIELD>,\n  @Semantics.text: true\n  <TEXT_FIELD>\n}"
)

_DIM_SKELETON = (
    "@AccessControl.authorizationCheck: #CHECK\n"
    "@Analytics.dataCategory: #DIMENSION\n"
    "@EndUserText.label: '<LABEL>'\n"
    "@ObjectModel.representativeKey: '<REP_KEY>'\n"
    "@VDM.viewType: #BASIC\n"
    "define view entity <OBJECT_NAME>\n"
    "  as select from <SOURCE>\n"
    "  <ASSOCIATIONS>\n"
    "{\n  <KEYS_AND_ATTRIBUTES>\n}"
)

_COMPOSITE_SKELETON = (
    "@AbapCatalog.viewEnhancementCategory: [#NONE]\n"
    "@AccessControl.authorizationCheck: #CHECK\n"
    "@EndUserText.label: '<LABEL>'\n"
    "@VDM.viewType: #COMPOSITE\n"
    "define view entity <OBJECT_NAME>\n"
    "  <PARAMETERS>\n"
    "  as select from <PRIMARY_SOURCE> as Source\n"
    "  <JOINS_AND_ASSOCIATIONS>\n"
    "{\n  <PROJECTED_ELEMENTS>\n}"
)

_COMPOSITE_UNION_SKELETON = (
    "@AbapCatalog.viewEnhancementCategory: [#NONE]\n"
    "@AccessControl.authorizationCheck: #CHECK\n"
    "@EndUserText.label: '<LABEL>'\n"
    "@VDM.viewType: #COMPOSITE\n"
    "define view entity <OBJECT_NAME>\n"
    "  <PARAMETERS>\n"
    "  as select from <ACTUAL_SOURCE> as Actual\n"
    "{\n  <ACTUAL_COLUMNS>\n}\n"
    "union all\n"
    "select from <TARGET_SOURCE> as Target\n"
    "{\n  <ALIGNED_TARGET_COLUMNS>\n}"
)

_CUBE_SKELETON = (
    "@EndUserText.label: '<LABEL>'\n"
    "@VDM.viewType: #COMPOSITE\n"
    "@Analytics.dataCategory: #CUBE\n"
    "@Analytics.internalName: #LOCAL\n"
    "@AccessControl.authorizationCheck: #CHECK\n"
    "@Metadata.ignorePropagatedAnnotations: true\n"
    "@AbapCatalog.viewEnhancementCategory: [#NONE]\n"
    "define view entity <OBJECT_NAME>\n"
    "  <PARAMETERS>\n"
    "  as select from <SOURCE_VIEW> as Source\n"
    "  <JOINS_AND_ASSOCIATIONS>\n"
    "{\n  <KEYS_DIMENSIONS_MEASURES>\n}"
)

_TRANSIENT_QUERY_SKELETON = (
    "@AccessControl.authorizationCheck: #NOT_ALLOWED\n"
    "@EndUserText.label: '<LABEL>'\n"
    "@VDM.viewType: #CONSUMPTION\n"
    "@ObjectModel.modelingPattern: #ANALYTICAL_QUERY\n"
    "@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]\n"
    "define transient view entity <OBJECT_NAME>\n"
    "  provider contract analytical_query\n"
    "  <PARAMETERS>\n"
    "  as projection on <CUBE_NAME>\n"
    "{\n  <ROWS_COLUMNS_FORMULAS>\n}"
)

_CLASSIC_QUERY_SKELETON = (
    "@AbapCatalog.sqlViewName: '<SQL_VIEW_NAME>'\n"
    "@AccessControl.authorizationCheck: #CHECK\n"
    "@EndUserText.label: '<LABEL>'\n"
    "@VDM.viewType: #CONSUMPTION\n"
    "@Analytics.query: true\n"
    "define view <OBJECT_NAME>\n"
    "  as select from <CUBE_NAME>\n"
    "{\n  <ROWS_COLUMNS_FORMULAS>\n}"
)

_DCL_SKELETON = (
    "@EndUserText.label: 'Access Control for <TARGET_CDS>'\n"
    "@MappingRole: true\n"
    "define role <DCL_NAME> {\n"
    "  grant select on <TARGET_CDS>\n"
    "    where <AUTH_CONDITION>;\n"
    "}"
)


def build_default_templates() -> list[TemplateSpec]:
    """All 47 release-aware CDS/DCL templates with full Phase 2 contracts."""
    return [
        # ---- Basic (9) ----
        _t("BASIC_TRANSACTIONAL", "Basic Transactional View", "Reusable transactional Basic CDS View Entity.", "BASIC", _BASIC_SKELETON, mandatory_anns=["@VDM.viewType: #BASIC", "@AccessControl.authorizationCheck", "@EndUserText.label"]),
        _t("BASIC_HEADER", "Basic Header View", "Header-grain Basic CDS View Entity.", "BASIC", _BASIC_SKELETON, conditions=["table_classification == HEADER"], mandatory_anns=["@VDM.viewType: #BASIC"]),
        _t("BASIC_ITEM", "Basic Item View", "Item-grain Basic CDS View Entity.", "BASIC", _BASIC_SKELETON, conditions=["table_classification == ITEM"], mandatory_anns=["@VDM.viewType: #BASIC"]),
        _t("BASIC_MASTER_DATA", "Basic Master Data View", "Master-data Basic CDS View Entity.", "BASIC", _BASIC_SKELETON, conditions=["table_classification == MASTER_DATA"], mandatory_anns=["@VDM.viewType: #BASIC"]),
        _t("BASIC_CONFIGURATION", "Basic Configuration View", "Customizing/configuration Basic CDS View Entity.", "BASIC", _BASIC_SKELETON, conditions=["table_classification == CONFIGURATION"], mandatory_anns=["@VDM.viewType: #BASIC"]),
        _t("BASIC_CALENDAR", "Basic Calendar View", "Calendar/time Basic CDS View Entity.", "BASIC", _BASIC_SKELETON, conditions=["table_classification == CALENDAR"], mandatory_anns=["@VDM.viewType: #BASIC"]),
        _t("BASIC_TARGET", "Basic Target/Plan View", "Target or budget Basic CDS View Entity.", "BASIC", _BASIC_SKELETON, conditions=["table_classification == TARGET"], mandatory_anns=["@VDM.viewType: #BASIC"]),
        _t("BASIC_FLAT_SOURCE", "Basic Flat Source View", "Single flat table Basic CDS View Entity.", "BASIC", _BASIC_SKELETON, conditions=["single_flat_source"], mandatory_anns=["@VDM.viewType: #BASIC"]),
        _t("BASIC_PARAMETERIZED", "Basic Parameterized View", "Parameterized Basic CDS View Entity.", "BASIC", _BASIC_SKELETON, conditions=["has_parameters"], mandatory_anns=["@VDM.viewType: #BASIC"], param_defs=["Declare P_KeyDate / source date parameter with verified ABAP/DDIC type"]),
        # ---- Text (3) ----
        _t("TEXT_LANGUAGE_DEPENDENT", "Language-Dependent Text View", "Text CDS view with @Semantics.language and @Semantics.text.", "TEXT", _TEXT_SKELETON, conditions=["has_language_field == True"], mandatory_anns=["@ObjectModel.dataCategory: #TEXT", "@Semantics.language: true", "@Semantics.text: true"]),
        _t("TEXT_LANGUAGE_INDEPENDENT", "Language-Independent Text View", "Text CDS view without language key.", "TEXT", _TEXT_LANG_INDEP_SKELETON, conditions=["has_language_field == False"], mandatory_anns=["@ObjectModel.dataCategory: #TEXT", "@Semantics.text: true"]),
        _t("TEXT_COMPOSITE_KEY", "Composite-Key Text View", "Text CDS view with multi-field key.", "TEXT", _TEXT_SKELETON, conditions=["composite_key == True"], mandatory_anns=["@ObjectModel.dataCategory: #TEXT", "@ObjectModel.representativeKey"]),
        # ---- Dimension (5) ----
        _t("DIMENSION_STANDARD", "Standard Dimension View", "Analytical Dimension CDS View Entity.", "DIMENSION", _DIM_SKELETON, mandatory_anns=["@Analytics.dataCategory: #DIMENSION", "@ObjectModel.representativeKey"]),
        _t("DIMENSION_WITH_TEXT", "Dimension View With Text Association", "Dimension CDS exposing _Text association.", "DIMENSION", _DIM_SKELETON, conditions=["has_text_view"], mandatory_anns=["@Analytics.dataCategory: #DIMENSION", "@ObjectModel.text.association"]),
        _t("DIMENSION_WITH_ASSOCIATIONS", "Dimension View With Associations", "Dimension CDS with attribute associations.", "DIMENSION", _DIM_SKELETON, conditions=["has_attribute_associations"], mandatory_anns=["@Analytics.dataCategory: #DIMENSION", "@ObjectModel.foreignKey.association"]),
        _t("DIMENSION_CALENDAR", "Calendar Dimension View", "Time/Calendar analytical Dimension CDS.", "DIMENSION", _DIM_SKELETON, conditions=["calendar_dimension"], mandatory_anns=["@Analytics.dataCategory: #DIMENSION", "@Semantics.calendar"]),
        _t("DIMENSION_HIERARCHICAL", "Hierarchical Dimension View", "Dimension CDS supporting parent-child/level hierarchy.", "DIMENSION", _DIM_SKELETON, conditions=["hierarchical_dimension"], mandatory_anns=["@Analytics.dataCategory: #DIMENSION", "@Hierarchy.parentChild"]),
        # ---- Composite (8) ----
        _t("COMPOSITE_JOIN", "Composite Multi-Table Join View", "Composite view combining header/item/master sources via explicit joins.", "COMPOSITE", _COMPOSITE_SKELETON, conditions=["has_joins == True"], mandatory_anns=["@VDM.viewType: #COMPOSITE"]),
        _t("COMPOSITE_UNION", "Composite Union View", "Composite view using UNION ALL across compatible sources.", "COMPOSITE", _COMPOSITE_UNION_SKELETON, conditions=["has_union == True"], mandatory_anns=["@VDM.viewType: #COMPOSITE"]),
        _t("COMPOSITE_PRE_AGGREGATION", "Composite Pre-Aggregation View", "Composite view aligning granularity via GROUP BY before Cube consumption.", "COMPOSITE", _COMPOSITE_SKELETON, conditions=["pre_aggregation_required"], mandatory_anns=["@VDM.viewType: #COMPOSITE"], agg="GROUP_BY"),
        _t("COMPOSITE_SNAPSHOT", "Composite Snapshot View", "Composite view computing key-date open/snapshot state.", "COMPOSITE", _COMPOSITE_SKELETON, conditions=["has_snapshot == True"], mandatory_anns=["@VDM.viewType: #COMPOSITE"], formulas=["Snapshot open items using $parameters.P_KeyDate"]),
        _t("COMPOSITE_HELPER", "Composite Helper View", "Intermediate helper view resolving fan-out or complex derivations.", "HELPER", _COMPOSITE_SKELETON, conditions=["layer == HELPER"], mandatory_anns=["@VDM.viewType: #COMPOSITE"]),
        _t("COMPOSITE_PARAMETERIZED", "Composite Parameterized View", "Composite view forwarding input parameters.", "COMPOSITE", _COMPOSITE_SKELETON, conditions=["has_parameters == True"], mandatory_anns=["@VDM.viewType: #COMPOSITE"]),
        _t("COMPOSITE_RECONCILIATION", "Composite Reconciliation View", "Composite view reconciling header/item or actual/cleared amounts.", "COMPOSITE", _COMPOSITE_SKELETON, conditions=["reconciliation_required"], mandatory_anns=["@VDM.viewType: #COMPOSITE"]),
        _t("COMPOSITE_MULTI_SOURCE", "Composite Multi-Source Integration View", "Composite view integrating multiple transactional/master sources.", "COMPOSITE", _COMPOSITE_SKELETON, conditions=["multi_source"], mandatory_anns=["@VDM.viewType: #COMPOSITE"]),
        # ---- Cube (10) ----
        _t("CUBE_STANDARD", "Standard Analytical Cube", "Analytical Cube CDS View Entity (@VDM.viewType:#COMPOSITE, @Analytics.dataCategory:#CUBE).", "CUBE", _CUBE_SKELETON, mandatory_anns=["@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE", "@Aggregation.default"], forbidden_anns=["@Analytics.query", "@Datasphere.*"], agg="ADDITIVE", sac_reqs=["Expose #SUM measures and dimension keys"]),
        _t("CUBE_PARAMETERIZED", "Parameterized Analytical Cube", "Cube with input parameters and parameter forwarding.", "CUBE", _CUBE_SKELETON, conditions=["has_parameters"], mandatory_anns=["@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE"], forbidden_anns=["@Analytics.query"], agg="ADDITIVE"),
        _t("CUBE_CURRENCY_CONVERSION", "Currency-Conversion Analytical Cube", "Cube performing currency_conversion() with P_DisplayCurrency and P_ExchangeRateType.", "CUBE", _CUBE_SKELETON, conditions=["currency_conversion_required"], mandatory_anns=["@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE", "@Semantics.amount.currencyCode"], forbidden_anns=["@Analytics.query"], formulas=["currency_conversion(amount=>..., source_currency=>..., target_currency=>$parameters.P_DisplayCurrency, exchange_rate_date=>..., exchange_rate_type=>$parameters.P_ExchangeRateType, error_handling=>'SET_TO_NULL')"], param_defs=["P_DisplayCurrency : vdm_v_display_currency", "P_ExchangeRateType : kurst"]),
        _t("CUBE_QUANTITY_CONVERSION", "Quantity-Conversion Analytical Cube", "Cube performing unit_conversion() across compatible UoMs.", "CUBE", _CUBE_SKELETON, conditions=["quantity_conversion_required"], mandatory_anns=["@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE", "@Semantics.quantity.unitOfMeasure"], forbidden_anns=["@Analytics.query"], formulas=["unit_conversion(...)"], param_defs=["P_TargetUnit : meins"]),
        _t("CUBE_ACTUAL_TARGET", "Actual vs Target Analytical Cube", "Cube unifying actual and target streams with common grain and currency.", "CUBE", _CUBE_SKELETON, conditions=["actual_vs_target"], mandatory_anns=["@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE"]),
        _t("CUBE_SNAPSHOT", "Snapshot Analytical Cube", "Cube modeling key-date balances/open amounts.", "CUBE", _CUBE_SKELETON, conditions=["has_snapshot"], mandatory_anns=["@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE"], param_defs=["P_KeyDate : abap.dats"]),
        _t("CUBE_RECONCILIATION", "Reconciliation Analytical Cube", "Cube exposing reconciled operational and financial measures.", "CUBE", _CUBE_SKELETON, conditions=["reconciliation"], mandatory_anns=["@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE"]),
        _t("CUBE_AGING", "Aging Analytical Cube", "Cube computing key-date aging buckets via CASE + DATS_DAYS_BETWEEN.", "CUBE", _CUBE_SKELETON, conditions=["has_aging"], mandatory_anns=["@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE"], formulas=["case when dats_days_between(DueDate, $parameters.P_KeyDate) <= 30 ... end"], param_defs=["P_KeyDate : abap.dats"]),
        _t("CUBE_MULTI_SOURCE", "Multi-Source Analytical Cube", "Cube built over Composite multi-source integration layer.", "CUBE", _CUBE_SKELETON, conditions=["multi_source"], mandatory_anns=["@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE"]),
        _t("CUBE_RESTRICTED_MEASURES", "Cube Supporting Restricted Measures", "Cube exposing period/status attributes required for Consumption restricted measures.", "CUBE", _CUBE_SKELETON, conditions=["has_restricted_measures"], mandatory_anns=["@VDM.viewType: #COMPOSITE", "@Analytics.dataCategory: #CUBE"]),
        # ---- Consumption Analytical Queries (8) ----
        _t("CONSUMPTION_CLASSIC_ANALYTICAL_QUERY", "Classic DDIC Analytical Query", "Classic DDIC-based analytical query (@Analytics.query: true; deprecated for new dev in 2025, backward compatible).", "CONSUMPTION", _CLASSIC_QUERY_SKELETON, def_type="DDIC_BASED_VIEW", releases=["2023", "2025"], mandatory_anns=["@AbapCatalog.sqlViewName", "@VDM.viewType: #CONSUMPTION", "@Analytics.query: true"], forbidden_anns=["provider contract analytical_query", "define transient view entity", "@Datasphere.*"], sac_reqs=["Prefer transient analytical projection query for new 2023/2025 queries"]),
        _t("CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY", "Transient Analytical Projection Query", "Modern S/4HANA 2023/2025 transient view entity with provider contract analytical_query.", "CONSUMPTION", _TRANSIENT_QUERY_SKELETON, def_type="PROJECTION_VIEW", releases=["2023", "2025"], mandatory_anns=["@AccessControl.authorizationCheck: #NOT_ALLOWED", "provider contract analytical_query"], forbidden_anns=["@Analytics.query: true", "@AbapCatalog.sqlViewName", "@Analytics.dataCategory: #CUBE", "@AnalyticsDetails.query.formula"], sac_reqs=["Designed for direct SAC Live InA analytical consumption (SAC connectivity out of workflow scope)"]),
        _t("CONSUMPTION_PARAMETERIZED_QUERY", "Parameterized Analytical Query", "Transient analytical query forwarding parameters to underlying Cube.", "CONSUMPTION", _TRANSIENT_QUERY_SKELETON, def_type="PROJECTION_VIEW", conditions=["has_parameters"], mandatory_anns=["@AccessControl.authorizationCheck: #NOT_ALLOWED", "provider contract analytical_query"], forbidden_anns=["@Analytics.query: true", "@AbapCatalog.sqlViewName", "@AnalyticsDetails.query.formula"]),
        _t("CONSUMPTION_RESTRICTED_MEASURES", "Analytical Query With Restricted Measures", "Query projecting Cube restricted period/status measures with analytical axes.", "CONSUMPTION", _TRANSIENT_QUERY_SKELETON, def_type="PROJECTION_VIEW", conditions=["has_restricted_measures"], mandatory_anns=["@AccessControl.authorizationCheck: #NOT_ALLOWED", "provider contract analytical_query"], forbidden_anns=["@Analytics.query: true", "@AnalyticsDetails.query.formula"]),
        _t("CONSUMPTION_FORMULA_MEASURES", "Analytical Query With Post-Aggregation Formulas", "Transient analytical projection computing ratios, margins, and averages inline via @Aggregation.default: #FORMULA + ratio_of / curr_to_decfloat_amount.", "CONSUMPTION", _TRANSIENT_QUERY_SKELETON, def_type="PROJECTION_VIEW", conditions=["has_formulas"], mandatory_anns=["@AccessControl.authorizationCheck: #NOT_ALLOWED", "@Aggregation.default: #FORMULA", "provider contract analytical_query"], forbidden_anns=["@Analytics.query: true", "@AnalyticsDetails.query.formula", "@AbapCatalog.sqlViewName"], formulas=["@Aggregation.default: #FORMULA\n@Semantics.quantity.unitOfMeasure: 'PercentUnit'\nratio_of( portion => <num>, total => <den> ) * 100 as <Alias>"]),
        _t("CONSUMPTION_EXCEPTION_AGGREGATION", "Analytical Query With Exception Aggregation", "Query defining @AnalyticsDetails.exceptionAggregationSteps.", "CONSUMPTION", _TRANSIENT_QUERY_SKELETON, def_type="PROJECTION_VIEW", conditions=["exception_aggregation"], mandatory_anns=["@AccessControl.authorizationCheck: #NOT_ALLOWED", "@AnalyticsDetails.exceptionAggregationSteps", "provider contract analytical_query"], forbidden_anns=["@Analytics.query: true", "@AnalyticsDetails.query.formula"], exc_agg="COUNT_DISTINCT / LAST / AVG"),
        _t("CONSUMPTION_DISTINCT_COUNT", "Analytical Query With Distinct Count", "Query counting distinct keys via @Aggregation.default: #FORMULA + @AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregationBehavior: #COUNT_DISTINCT }].", "CONSUMPTION", _TRANSIENT_QUERY_SKELETON, def_type="PROJECTION_VIEW", conditions=["has_distinct_count"], mandatory_anns=["@AccessControl.authorizationCheck: #NOT_ALLOWED", "@Aggregation.default: #FORMULA", "@AnalyticsDetails.exceptionAggregationSteps"], forbidden_anns=["@Analytics.query: true", "@AnalyticsDetails.query.formula"], exc_agg="COUNT_DISTINCT"),
        _t("CONSUMPTION_TIME_COMPARISON", "Analytical Query With YoY/MoM Time Comparison", "Query computing YoY/MoM growth inline via @Aggregation.default: #FORMULA + ratio_of over Cube current/previous year measures.", "CONSUMPTION", _TRANSIENT_QUERY_SKELETON, def_type="PROJECTION_VIEW", conditions=["has_time_comparison"], mandatory_anns=["@AccessControl.authorizationCheck: #NOT_ALLOWED", "@Aggregation.default: #FORMULA", "provider contract analytical_query"], forbidden_anns=["@Analytics.query: true", "@AnalyticsDetails.query.formula"], param_defs=["P_CurrentYear : abap.numc(4)", "P_PreviousYear : abap.numc(4)"]),
        # ---- DCL Authorization (4) ----
        _t("DCL_PFCG_AUTHORIZATION", "PFCG Role-Based DCL", "CDS Access Control role mapping PFCG authorization objects.", "DCL", _DCL_SKELETON, def_type="DCL", conditions=["pfcg_authorization"], mandatory_anns=["@MappingRole: true"]),
        _t("DCL_INHERITED_AUTHORIZATION", "Inherited DCL Role", "CDS Access Control inheriting conditions from underlying Basic/Composite CDS.", "DCL", _DCL_SKELETON, def_type="DCL", conditions=["inherited_authorization"], mandatory_anns=["@MappingRole: true"]),
        _t("DCL_CUBE_AUTHORIZATION", "Cube Analytical DCL Role", "CDS Access Control protecting Analytical Cube records.", "DCL", _DCL_SKELETON, def_type="DCL", conditions=["cube_authorization"], mandatory_anns=["@MappingRole: true"]),
        _t("DCL_QUERY_AUTHORIZATION", "Classic Query DCL Role", "CDS Access Control protecting Classic Analytical Queries (transient queries use #NOT_ALLOWED and inherit Cube DCL).", "DCL", _DCL_SKELETON, def_type="DCL", releases=["2023", "2025"], conditions=["query_authorization"], mandatory_anns=["@MappingRole: true"]),
    ]


class TemplateRegistry:
    """Release-aware registry of CDS & DCL templates enriched with disk template skeletons."""

    def __init__(self, project_root: Optional[Path] = None) -> None:
        self.project_root = project_root or Path(__file__).resolve().parents[3]
        self.templates: list[TemplateSpec] = build_default_templates()
        self.by_id: dict[str, TemplateSpec] = {t.template_id: t for t in self.templates}
        self._enrich_from_disk_templates()

    def _enrich_from_disk_templates(self) -> None:
        tech_root = self.project_root / "sap_cds_technical_knowledge"
        mapping = {
            "basic_view_entity.json": "BASIC_TRANSACTIONAL",
            "cube_view_entity.json": "CUBE_STANDARD",
            "analytical_projection.json": "CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY",
            "dimension_view.json": "DIMENSION_STANDARD",
            "text_view.json": "TEXT_LANGUAGE_DEPENDENT",
        }
        for rel in ("2023", "2025"):
            tdir = tech_root / f"s4hana_{rel}" / "templates"
            if not tdir.exists():
                continue
            for fname, tid in mapping.items():
                p = tdir / fname
                if p.exists() and tid in self.by_id:
                    try:
                        data = json.loads(p.read_text(encoding="utf-8"))
                        rec = data[0] if isinstance(data, list) and data else data
                        if isinstance(rec, dict):
                            skel = rec.get("code_skeleton") or rec.get("skeleton")
                            if skel and isinstance(skel, str):
                                self.by_id[tid].code_skeleton = skel
                            ev = rec.get("source_evidence_ids")
                            if isinstance(ev, list):
                                for e in ev:
                                    if e not in self.by_id[tid].documentation_evidence:
                                        self.by_id[tid].documentation_evidence.append(str(e))
                    except Exception:
                        pass

    def get(self, template_id: str) -> Optional[TemplateSpec]:
        return self.by_id.get(template_id)

    def list_by_layer(self, layer: str, release: str = "2023") -> list[TemplateSpec]:
        lu = layer.strip().upper()
        return [
            t
            for t in self.templates
            if t.applicable_cds_layer.upper() == lu and release in t.supported_sap_releases
        ]

    @staticmethod
    def is_generation_ready(spec: TemplateSpec) -> tuple[bool, list[str]]:
        missing: list[str] = []
        if not spec.code_skeleton.strip():
            missing.append("code_skeleton")
        if not spec.required_fields:
            missing.append("required_fields")
        if not spec.mandatory_annotations:
            missing.append("mandatory_annotations")
        if not spec.pre_generation_validation_rules:
            missing.append("pre_generation_validation_rules")
        if not spec.post_generation_validation_rules:
            missing.append("post_generation_validation_rules")
        if not spec.generation_instructions:
            missing.append("generation_instructions")
        if not spec.documentation_evidence:
            missing.append("documentation_evidence")
        return len(missing) == 0, missing

    def audit_readiness(self) -> dict[str, Any]:
        ready: list[str] = []
        incomplete: dict[str, list[str]] = {}
        for t in self.templates:
            ok, missing = self.is_generation_ready(t)
            if ok:
                ready.append(t.template_id)
            else:
                incomplete[t.template_id] = missing
        return {
            "total": len(self.templates),
            "total_templates": len(self.templates),
            "generation_ready_count": len(ready),
            "incomplete_count": len(incomplete),
            "ready_ids": ready,
            "incomplete_details": incomplete,
        }

    def summary(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for t in self.templates:
            counts[t.applicable_cds_layer] = counts.get(t.applicable_cds_layer, 0) + 1
        return counts


class TemplateSelector:
    """Selects compatible templates for an object based on release, layer, parameters, and formulas."""

    def __init__(self, registry: Optional[TemplateRegistry] = None) -> None:
        self.registry = registry or TemplateRegistry()

    def select_for_object(
        self,
        *,
        cds_layer: str,
        object_type: str = "",
        release: str = "2023",
        has_parameters: bool = False,
        currency_conversion: bool = False,
        quantity_conversion: bool = False,
        has_formulas: bool = False,
        has_distinct_count: bool = False,
        has_time_comparison: bool = False,
        has_restricted_measures: bool = False,
        has_aging: bool = False,
        has_snapshot: bool = False,
        has_union: bool = False,
        has_joins: bool = False,
        language_dependent: bool = True,
    ) -> list[TemplateSpec]:
        layer = cds_layer.strip().upper()
        ot = object_type.strip().upper()
        candidates = self.registry.list_by_layer(layer, release=release)
        selected_ids: list[str] = []

        if layer == "BASIC":
            if ot in ("BASIC_HEADER", "BASIC_ITEM", "BASIC_MASTER_DATA", "BASIC_CONFIGURATION", "BASIC_CALENDAR", "BASIC_TARGET", "BASIC_FLAT_SOURCE"):
                selected_ids.append(ot)
            else:
                selected_ids.append("BASIC_TRANSACTIONAL")
            if has_parameters:
                selected_ids.append("BASIC_PARAMETERIZED")
        elif layer == "TEXT":
            if "COMPOSITE" in ot:
                selected_ids.append("TEXT_COMPOSITE_KEY")
            elif not language_dependent or "INDEPENDENT" in ot:
                selected_ids.append("TEXT_LANGUAGE_INDEPENDENT")
            else:
                selected_ids.append("TEXT_LANGUAGE_DEPENDENT")
        elif layer == "DIMENSION":
            if "CALENDAR" in ot:
                selected_ids.append("DIMENSION_CALENDAR")
            elif "HIERARCH" in ot:
                selected_ids.append("DIMENSION_HIERARCHICAL")
            elif "ASSOC" in ot:
                selected_ids.append("DIMENSION_WITH_ASSOCIATIONS")
            elif "TEXT" in ot:
                selected_ids.append("DIMENSION_WITH_TEXT")
            else:
                selected_ids.append("DIMENSION_STANDARD")
        elif layer in ("COMPOSITE", "HELPER", "UNION", "SNAPSHOT", "PRE_AGGREGATION"):
            if layer == "HELPER":
                selected_ids.append("COMPOSITE_HELPER")
            elif has_union or layer == "UNION":
                selected_ids.append("COMPOSITE_UNION")
            elif has_snapshot or layer == "SNAPSHOT":
                selected_ids.append("COMPOSITE_SNAPSHOT")
            elif layer == "PRE_AGGREGATION":
                selected_ids.append("COMPOSITE_PRE_AGGREGATION")
            elif "RECONCIL" in ot:
                selected_ids.append("COMPOSITE_RECONCILIATION")
            elif has_joins:
                selected_ids.append("COMPOSITE_JOIN")
            else:
                selected_ids.append("COMPOSITE_MULTI_SOURCE")
            if has_parameters:
                selected_ids.append("COMPOSITE_PARAMETERIZED")
        elif layer == "CUBE":
            if "ACTUAL_TARGET" in ot:
                selected_ids.append("CUBE_ACTUAL_TARGET")
            elif "RECONCIL" in ot:
                selected_ids.append("CUBE_RECONCILIATION")
            elif "MULTI_SOURCE" in ot:
                selected_ids.append("CUBE_MULTI_SOURCE")
            else:
                selected_ids.append("CUBE_STANDARD")
            if has_parameters:
                selected_ids.append("CUBE_PARAMETERIZED")
            if currency_conversion:
                selected_ids.append("CUBE_CURRENCY_CONVERSION")
            if quantity_conversion:
                selected_ids.append("CUBE_QUANTITY_CONVERSION")
            if has_aging:
                selected_ids.append("CUBE_AGING")
            if has_snapshot:
                selected_ids.append("CUBE_SNAPSHOT")
            if has_restricted_measures:
                selected_ids.append("CUBE_RESTRICTED_MEASURES")
        elif layer == "CONSUMPTION":
            if ot == "CLASSIC_ANALYTICAL_QUERY" and release == "2023":
                selected_ids.append("CONSUMPTION_CLASSIC_ANALYTICAL_QUERY")
            else:
                selected_ids.append("CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY")
            if has_parameters:
                selected_ids.append("CONSUMPTION_PARAMETERIZED_QUERY")
            if has_formulas:
                selected_ids.append("CONSUMPTION_FORMULA_MEASURES")
            if has_distinct_count:
                selected_ids.append("CONSUMPTION_DISTINCT_COUNT")
                selected_ids.append("CONSUMPTION_EXCEPTION_AGGREGATION")
            if has_time_comparison:
                selected_ids.append("CONSUMPTION_TIME_COMPARISON")
            if has_restricted_measures:
                selected_ids.append("CONSUMPTION_RESTRICTED_MEASURES")
        elif layer == "DCL":
            if "CUBE" in ot:
                selected_ids.append("DCL_CUBE_AUTHORIZATION")
            elif "QUERY" in ot or "CONSUMPTION" in ot:
                selected_ids.append("DCL_QUERY_AUTHORIZATION")
            elif "INHERITED" in ot:
                selected_ids.append("DCL_INHERITED_AUTHORIZATION")
            else:
                selected_ids.append("DCL_PFCG_AUTHORIZATION")

        out = [self.registry.get(tid) for tid in selected_ids if self.registry.get(tid) is not None]
        out = [t for t in out if t and release in t.supported_sap_releases]
        return out or candidates[:1]
