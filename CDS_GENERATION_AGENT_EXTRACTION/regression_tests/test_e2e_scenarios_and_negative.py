"""End-to-End Business Scenarios (Sales, Collections, Procurement, Inventory) & Negative Tests (Phase 30)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from app.activation.activation_manager import ActivationManager
from app.activation.approval_manager import ApprovalManager
from app.activation.error_handler import ErrorCorrectionHandler
from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.config.settings import Settings
from app.connectors.adt_connector import SAPADTConnector
from app.generators.template_renderer import CubeTemplateRenderer
from app.knowledge import KnowledgeBaseService
from app.models.common import TypeVerificationState, VerificationStatus
from app.models.table import TableFieldMetadata, TableMetadataRecord
from app.planning.architecture_planner import ArchitecturePlanner
from app.storage.sqlite_store import SQLiteStore
from app.testing.functional_tests import FunctionalTestRunner
from app.validators import ValidationEngine
from app.workflow.models import PlanEditRequest, WorkflowStageStatus
from app.workflow.orchestrator import WorkflowOrchestrator


def _f(name: str, dtype: str = "CHAR", *, key: bool = False, curr: str | None = None, unit: str | None = None, fk_tbl: str | None = None, fk_fld: str | None = None, lang: bool = False) -> TableFieldMetadata:
    return TableFieldMetadata(
        field_name=name,
        description=name,
        is_key=key,
        is_foreign_key=bool(fk_tbl),
        foreign_key_table=fk_tbl,
        foreign_key_field=fk_fld,
        check_table=fk_tbl,
        abap_data_type=dtype,
        currency_ref_field=curr,
        quantity_ref_field=unit,
        is_language=lang,
        provenance=TypeVerificationState.SAP_VERIFIED,
    )


def _tbl(name: str, desc: str, fields: list[TableFieldMetadata]) -> dict:
    return TableMetadataRecord(
        table_name=name,
        description=desc,
        retrieval_status="VERIFIED",
        verification_status=VerificationStatus.SAP_VERIFIED,
        primary_keys=[x.field_name for x in fields if x.is_key],
        foreign_keys=[
            {"source_field": x.field_name, "target_table": x.foreign_key_table, "target_field": x.foreign_key_field or x.field_name}
            for x in fields if x.foreign_key_table
        ],
        check_tables=[x.foreign_key_table for x in fields if x.foreign_key_table],
        fields=fields,
        sap_release="2023",
    ).model_dump()


def _make_orch(tmp_path: Path) -> WorkflowOrchestrator:
    store = SQLiteStore(tmp_path / "e2e.db")
    settings = Settings(_env_file=None, analysis_mode="DETERMINISTIC", sap_live_read_only=True)
    kb = KnowledgeBaseService()
    conn = SAPADTConnector(settings)
    err = ErrorCorrectionHandler(kb, settings=settings, store=store)
    svcs = SimpleNamespace(
        settings=settings,
        store=store,
        kb=kb,
        connector=conn,
        req_analyzer=RequirementAnalyzer(settings),
        planner=ArchitecturePlanner(kb),
        validation_engine=ValidationEngine(),
        renderer=CubeTemplateRenderer(),
        error_handler=err,
        activation_manager=ActivationManager(settings, conn, ApprovalManager(settings, store), err, store),
        functional_runner=FunctionalTestRunner(settings, conn),
    )
    return WorkflowOrchestrator(svcs)


def test_e2e_scenario_1_sales_performance_multi_table(tmp_path: Path) -> None:
    orch = _make_orch(tmp_path)
    tables = [
        _tbl("VBRK", "Billing Header", [_f("VBELN", "CHAR", key=True), _f("FKDAT", "DATS"), _f("KUNAG", "CHAR", fk_tbl="KNA1", fk_fld="KUNNR")]),
        _tbl("VBRP", "Billing Item", [_f("VBELN", "CHAR", key=True, fk_tbl="VBRK", fk_fld="VBELN"), _f("POSNR", "NUMC", key=True), _f("MATNR", "CHAR", fk_tbl="MARA", fk_fld="MATNR"), _f("NETWR", "CURR", curr="WAERK"), _f("WAERK", "CUKY"), _f("FKIMG", "QUAN", unit="VRKME"), _f("VRKME", "UNIT")]),
        _tbl("KNA1", "Customer Master", [_f("KUNNR", "CHAR", key=True), _f("NAME1", "CHAR")]),
        _tbl("MARA", "Material Master", [_f("MATNR", "CHAR", key=True), _f("MTART", "CHAR")]),
        _tbl("MAKT", "Material Text", [_f("MATNR", "CHAR", key=True, fk_tbl="MARA", fk_fld="MATNR"), _f("SPRAS", "LANG", key=True, lang=True), _f("MAKTX", "CHAR")]),
        _tbl("TCURR", "Exchange Rates", [_f("KURST", "CHAR", key=True), _f("FCURR", "CUKY", key=True)]),
    ]
    s = orch.create_session(
        sap_release="2023",
        business_requirement=(
            "Create Sales Performance analytics for NetRevenue and BilledQuantity by Customer, Product, and BillingDate "
            "with display currency conversion, YoY growth, and distinct customer count."
        ),
        available_tables=[t["table_name"] for t in tables],
        offline_table_metadata=tables,
        authorization_policy={"pfcg_object": "V_VBRK_VKO", "auth_field": "FKART", "pfcg_field": "BillingDocument"},
    )
    r1 = orch.run_until_pause_or_done(s.workflow_id)
    assert r1.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL
    # Must NOT generate code before user approval
    assert "generated_artifacts" not in r1.context
    assert "TCURR" in r1.context["table_selection"]["rejected_tables"]

    # Approve and verify full multi-layer generation + validation + SAC pending
    r2 = orch.approve_requirement_plan(s.workflow_id, approved_by="ARCHITECT")
    cur_stage_res = r2.stages.get(r2.current_stage)
    assert r2.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL, (
        f"workflow_id={s.workflow_id}, stage={r2.current_stage}, "
        f"blocking_errors={cur_stage_res.blocking_errors if cur_stage_res else []}, "
        f"warnings={cur_stage_res.warnings if cur_stage_res else []}"
    )
    arts = r2.context["generated_artifacts"]
    layers = {a["cds_layer"] for a in arts}
    assert {"BASIC", "COMPOSITE", "CUBE", "CONSUMPTION", "DCL"}.issubset(layers)
    cons_ddl = next(a["ddl_source"] for a in arts if a["cds_layer"] == "CONSUMPTION")
    assert "1 as yoygrowthpercentage" not in cons_ddl.lower()
    assert "1 as distinctcustomercount" not in cons_ddl.lower()
    assert "@AnalyticsDetails.exceptionAggregationSteps" in cons_ddl
    assert "@Aggregation.default: #FORMULA" in cons_ddl
    assert "ratio_of(" in cons_ddl
    assert "@AnalyticsDetails.query.formula" not in cons_ddl
    assert "NDIV0(" not in cons_ddl
    assert r2.context["cross_layer_validation"]["passed"] is True

    # Approve deployment in read-only mode -> completes cleanly without SAC/RSRT blocker (marks SAP_ACTIVATION_PENDING & SAC OUT_OF_SCOPE)
    r3 = orch.approve_and_deploy(s.workflow_id, package="ZSALES_ANLY", transport_request="S3DK900001")
    assert r3.overall_status == WorkflowStageStatus.VERIFICATION_PENDING
    assert r3.context["final_output_summary"]["sac_status"] == "OUT_OF_SCOPE"
    assert r3.context["final_output_summary"]["sap_activation_status"] == "SAP_ACTIVATION_PENDING"
    assert r3.context["final_output_summary"]["intended_sac_data_source"].startswith("ZC_")


def test_e2e_scenario_2_collections_aging_and_snapshot(tmp_path: Path) -> None:
    orch = _make_orch(tmp_path)
    tables = [
        _tbl("BSID", "Open Customer Items", [_f("BUKRS", "CHAR", key=True), _f("BELNR", "CHAR", key=True), _f("KUNNR", "CHAR", fk_tbl="KNA1", fk_fld="KUNNR"), _f("BUDAT", "DATS"), _f("NETDT", "DATS"), _f("WRBTR", "CURR", curr="WAERS"), _f("WAERS", "CUKY")]),
        _tbl("KNA1", "Customer Master", [_f("KUNNR", "CHAR", key=True), _f("NAME1", "CHAR")]),
    ]
    s = orch.create_session(
        sap_release="2025",
        business_requirement="Create Collections snapshot analytics for OpenAmount and AgingBucket by Customer and CompanyCode as of key date.",
        available_tables=["BSID", "KNA1"],
        offline_table_metadata=tables,
        authorization_policy={"pfcg_object": "F_BKPF_BUK", "auth_field": "BUKRS", "pfcg_field": "CompanyCode"},
    )
    r1 = orch.run_until_pause_or_done(s.workflow_id)
    assert r1.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL
    r2 = orch.approve_requirement_plan(s.workflow_id)
    assert r2.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL
    assert any("P_KeyDate" in a["ddl_source"] for a in r2.context["generated_artifacts"])


def test_e2e_scenario_3_procurement(tmp_path: Path) -> None:
    orch = _make_orch(tmp_path)
    tables = [
        _tbl("EKKO", "PO Header", [_f("EBELN", "CHAR", key=True), _f("LIFNR", "CHAR", fk_tbl="LFA1", fk_fld="LIFNR"), _f("EKORG", "CHAR")]),
        _tbl("EKPO", "PO Item", [_f("EBELN", "CHAR", key=True, fk_tbl="EKKO", fk_fld="EBELN"), _f("EBELP", "NUMC", key=True), _f("MATNR", "CHAR"), _f("WERKS", "CHAR"), _f("NETWR", "CURR", curr="WAERS"), _f("WAERS", "CUKY"), _f("MENGE", "QUAN", unit="MEINS"), _f("MEINS", "UNIT")]),
        _tbl("LFA1", "Supplier Master", [_f("LIFNR", "CHAR", key=True), _f("NAME1", "CHAR")]),
    ]
    s = orch.create_session(
        sap_release="2023",
        business_requirement="Create Procurement analytics for PurchaseOrderValue and OrderQuantity by Supplier, Material, and Plant.",
        available_tables=["EKKO", "EKPO", "LFA1"],
        offline_table_metadata=tables,
        authorization_policy={"pfcg_object": "M_BEST_WRK", "auth_field": "WERKS", "pfcg_field": "Plant"},
    )
    r1 = orch.run_until_pause_or_done(s.workflow_id)
    assert r1.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL
    r2 = orch.approve_requirement_plan(s.workflow_id)
    assert r2.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL


def test_e2e_scenario_4_inventory(tmp_path: Path) -> None:
    orch = _make_orch(tmp_path)
    tables = [
        _tbl("MARD", "Storage Location Stock", [_f("MATNR", "CHAR", key=True), _f("WERKS", "CHAR", key=True), _f("LGORT", "CHAR", key=True), _f("LABST", "QUAN", unit="MEINS"), _f("MEINS", "UNIT")]),
    ]
    s = orch.create_session(
        sap_release="2023",
        business_requirement="Create Inventory stock analytics for StockQuantity by Material, Plant, and StorageLocation.",
        available_tables=["MARD"],
        offline_table_metadata=tables,
        authorization_policy={"pfcg_object": "M_MSEG_WWA", "auth_field": "WERKS", "pfcg_field": "Plant"},
    )
    r1 = orch.run_until_pause_or_done(s.workflow_id)
    assert r1.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL
    r2 = orch.approve_requirement_plan(s.workflow_id)
    assert r2.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL


def test_e2e_scenario_5_negative_cases(tmp_path: Path) -> None:
    orch = _make_orch(tmp_path)
    # 1. Missing mandatory field blocks gap analysis
    tables = [_tbl("VBRP", "Billing Item", [_f("VBELN", "CHAR", key=True), _f("NETWR", "CURR", curr="WAERK"), _f("WAERK", "CUKY")])]
    s_miss = orch.create_session(
        sap_release="2023",
        business_requirement="Analyze NetRevenue by WarehouseBinLocation.",
        available_tables=["VBRP"],
        offline_table_metadata=tables,
    )
    r_miss = orch.run_until_pause_or_done(s_miss.workflow_id)
    assert r_miss.overall_status == WorkflowStageStatus.BLOCKED
    assert "generated_artifacts" not in r_miss.context

    # 2. Plan edit invalidates and re-runs cleanly
    s_edit = orch.create_session(
        sap_release="2023",
        business_requirement="Analyze NetRevenue by Customer.",
        available_tables=["VBRP", "KNA1"],
        offline_table_metadata=[
            _tbl("VBRP", "Item", [_f("VBELN", "CHAR", key=True), _f("KUNNR", "CHAR", fk_tbl="KNA1", fk_fld="KUNNR"), _f("NETWR", "CURR", curr="WAERK"), _f("WAERK", "CUKY")]),
            _tbl("KNA1", "Cust", [_f("KUNNR", "CHAR", key=True), _f("NAME1", "CHAR")]),
        ],
    )
    orch.run_until_pause_or_done(s_edit.workflow_id)
    edited = orch.edit_plan_and_revalidate(s_edit.workflow_id, PlanEditRequest(selected_tables=["VBRP", "KNA1"]))
    assert edited.plan_version == 2
    assert edited.plan_approved is False
