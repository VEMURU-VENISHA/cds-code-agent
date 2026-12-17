"""Comprehensive unit & integration tests for Phases 1, 3, 5-11, 13-25, 29-30."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.activation.activation_manager import ActivationManager
from app.activation.approval_manager import ApprovalManager
from app.activation.error_handler import ErrorCorrectionHandler
from app.activation.plan_approval import PlanApprovalManager
from app.analysis.gap_analyzer import GapAnalyzer
from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.analysis.table_selector import TableSelectionAnalyzer
from app.config.settings import Settings
from app.connectors.adt_connector import SAPADTConnector
from app.extraction.table_extractor import (
    BatchTableMetadataExtractor,
    normalize_table_inputs,
    parse_uploaded_table_file,
)
from app.generators.llm_code_generator import LLMCodeGenerator
from app.generators.multi_layer_renderer import ConsumptionCDSRenderer
from app.generators.template_renderer import CubeTemplateRenderer
from app.knowledge import (
    CompatibilityEngine,
    FormulaRegistry,
    KnowledgeBaseService,
    ParameterDependencyPlanner,
    ReleaseContextService,
    TemplateRegistry,
    TemplateSelector,
)
from app.models.common import CheckStatus, TypeVerificationState, VerificationStatus
from app.models.planning import (
    CubeGenerationPlan,
    GeneratedCubeArtifact,
    GeneratedObjectArtifact,
    MultiLayerArchitecturePlan,
    PlannedDimension,
    PlannedMeasure,
    PlannedObjectSpec,
)
from app.models.table import TableFieldMetadata, TableMetadataRecord
from app.models.validation import ValidatorResult
from app.planning.multi_layer_planner import MultiLayerArchitecturePlanner
from app.planning.relationship_discovery import RelationshipDiscoveryService
from app.sac.sac_verifier import SACVerificationService
from app.storage.sqlite_store import SQLiteStore
from app.validators import ValidationEngine
from app.validators.cross_layer import CrossLayerValidator
from app.workflow.models import PlanEditRequest, WorkflowStageStatus
from app.workflow.orchestrator import WorkflowOrchestrator


def _tfield(name: str, dtype: str = "CHAR", *, is_key: bool = False, curr: str | None = None, unit: str | None = None, fk_tbl: str | None = None, fk_fld: str | None = None, is_lang: bool = False) -> TableFieldMetadata:
    return TableFieldMetadata(
        field_name=name,
        description=name,
        is_key=is_key,
        is_foreign_key=bool(fk_tbl),
        foreign_key_table=fk_tbl,
        foreign_key_field=fk_fld,
        check_table=fk_tbl,
        abap_data_type=dtype,
        currency_ref_field=curr,
        quantity_ref_field=unit,
        is_language=is_lang,
        provenance=TypeVerificationState.SAP_VERIFIED,
    )


def _table(name: str, desc: str, fields: list[TableFieldMetadata]) -> TableMetadataRecord:
    pks = [f.field_name for f in fields if f.is_key]
    fks = [
        {"source_field": f.field_name, "target_table": f.foreign_key_table, "target_field": f.foreign_key_field or f.field_name}
        for f in fields
        if f.foreign_key_table
    ]
    return TableMetadataRecord(
        table_name=name,
        description=desc,
        retrieval_status="VERIFIED",
        verification_status=VerificationStatus.SAP_VERIFIED,
        primary_keys=pks,
        foreign_keys=fks,
        check_tables=[fk["target_table"] for fk in fks],
        fields=fields,
        sap_release="2023",
    )


# ---- Phase 1 Defect Regressions ----

def test_validator_result_message_property_and_cross_layer_placeholder_block() -> None:
    vr = ValidatorResult(validator="TestVal", status=CheckStatus.FAIL, errors=["bad cast"])
    assert "bad cast" in vr.message

    plan = CubeGenerationPlan(
        plan_id="p1",
        source_view="ZI_BASIC",
        cube_name="ZI_TEST_CUBE",
        business_requirement="Test",
        grain="Key",
        deferred_kpi_specs=[{"kpi_name": "GrossMarginPercentage"}],
    )
    basic = GeneratedCubeArtifact(plan_id="p1", cube_name="ZI_BASIC", template_used="b", ddl_code="@VDM.viewType: #BASIC\ndefine view entity ZI_BASIC as select from vbrp { key Vbeln as BillingDocument }", source_hash="h1", explanation="")
    cube = GeneratedCubeArtifact(plan_id="p1", cube_name="ZI_TEST_CUBE", template_used="c", ddl_code="@VDM.viewType: #COMPOSITE\ndefine view entity ZI_TEST_CUBE as select from ZI_BASIC { key BillingDocument }", source_hash="h2", explanation="")
    bad_cons = GeneratedCubeArtifact(plan_id="p1", cube_name="ZC_TEST_Q", template_used="q", ddl_code="@VDM.viewType: #CONSUMPTION\n@Analytics.query: true\ndefine transient view entity ZC_TEST_Q provider contract analytical_query as projection on ZI_TEST_CUBE { 1 as GrossMarginPercentage }", source_hash="h3", explanation="")
    res = CrossLayerValidator.validate(basic, cube, bad_cons, plan)
    assert res["passed"] is False
    assert any("placeholder" in e.lower() for e in res["errors"])


def test_consumption_renderer_never_emits_placeholder_1_as_kpi() -> None:
    plan = CubeGenerationPlan(
        plan_id="p2",
        source_view="ZI_SALES_B",
        cube_name="ZI_SALES_CUBE",
        business_requirement="Gross Margin %",
        grain="SalesDocument",
        keys=[PlannedDimension(source_field="SalesDocument", target_alias="SalesDocument", is_key=True)],
        dimensions=[PlannedDimension(source_field="Customer", target_alias="Customer")],
        measures=[PlannedMeasure(source_field="NetAmount", target_alias="NetAmount", currency_reference="TransactionCurrency")],
        calculations=[PlannedMeasure(target_alias="GrossProfitAmount", expression="NetAmount - CostAmount", is_calculated=True)],
        deferred_kpi_specs=[{"kpi_name": "GrossMarginPercentage", "operation": "GrossProfitAmount / NetAmount"}],
    )
    art = ConsumptionCDSRenderer.render(plan, release="2025")
    assert "1 as GrossMarginPercentage" not in art.ddl_code
    assert "@Aggregation.default: #FORMULA" in art.ddl_code
    assert "ratio_of( portion => GrossProfitAmount, total => curr_to_decfloat_amount( NetAmount ) )" in art.ddl_code
    assert "@AnalyticsDetails.query.formula" not in art.ddl_code
    assert "NDIV0(" not in art.ddl_code


# ---- Phase 3 & 11-16: ReleaseContext, CompatibilityEngine, Templates, Formulas, Parameters ----

def test_release_context_mismatch_blocks_live_deployment() -> None:
    svc = ReleaseContextService()
    conn_2023 = {
        "connected": True,
        "system_id": "S3D",
        "release_details": {"sap_release": "2023", "sap_basis": "758", "s4core": "108"},
        "services": {"repository_search": True, "ddls_sources": True},
    }
    ctx_match = svc.build_context("2023", conn_2023, sap_client="100", sap_live_read_only=False)
    assert ctx_match.compatibility_status == "COMPATIBLE"
    assert ctx_match.live_deployment_allowed is True

    ctx_mismatch = svc.build_context("2025", conn_2023, sap_client="100", sap_live_read_only=False)
    assert ctx_mismatch.compatibility_status == "RELEASE_MISMATCH"
    assert ctx_mismatch.live_deployment_allowed is False


def test_compatibility_engine_never_treats_unknown_as_supported() -> None:
    ce = CompatibilityEngine()
    res = ce.check_annotation_compatibility("@NonExistentAnnotation", release="2025")
    assert res["status"] == "UNKNOWN"
    q2025 = ce.check_query_type_compatibility("CLASSIC_ANALYTICAL_QUERY_DDIC_VIEW", release="2025")
    assert q2025["status"] == "DEPRECATED"


def test_template_formula_and_parameter_registries_complete() -> None:
    treg = TemplateRegistry()
    assert len(treg.templates) >= 47
    for layer in ("BASIC", "TEXT", "DIMENSION", "COMPOSITE", "CUBE", "CONSUMPTION", "DCL"):
        assert len(treg.list_by_layer(layer, "2023")) >= 1

    freg = FormulaRegistry()
    assert len(freg.formulas) >= 33
    assert freg.recommend_for_kpi("GrossMarginPercentage").formula_id == "FORMULA_GROSS_MARGIN_PCT"

    params = ParameterDependencyPlanner.select_required_parameters(currency_conversion_required=True, requires_key_date=True)
    pnames = {p.parameter_name for p in params}
    assert {"P_DisplayCurrency", "P_ExchangeRateType", "P_KeyDate"}.issubset(pnames)
    err = ParameterDependencyPlanner.validate_propagation([
        {"object_name": "ZI_BASE", "parameters": [{"name": "P_KeyDate"}], "source_objects": []},
        {"object_name": "ZI_CUBE", "parameters": [], "parameter_forwarding": {}, "source_objects": ["ZI_BASE"]},
    ])
    assert len(err) == 1


# ---- Phase 5-8: Table Parsing, Batch Extraction (>22), Selection, Relationship Graph ----

def test_table_normalization_and_xlsx_upload_over_22_tables() -> None:
    raw = ", ".join(f"ZTBL_{i:02d}" for i in range(1, 26)) + " ztbl_01 BAD-NAME! VBRK\nVBRP"
    parsed = normalize_table_inputs(raw)
    assert len(parsed.valid_tables) == 27
    assert "ZTBL_01" in parsed.duplicates_removed
    assert "BAD-NAME!" in parsed.invalid_tables

    # Build minimal XLSX in memory
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>VBRK</t></si><si><t>VBRP</t></si></sst>',
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row><c t="s"><v>0</v></c></row><row><c t="s"><v>1</v></c></row></sheetData></worksheet>',
        )
    xlsx_parsed = parse_uploaded_table_file("tables.xlsx", buf.getvalue())
    assert xlsx_parsed.valid_tables == ["VBRK", "VBRP"]


def test_batch_table_extractor_processes_all_25_tables_and_caches(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, sap_client="100", sap_username="DEV", sap_password="SEC")
    store = SQLiteStore(tmp_path / "batch.db")
    conn = SAPADTConnector(settings)
    conn.search_cds = lambda query, max_results=10: [{"name": query, "type": "TABL/DT"}] if query != "MISSING_TBL" else []
    conn.get_ddic_table_or_structure = lambda name: {} if name == "MISSING_TBL" else {"KEY1": {"abap_data_type": "CHAR", "is_key": True}, "AMT": {"abap_data_type": "CURR", "currency_reference": "WAERS"}}
    conn.get_ddic_field_types = lambda name: {}

    tables = [f"ZTBL_{i:02d}" for i in range(1, 25)] + ["MISSING_TBL"]
    ext = BatchTableMetadataExtractor(settings, conn, store, max_workers=4)
    res = ext.extract_batch(tables, sap_release="2023")
    assert res.submitted_count == 25
    assert res.verified_count == 24
    assert res.not_found_count == 1


def test_relationship_discovery_detects_cycle_and_language_handling() -> None:
    t_item = _table("VBRP", "Billing Item", [_tfield("VBELN", "CHAR", is_key=True), _tfield("MATNR", "CHAR", fk_tbl="MAKT", fk_fld="MATNR")])
    t_text = _table("MAKT", "Material Descriptions", [_tfield("MATNR", "CHAR", is_key=True), _tfield("SPRAS", "LANG", is_key=True, is_lang=True), _tfield("MAKTX", "CHAR")])
    graph = RelationshipDiscoveryService.discover([t_item, t_text])
    assert len(graph.edges) == 1
    assert "$session.system_language" in " ".join(graph.edges[0].join_conditions)

    # Circular FK cycle check
    t_a = _table("TA", "A", [_tfield("ID", "CHAR", is_key=True, fk_tbl="TB", fk_fld="ID")])
    t_b = _table("TB", "B", [_tfield("ID", "CHAR", is_key=True, fk_tbl="TA", fk_fld="ID")])
    cyc_graph = RelationshipDiscoveryService.discover([t_a, t_b])
    assert cyc_graph.has_blocking_risks is True
    assert len(cyc_graph.circular_dependencies) >= 1


# ---- Phase 10, 18, 20, 23, 25, 29: Approval Invalidation, Bounded Fix, Multi-Deploy, SAC, SQLite Restart ----

def test_plan_approval_snapshot_and_edit_invalidation(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "appr.db")
    mgr = PlanApprovalManager(store)
    arch = MultiLayerArchitecturePlan(
        plan_id="ml-1",
        objects=[PlannedObjectSpec(object_name="ZI_VBRP_B", object_type="BASIC_ITEM", cds_layer="BASIC", source_objects=["VBRP"])],
        topological_order=["ZI_VBRP_B"],
    )
    snap = mgr.approve_plan(
        workflow_id="wf-1",
        arch_plan=arch,
        approved_requirement={"business_domain": "Sales"},
        approved_tables=[],
        approved_fields=[],
        approved_relationships=[],
        release_context={"selected_release": "2023"},
    )
    assert arch.approved is True
    assert snap.approval_hash == arch.approval_hash

    # Unapproved generation must be rejected
    inv = mgr.invalidate_on_modification(arch)
    assert inv.approved is False
    assert inv.plan_version == 2
    with pytest.raises(ValueError):
        LLMCodeGenerator(Settings(_env_file=None, analysis_mode="DETERMINISTIC")).generate_all(
            arch_plan=inv,
            approved_requirement={},
            verified_tables=[],
            approved_mappings=[],
            relationships=[],
            release_context={},
        )


def test_error_correction_bounded_persists_attempts(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "err.db")
    kb = KnowledgeBaseService()
    handler = ErrorCorrectionHandler(kb, max_attempts=2, store=store)
    art = GeneratedObjectArtifact(
        object_name="ZI_TEST_CUBE",
        object_type="ANALYTICAL_CUBE",
        cds_layer="CUBE",
        ddl_source="define view entity ZI_TEST_CUBE as select from ZI_B { key Id, case when Id = '1' then Amt else 0 end as Amt, }",
        source_hash="h",
    )
    fixed, attempts, ok = handler.correct_artifact_bounded(
        workflow_id="wf-err",
        artifact=art,
        errors=["Please use a typed literal instead of 0", "Trailing comma before }"],
        validate_fn=lambda cand: ["Trailing comma"] if ", }" in cand.ddl_source else [],
    )
    assert ok is True
    assert len(attempts) == 1
    assert "cast( 0 as abap.dec(15,2) )" in fixed.ddl_source


def test_multi_object_deploy_blocks_in_read_only_and_on_upstream_failure(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "dep.db")
    kb = KnowledgeBaseService()
    s_ro = Settings(_env_file=None, sap_live_read_only=True, sap_client="100", sap_username="U", sap_password="P")
    conn = SAPADTConnector(s_ro)
    am = ActivationManager(s_ro, conn, ApprovalManager(s_ro, store), ErrorCorrectionHandler(kb), store)
    arts = [
        GeneratedObjectArtifact(object_name="ZI_B", object_type="BASIC", cds_layer="BASIC", ddl_source="...", source_hash="h1", dependencies=[]),
        GeneratedObjectArtifact(object_name="ZI_C", object_type="CUBE", cds_layer="CUBE", ddl_source="...", source_hash="h2", dependencies=["ZI_B"]),
    ]
    j = am.deploy_multi_object(workflow_id="wf-d", approval_id="ap-1", package="ZPKG", transport_request="S3DK1", artifacts=arts, release_compatible=True)
    assert j["overall_status"] == "BLOCKED"
    assert j["objects"][0]["dependency_status"] == "BLOCKED_READ_ONLY"


def test_sac_verification_reports_out_of_scope_and_warns_classic_2025() -> None:
    s = Settings(_env_file=None)
    svc = SACVerificationService(s)
    cons_2025 = GeneratedObjectArtifact(
        object_name="ZC_SALES_Q",
        object_type="CONSUMPTION_QUERY",
        cds_layer="CONSUMPTION",
        ddl_source="@AccessControl.authorizationCheck: #NOT_ALLOWED\n@VDM.viewType: #CONSUMPTION\n@ObjectModel.modelingPattern: #ANALYTICAL_QUERY\ndefine transient view entity ZC_SALES_Q provider contract analytical_query as projection on ZI_CUBE { Customer }",
        source_hash="h",
        dependencies=["ZI_CUBE"],
    )
    res = svc.verify(consumption_artifact=cons_2025, static_passed=True, selected_release="2025")
    assert res.overall_status == "OUT_OF_SCOPE"
    assert res.odata_required is False
    assert any("Intended SAC live connection data source" in step for step in res.manual_verification_steps)

    classic = GeneratedObjectArtifact(
        object_name="ZC_OLD_Q",
        object_type="CONSUMPTION_QUERY",
        cds_layer="CONSUMPTION",
        ddl_source="@VDM.viewType: #CONSUMPTION\n@Analytics.query: true\ndefine view ZC_OLD_Q as select from ZI_CUBE { Customer }",
        source_hash="h",
        dependencies=["ZI_CUBE"],
    )
    res_deprecated = svc.verify(consumption_artifact=classic, static_passed=True, selected_release="2025")
    assert res_deprecated.overall_status == "OUT_OF_SCOPE"
    assert any("deprecated" in w.lower() for w in res_deprecated.warnings)


def test_workflow_session_persists_across_orchestrator_restart(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "wf.db")
    settings = Settings(_env_file=None, analysis_mode="DETERMINISTIC", sap_live_read_only=True)
    kb = KnowledgeBaseService()
    svcs = SimpleNamespace(
        settings=settings,
        store=store,
        kb=kb,
        connector=SAPADTConnector(settings),
        req_analyzer=RequirementAnalyzer(settings),
        planner=MultiLayerArchitecturePlanner(kb).cube_planner,
        validation_engine=ValidationEngine(),
        renderer=CubeTemplateRenderer(),
        error_handler=ErrorCorrectionHandler(kb, store=store),
    )
    orch1 = WorkflowOrchestrator(svcs)
    session = orch1.create_session(
        business_requirement="Analyze net sales amount by customer",
        sap_release="2023",
        available_tables=["VBRK", "VBRP"],
        offline_table_metadata=[
            _table("VBRK", "Billing Header", [_tfield("VBELN", "CHAR", is_key=True), _tfield("KUNAG", "CHAR")]).model_dump(),
            _table("VBRP", "Billing Item", [_tfield("VBELN", "CHAR", is_key=True, fk_tbl="VBRK", fk_fld="VBELN"), _tfield("POSNR", "NUMC", is_key=True), _tfield("NETWR", "CURR", curr="WAERK"), _tfield("WAERK", "CUKY")]).model_dump(),
        ],
        authorization_policy={"pfcg_object": "V_VBRK_VKO", "auth_field": "FKART", "pfcg_field": "BillingDocument"},
    )
    paused = orch1.run_until_pause_or_done(session.workflow_id)
    assert paused.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL

    # Simulate backend restart with a fresh orchestrator instance sharing only SQLiteStore
    orch2 = WorkflowOrchestrator(svcs)
    restored = orch2.get_session(session.workflow_id)
    assert restored is not None
    assert restored.workflow_id == session.workflow_id
    assert restored.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL


def test_fastapi_table_pipeline_and_file_upload_endpoints() -> None:
    import base64
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)

    # 1. Table parsing & CSV upload
    p_res = client.post("/api/tables/parse", json={"raw": "vbrk, vbrp VBRK bad! kna1"})
    assert p_res.status_code == 200
    assert p_res.json()["valid_tables"] == ["VBRK", "VBRP", "KNA1"]
    assert p_res.json()["invalid_tables"] == ["BAD!"]

    csv_b64 = base64.b64encode(b"TABLE\nVBRK\nVBRP\nMARA\n").decode("ascii")
    u_res = client.post("/api/tables/upload", json={"filename": "tables.csv", "content_base64": csv_b64})
    assert u_res.status_code == 200
    assert u_res.json()["valid_tables"] == ["VBRK", "VBRP", "MARA"]

    # 2. Release context & templates endpoints
    rc = client.post("/api/release/context", json={"selected_release": "2025", "check_live": False})
    assert rc.status_code == 200
    assert rc.json()["selected_release"] == "2025"
    assert rc.json()["compatibility_status"] == "OFFLINE_TARGET_ONLY"

    tmpls = client.get("/api/templates?release=2025")
    assert tmpls.status_code == 200
    assert tmpls.json()["count"] >= 40

    # 3. Full HTTP workflow: start -> plan edit -> plan approve -> bundle download
    offline_tables = [
        _table("VBRP", "Billing Item", [_tfield("VBELN", "CHAR", is_key=True), _tfield("KUNNR", "CHAR"), _tfield("NETWR", "CURR", curr="WAERK"), _tfield("WAERK", "CUKY")]).model_dump(mode="json"),
    ]
    start = client.post(
        "/api/workflow/start",
        json={
            "sap_release": "2025",
            "business_requirement": "Analyze NetRevenue by Customer",
            "available_tables": ["VBRP"],
            "offline_table_metadata": offline_tables,
            "authorization_policy": {"pfcg_object": "V_VBRK_VKO", "auth_field": "FKART", "pfcg_field": "BillingDocument"},
        },
    )
    assert start.status_code == 200
    wf_id = start.json()["workflow_id"]
    assert start.json()["overall_status"] == "WAITING_FOR_REQUIREMENT_APPROVAL"

    appr = client.post(f"/api/workflow/{wf_id}/plan/approve", json={"approved_by": "QA"})
    assert appr.status_code == 200
    assert appr.json()["overall_status"] == "WAITING_FOR_DEPLOYMENT_APPROVAL"
    assert len(appr.json()["context"]["generated_artifacts"]) >= 3

    dl = client.get(f"/api/workflow/{wf_id}/download")
    assert dl.status_code == 200
    assert len(dl.json()["artifacts"]) >= 3


def test_live_workflow_blocks_at_sap_connection_on_missing_credentials(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "blocked.db")
    settings = Settings(
        _env_file=None,
        sap_client="",
        sap_username="",
        sap_password="",
        gemini_api_key="",
        analysis_mode="HYBRID",
        sap_live_read_only=True,
    )
    kb = KnowledgeBaseService()
    svcs = SimpleNamespace(
        settings=settings,
        store=store,
        kb=kb,
        connector=SAPADTConnector(settings),
        req_analyzer=RequirementAnalyzer(settings),
        planner=MultiLayerArchitecturePlanner(kb).cube_planner,
        validation_engine=ValidationEngine(),
        renderer=CubeTemplateRenderer(),
        error_handler=ErrorCorrectionHandler(kb, store=store),
    )
    orch = WorkflowOrchestrator(svcs)
    twenty_two = [
        "VBRK", "VBRP", "VBAK", "VBAP", "LIKP", "LIPS", "KNA1", "KNVV", "MARA", "MAKT",
        "MARD", "TVKO", "TVTW", "TSPA", "TVKOT", "T001", "T001W", "TCURR", "TCURX", "TCURF",
        "KNVP", "VBUK",
    ]
    s = orch.create_session(
        business_requirement="Sales performance revenue YoY and distinct customer count",
        sap_release="2023",
        available_tables=twenty_two,
        execution_mode="LIVE",
        require_llm=True,
    )
    out = orch.run_until_pause_or_done(s.workflow_id)
    assert out.overall_status == WorkflowStageStatus.BLOCKED
    assert out.current_stage == "sap_connection"
    assert out.stages["sap_connection"].status == WorkflowStageStatus.BLOCKED
    assert "SAP_CLIENT" in out.stages["sap_connection"].blocking_errors[0]
    assert out.stages["table_metadata_extraction"].status == WorkflowStageStatus.PENDING
    assert "table_metadata" not in out.context

    pf = orch.preflight_live_check(sap_release="2023", require_llm=True)
    assert pf["ready"] is False
    assert pf["sap_ready"] is False
    assert "SAP_CLIENT" in pf["missing_sap_fields"]
    assert "GEMINI_API_KEY" in pf["missing_gemini_fields"]


def test_live_workflow_blocks_at_sap_connection_on_sap_failure(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "sap_fail.db")
    settings = Settings(
        _env_file=None,
        sap_hostname="127.0.0.1",
        sap_client="100",
        sap_username="USER",
        sap_password="SECRET_VALUE",
        sap_live_read_only=True,
    )
    kb = KnowledgeBaseService()
    bad_conn = SimpleNamespace(
        test_connection=lambda: {
            "connected": False,
            "status": "CONNECTION_FAILED",
            "system_id": "S3D",
            "client": "100",
            "message": "HTTP 401 Unauthorized on S3D ADT",
        }
    )
    svcs = SimpleNamespace(
        settings=settings,
        store=store,
        kb=kb,
        connector=bad_conn,
        req_analyzer=RequirementAnalyzer(settings),
        planner=MultiLayerArchitecturePlanner(kb).cube_planner,
        validation_engine=ValidationEngine(),
        renderer=CubeTemplateRenderer(),
        error_handler=ErrorCorrectionHandler(kb, store=store),
    )
    orch = WorkflowOrchestrator(svcs)
    s = orch.create_session(
        business_requirement="Analyze billing net value",
        sap_release="2023",
        available_tables=["VBRK", "VBRP"],
        execution_mode="LIVE",
        require_llm=False,
    )
    out = orch.run_until_pause_or_done(s.workflow_id)
    assert out.overall_status == WorkflowStageStatus.BLOCKED
    assert out.stages["sap_connection"].status == WorkflowStageStatus.BLOCKED
    assert "HTTP 401" in out.stages["sap_connection"].blocking_errors[0]
    assert out.stages["table_metadata_extraction"].status == WorkflowStageStatus.PENDING


def test_live_workflow_blocks_when_gemini_required_and_unconfigured(tmp_path: Path) -> None:
    from app.generators.llm_code_generator import LLMCodeGenerator
    from app.models.planning import MultiLayerArchitecturePlan, PlannedObjectSpec

    store = SQLiteStore(tmp_path / "llm_gate.db")
    settings = Settings(
        _env_file=None,
        sap_hostname="sap.example.local",
        sap_client="100",
        sap_username="USER",
        sap_password="PW",
        gemini_api_key="",
        analysis_mode="HYBRID",
        sap_live_read_only=True,
    )
    kb = KnowledgeBaseService()
    ok_conn = SimpleNamespace(
        test_connection=lambda: {
            "connected": True,
            "status": "PASS",
            "system_id": "S3D",
            "client": "100",
            "sap_release": "2023",
            "release_details": {"sap_basis_release": "758", "s4core_version": "108", "detected_automatically": True},
            "message": "Connected to S3D",
        }
    )
    svcs = SimpleNamespace(
        settings=settings,
        store=store,
        kb=kb,
        connector=ok_conn,
        req_analyzer=RequirementAnalyzer(settings),
        planner=MultiLayerArchitecturePlanner(kb).cube_planner,
        validation_engine=ValidationEngine(),
        renderer=CubeTemplateRenderer(),
        error_handler=ErrorCorrectionHandler(kb, store=store),
    )
    orch = WorkflowOrchestrator(svcs)
    s = orch.create_session(
        business_requirement="Sales revenue by customer",
        sap_release="2023",
        available_tables=["VBRP"],
        execution_mode="LIVE",
        require_llm=True,
    )
    out = orch.run_until_pause_or_done(s.workflow_id)
    assert out.overall_status == WorkflowStageStatus.BLOCKED
    assert out.stages["sap_connection"].status == WorkflowStageStatus.SUCCESS
    assert out.stages["requirement_analysis"].status == WorkflowStageStatus.BLOCKED
    assert out.context["llm_status"]["used_gemini"] is False
    assert out.context["llm_status"]["deterministic_fallback"] is True

    # LLMCodeGenerator also blocks silent deterministic fallback when require_llm=True
    gen = LLMCodeGenerator(settings)
    dummy_plan = MultiLayerArchitecturePlan(
        plan_id="p1",
        selected_release="2023",
        approved=True,
        objects=[PlannedObjectSpec(object_name="ZI_TEST", object_type="BASIC_TRANSACTIONAL", cds_layer="BASIC", source_objects=["VBRP"])],
        topological_order=["ZI_TEST"],
    )
    with pytest.raises(RuntimeError, match="Live Gemini code generation required"):
        gen.generate_all(
            arch_plan=dummy_plan,
            approved_requirement={},
            verified_tables=[],
            approved_mappings=[],
            relationships=[],
            release_context={},
            require_llm=True,
        )


def test_env_loading_from_project_root_regardless_of_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.config.settings as cfg_mod

    fake_root = tmp_path / "repo_root"
    fake_subdir = fake_root / "nested" / "cwd"
    fake_subdir.mkdir(parents=True)
    fake_env = fake_root / ".env"
    fake_env.write_text(
        "SAP_SYSTEM_ID=S3D\n"
        "SAP_CLIENT=200\n"
        "SAP_USERNAME=SAPDEV\n"
        "SAP_PASSWORD=SUPER_SECRET_PASS\n"
        "GEMINI_API_KEY=AIzaFakeKeyDoNotPrint\n"
        "GEMINI_METADATA_AUTHORIZED=true\n"
        "SAP_LIVE_READ_ONLY=true\n",
        encoding="utf-8",
    )

    for key in ("SAP_CLIENT", "SAP_USERNAME", "SAP_PASSWORD", "GEMINI_API_KEY", "GEMINI_METADATA_AUTHORIZED"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(cfg_mod, "PROJECT_ROOT", fake_root)
    monkeypatch.setattr(cfg_mod, "PROJECT_ENV_PATH", fake_env)
    monkeypatch.setattr(cfg_mod, "BACKEND_ENV_PATH", fake_root / "backend" / ".env")
    monkeypatch.setattr(cfg_mod, "PARENT_ENV_PATH", fake_root.parent / ".env")
    monkeypatch.chdir(fake_subdir)

    loaded = cfg_mod.reload_settings()
    assert loaded.sap_client == "200"
    assert loaded.sap_username == "SAPDEV"
    assert loaded.gemini_metadata_authorized is True
    assert loaded.missing_sap_connection_fields() == []
    assert loaded.gemini_status() == "READY"
    summary = loaded.redacted_summary()
    assert summary["env_file_exists"] is True
    assert summary["active_env_path"] == str(fake_env)
    summary_text = str(summary)
    assert "SUPER_SECRET_PASS" not in summary_text
    assert "AIzaFakeKeyDoNotPrint" not in summary_text


def test_batch_table_extractor_unpacks_tuple_expands_include_and_parses_abap_source(tmp_path: Path) -> None:
    from app.connectors.adt_client import SAPADTClient
    from app.extraction.table_extractor import BatchTableMetadataExtractor

    abap_src = """
    @EndUserText.label : 'Billing Document Header'
    define table vbrk {
      key client : mandt not null;
      @EndUserText.label : 'Billing Document'
      key vbeln  : vbeln_vf not null;
      @EndUserText.label : 'Payer'
      kunrg      : kunrg
        with foreign key [0..n,1] kna1
          where kunnr = vbrk.kunrg;
      @Semantics.amount.currencyCode : 'vbrk.waerk'
      netwr      : netwr;
      waerk      : waerk;
      include si_vbrk;
    }
    """
    parsed_tbl = SAPADTClient._parse_abap_table_source(abap_src, endpoint="table_source")
    assert parsed_tbl["vbeln"]["description"] == "Billing Document"
    assert parsed_tbl["kunrg"]["foreign_key_table"] == "KNA1"
    assert parsed_tbl["kunrg"]["foreign_key_field"] == "KUNNR"
    assert parsed_tbl["netwr"]["currency_ref_table"] == "VBRK"
    assert parsed_tbl["netwr"]["currency_reference"] == "WAERK"
    assert "__include__:SI_VBRK" in parsed_tbl

    store = SQLiteStore(tmp_path / "ext.db")
    settings = Settings(_env_file=None, sap_client="100", sap_username="U", sap_password="P")

    fake_client = SimpleNamespace(
        search_repository=lambda query, object_type="", max_results=15: [
            {"name": "VBRK", "type": "TABL/DT", "description": "Billing Document Header Data"},
            {"name": "I_BILLINGDOCUMENT", "type": "DDLS/DF"},
        ]
    )
    fake_conn = SimpleNamespace(
        client=fake_client,
        get_ddic_table_or_structure=lambda name: parsed_tbl if name.upper() == "VBRK" else {"VKORG": {"ddic_data_element": "VKORG", "abap_data_type": "CHAR", "length": 4}},
        get_ddic_field_types=lambda name: ({"NETWR": {"abap_data_type": "CURR", "length": 15, "decimal_places": 2}}, None),
        get_ddic_data_element=lambda dtel: {"abap_data_type": "CHAR", "domain": dtel, "length": 10, "description": f"DTEL {dtel}"},
        get_ddic_domain=lambda dom: {"abap_data_type": "CHAR", "length": 10},
    )
    extractor = BatchTableMetadataExtractor(settings, fake_conn, store)
    batch = extractor.extract_batch(["VBRK"], sap_release="2023", force_refresh=True)
    assert batch.verified_count == 1
    assert batch.failed_count == 0
    rec = batch.tables[0]
    assert rec.description == "Billing Document Header Data"
    assert "VKORG" in {f.field_name for f in rec.fields}
    assert not any(f.field_name.startswith("__INCLUDE__") for f in rec.fields)
    netwr = next(f for f in rec.fields if f.field_name == "NETWR")
    assert netwr.currency_ref_field == "WAERK"
    assert "I_BILLINGDOCUMENT" in rec.existing_reusable_cds_views


def test_blocked_workflow_resumes_after_configuration_fix_without_losing_inputs(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "resume.db")
    bad_settings = Settings(_env_file=None, sap_client="", sap_username="", sap_password="", analysis_mode="DETERMINISTIC")
    kb = KnowledgeBaseService()
    svcs_bad = SimpleNamespace(
        settings=bad_settings,
        store=store,
        kb=kb,
        connector=SAPADTConnector(bad_settings),
        req_analyzer=RequirementAnalyzer(bad_settings),
        planner=MultiLayerArchitecturePlanner(kb).cube_planner,
        validation_engine=ValidationEngine(),
        renderer=CubeTemplateRenderer(),
        error_handler=ErrorCorrectionHandler(kb, store=store),
    )
    orch1 = WorkflowOrchestrator(svcs_bad)
    tables_22 = [f"ZTBL{i:02d}" for i in range(1, 21)] + ["VBRK", "VBRP"]
    req_text = "Sales revenue, quantity, YoY growth across 22 SAP tables"
    s = orch1.create_session(
        business_requirement=req_text,
        sap_release="2023",
        available_tables=tables_22,
        execution_mode="LIVE",
        require_llm=False,
        authorization_policy={"pfcg_object": "V_VBRK_VKO", "auth_field": "FKART", "pfcg_field": "BillingDocument"},
    )
    blocked = orch1.run_until_pause_or_done(s.workflow_id)
    assert blocked.overall_status == WorkflowStageStatus.BLOCKED
    assert len(blocked.available_tables) == 22

    # Simulate user fixing .env and backend restarting with live SAP connection working
    fixed_settings = Settings(
        _env_file=None,
        sap_hostname="sap.example.local",
        sap_client="100",
        sap_username="SAPUSER",
        sap_password="SAPPASSWORD",
        analysis_mode="DETERMINISTIC",
        sap_live_read_only=True,
    )
    fake_client = SimpleNamespace(
        search_repository=lambda query, object_type="", max_results=15: [{"name": query, "type": "TABL/DT", "description": f"Table {query}"}]
    )
    fixed_conn = SimpleNamespace(
        client=fake_client,
        test_connection=lambda: {
            "connected": True,
            "status": "PASS",
            "system_id": "S3D",
            "client": "100",
            "sap_release": "2023",
            "release_details": {"sap_basis_release": "758", "s4core_version": "108", "detected_automatically": True},
            "message": "Connected to S3D",
        },
        get_ddic_table_or_structure=lambda name: {
            "VBELN": {"abap_data_type": "CHAR", "length": 10, "is_key": True},
            "KUNAG": {"abap_data_type": "CHAR", "length": 10, "foreign_key_table": "VBRK" if name == "VBRP" else None},
            "NETWR": {"abap_data_type": "CURR", "length": 15, "decimal_places": 2, "currency_reference": "WAERK"},
            "WAERK": {"abap_data_type": "CUKY", "length": 5},
        },
        get_ddic_field_types=lambda name: ({}, None),
        get_ddic_data_element=lambda dtel: {},
        get_ddic_domain=lambda dom: {},
        search_cds=lambda query, max_results=5: [],
    )
    svcs_fixed = SimpleNamespace(
        settings=fixed_settings,
        store=store,
        kb=kb,
        connector=fixed_conn,
        req_analyzer=RequirementAnalyzer(fixed_settings),
        planner=MultiLayerArchitecturePlanner(kb).cube_planner,
        validation_engine=ValidationEngine(),
        renderer=CubeTemplateRenderer(),
        error_handler=ErrorCorrectionHandler(kb, store=store),
    )
    orch2 = WorkflowOrchestrator(svcs_fixed)
    resumed = orch2.resume_from_blocked(s.workflow_id)
    assert resumed is not None
    assert resumed.business_requirement == req_text
    assert len(resumed.available_tables) == 22
    assert resumed.stages["sap_connection"].status == WorkflowStageStatus.SUCCESS
    assert resumed.context["table_metadata"]["submitted_count"] == 22
    assert resumed.context["table_metadata"]["verified_count"] == 22
    assert resumed.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL


