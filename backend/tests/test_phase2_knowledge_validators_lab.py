"""Phase 2 comprehensive positive, negative, mutation, lineage, prompt, and mathematical dataset tests."""

from pathlib import Path
from fastapi.testclient import TestClient

from app.activation.error_handler import ErrorCorrectionHandler
from app.extraction.ddl_parser import DDLParser
from app.generators.context_builder import GenerationContextBuilder
from app.generators.multi_layer_renderer import MultiLayerDeterministicRenderer
from app.generators.prompt_builders import (
    PROMPT_CATEGORIES,
    build_cds_generation_prompt,
    build_stage_prompt,
)
from app.knowledge.compatibility_engine import CompatibilityEngine
from app.knowledge.coverage_report import generate_knowledge_coverage_report
from app.knowledge.datatypes_casts_registry import evaluate_cast_compatibility, infer_expression_type
from app.knowledge.formulas_registry import FormulaCompiler, FormulaRegistry
from app.knowledge.functions_expressions_registry import check_function_usage
from app.knowledge.parameters_registry import ParameterDependencyPlanner
from app.knowledge.registry_service import KnowledgeBaseService
from app.knowledge.template_registry import TemplateRegistry
from app.knowledge.unified_loader import UnifiedKnowledgeLoader
from app.main import app
from app.models.common import CDSEntityType
from app.models.planning import (
    GeneratedObjectArtifact,
    MultiLayerArchitecturePlan,
    PlannedDimension,
    PlannedMeasure,
    PlannedObjectSpec,
)
from app.testing.offline_lab import OfflineGenerationLab
from app.validators.cross_layer import CrossLayerValidator
from app.validators.multi_stage_validator import MultiStageValidator


def test_unified_loader_loads_all_27_categories_and_conflicts_resolved() -> None:
    loader = UnifiedKnowledgeLoader()
    bundle_2023 = loader.load_bundle("2023")
    bundle_2025 = loader.load_bundle("2025")
    assert len(bundle_2023["by_category"]) == 27
    assert (bundle_2023["total_records"] + bundle_2025["total_records"]) >= 390
    assert len(bundle_2023["parameters"]) >= 1
    assert len(bundle_2023["templates"]) >= 1
    assert len(bundle_2023["compatibility_rules"]) >= 1

    # NDIV0 allowed ONLY in Consumption analytical formula string, blocked in ABAP_CDS_SELECT_LIST
    ndiv_sql = check_function_usage("NDIV0", release="2023", expression_context="ABAP_CDS_SELECT_LIST")
    assert ndiv_sql["supported"] is False
    ndiv_formula = check_function_usage("NDIV0", release="2023", expression_context="ANALYTICAL_FORMULA_ANNOTATION")
    assert ndiv_formula["supported"] is True

    # Direct CURR -> DECFLOAT34 blocked; two-step CURR -> DEC -> DECFLOAT34 valid
    direct_curr_ok, _, _ = evaluate_cast_compatibility("CURR", "DECFLOAT34")
    assert direct_curr_ok is False
    step1_ok, _, _ = evaluate_cast_compatibility("CURR", "DEC")
    step2_ok, _, _ = evaluate_cast_compatibility("DEC", "DECFLOAT34")
    assert step1_ok is True and step2_ok is True

    # Expression type inference
    inferred = infer_expression_type("division( NetRevenue, BilledQuantity, 2 )", {"NetRevenue": "CURR", "BilledQuantity": "QUAN"})
    assert inferred == "DECFLOAT34"


def test_12_object_types_and_release_2023_vs_2025_compatibility() -> None:
    ce = CompatibilityEngine()
    otypes = ce.list_object_types()
    assert len(otypes) == 12
    c2023 = ce.check_object_type_compatibility("CLASSIC_ANALYTICAL_QUERY", release="2023")
    c2025 = ce.check_object_type_compatibility("CLASSIC_ANALYTICAL_QUERY", release="2025")
    t2025 = ce.check_object_type_compatibility("TRANSIENT_ANALYTICAL_QUERY", release="2025")
    assert c2023["compatible"] is True
    assert c2025["status"] == "DEPRECATED"
    assert c2025["compatible"] is True  # Deprecated with warning in 2025, not arbitrarily hard-blocked
    assert "deprecated" in c2025.get("warning", "").lower()
    assert t2025["compatible"] is True


