"""Phase 3 Comprehensive Technical Correctness, Mutation, Prompt Consistency & Scenario Verification Tests."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from app.activation.error_handler import ErrorCorrectionHandler
from app.generators.context_builder import GenerationContextBuilder
from app.generators.multi_layer_renderer import ConsumptionCDSRenderer, MultiLayerDeterministicRenderer
from app.generators.prompt_builders import (
    audit_prompt_consistency,
    build_cds_generation_prompt,
    trace_knowledge_utilization,
)
from app.knowledge.compatibility_engine import CompatibilityEngine
from app.knowledge.formulas_registry import FormulaCompiler, FormulaRegistry
from app.knowledge.reference_importer import ReferenceProjectImporter
from app.knowledge.registry_service import KnowledgeBaseService
from app.knowledge.template_verifier import verify_all_templates_individually
from app.models.common import CDSEntityType
from app.models.planning import (
    CubeGenerationPlan,
    GeneratedObjectArtifact,
    MultiLayerArchitecturePlan,
    PlannedDimension,
    PlannedMeasure,
    PlannedObjectSpec,
    PlannedParameter,
)
from app.testing.offline_lab import OfflineGenerationLab
from app.validators.multi_stage_validator import MultiStageValidator


def test_task1_and_task2_transient_vs_classic_query_and_prompt_consistency() -> None:
    kb = KnowledgeBaseService()
    cb = GenerationContextBuilder(kb)

    for rel in ("2023", "2025"):
        obj = PlannedObjectSpec(
            object_name="ZC_SALES_Q",
            object_type="CONSUMPTION_QUERY",
            cds_layer="CONSUMPTION",
            entity_type=CDSEntityType.VIEW_ENTITY,
            source_objects=["ZI_SALES_CUBE"],
            dimensions=[PlannedDimension(source_field="Customer", target_alias="Customer", data_type="CHAR")],
            measures=[
                PlannedMeasure(source_field="NetRevenue", target_alias="NetRevenue", data_type="CURR", currency_reference="TransactionCurrency"),
                PlannedMeasure(source_field="CostAmount", target_alias="CostAmount", data_type="CURR", currency_reference="TransactionCurrency"),
            ],
            formulas=[{"kpi_name": "GrossMarginPct", "numerator": "NetRevenue - CostAmount", "denominator": "NetRevenue", "formula_id": "FORMULA_GROSS_MARGIN_PCT"}],
            template_candidates=["CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY"],
        )
        arch = MultiLayerArchitecturePlan(plan_id=f"p-{rel}", selected_release=rel, objects=[obj])
        ctx = cb.build_for_object(
            obj=obj,
            arch_plan=arch,
            approved_requirement={"business_requirement": "Sales Margin %"},
            verified_tables=[],
            approved_mappings=[],
            relationships=[],
            dependency_metadata={},
            release_context={"selected_release": rel},
        )
        assert len(ctx["formula_irs"]) == 1
        assert ctx["formula_irs"][0]["compiled_pattern"]["compiled"] is True
        prompt = build_cds_generation_prompt(ctx)
        audit = audit_prompt_consistency(prompt, ctx)
        assert audit["consistent"] is True, f"Prompt inconsistency on {rel}: {audit['issues']}"
        assert "@Analytics.query: true" in ctx["object_type_spec"]["forbidden_annotations"]
        assert "#NOT_ALLOWED" in ctx["object_type_spec"]["authorization_behavior"]

        # Deterministic Consumption render follows exact modern transient analytical projection rules
        art = MultiLayerDeterministicRenderer.render_object(obj, release=rel)
        assert "@AccessControl.authorizationCheck: #NOT_ALLOWED" in art.ddl_source
        assert "@Analytics.query: true" not in art.ddl_source
        assert "@AnalyticsDetails.query.formula" not in art.ddl_source
        assert "NDIV0(" not in art.ddl_source
        assert "@Aggregation.default: #FORMULA" in art.ddl_source
        assert "ratio_of(" in art.ddl_source
        assert "cast( '%' as abap.unit( 3 ) ) as PercentUnit" in art.ddl_source
        assert "cast( 0 as abap.decfloat34 ) as GrossMarginPct" not in art.ddl_source
        assert not MultiStageValidator(kb).validate_artifact_20_stages(art, planned_obj=obj, release=rel).blocking_error_count

    # Negative prompt consistency checks (catching mixed classic vs transient prompt contradictions)
    bad_ctx = {
        "selected_release": "2025",
        "object_spec": {"cds_layer": "CONSUMPTION", "entity_type": "PROJECTION_VIEW"},
        "object_type_spec": {"object_type": "TRANSIENT_ANALYTICAL_QUERY"},
    }
    bad_prompt = (
        "=== SECTION A ===\nGenerate transient view entity ... "
        "emit `@AnalyticsDetails.query.formula: '...'` and `@Analytics.query: true`.\n"
        "=== SECTION B ===\n{}\n=== SECTION F ===\n[]\n=== SECTION G ===\n{}\n"
        "=== SECTION H ===\n[]\n=== SECTION J ===\n{}\n=== SECTION N ===\n{}\n=== SECTION O ===\n[]"
    )
    bad_audit = audit_prompt_consistency(bad_prompt, bad_ctx)
    assert bad_audit["consistent"] is False
    assert len(bad_audit["issues"]) >= 3


def test_task3_to_task5_formula_compiler_exception_agg_and_semantics() -> None:
    # 1. Modern projection percentage MUST emit inline ratio_of + @Aggregation.default: #FORMULA and block AMOUNT semantics
    bad_pct = FormulaCompiler.compile(
        {
            "formula_id": "FORMULA_PERCENTAGE",
            "alias": "GrossMarginPct",
            "numerator": "NetRevenue - CostAmount",
            "denominator": "NetRevenue",
            "operation": "PERCENTAGE",
            "result_semantics": "AMOUNT",
            "currency_reference": "TransactionCurrency",
        },
        release="2025",
        target_layer="CONSUMPTION",
    )
    assert bad_pct["compiled"] is False

    ok_pct = FormulaCompiler.compile(
        {
            "formula_id": "FORMULA_GROSS_MARGIN_PCT",
            "alias": "GrossMarginPct",
            "numerator": "NetRevenue - CostAmount",
            "denominator": "NetRevenue",
            "operation": "PERCENTAGE",
            "result_semantics": "DIMENSIONLESS",
        },
        release="2025",
        target_layer="CONSUMPTION",
    )
    assert ok_pct["compiled"] is True
    assert ok_pct["strategy"] == "MODERN_ANALYTICAL_PROJECTION"
    assert "@Aggregation.default: #FORMULA" in ok_pct["annotations"]
    assert "ratio_of(" in str(ok_pct["expression"])
    assert "cast( 0 as abap.decfloat34 )" not in str(ok_pct["expression"])

    # 2. Classic analytical query in 2025 uses CLASSIC_ANALYTICAL_QUERY strategy with deprecation warning (NOT arbitrarily blocked)
    classic_2025 = FormulaCompiler.compile(
        {
            "formula_id": "FORMULA_RATIO",
            "alias": "AverageSellingPrice",
            "numerator": "NetRevenue",
            "denominator": "BilledQuantity",
            "operation": "SAFE_DIVIDE",
        },
        release="2025",
        target_layer="CONSUMPTION",
        entity_type="CLASSIC_ANALYTICAL_QUERY",
    )
    assert classic_2025["compiled"] is True
    assert classic_2025["strategy"] == "CLASSIC_ANALYTICAL_QUERY"
    assert any("deprecated" in w.lower() for w in classic_2025["warnings"])
    assert any("@AnalyticsDetails.query.formula" in a for a in classic_2025["annotations"])

    # 3. NDIV0 / @AnalyticsDetails.query.formula blocked in Cube/SQL select list AND modern projection context
    ndiv_cube = FormulaCompiler.check_context_matrix(
        operation="RATIO",
        release="2025",
        entity_type="CUBE_VIEW",
        expression_context="ANALYTICAL_FORMULA_ANNOTATION",
    )
    assert ndiv_cube[0] is False
    ndiv_modern = FormulaCompiler.check_context_matrix(
        operation="PERCENTAGE",
        release="2025",
        entity_type="TRANSIENT_ANALYTICAL_QUERY",
        expression_context="ANALYTICAL_FORMULA_ANNOTATION",
    )
    assert ndiv_modern[0] is False

    # 4. Distinguish AverageSellingPrice (Amount / Quantity + dd_cds_calculated_unit)
    #    vs AverageInvoiceValue (Amount / Distinct Billing Docs + currencyCode)
    plan = CubeGenerationPlan(
        plan_id="p-asp-aiv",
        source_view="ZI_VBRP_B",
        cube_name="ZI_SALES_CUBE",
        business_requirement="ASP vs AIV",
        grain="BillingDocument, BillingDocumentItem",
        keys=[PlannedDimension(source_field="BillingDocument", target_alias="BillingDocument", is_key=True)],
        dimensions=[PlannedDimension(source_field="Customer", target_alias="Customer")],
        currency_references=[PlannedDimension(source_field="TransactionCurrency", target_alias="TransactionCurrency", data_type="CUKY")],
        quantity_references=[PlannedDimension(source_field="SalesUnit", target_alias="SalesUnit", data_type="UNIT")],
        measures=[
            PlannedMeasure(source_field="NetRevenue", target_alias="NetRevenue", currency_reference="TransactionCurrency"),
            PlannedMeasure(source_field="BilledQuantity", target_alias="BilledQuantity", quantity_reference="SalesUnit"),
        ],
        deferred_kpi_specs=[
            {"kpi_name": "AverageSellingPrice"},
            {"kpi_name": "AverageInvoiceValue"},
            {"kpi_name": "DistinctCustomerCount"},
        ],
    )
    cons_art = ConsumptionCDSRenderer.render(plan, release="2025")
    assert "virtual CalcPriceUnit : dd_cds_calculated_unit" in cons_art.ddl_code
    assert "@Semantics.quantity.unitOfMeasure: 'CalcPriceUnit'" in cons_art.ddl_code
    assert "DistinctBillingDocumentCount" in cons_art.ddl_code
    assert "ratio_of( portion => curr_to_decfloat_amount( NetRevenue ), total => BilledQuantity ) as AverageSellingPrice" in cons_art.ddl_code
    assert "ratio_of( portion => curr_to_decfloat_amount( NetRevenue ), total => $projection.DistinctBillingDocumentCount ) as AverageInvoiceValue" in cons_art.ddl_code
    assert "#COUNT_DISTINCT" in cons_art.ddl_code
    assert "exceptionAggregationElements: ['Customer']" in cons_art.ddl_code
    assert "exceptionAggregationElements: ['BillingDocument']" in cons_art.ddl_code
    assert "@AccessControl.authorizationCheck: #NOT_ALLOWED" in cons_art.ddl_code


def test_task6_to_task8_header_item_separation_and_phase3_mutations() -> None:
    lab = OfflineGenerationLab()
    p3_mut = lab.run_phase3_mutation_suite(release="2025")
    assert p3_mut["total_mutations"] == 10
    assert p3_mut["mutations_caught"] == 10, f"Uncaught P3.1 mutations: {p3_mut['results']}"
    assert p3_mut["catch_rate"] == 100.0

    # Verify SALES_PERFORMANCE multi-table fixture separates VBRP item vs VBRK header cleanly
    for rel in ("2023", "2025"):
        res = lab.run_experiment(fixture_id="SALES_PERFORMANCE", sap_release=rel, mode="DETERMINISTIC")
        names = [a["object_name"] for a in res["artifacts"]]
        assert "ZI_VBRP_B" in names and "ZI_VBRK_B" in names
        assert "ZI_KNA1_DIM" in names and "ZI_MAKT_T" in names
        assert "ZI_VBRP_FACT" in names
        assert res["validation_20_stage"]["passed"] is True, res["validation_20_stage"]["errors"]
        assert res["SAC_VERIFICATION_STATUS"] == "OUT_OF_SCOPE"
        assert all(pc["consistent"] for pc in res["prompt_consistency"].values())


def test_task11_correction_semantic_invariance_and_report() -> None:
    before = (
        "@AccessControl.authorizationCheck: #NOT_ALLOWED\n"
        "@VDM.viewType: #CONSUMPTION\n"
        "define transient view entity ZC_Q provider contract analytical_query as projection on ZI_CUBE {\n"
        "  @Aggregation.default: #FORMULA\n"
        "  ratio_of( portion => GrossProfit, total => NetRevenue ) * 100 as GrossMarginPct\n"
        "}\n"
    )
    bad_swap_math = before.replace(
        "ratio_of( portion => GrossProfit, total => NetRevenue ) * 100",
        "NetRevenue + CostAmount",
    )
    bad_strip_formula = (
        "@AccessControl.authorizationCheck: #NOT_ALLOWED\n"
        "@VDM.viewType: #CONSUMPTION\n"
        "define transient view entity ZC_Q provider contract analytical_query as projection on ZI_CUBE {\n"
        "  1 as GrossMarginPct\n"
        "}\n"
    )
    assert ErrorCorrectionHandler._preserves_business_invariants(before, bad_swap_math) is False
    assert ErrorCorrectionHandler._preserves_business_invariants(before, bad_strip_formula) is False

    rep = ErrorCorrectionHandler.build_correction_report(
        before_ddl=before,
        after_ddl=bad_swap_math,
        original_errors=["Syntax issue"],
        rules_used=["TEST_RULE"],
    )
    assert rep["mathematical_equivalence_status"] == "DIVERGED_MANUAL_REVIEW_REQUIRED"
    assert rep["business_logic_preservation_result"] == "VIOLATED_MANUAL_REVIEW_REQUIRED"
    assert "--- before.cds" in rep["exact_source_diff"]


def test_task12_to_task18_individual_templates_5_scenarios_and_ref_importer(tmp_path: Path) -> None:
    # 1. All 47 templates individually verified across supported releases (without SAC_VERIFIED)
    tv = verify_all_templates_individually()
    assert tv["total_templates"] == 47
    assert tv["sap_syntax_verified_count"] == 0
    assert tv["sap_activated_count"] == 0
    assert tv["sac_status"] == "OUT_OF_SCOPE"
    failed = [r for r in tv["results"] if not r["readiness_levels"]["OFFLINE_VALIDATED"]]
    assert failed == [], f"Failed template validations: {failed}"

    # 2. 5 complete scenario packages x 2023 & 2025
    lab = OfflineGenerationLab()
    for scen in ("SALES_PERFORMANCE", "COLLECTIONS", "PROCUREMENT", "INVENTORY", "ACTUAL_VS_TARGET"):
        for rel in ("2023", "2025"):
            out = lab.run_experiment(fixture_id=scen, sap_release=rel, mode="DETERMINISTIC")
            assert out["validation_20_stage"]["passed"] is True, f"{scen}/{rel}: {out['validation_20_stage']['errors']}"
            assert out["cross_layer_validation"]["passed"] is True, f"{scen}/{rel}: {out['cross_layer_validation']['errors']}"
            assert any(tr["supplied_and_applied_count"] > 0 for tr in out["knowledge_traces"].values())

    # 3. Conflict resolution check
    conf_path = Path(__file__).resolve().parents[2] / "sap_cds_knowledge_base" / "reports" / "conflicting_knowledge.json"
    conf_data = json.loads(conf_path.read_text(encoding="utf-8"))
    assert conf_data[0]["resolution_status"] == "DOCUMENTATION_VERIFIED"

    # 4. Reference archive importer works on supplied zip & keeps pending when official zips absent
    zpath = tmp_path / "Sales Performance-1.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr(
            "ZC_REF_Q.asddls",
            "@AccessControl.authorizationCheck: #NOT_ALLOWED\n@VDM.viewType: #CONSUMPTION\ndefine transient view entity ZC_REF_Q provider contract analytical_query as projection on ZI_CUBE { Customer }\n",
        )
    imp = ReferenceProjectImporter()
    ext = imp.inspect_zip(zpath)
    assert ext["status"] == "EXTRACTED"
    assert ext["objects"][0]["layer"] == "CONSUMPTION"
    assert ext["objects"][0]["sap_activated"] is False


def test_phase3_1_workflow_completes_on_sap_activation_without_sac_or_rsrt(tmp_path: Path) -> None:
    from types import SimpleNamespace
    from app.activation.activation_manager import ActivationManager
    from app.activation.approval_manager import ApprovalManager
    from app.analysis.requirement_analyzer import RequirementAnalyzer
    from app.config.settings import Settings
    from app.connectors.adt_connector import SAPADTConnector
    from app.generators.template_renderer import CubeTemplateRenderer
    from app.planning.architecture_planner import ArchitecturePlanner
    from app.storage.sqlite_store import SQLiteStore
    from app.testing.functional_tests import FunctionalTestRunner
    from app.validators import ValidationEngine
    from app.validators.multi_stage_validator import MultiStageValidator  # ensure imported
    from app.workflow.models import WORKFLOW_STAGE_ORDER, WorkflowStageStatus
    from app.workflow.orchestrator import WorkflowOrchestrator

    _ = MultiStageValidator
    assert "sac_verification" not in WORKFLOW_STAGE_ORDER
    store = SQLiteStore(tmp_path / "p31_wf.db")
    settings = Settings(_env_file=None, analysis_mode="DETERMINISTIC", sap_live_read_only=False, sap_host="https://s3d.local", sap_client="100", sap_username="TESTUSER", sap_password="SECRET")
    kb = KnowledgeBaseService()
    connector = SAPADTConnector(settings)
    uploaded_sources: dict[str, str] = {}
    connector.test_connection = lambda: {"connected": True, "system_id": "S3D", "client": "100", "release_details": {"sap_release": "2023", "sap_basis": "758", "s4core": "108"}, "services": {"repository_search": True, "ddls_sources": True}}  # type: ignore[method-assign]
    connector.search_cds = lambda query="", max_results=10: [{"name": "VBRP", "type": "TABL/DT", "description": "Billing Item"}] if query.upper() == "VBRP" else []  # type: ignore[method-assign]
    connector.get_ddic_table_or_structure = lambda tbl: {
        "VBELN": {"abap_data_type": "CHAR", "is_key": True, "description": "Billing Doc"},
        "POSNR": {"abap_data_type": "NUMC", "is_key": True, "description": "Item"},
        "MATNR": {"abap_data_type": "CHAR", "description": "Material"},
        "WAERK": {"abap_data_type": "CUKY", "description": "Currency"},
        "NETWR": {"abap_data_type": "CURR", "currency_reference": "WAERK", "description": "Net Value"},
        "WAVWR": {"abap_data_type": "CURR", "currency_reference": "WAERK", "description": "Cost"},
    }  # type: ignore[method-assign]
    connector.get_ddic_field_types = lambda tbl: {}  # type: ignore[method-assign]
    connector.get_package_metadata = lambda pkg: {"package": pkg}  # type: ignore[method-assign]
    connector.get_transport_requests = lambda: [{"number": "S3DK900099"}]  # type: ignore[method-assign]
    connector.check_object_exists = lambda obj: False  # type: ignore[method-assign]
    connector.create_ddls_shell = lambda **kw: {"created": True}  # type: ignore[method-assign]
    connector.lock_ddls_object = lambda obj, **kw: "LOCK_1"  # type: ignore[method-assign]
    connector.get_ddl_source_etag = lambda obj: "ETAG_1"  # type: ignore[method-assign]
    connector.upload_ddl_source = lambda **kw: (uploaded_sources.__setitem__(kw["ddls_name"].upper(), kw["ddl_source"]), {"uploaded": True})[1]  # type: ignore[method-assign]
    connector.unlock_ddls_object = lambda obj, lh: {"unlocked": True}  # type: ignore[method-assign]
    connector.run_syntax_check = lambda obj: {"diagnostics": []}  # type: ignore[method-assign]
    connector.activate_ddls_object = lambda obj, **kw: {"diagnostics": []}  # type: ignore[method-assign]
    connector.verify_active_object = lambda obj: {"activation_status": "ACTIVE", "source": uploaded_sources.get(obj.upper(), ""), "source_hash": "ok"}  # type: ignore[method-assign]

    err_handler = ErrorCorrectionHandler(kb, settings=settings, store=store)
    approval_mgr = ApprovalManager(settings, store)
    approval_mgr.verify_and_consume = lambda **kw: None  # type: ignore[method-assign]
    svcs = SimpleNamespace(
        settings=settings,
        store=store,
        kb=kb,
        connector=connector,
        req_analyzer=RequirementAnalyzer(settings),
        planner=ArchitecturePlanner(kb),
        validation_engine=ValidationEngine(),
        renderer=CubeTemplateRenderer(),
        error_handler=err_handler,
        activation_manager=ActivationManager(settings, connector, approval_mgr, err_handler, store),
        functional_runner=FunctionalTestRunner(settings, connector),
    )
    orch = WorkflowOrchestrator(svcs)
    s = orch.create_session(
        sap_release="2023",
        business_requirement="Sales NetRevenue and GrossMarginPct by Material",
        available_tables=["VBRP"],
        execution_mode="LIVE",
        require_llm=False,
        authorization_policy={"pfcg_object": "V_VBRK_VKO", "auth_field": "FKART", "pfcg_field": "BillingDocument"},
    )
    r1 = orch.run_until_pause_or_done(s.workflow_id)
    assert r1.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL
    r2 = orch.approve_requirement_plan(s.workflow_id)
    assert r2.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL, (
        r2.current_stage,
        getattr(r2.stages.get(r2.current_stage), "blocking_errors", None),
        getattr(r2.stages.get(r2.current_stage), "warnings", None),
    )
    orch_arts = r2.context["generated_artifacts"]
    r3 = orch.approve_and_deploy(s.workflow_id, package="ZSALES", transport_request="S3DK900099")
    assert r3.overall_status == WorkflowStageStatus.COMPLETED, r3.context.get("deployment_journal")
    assert r3.context["final_output_summary"]["sap_activation_status"] == "SAP_ACTIVATED"
    assert r3.context["final_output_summary"]["activated_source_verification_status"] == "ACTIVATED_SOURCE_VERIFIED"
    assert r3.context["final_output_summary"]["sac_status"] == "OUT_OF_SCOPE"
    assert r3.context["final_output_summary"]["intended_sac_data_source"].startswith("ZC_")
    assert len(orch_arts) >= 3


def test_phase3_1_all_4_formula_strategies_and_mandatory_vs_recommended_annotations() -> None:
    kb = KnowledgeBaseService()
    msv = MultiStageValidator(kb)

    # 1. All 4 FormulaCompiler strategies execute cleanly with distinct syntax per strategy
    s_sql = FormulaCompiler.compile({"formula_id": "RATIO", "alias": "RatioVal", "numerator": "NetRevenue", "denominator": "BilledQuantity", "operation": "SAFE_DIVIDE", "calculation_phase": "ROW_LEVEL_SQL"}, release="2023", target_layer="COMPOSITE")
    s_cube = FormulaCompiler.compile({"formula_id": "PROFIT", "alias": "GrossProfit", "numerator": "NetRevenue", "denominator": "CostAmount", "operation": "SUBTRACT", "calculation_phase": "PRE_AGGREGATION", "result_semantics": "AMOUNT", "currency_reference": "WAERK"}, release="2023", target_layer="CUBE")
    s_classic = FormulaCompiler.compile({"formula_id": "MARGIN", "alias": "GrossMarginPct", "numerator": "GrossProfit", "denominator": "NetRevenue", "operation": "PERCENTAGE"}, release="2025", target_layer="CONSUMPTION", entity_type="CLASSIC_ANALYTICAL_QUERY")
    s_modern = FormulaCompiler.compile({"formula_id": "MARGIN", "alias": "GrossMarginPct", "numerator": "GrossProfit", "denominator": "NetRevenue", "operation": "PERCENTAGE"}, release="2025", target_layer="CONSUMPTION", entity_type="TRANSIENT_ANALYTICAL_QUERY")
    assert s_sql["strategy"] == "BASIC_COMPOSITE_SQL" and "division(" in str(s_sql["expression"])
    assert s_cube["strategy"] == "CUBE_EXPRESSION" and "@Aggregation.default: #SUM" in s_cube["annotations"]
    assert s_classic["strategy"] == "CLASSIC_ANALYTICAL_QUERY" and "NDIV0(" in "\n".join(s_classic["annotations"])
    assert s_modern["strategy"] == "MODERN_ANALYTICAL_PROJECTION" and "ratio_of(" in str(s_modern["expression"])
    assert "@AnalyticsDetails.query.formula" not in "\n".join(s_modern["annotations"])

    # 2. Pure ABAP Cloud transient analytical projection omitting recommended @VDM.viewType passes (only #NOT_ALLOWED is mandatory)
    pure_modern = GeneratedObjectArtifact(
        object_name="ZC_PURE_MOD_Q",
        object_type="CONSUMPTION_QUERY",
        cds_layer="CONSUMPTION",
        ddl_source=(
            "@AccessControl.authorizationCheck: #NOT_ALLOWED\n"
            "@EndUserText.label: 'Pure Modern Analytical Projection'\n"
            "define transient view entity ZC_PURE_MOD_Q\n"
            "  provider contract analytical_query\n"
            "  as projection on ZI_CUBE\n"
            "{\n"
            "  @AnalyticsDetails.query.axis: #ROWS\n"
            "  Customer,\n"
            "  cast( '%' as abap.unit( 3 ) ) as PercentUnit,\n"
            "  @AnalyticsDetails.query.axis: #COLUMNS\n"
            "  NetRevenue,\n"
            "  @AnalyticsDetails.query.axis: #COLUMNS\n"
            "  @Aggregation.default: #FORMULA\n"
            "  @Semantics.quantity.unitOfMeasure: 'PercentUnit'\n"
            "  ratio_of( portion => GrossProfit, total => NetRevenue ) * 100 as GrossMarginPct\n"
            "}\n"
        ),
        source_hash="p31",
    )
    rep = msv.validate_artifact_20_stages(pure_modern, release="2025")
    assert rep.passed is True, [i.description for i in rep.issues if i.severity == "ERROR"]

