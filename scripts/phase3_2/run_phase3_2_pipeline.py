"""Phase 3.2 Execution Harness: Sales Performance 2023 First-Run Inspection & Package Builder."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(r"c:\Users\vsrik\OneDrive\Desktop\venisha\yash\cds-code-agent\cds-code-agent")
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.activation.activation_manager import ActivationManager
from app.activation.approval_manager import ApprovalManager
from app.activation.error_handler import ErrorCorrectionHandler
from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.config.settings import get_settings, reload_settings
from app.connectors.adt_connector import SAPADTConnector
from app.connectors.gemini_client import QuotaAwareGeminiClient
from app.generators.context_builder import GenerationContextBuilder
from app.generators.prompt_builders import audit_prompt_consistency, build_cds_generation_prompt, trace_knowledge_utilization
from app.generators.template_renderer import CubeTemplateRenderer
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.table import TableFieldMetadata, TableMetadataRecord
from app.planning.multi_layer_planner import MultiLayerArchitecturePlanner
from app.storage.sqlite_store import SQLiteStore
from app.testing.functional_tests import FunctionalTestRunner
from app.validators import ValidationEngine
from app.validators.multi_stage_validator import MultiStageValidator
from app.workflow.orchestrator import WorkflowOrchestrator


def _f(name: str, dtype: str = "CHAR", *, key: bool = False, desc: str = "", curr: str | None = None, unit: str | None = None, fk_tbl: str | None = None, fk_fld: str | None = None, is_date: bool = False, is_lang: bool = False) -> TableFieldMetadata:
    return TableFieldMetadata(
        field_name=name,
        description=desc or name,
        is_key=key,
        is_foreign_key=bool(fk_tbl),
        foreign_key_table=fk_tbl,
        foreign_key_field=fk_fld,
        check_table=fk_tbl,
        abap_data_type=dtype,
        currency_ref_field=curr,
        quantity_ref_field=unit,
        is_date=is_date,
        is_language=is_lang,
        data_element=name,
        domain=dtype,
    )


def _tbl(name: str, desc: str, fields: list[TableFieldMetadata]) -> dict:
    return TableMetadataRecord(
        table_name=name,
        description=f"{desc} (Synthetic Offline Fixture - Not SAP Verified)",
        category="TRANSP",
        retrieval_status="VERIFIED",
        primary_keys=[f.field_name for f in fields if f.is_key],
        foreign_keys=[
            {"source_field": f.field_name, "target_table": f.foreign_key_table, "target_field": f.foreign_key_field or f.field_name}
            for f in fields if f.foreign_key_table
        ],
        check_tables=[f.foreign_key_table for f in fields if f.foreign_key_table],
        fields=fields,
        source_evidence=["SYNTHETIC_OFFLINE_FIXTURE_NOT_SAP_VERIFIED"],
        sap_verified=False,
        sap_release="2023",
    ).model_dump()


def build_sales_22_tables() -> list[dict]:
    return [
        _tbl("VBRK", "Billing Document Header", [
            _f("MANDT", "CLNT", key=True),
            _f("VBELN", "CHAR", key=True, desc="Billing Document"),
            _f("FKART", "CHAR", desc="Billing Type"),
            _f("VBTYP", "CHAR", desc="SD Document Category"),
            _f("FKDAT", "DATS", is_date=True, desc="Billing Date"),
            _f("BUKRS", "CHAR", fk_tbl="T001", fk_fld="BUKRS", desc="Company Code"),
            _f("VKORG", "CHAR", fk_tbl="TVKO", fk_fld="VKORG", desc="Sales Organization"),
            _f("VTWEG", "CHAR", fk_tbl="TVTW", fk_fld="VTWEG", desc="Distribution Channel"),
            _f("KUNAG", "CHAR", fk_tbl="KNA1", fk_fld="KUNNR", desc="Sold-to Party Customer"),
            _f("FKSTO", "CHAR", desc="Billing Document Cancelled Flag"),
            _f("WAERK", "CUKY", desc="Document Currency"),
        ]),
        _tbl("VBRP", "Billing Document Item", [
            _f("MANDT", "CLNT", key=True),
            _f("VBELN", "CHAR", key=True, fk_tbl="VBRK", fk_fld="VBELN", desc="Billing Document"),
            _f("POSNR", "NUMC", key=True, desc="Billing Document Item"),
            _f("MATNR", "CHAR", fk_tbl="MARA", fk_fld="MATNR", desc="Product / Material"),
            _f("SPART", "CHAR", fk_tbl="TSPA", fk_fld="SPART", desc="Division"),
            _f("WERKS", "CHAR", desc="Plant"),
            _f("SHKZG", "CHAR", desc="Returns Item Flag"),
            _f("FKIMG", "QUAN", unit="VRKME", desc="Billed Quantity"),
            _f("VRKME", "UNIT", desc="Billing Quantity Unit"),
            _f("NETWR", "CURR", curr="WAERK", desc="Total Net Revenue"),
            _f("WAVWR", "CURR", curr="WAERK", desc="Cost Amount"),
            _f("WAERK", "CUKY", desc="Transaction Currency"),
        ]),
        _tbl("VBAK", "Sales Document Header", [_f("MANDT", "CLNT", key=True), _f("VBELN", "CHAR", key=True), _f("ERDAT", "DATS", is_date=True)]),
        _tbl("VBAP", "Sales Document Item", [_f("MANDT", "CLNT", key=True), _f("VBELN", "CHAR", key=True), _f("POSNR", "NUMC", key=True), _f("NETWR", "CURR", curr="WAERK"), _f("WAERK", "CUKY")]),
        _tbl("KNA1", "Customer Master General", [_f("MANDT", "CLNT", key=True), _f("KUNNR", "CHAR", key=True, desc="Customer ID"), _f("NAME1", "CHAR", desc="Customer Name"), _f("LAND1", "CHAR", fk_tbl="T005T", fk_fld="LAND1", desc="Country")]),
        _tbl("KNVV", "Customer Master Sales Data", [_f("MANDT", "CLNT", key=True), _f("KUNNR", "CHAR", key=True), _f("VKORG", "CHAR", key=True), _f("VTWEG", "CHAR", key=True), _f("SPART", "CHAR", key=True)]),
        _tbl("KNB1", "Customer Master Company Code", [_f("MANDT", "CLNT", key=True), _f("KUNNR", "CHAR", key=True), _f("BUKRS", "CHAR", key=True)]),
        _tbl("MARA", "General Material Data", [_f("MANDT", "CLNT", key=True), _f("MATNR", "CHAR", key=True, desc="Product ID"), _f("MTART", "CHAR"), _f("MATKL", "CHAR")]),
        _tbl("MAKT", "Material Descriptions", [_f("MANDT", "CLNT", key=True), _f("MATNR", "CHAR", key=True, fk_tbl="MARA", fk_fld="MATNR"), _f("SPRAS", "LANG", key=True, is_lang=True), _f("MAKTX", "CHAR", desc="Product Description")]),
        _tbl("MARC", "Plant Data for Material", [_f("MANDT", "CLNT", key=True), _f("MATNR", "CHAR", key=True), _f("WERKS", "CHAR", key=True)]),
        _tbl("TVKO", "Sales Organizations", [_f("MANDT", "CLNT", key=True), _f("VKORG", "CHAR", key=True, desc="Sales Organization"), _f("BUKRS", "CHAR"), _f("WAERS", "CUKY")]),
        _tbl("TVKOT", "Sales Organization Texts", [_f("MANDT", "CLNT", key=True), _f("SPRAS", "LANG", key=True, is_lang=True), _f("VKORG", "CHAR", key=True, fk_tbl="TVKO", fk_fld="VKORG"), _f("VTEXT", "CHAR", desc="Sales Organization Description")]),
        _tbl("TVTW", "Distribution Channels", [_f("MANDT", "CLNT", key=True), _f("VTWEG", "CHAR", key=True)]),
        _tbl("TVTWT", "Distribution Channel Texts", [_f("MANDT", "CLNT", key=True), _f("SPRAS", "LANG", key=True, is_lang=True), _f("VTWEG", "CHAR", key=True), _f("VTEXT", "CHAR")]),
        _tbl("TSPA", "Divisions", [_f("MANDT", "CLNT", key=True), _f("SPART", "CHAR", key=True)]),
        _tbl("TSPAT", "Division Texts", [_f("MANDT", "CLNT", key=True), _f("SPRAS", "LANG", key=True, is_lang=True), _f("SPART", "CHAR", key=True), _f("VTEXT", "CHAR")]),
        _tbl("T001", "Company Codes", [_f("MANDT", "CLNT", key=True), _f("BUKRS", "CHAR", key=True), _f("WAERS", "CUKY")]),
        _tbl("T005T", "Country Names", [_f("MANDT", "CLNT", key=True), _f("SPRAS", "LANG", key=True, is_lang=True), _f("LAND1", "CHAR", key=True), _f("LANDX", "CHAR")]),
        _tbl("TCURR", "Exchange Rates", [_f("MANDT", "CLNT", key=True), _f("KURST", "CHAR", key=True), _f("FCURR", "CUKY", key=True), _f("TCURR", "CUKY", key=True)]),
        _tbl("TCURX", "Decimal Places in Currencies", [_f("CURRKEY", "CUKY", key=True), _f("CURRDEC", "INT1")]),
        _tbl("VBPA", "Sales Document Partner", [_f("MANDT", "CLNT", key=True), _f("VBELN", "CHAR", key=True), _f("POSNR", "NUMC", key=True), _f("PARVW", "CHAR", key=True)]),
        _tbl("BKPF", "Accounting Document Header", [_f("MANDT", "CLNT", key=True), _f("BUKRS", "CHAR", key=True), _f("BELNR", "CHAR", key=True), _f("GJAHR", "NUMC", key=True)]),
    ]


SALES_2023_REQUIREMENT = (
    "Create a Sales Performance analytical CDS package that supports customer, product and sales organization "
    "analysis using billing transactions. The final Consumption CDS must be designed for direct analytical "
    "consumption in SAP Analytics Cloud from S/4HANA without Datasphere. "
    "Required dimensions: Customer ID, Customer name, Product ID, Product description, Sales Organization, "
    "Sales Organization description, Billing Document, Billing Document Item, Billing Date, Calendar Year, Calendar Month. "
    "Required measures and KPIs: Total Net Revenue, Total Billed Quantity, Distinct Billing Document Count, "
    "Distinct Customer Count, Current Year Revenue, Previous Year Revenue, YoY Revenue Growth Percentage, "
    "Average Invoice Value, Average Selling Price. "
    "Required parameters: Display Currency, Exchange Rate Type, Current Year, Previous Year. "
    "Exclude cancelled billing documents and convert net revenue to display currency using billing date."
)


def run_sales_2023(*, live_gemini: bool = False) -> dict:
    mode = "AUTO" if live_gemini else "DETERMINISTIC"
    base_settings = reload_settings()
    settings = base_settings.model_copy(update={"analysis_mode": mode, "sap_live_read_only": True})
    data_dir = PROJECT_ROOT / "data" / "phase3_2"
    data_dir.mkdir(parents=True, exist_ok=True)
    db_name = "p32_sales2023_gemini.db" if live_gemini else "p32_sales2023_det.db"
    db_path = data_dir / db_name
    if db_path.exists():
        db_path.unlink()
    store = SQLiteStore(db_path)
    kb = KnowledgeBaseService()
    conn = SAPADTConnector(settings)
    err = ErrorCorrectionHandler(kb, settings=settings, store=store)
    shared_gemini = QuotaAwareGeminiClient(settings)
    svcs = SimpleNamespace(
        settings=settings,
        store=store,
        kb=kb,
        connector=conn,
        req_analyzer=RequirementAnalyzer(settings, gemini_client=shared_gemini),
        planner=MultiLayerArchitecturePlanner(kb),
        validation_engine=ValidationEngine(),
        renderer=CubeTemplateRenderer(),
        error_handler=err,
        activation_manager=ActivationManager(settings, conn, ApprovalManager(settings, store), err, store),
        functional_runner=FunctionalTestRunner(settings, conn),
    )
    orch = WorkflowOrchestrator(svcs)
    tables = build_sales_22_tables()
    s = orch.create_session(
        sap_release="2023",
        business_requirement=SALES_2023_REQUIREMENT,
        available_tables=[t["table_name"] for t in tables],
        offline_table_metadata=tables,
        execution_mode="OFFLINE_TEST",
        require_llm=live_gemini,
    )
    s.context["scenario"] = f"SALES_PERFORMANCE_2023_{'GEMINI' if live_gemini else 'DETERMINISTIC'}"
    r1 = orch.run_until_pause_or_done(s.workflow_id)
    out = {
        "mode": "GEMINI" if live_gemini else "DETERMINISTIC",
        "pause1_status": r1.overall_status.value,
        "pause1_stage": r1.current_stage,
        "selected_tables": r1.context.get("table_selection", {}).get("selected_tables"),
        "rejected_tables": r1.context.get("table_selection", {}).get("rejected_tables"),
        "gap_blocking": r1.context.get("gap", {}).get("blocking_reasons"),
        "arch_objects": [(o["object_name"], o["cds_layer"], o["entity_type"]) for o in r1.context.get("arch_plan", {}).get("objects", [])],
        "req_engine": r1.context.get("requirement", {}).get("analysis_engine"),
        "req_fallback": r1.context.get("requirement", {}).get("fallback_reason"),
        "req_telemetry": r1.context.get("gemini_requirement_telemetry"),
    }
    if r1.overall_status.value == "WAITING_FOR_REQUIREMENT_APPROVAL":
        r2 = orch.approve_requirement_plan(s.workflow_id, approved_by="TEST_SCENARIO_APPROVAL")
        out["pause2_status"] = r2.overall_status.value
        out["pause2_stage"] = r2.current_stage
        out["stage_blocking"] = getattr(r2.stages.get(r2.current_stage), "blocking_errors", None)
        out["generation_engine_summary"] = r2.context.get("generation_engine_summary")
        out["gen_telemetry"] = r2.context.get("gemini_generation_telemetry")
        out["gen_ledger"] = r2.context.get("gemini_generation_ledger")
        out["static_validation"] = r2.context.get("static_validation")
        out["cross_layer_validation"] = r2.context.get("cross_layer_validation")
        out["artifacts"] = r2.context.get("generated_artifacts", [])
    return out


if __name__ == "__main__":
    mode_arg = (sys.argv[1] if len(sys.argv) > 1 else "dry").lower()
    live = mode_arg == "gemini"
    res = run_sales_2023(live_gemini=live)
    out_dir = PROJECT_ROOT / "data" / "phase3_2"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"sales2023_{mode_arg}.json"
    out_path.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    summary = {k: v for k, v in res.items() if k not in ("artifacts", "gen_ledger", "static_validation")}
    summary["artifact_count"] = len(res.get("artifacts", []))
    summary["artifact_engines"] = [(a["object_name"], a["cds_layer"], a["generation_engine"]) for a in res.get("artifacts", [])]
    print(json.dumps(summary, indent=2, default=str))