def test_all_47_templates_generation_ready_and_honest_provenance() -> None:
    reg = TemplateRegistry()
    assert len(reg.templates) == 47
    readiness = reg.audit_readiness()
    assert readiness["total_templates"] == 47
    assert readiness["generation_ready_count"] == 47
    assert readiness["incomplete_count"] == 0

    for t in reg.templates:
        assert t.activation_evidence == "NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY"
        assert t.code_skeleton
        assert t.mandatory_annotations or t.cds_layer in ("CONSUMPTION", "DCL", "BASIC")
        assert t.functional_test_cases
        assert t.invalid_examples

    txt_indep = reg.get("TEXT_LANGUAGE_INDEPENDENT")
    assert txt_indep is not None
    assert "spras" not in txt_indep.code_skeleton.lower()
    assert "@Semantics.language" not in txt_indep.code_skeleton


def test_formula_compiler_and_parameter_dependency_graph() -> None:
    reg = FormulaRegistry()
    f_list_2025 = reg.list_for_release("2025")
    assert len(f_list_2025) >= 33

    # Post-aggregation ratio blocked in CUBE, compiled cleanly in CONSUMPTION
    bad_place = FormulaCompiler.compile(
        {
            "formula_id": "FORMULA_RATIO",
            "alias": "AverageSellingPrice",
            "numerator": "NetRevenue",
            "denominator": "BilledQuantity",
            "operation": "SAFE_DIVIDE",
            "calculation_phase": "POST_AGGREGATION",
        },
        release="2025",
        target_layer="CUBE",
    )
    assert bad_place["compiled"] is False
    good_place = FormulaCompiler.compile(
        {
            "formula_id": "FORMULA_RATIO",
            "alias": "AverageSellingPrice",
            "numerator": "NetRevenue",
            "denominator": "BilledQuantity",
            "operation": "SAFE_DIVIDE",
            "calculation_phase": "POST_AGGREGATION",
        },
        release="2025",
        target_layer="CONSUMPTION",
    )
    assert good_place["compiled"] is True
    assert good_place["strategy"] == "MODERN_ANALYTICAL_PROJECTION"
    assert "@Aggregation.default: #FORMULA" in good_place["annotations"]
    assert "ratio_of(" in str(good_place["expression"])

    # ParameterDependencyPlanner detects invalid 'displaycurrency' DDIC type and unforwarded params
    graph = ParameterDependencyPlanner.build_dependency_graph(
        [
            {"object_name": "ZI_B", "parameters": [{"name": "P_DisplayCurrency", "data_type": "displaycurrency"}], "parameter_forwarding": {}, "source_objects": []},
            {"object_name": "ZI_C", "parameters": [], "parameter_forwarding": {}, "source_objects": ["ZI_B"]},
        ]
    )
    assert any("displaycurrency" in err.lower() for err in graph["errors"])
    assert any("forwarding" in err.lower() or "forward" in err.lower() for err in graph["errors"])


def test_16_layer_prompts_and_context_builder_retains_mandatory_rules() -> None:
    assert len(PROMPT_CATEGORIES) == 16
    kb = KnowledgeBaseService()
    cb = GenerationContextBuilder(kb)
    obj = PlannedObjectSpec(
        object_name="ZC_SALES_Q",
        object_type="CONSUMPTION_QUERY",
        cds_layer="CONSUMPTION",
        source_objects=["ZI_SALES_CUBE"],
        keys=[PlannedDimension(source_field="VBELN", target_alias="BillingDoc", data_type="CHAR", is_key=True)],
        dimensions=[PlannedDimension(source_field="KUNNR", target_alias="Customer", data_type="CHAR")],
        measures=[PlannedMeasure(source_field="NETWR", target_alias="NetRevenue", data_type="CURR", currency_reference="WAERK")],
        formulas=[{"kpi_name": "AvgInvoiceValue", "numerator": "NetRevenue", "denominator": "DistinctInvoices"}],
        template_candidates=["CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY"],
        authorization_policy={"check": "#CHECK"},
    )
    arch_plan = MultiLayerArchitecturePlan(plan_id="p-ctx-test", selected_release="2025", objects=[obj])
    ctx = cb.build_for_object(
        obj=obj,
        arch_plan=arch_plan,
        approved_requirement={"business_requirement": "Analyze AvgInvoiceValue by Customer"},
        verified_tables=[],
        approved_mappings=[],
        relationships=[],
        dependency_metadata={},
        release_context={"selected_release": "2025"},
        workflow_id="wf-ctx-test",
        approved_plan_hash="abc123",
    )
    assert len(ctx["mandatory_rules"]) > 0
    assert len(ctx["knowledge_ids_supplied"]) > 0
    san = cb.sanitize_for_inspection(ctx)
    assert "gemini_api_key" not in str(san).lower()
    prompt = build_cds_generation_prompt(ctx)
    for sec in ("SECTION A", "SECTION B", "SECTION F", "SECTION G", "SECTION N", "SECTION O"):
        assert sec in prompt
    req_prompt = build_stage_prompt("requirement_analysis", release="2025", payload={"requirement": "Analyze revenue", "domain": "SALES"})
    assert "SECTION A" in req_prompt and "2025" in req_prompt


def test_ddl_parser_transient_query_union_dcl_and_location() -> None:
    query_ddl = (
        "-- Header comment\n"
        "@AccessControl.authorizationCheck: #CHECK\n"
        "@VDM.viewType: #CONSUMPTION\n"
        "@Analytics.query: true\n"
        "define transient view entity ZC_SALES_Q\n"
        "  provider contract analytical_query\n"
        "  as projection on ZI_SALES_CUBE\n"
        "{\n"
        "  @AnalyticsDetails.query.axis: #ROWS\n"
        "  Customer,\n"
        "  @AnalyticsDetails.query.axis: #COLUMNS\n"
        "  NetRevenue\n"
        "}\n"
    )
    parsed = DDLParser.parse(query_ddl, cds_name_hint="ZC_SALES_Q")
    assert parsed.cds_name == "ZC_SALES_Q"
    assert parsed.vdm_type == "#CONSUMPTION"
    assert parsed.primary_source == "ZI_SALES_CUBE"
    assert len(parsed.fields) == 2
    loc = DDLParser.find_location(query_ddl, "NetRevenue")
    assert loc is not None and loc[0] >= 9

    dcl_parsed = DDLParser.parse(
        "@MappingRole: true\ndefine role Z_DCL { grant select on ZI_SALES_CUBE where inheriting conditions from entity; }",
        cds_name_hint="Z_DCL",
    )
    assert dcl_parsed.entity_type == CDSEntityType.ACCESS_CONTROL
    assert "ZI_SALES_CUBE" in dcl_parsed.source_dependencies

    union_parsed = DDLParser.parse(
        "define view entity ZI_U as select from T1 { key A } union all select from T2 { key A }",
        cds_name_hint="ZI_U",
    )
    assert "T1" in union_parsed.source_dependencies and "T2" in union_parsed.source_dependencies


def test_offline_lab_all_10_fixtures_2023_and_2025_mutations_and_math() -> None:
    lab = OfflineGenerationLab()
    fixtures = lab.list_fixtures()
    assert len(fixtures) == 10

    for rel in ("2023", "2025"):
        for f in fixtures:
            res = lab.run_experiment(fixture_id=f["fixture_id"], sap_release=rel, mode="DETERMINISTIC")
            assert res["OFFLINE_TEST_ONLY"] is True
            assert res["SAP_VERIFIED"] is False
            assert res["DEPLOYMENT_ALLOWED"] is False
            assert res["validation_20_stage"]["passed"] is True, (
                f"{f['fixture_id']} ({rel}) failed 20-stage: {res['validation_20_stage']['errors']}"
            )
            assert res["cross_layer_validation"]["passed"] is True, (
                f"{f['fixture_id']} ({rel}) failed cross-layer: {res['cross_layer_validation']['errors']}"
            )

    mut = lab.run_mutation_suite(release="2025")
    assert mut["total_mutations"] == 16
    assert mut["mutations_caught"] == 16
    assert mut["catch_rate"] == 100.0

    math_res = lab.run_formula_math_suite()
    assert math_res["OFFLINE_MATH_ONLY"] is True
    assert math_res["SAP_ANALYTICAL_ENGINE_VERIFIED"] is False
    assert math_res["passed"] is True


def test_cross_layer_lineage_and_error_correction_invariant_guard(tmp_path: Path) -> None:
    kb = KnowledgeBaseService()
    handler = ErrorCorrectionHandler(kb, max_attempts=3)
    bad_cube = GeneratedObjectArtifact(
        object_name="ZI_C",
        object_type="ANALYTICAL_CUBE",
        cds_layer="CUBE",
        ddl_source=(
            "@AccessControl.authorizationCheck: #CHECK\n"
            "@VDM.viewType: #COMPOSITE\n"
            "@Analytics.dataCategory: #CUBE\n"
            "define view entity ZI_C\n"
            "  with parameters P_DisplayCurrency : displaycurrency\n"
            "  as select from ZI_B { key ID as ID, NDIV0( Amt / Qty ) as BadRatio, Amt as Amt, }\n"
        ),
        source_hash="h",
    )
    msv = MultiStageValidator(kb)
    fixed, attempts, ok = handler.correct_artifact_bounded(
        workflow_id="wf-fix",
        artifact=bad_cube,
        errors=[
            "Trailing comma before '}'",
            "NDIV0() unsupported in SQL select list",
            "Invalid displaycurrency type",
        ],
        validate_fn=lambda cand: [i.description for i in msv.validate_artifact_20_stages(cand).issues if i.severity == "ERROR"],
    )
    assert ok is True
    assert len(attempts) >= 1
    assert "vdm_v_display_currency" in fixed.ddl_source
    assert "NDIV0" not in fixed.ddl_source.upper()
    assert "#CHECK" in fixed.ddl_source

    # Reject unsafe rewrite that downgrades #CHECK -> #NOT_REQUIRED or drops KPIs
    assert handler._preserves_business_invariants(
        "@AccessControl.authorizationCheck: #CHECK\ndefine view entity X as select from T { A as Revenue }",
        "@AccessControl.authorizationCheck: #NOT_REQUIRED\ndefine view entity X as select from T { A as Revenue }",
    ) is False
    assert handler._preserves_business_invariants(
        "@AccessControl.authorizationCheck: #CHECK\ndefine view entity X as select from T { A as Revenue, B as Margin }",
        "@AccessControl.authorizationCheck: #CHECK\ndefine view entity X as select from T { A as Revenue }",
    ) is False

    # CrossLayerValidator detects unexposed upstream field in Field Lineage Graph
    b_art = GeneratedObjectArtifact(
        object_name="ZI_B", object_type="BASIC_TRANSACTIONAL", cds_layer="BASIC",
        ddl_source="@VDM.viewType: #BASIC\ndefine view entity ZI_B as select from T { key ID as ID }",
        source_hash="b",
    )
    c_art = GeneratedObjectArtifact(
        object_name="ZI_C", object_type="ANALYTICAL_CUBE", cds_layer="CUBE",
        ddl_source="@VDM.viewType: #COMPOSITE\n@Analytics.dataCategory: #CUBE\ndefine view entity ZI_C as select from ZI_B { key ID as ID, NonExistent as Ghost }",
        source_hash="c",
    )
    arch = MultiLayerArchitecturePlan(plan_id="test-cl-lineage", selected_release="2023")
    cl = CrossLayerValidator.validate_multi_object([b_art, c_art], arch)
    assert cl["passed"] is False
    assert any("Ghost" in e or "NonExistent" in e for e in cl["errors"])


def test_knowledge_coverage_and_phase2_fastapi_endpoints() -> None:
    cov = generate_knowledge_coverage_report()
    assert cov["total_knowledge_records"] >= 390
    assert cov["templates"]["total"] == 47
    assert cov["templates"]["generation_ready"] == 47
    assert cov["object_types"]["total"] == 12

    client = TestClient(app)
    r_exp = client.get("/api/knowledge/explorer?release=2025")
    assert r_exp.status_code == 200
    assert len(r_exp.json()["templates"]) > 40
    assert r_exp.json()["templates"][0]["generation_ready"] is True
    assert len(r_exp.json()["object_types"]) == 12

    r_cov = client.get("/api/knowledge/coverage")
    assert r_cov.status_code == 200
    assert r_cov.json()["templates"]["generation_ready"] == 47

    r_fix = client.get("/api/offline-lab/fixtures")
    assert r_fix.status_code == 200
    assert r_fix.json()["DEPLOYMENT_ALLOWED"] is False
    assert len(r_fix.json()["fixtures"]) == 10

    r_run = client.post("/api/offline-lab/run", json={"fixture_id": "COLLECTIONS", "sap_release": "2025", "mode": "DETERMINISTIC"})
    assert r_run.status_code == 200
    assert r_run.json()["OFFLINE_TEST_ONLY"] is True
    assert r_run.json()["validation_20_stage"]["passed"] is True

    r_mut = client.post("/api/offline-lab/mutate", json={"sap_release": "2025"})
    assert r_mut.status_code == 200
    assert r_mut.json()["catch_rate"] == 100.0

    r_math = client.post("/api/offline-lab/formula-math-test")
    assert r_math.status_code == 200
    assert r_math.json()["passed"] is True


def test_all_layer_renderers_context_inspector_and_regression_errors() -> None:
    kb = KnowledgeBaseService()
    msv = MultiStageValidator(kb)

    # 1. Text (lang-dep vs lang-indep), Dimension, Composite UNION ALL & PRE_AGGREGATION GROUP BY, DCL PFCG
    txt_spec = PlannedObjectSpec(
        object_name="ZI_CUST_T", object_type="TEXT_VIEW", cds_layer="TEXT", source_objects=["T005T"],
        keys=[PlannedDimension(source_field="SPRAS", target_alias="Language", data_type="LANG", is_key=True),
              PlannedDimension(source_field="LAND1", target_alias="Country", data_type="CHAR", is_key=True)],
        dimensions=[PlannedDimension(source_field="LANDX", target_alias="CountryName", data_type="CHAR")],
        template_candidates=["TEXT_LANGUAGE_DEPENDENT"],
    )
    txt_art = MultiLayerDeterministicRenderer.render_object(txt_spec, release="2025")
    assert "@Semantics.language: true" in txt_art.ddl_source
    assert "@Semantics.text: true" in txt_art.ddl_source

    union_spec = PlannedObjectSpec(
        object_name="ZI_ACT_TGT_U", object_type="COMPOSITE_VIEW", cds_layer="UNION", source_objects=["ZI_ACTUAL", "ZI_TARGET"],
        keys=[PlannedDimension(source_field="VKORG", target_alias="SalesOrg", data_type="CHAR", is_key=True)],
        measures=[PlannedMeasure(source_field="AMT", target_alias="Amount", data_type="CURR", currency_reference="WAERK")],
        template_candidates=["COMPOSITE_UNION"],
    )
    union_art = MultiLayerDeterministicRenderer.render_object(union_spec, release="2025")
    assert "union all" in union_art.ddl_source.lower()

    preagg_spec = PlannedObjectSpec(
        object_name="ZI_PREAGG_P", object_type="COMPOSITE_VIEW", cds_layer="PRE_AGGREGATION", source_objects=["ZI_ITEM_B"],
        keys=[PlannedDimension(source_field="VBELN", target_alias="SalesDoc", data_type="CHAR", is_key=True)],
        measures=[PlannedMeasure(source_field="NETWR", target_alias="NetAmount", data_type="CURR")],
        template_candidates=["COMPOSITE_PRE_AGGREGATION"],
    )
    preagg_art = MultiLayerDeterministicRenderer.render_object(preagg_spec, release="2025")
    assert "sum(" in preagg_art.ddl_source.lower() and "group by" in preagg_art.ddl_source.lower()

    pfcg_dcl = PlannedObjectSpec(
        object_name="Z_DCL_PFCG", object_type="ACCESS_CONTROL", cds_layer="DCL",
        entity_type=CDSEntityType.ACCESS_CONTROL, source_objects=["ZI_SALES_CUBE"],
        authorization_policy={"grant_select_on": "ZI_SALES_CUBE", "pfcg_object": "V_VBAK_VKO", "pfcg_field": "SalesOrganization", "auth_field": "VKORG"},
    )
    dcl_art = MultiLayerDeterministicRenderer.render_object(pfcg_dcl, release="2025")
    assert "pfcg_auth( V_VBAK_VKO, VKORG" in dcl_art.ddl_source

    # 2. Historical regression checks: GET_NUMERIC_VALUE, CURR->DECFLOAT, missing unit/curr, CALCULATEDCURRENCYUNIT, missing param forwarding
    curr_decfloat = evaluate_cast_compatibility("CURR", "DECFLOAT16")
    assert curr_decfloat[0] is False
    bad_unit = GeneratedObjectArtifact(
        object_name="ZI_UNIT_ERR", object_type="ANALYTICAL_CUBE", cds_layer="CUBE",
        ddl_source="@VDM.viewType: #COMPOSITE\n@Analytics.dataCategory: #CUBE\ndefine view entity ZI_UNIT_ERR as select from T {\n  @Semantics.quantity.unitOfMeasure: 'MissingUnit'\n  key ID as ID,\n  Qty as Qty\n}",
        source_hash="u",
    )
    rep_u = msv.validate_artifact_20_stages(bad_unit)
    assert any(i.rule_id == "SEM_MISSING_UNIT_REF" for i in rep_u.issues)

    calc_unit = GeneratedObjectArtifact(
        object_name="ZI_CALC_UNIT", object_type="ANALYTICAL_CUBE", cds_layer="CUBE",
        ddl_source="@VDM.viewType: #COMPOSITE\n@Analytics.dataCategory: #CUBE\ndefine view entity ZI_CALC_UNIT as select from T { key ID as ID, CALCULATEDCURRENCYUNIT as U }",
        source_hash="cu",
    )
    assert any(i.rule_id == "SEM_SYNTHETIC_UNIT" for i in msv.validate_artifact_20_stages(calc_unit).issues)

    # 3. Context Inspector FastAPI endpoint returns sanitized payload after offline workflow approval
    from app.models.common import VerificationStatus
    from app.models.table import TableFieldMetadata, TableMetadataRecord

    client = TestClient(app)
    offline_tbl = TableMetadataRecord(
        table_name="VBRP",
        description="Billing Item",
        retrieval_status="VERIFIED",
        verification_status=VerificationStatus.SAP_VERIFIED,
        fields=[
            TableFieldMetadata(field_name="VBELN", description="VBELN", is_key=True, abap_data_type="CHAR"),
            TableFieldMetadata(field_name="KUNNR", description="KUNNR", is_key=False, abap_data_type="CHAR"),
            TableFieldMetadata(field_name="NETWR", description="NETWR", is_key=False, abap_data_type="CURR", currency_ref_field="WAERK"),
            TableFieldMetadata(field_name="WAERK", description="WAERK", is_key=False, abap_data_type="CUKY"),
        ],
        primary_keys=["VBELN"],
        sap_verified=False,
    ).model_dump(mode="json")
    s = client.post(
        "/api/workflow/start",
        json={
            "sap_release": "2025",
            "business_requirement": "Analyze NetRevenue by Customer",
            "available_tables": ["VBRP"],
            "offline_table_metadata": [offline_tbl],
            "authorization_policy": {"pfcg_object": "V_VBRK_VKO", "auth_field": "FKART", "pfcg_field": "BillingDocument"},
        },
    )
    assert s.status_code == 200
    assert s.json()["overall_status"] == "WAITING_FOR_REQUIREMENT_APPROVAL"
    wf_id = s.json()["workflow_id"]
    appr = client.post(f"/api/workflow/{wf_id}/plan/approve", json={"approved_by": "QA"})
    assert appr.status_code == 200
    ci = client.get(f"/api/workflow/{wf_id}/context-inspector")
    assert ci.status_code == 200
    ci_j = ci.json()
    assert ci_j["secrets_sanitized"] is True
    assert len(ci_j["objects"]) >= 3
    assert "field_lineage" in ci_j
    assert "kpi_lineage" in ci_j

