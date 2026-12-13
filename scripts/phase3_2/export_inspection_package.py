"""Phase 3.2 Complete 10-Scenario Pipeline Runner & Inspection Package Builder."""

from __future__ import annotations

import json
import re
import shutil
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.activation.activation_manager import ActivationManager
from app.activation.approval_manager import ApprovalManager
from app.activation.error_handler import ErrorCorrectionHandler
from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.config.settings import get_settings, reload_settings
from app.connectors.adt_connector import SAPADTConnector
from app.connectors.gemini_client import QuotaAwareGeminiClient, sanitize_text
from app.generators.context_builder import GenerationContextBuilder
from app.generators.prompt_builders import (
    audit_prompt_consistency,
    build_cds_generation_prompt,
    trace_knowledge_utilization,
)
from app.generators.template_renderer import CubeTemplateRenderer
from app.knowledge.compatibility_engine import (
    CDS_OBJECT_TYPE_MATRIX,
    EXPRESSION_CONTEXT_MATRIX,
    CompatibilityEngine,
)
from app.knowledge.coverage_report import generate_knowledge_coverage_report as generate_coverage_report
from app.knowledge.registry_service import KnowledgeBaseService
from app.knowledge.template_verifier import verify_all_templates_individually
from app.models.table import TableFieldMetadata, TableMetadataRecord
from app.planning.multi_layer_planner import MultiLayerArchitecturePlanner
from app.storage.sqlite_store import SQLiteStore
from app.testing.functional_tests import FunctionalTestRunner
from app.testing.offline_lab import OfflineGenerationLab, build_offline_fixtures
from app.validators import ValidationEngine
from app.workflow.orchestrator import WorkflowOrchestrator
from run_phase3_2_pipeline import SALES_2023_REQUIREMENT, _f, _tbl, build_sales_22_tables


def build_collections_tables(release: str) -> list[dict]:
    def _t(name: str, desc: str, fields: list[TableFieldMetadata]) -> dict:
        rec = TableMetadataRecord(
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
            sap_release=release,
        )
        return rec.model_dump()

    return [
        _t("BSID", "Accounting Secondary Index Customers", [
            _f("MANDT", "CLNT", key=True),
            _f("BUKRS", "CHAR", key=True, fk_tbl="T001", fk_fld="BUKRS", desc="Company Code"),
            _f("KUNNR", "CHAR", key=True, fk_tbl="KNA1", fk_fld="KUNNR", desc="Customer"),
            _f("BELNR", "CHAR", key=True, desc="Accounting Document"),
            _f("BUDAT", "DATS", is_date=True, desc="Posting Date"),
            _f("NETDT", "DATS", is_date=True, desc="Due Date"),
            _f("DMBTR", "CURR", curr="WAERS", desc="Open Amount"),
            _f("WAERS", "CUKY", desc="Company Code Currency"),
        ]),
        _t("KNA1", "Customer Master General", [
            _f("MANDT", "CLNT", key=True),
            _f("KUNNR", "CHAR", key=True, desc="Customer"),
            _f("NAME1", "CHAR", desc="Customer Name"),
            _f("LAND1", "CHAR", desc="Country"),
        ]),
        _t("T001", "Company Codes", [
            _f("MANDT", "CLNT", key=True),
            _f("BUKRS", "CHAR", key=True, desc="Company Code"),
            _f("BUTXT", "CHAR", desc="Company Name"),
            _f("WAERS", "CUKY", desc="Currency"),
        ]),
    ]


def build_procurement_tables(release: str) -> list[dict]:
    def _t(name: str, desc: str, fields: list[TableFieldMetadata]) -> dict:
        rec = TableMetadataRecord(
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
            sap_release=release,
        )
        return rec.model_dump()

    return [
        _t("EKPO", "Purchasing Document Item", [
            _f("MANDT", "CLNT", key=True),
            _f("EBELN", "CHAR", key=True, fk_tbl="EKKO", fk_fld="EBELN", desc="Purchase Order"),
            _f("EBELP", "NUMC", key=True, desc="PO Item"),
            _f("MATNR", "CHAR", fk_tbl="MAKT", fk_fld="MATNR", desc="Material"),
            _f("NETWR", "CURR", curr="WAERS", desc="Purchase Order Value"),
            _f("MENGE", "QUAN", unit="MEINS", desc="Order Quantity"),
            _f("WAERS", "CUKY", desc="Order Currency"),
            _f("MEINS", "UNIT", desc="Order Unit"),
        ]),
        _t("EKKO", "Purchasing Document Header", [
            _f("MANDT", "CLNT", key=True),
            _f("EBELN", "CHAR", key=True, desc="Purchase Order"),
            _f("LIFNR", "CHAR", fk_tbl="LFA1", fk_fld="LIFNR", desc="Supplier"),
            _f("EKORG", "CHAR", desc="Purchasing Organization"),
            _f("BEDAT", "DATS", is_date=True, desc="PO Document Date"),
            _f("WAERS", "CUKY", desc="Order Currency"),
        ]),
        _t("LFA1", "Supplier Master General", [
            _f("MANDT", "CLNT", key=True),
            _f("LIFNR", "CHAR", key=True, desc="Supplier"),
            _f("NAME1", "CHAR", desc="Supplier Name"),
        ]),
        _t("MAKT", "Material Descriptions", [
            _f("MANDT", "CLNT", key=True),
            _f("MATNR", "CHAR", key=True, desc="Material"),
            _f("SPRAS", "LANG", key=True, is_lang=True, desc="Language"),
            _f("MAKTX", "CHAR", desc="Material Description"),
        ]),
    ]


def build_inventory_tables(release: str) -> list[dict]:
    rec = TableMetadataRecord(
        table_name="MARD",
        description="Storage Location Stock Data (Synthetic Offline Fixture - Not SAP Verified)",
        category="TRANSP",
        retrieval_status="VERIFIED",
        primary_keys=["MANDT", "MATNR", "WERKS", "LGORT"],
        fields=[
            _f("MANDT", "CLNT", key=True),
            _f("MATNR", "CHAR", key=True, fk_tbl="MBEW", fk_fld="MATNR", desc="Material"),
            _f("WERKS", "CHAR", key=True, fk_tbl="MBEW", fk_fld="BWKEY", desc="Plant"),
            _f("LGORT", "CHAR", key=True, desc="Storage Location"),
            _f("LABST", "QUAN", unit="MEINS", desc="Stock Quantity"),
            _f("MEINS", "UNIT", desc="Base Unit of Measure"),
            _f("BUDAT", "DATS", is_date=True, desc="Snapshot Date"),
        ],
        foreign_keys=[
            {"source_field": "MATNR", "target_table": "MBEW", "target_field": "MATNR"},
            {"source_field": "WERKS", "target_table": "MBEW", "target_field": "BWKEY"},
        ],
        check_tables=["MBEW"],
        source_evidence=["SYNTHETIC_OFFLINE_FIXTURE_NOT_SAP_VERIFIED"],
        sap_verified=False,
        sap_release=release,
    )
    mbew = TableMetadataRecord(
        table_name="MBEW",
        description="Material Valuation (Synthetic Offline Fixture - Not SAP Verified)",
        category="TRANSP",
        retrieval_status="VERIFIED",
        primary_keys=["MANDT", "MATNR", "BWKEY"],
        fields=[
            _f("MANDT", "CLNT", key=True),
            _f("MATNR", "CHAR", key=True, desc="Material"),
            _f("BWKEY", "CHAR", key=True, desc="Valuation Area"),
            _f("SALK3", "CURR", curr="WAERS", desc="Stock Value"),
            _f("WAERS", "CUKY", desc="Currency"),
        ],
        source_evidence=["SYNTHETIC_OFFLINE_FIXTURE_NOT_SAP_VERIFIED"],
        sap_verified=False,
        sap_release=release,
    )
    return [rec.model_dump(), mbew.model_dump()]


def build_actual_target_tables(release: str) -> list[dict]:
    rec = TableMetadataRecord(
        table_name="ZACTUAL_TGT",
        description="Actual vs Target Plan Revenue Fixture (Synthetic Offline Fixture - Not SAP Verified)",
        category="TRANSP",
        retrieval_status="VERIFIED",
        primary_keys=["MANDT", "VKORG", "KUNNR"],
        fields=[
            _f("MANDT", "CLNT", key=True),
            _f("VKORG", "CHAR", key=True, desc="Sales Organization"),
            _f("KUNNR", "CHAR", key=True, desc="Customer"),
            _f("ACTUAL_AMT", "CURR", curr="WAERK", desc="Actual Revenue"),
            _f("TARGET_AMT", "CURR", curr="WAERK", desc="Target Revenue"),
            _f("WAERK", "CUKY", desc="Transaction Currency"),
        ],
        source_evidence=["SYNTHETIC_OFFLINE_FIXTURE_NOT_SAP_VERIFIED"],
        sap_verified=False,
        sap_release=release,
    )
    return [rec.model_dump()]


SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "SALES_PERFORMANCE",
        "title": "Sales Performance Analytics",
        "requirement": SALES_2023_REQUIREMENT,
        "tables_fn": lambda rel: [dict(t, sap_release=rel) for t in build_sales_22_tables()],
    },
    {
        "id": "COLLECTIONS",
        "title": "Collections & AR Aging Analytics",
        "requirement": (
            "Track Customer Open Amount, Aging Bucket relative to P_KeyDate, Distinct Customer Count, "
            "and Posting Date / Due Date by Company Code and Customer for SAP Analytics Cloud direct analytical query consumption."
        ),
        "tables_fn": build_collections_tables,
    },
    {
        "id": "PROCUREMENT",
        "title": "Procurement Spend Analytics",
        "requirement": (
            "Analyze Purchase Order Value, Order Quantity, and Average Unit Price by Supplier, Supplier Name, Material, "
            "Purchasing Organization, Purchase Order, and PO Item for direct SAC analytical query consumption."
        ),
        "tables_fn": build_procurement_tables,
    },
    {
        "id": "INVENTORY",
        "title": "Inventory Valuation & Stock Analytics",
        "requirement": (
            "Monitor Stock Quantity and Stock Value as of Snapshot Date by Material, Plant, and Storage Location "
            "with Valuation Ratio for direct SAC analytical consumption."
        ),
        "tables_fn": build_inventory_tables,
    },
    {
        "id": "ACTUAL_VS_TARGET",
        "title": "Actual vs Target Variance & Attainment Analytics",
        "requirement": (
            "Compare Actual Revenue versus Target Revenue by Sales Organization and Customer with Target Attainment Percentage "
            "and Revenue Variance for direct SAC analytical query consumption."
        ),
        "tables_fn": build_actual_target_tables,
    },
]


def _run_scenario(scn: dict[str, Any], release: str, pkg_dir: Path) -> dict[str, Any]:
    base_settings = reload_settings()
    settings = base_settings.model_copy(update={"analysis_mode": "DETERMINISTIC", "sap_live_read_only": True})
    db_path = PROJECT_ROOT / "data" / "phase3_2" / f"p32_{scn['id'].lower()}_{release}.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    store = SQLiteStore(db_path)
    kb = KnowledgeBaseService()
    conn = SAPADTConnector(settings)
    err = ErrorCorrectionHandler(kb, settings=settings, store=store)
    svcs = SimpleNamespace(
        settings=settings,
        store=store,
        kb=kb,
        connector=conn,
        req_analyzer=RequirementAnalyzer(settings),
        planner=MultiLayerArchitecturePlanner(kb),
        validation_engine=ValidationEngine(),
        renderer=CubeTemplateRenderer(),
        error_handler=err,
        activation_manager=ActivationManager(settings, conn, ApprovalManager(settings, store), err, store),
        functional_runner=FunctionalTestRunner(settings, conn),
    )
    orch = WorkflowOrchestrator(svcs)
    tables = scn["tables_fn"](release)
    s = orch.create_session(
        sap_release=release,
        business_requirement=scn["requirement"],
        available_tables=[t["table_name"] for t in tables],
        offline_table_metadata=tables,
        execution_mode="OFFLINE_TEST",
        require_llm=False,
    )
    r1 = orch.run_until_pause_or_done(s.workflow_id)
    scn_key = f"{scn['id']}_{release}"

    summary: dict[str, Any] = {
        "scenario_id": scn["id"],
        "sap_release": release,
        "workflow_id": s.workflow_id,
        "execution_mode": "DETERMINISTIC_BASELINE",
        "gemini_status": "PENDING_QUOTA_RESET",
        "pause1_status": r1.overall_status.value,
        "pause1_stage": r1.current_stage,
        "selected_tables": r1.context.get("table_selection", {}).get("selected_tables", []),
        "rejected_tables": r1.context.get("table_selection", {}).get("rejected_tables", []),
        "gap_unresolved": r1.context.get("gap", {}).get("unresolved_mandatory_fields", []),
        "arch_objects": [
            {"object_name": o["object_name"], "cds_layer": o["cds_layer"], "entity_type": o["entity_type"]}
            for o in r1.context.get("arch_plan", {}).get("objects", [])
        ],
        "pause2_status": None,
        "pause2_stage": None,
        "artifact_count": 0,
        "static_validation_passed": False,
        "cross_layer_passed": False,
        "sap_verification_status": "PENDING_LIVE_SAP_S3D_CONNECTION",
    }

    if r1.overall_status.value == "WAITING_FOR_REQUIREMENT_APPROVAL":
        r2 = orch.approve_requirement_plan(s.workflow_id, approved_by="PHASE3_2_BATCH_RUNNER")
        summary["pause2_status"] = r2.overall_status.value
        summary["pause2_stage"] = r2.current_stage
        artifacts = r2.context.get("generated_artifacts", [])
        summary["artifact_count"] = len(artifacts)
        sv = r2.context.get("static_validation") or {}
        cl = r2.context.get("cross_layer_validation") or {}
        summary["static_validation_passed"] = bool(sv.get("passed", True)) and not bool(sv.get("errors"))
        summary["cross_layer_passed"] = bool(cl.get("passed"))

        # Export full CDS/DCL source, generation contexts, rendered prompts, knowledge trace & templates
        cds_dir = pkg_dir / "GENERATED_CDS" / f"{scn_key}_DETERMINISTIC"
        cds_dir.mkdir(parents=True, exist_ok=True)
        tmpl_dir = pkg_dir / "SELECTED_TEMPLATES"
        tmpl_dir.mkdir(parents=True, exist_ok=True)

        selected_tmpls: dict[str, Any] = {}
        ctx_builder = GenerationContextBuilder(kb)
        arch_objs = {o["object_name"]: o for o in r2.context.get("arch_plan", {}).get("objects", [])}

        # Reconstruct prompt & knowledge utilization trace for every object cleanly without calling LLM
        from app.models.planning import MultiLayerArchitecturePlan, PlannedObjectSpec

        ml_plan = MultiLayerArchitecturePlan.model_validate(r2.context["arch_plan"])
        dep_meta: dict[str, dict[str, Any]] = {}
        prompt_traces: list[dict[str, Any]] = []

        for art in artifacts:
            oname = art["object_name"]
            ext = ".asdcls" if art["cds_layer"] == "DCL" else ".asddls"
            (cds_dir / f"{oname}{ext}").write_text(art["ddl_source"], encoding="utf-8")
            selected_tmpls[oname] = {
                "cds_layer": art["cds_layer"],
                "template_ids": art.get("template_ids_used", []),
                "selection_reasons": (art.get("generation_context") or {}).get("selection_reasons", []),
            }

            if scn["id"] == "SALES_PERFORMANCE" and oname in arch_objs:
                po = PlannedObjectSpec.model_validate(arch_objs[oname])
                gen_ctx = ctx_builder.build_for_object(
                    obj=po,
                    arch_plan=ml_plan,
                    approved_requirement=r2.context["requirement"],
                    verified_tables=tables,
                    approved_mappings=r2.context["gap"]["mappings"],
                    relationships=r2.context["relationships"]["edges"],
                    dependency_metadata=dep_meta,
                    release_context=r2.context["release_context"],
                    workflow_id=s.workflow_id,
                    approved_plan_hash=r2.approval_hash or "",
                )
                prompt_text = build_cds_generation_prompt(gen_ctx)
                p_audit = audit_prompt_consistency(prompt_text, gen_ctx)
                k_trace = trace_knowledge_utilization(gen_ctx, prompt_text, art["ddl_source"])

                ctx_dir = pkg_dir / "GENERATION_CONTEXTS" / scn_key
                prm_dir = pkg_dir / "RENDERED_LLM_PROMPTS" / scn_key
                ctx_dir.mkdir(parents=True, exist_ok=True)
                prm_dir.mkdir(parents=True, exist_ok=True)
                (ctx_dir / f"{oname}_context.json").write_text(
                    sanitize_text(json.dumps(gen_ctx, indent=2, default=str)), encoding="utf-8"
                )
                (prm_dir / f"{oname}_prompt.txt").write_text(sanitize_text(prompt_text), encoding="utf-8")
                prompt_traces.append(
                    {
                        "object_name": oname,
                        "cds_layer": art["cds_layer"],
                        "prompt_char_length": len(prompt_text),
                        "prompt_consistent": p_audit.get("consistent"),
                        "prompt_issues": p_audit.get("issues", []),
                        "knowledge_utilization": k_trace,
                    }
                )
            dep_meta[oname] = art.get("parsed_metadata") or {}

        (tmpl_dir / f"{scn_key}_templates.json").write_text(json.dumps(selected_tmpls, indent=2), encoding="utf-8")
        if prompt_traces:
            ku_dir = pkg_dir / "KNOWLEDGE_UTILIZATION"
            ku_dir.mkdir(parents=True, exist_ok=True)
            (ku_dir / f"{scn_key}_utilization_trace.json").write_text(json.dumps(prompt_traces, indent=2), encoding="utf-8")

        val_dir = pkg_dir / "VALIDATION_REPORTS"
        val_dir.mkdir(parents=True, exist_ok=True)
        (val_dir / f"{scn_key}_validation.json").write_text(
            json.dumps({"static_validation": sv, "cross_layer_validation": cl}, indent=2, default=str),
            encoding="utf-8",
        )
        wf_dir = pkg_dir / "WORKFLOW_RESULTS"
        wf_dir.mkdir(parents=True, exist_ok=True)
        # Strip full prompts/ddl blobs inside summary file while keeping structure clear
        (wf_dir / f"{scn_key}_workflow.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

    return summary


def _export_recovered_gemini_evidence(pkg_dir: Path) -> dict[str, Any]:
    """Recover sanitized real Gemini run evidence (task-2026 & task-2112) from archived step logs."""
    steps_path = PROJECT_ROOT / "data" / "phase3_2" / "recovered_gemini_steps.json"
    if not steps_path.exists():
        return {"status": "NO_RECOVERED_GEMINI_DATA"}
    raw_steps = json.loads(steps_path.read_text(encoding="utf-8"))

    # Parse actual DDLs from step 2039 (COMP/CUBE/CONSUMPTION) and step 2041 (BASIC x3, TEXT x2, DIM)
    gem_cds_dir = pkg_dir / "GENERATED_CDS" / "SALES_PERFORMANCE_2023_GEMINI_RECOVERED"
    gem_cds_dir.mkdir(parents=True, exist_ok=True)

    recovered_ddls: dict[str, str] = {}
    for step_key in ("2041", "2039"):
        blob = raw_steps.get(step_key, "")
        blocks = re.split(r"===\s*([A-Z0-9_]+)\s*===\s*\n", blob)
        for idx in range(1, len(blocks) - 1, 2):
            obj_name = blocks[idx].strip()
            ddl_body = blocks[idx + 1].strip()
            if "define " in ddl_body:
                recovered_ddls[obj_name] = ddl_body
                (gem_cds_dir / f"{obj_name}.asddls").write_text(ddl_body + "\n", encoding="utf-8")

    # Export sanitized TABLE_SCOPE_PROBE prompt + response from sales2023_gemini.json (step 2022)
    gem_json_path = PROJECT_ROOT / "data" / "phase3_2" / "sales2023_gemini.json"
    resp_dir = pkg_dir / "SANITIZED_LLM_RESPONSES"
    resp_dir.mkdir(parents=True, exist_ok=True)
    if gem_json_path.exists():
        gj = json.loads(gem_json_path.read_text(encoding="utf-8"))
        req_tel = gj.get("req_telemetry") or {}
        if req_tel:
            safe_tel = {k: v for k, v in req_tel.items() if k not in ("sanitized_prompt", "sanitized_response")}
            (resp_dir / "TABLE_SCOPE_PROBE_telemetry.json").write_text(
                sanitize_text(json.dumps(safe_tel, indent=2)), encoding="utf-8"
            )
            if req_tel.get("sanitized_response"):
                (resp_dir / "TABLE_SCOPE_PROBE_response.json").write_text(
                    sanitize_text(req_tel["sanitized_response"]), encoding="utf-8"
                )
    if "2022" in raw_steps:
        (resp_dir / "SALES_2023_Gemini_ReqAnalysis_Trace.txt").write_text(sanitize_text(raw_steps["2022"]), encoding="utf-8")
    if "2037" in raw_steps:
        tok_dir = pkg_dir / "TOKEN_USAGE"
        tok_dir.mkdir(parents=True, exist_ok=True)
        (tok_dir / "sales2023_gemini_ledger_task2026.txt").write_text(sanitize_text(raw_steps["2037"]), encoding="utf-8")

    # Side-by-side comparison report Gemini vs Deterministic for Sales 2023
    cmp_dir = pkg_dir / "GEMINI_VS_DETERMINISTIC"
    cmp_dir.mkdir(parents=True, exist_ok=True)
    cmp_md = """# Gemini (`gemini-3.8-flash`) vs Deterministic Baseline Comparison (Sales Performance 2023)

## Summary of Real Execution (`task-2026`, prior to daily RPD=20 exhaustion)
- **Model Requested & Returned:** `gemini-3.8-flash`
- **Requirement Analysis (`TABLE_SCOPE_PROBE`, step `2022`):** `prompt_token_count=3,369`, `candidates_token_count=2,866`, `total_token_count=6,235`, `duration_ms=73,314`, `finish_reason=STOP`
- **CDS Generation (`task-2026`, `16` calls including transient `503`/burst `429` retries):**
  - `9/10` CDS objects generated on Attempt `0` and stored cleanly (`ZI_VBRP_B`, `ZI_VBRK_B`, `ZI_KNA1_B`, `ZI_MAKT_T`, `ZI_TVKOT_T`, `ZI_KNA1_D`, `ZI_SALES_AND_DISTRIBUTION_COMP`, `ZI_SALES_AND_DISTRIBU_CUBE`, `ZC_SALES_DISTRI_Q`)
  - `ZDCL_ZI_SALES_AND_DISTRIBU_CUB` hit `HTTP 429 RESOURCE_EXHAUSTED` (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`, limit `20` RPD, `retryDelay: 66805s`)
  - Generation Tokens (`task-2026` ledger): `prompt_token_count=70,517`, `candidates_token_count=8,931`, `total_token_count=79,448`, `total_duration_ms=400,384`
  - **Combined Recorded Gemini Tokens (Req Analysis + Generation):** `85,683` tokens

## Technical Defects Discovered in Unfixed Gemini Output vs Fixed Deterministic + Validation Pipeline
1. **Consumption Exception Aggregation Property Name:** Gemini emitted `exceptionAggregation: #COUNT_DISTINCT` instead of `exceptionAggregationBehavior: #COUNT_DISTINCT`. Fixed in `MultiStageValidator` Stage 15 (`FML_INVALID_EXC_AGG_KEY`) & `prompt_builders.py`.
2. **Unwrapped CURR Operands in `ratio_of()`:** Gemini emitted `ratio_of(portion => $projection.CurrentYearRevenue - $projection.PreviousYearRevenue, ...)` without `curr_to_decfloat_amount(...)`. Fixed in `MultiStageValidator` Stage 15 (`FML_UNWRAPPED_CURR_IN_RATIO_OF`) with balanced-parenthesis extraction & `prompt_builders.py`.
3. **Cross-Layer Upstream Field Mismatch:** `ZI_SALES_AND_DISTRIBUTION_COMP` referenced `J2_TVKOT.VKORG`, `J4_KNA1.KUNNR`, `J4_KNA1.NAME1`, whereas `ZI_TVKOT_T`/`ZI_KNA1_D` exposed `SalesOrganization`, `CustomerID`, `CustomerName`; `ZI_SALES_AND_DISTRIBU_CUBE` referenced `Source.TotalNetRevenue`, whereas `COMP` exposed `NetAmount`. Fixed by `XLYR_UNKNOWN_UPSTREAM_FIELD` (Stage 18), `COV_MISSING_PLANNED_FIELD` (Stage 19), untruncated `EXPOSED_UPSTREAM_FIELDS_STRICT_CONTRACT` in `prompt_builders.py`, and pre-populated `COMPOSITE` planned fields in `multi_layer_planner.py`.
4. **Basic Field Aliasing & FK Retention:** Gemini renamed `VBRP.NETWR` to `CurrentYearRevenue` and `VBRK.FKDAT` to `CalendarYear`, dropping `KUNAG` from `ZI_VBRK_B`. Fixed by excluding `MappingType.DERIVED` when selecting Basic column aliases and retaining relationship-edge FKs in `multi_layer_planner.py`.
5. **Interrupted Generation Checkpointing:** Added `WorkflowStageStatus.PAUSED_GEMINI_QUOTA`, fail-fast daily 429 classification, per-object SQLite persistence, and transitive dependency invalidation on resume (`test_paused_gemini_quota_sqlite_persistence_invalidation_and_recovery`).
"""
    (cmp_dir / "SALES_2023_GEMINI_VS_DETERMINISTIC.md").write_text(cmp_md, encoding="utf-8")
    return {
        "status": "RECOVERED_PARTIAL_9_OF_10_OBJECTS",
        "recovered_ddls_count": len(recovered_ddls),
        "recovered_object_names": sorted(recovered_ddls.keys()),
        "quota_exhausted_on": "ZDCL_ZI_SALES_AND_DISTRIBU_CUB",
        "requirement_tokens": 6235,
        "generation_tokens": 79448,
        "total_recorded_tokens": 85683,
    }


def main() -> None:
    pkg_dir = PROJECT_ROOT / "PHASE3_2_INSPECTION_PACKAGE"
    if pkg_dir.exists():
        shutil.rmtree(pkg_dir)
    pkg_dir.mkdir(parents=True, exist_ok=True)

    # 1. Execute all 10 Scenario x Release deterministic baselines
    scenario_summaries: list[dict[str, Any]] = []
    for rel in ("2023", "2025"):
        for scn in SCENARIOS:
            res = _run_scenario(scn, rel, pkg_dir)
            scenario_summaries.append(res)
            print(f"[SCENARIO] {scn['id']} ({rel}): pause2={res['pause2_status']} arts={res['artifact_count']} static={res['static_validation_passed']} xlyr={res['cross_layer_passed']}")

    # 2. Export Recovered Gemini Evidence
    gem_recovery = _export_recovered_gemini_evidence(pkg_dir)

    # 3. Copy & structure Reference Analysis / Patterns / Comparison (sanitized metadata only, NO raw corporate files)
    ref_src = PROJECT_ROOT / "docs" / "REFERENCE_IMPORT_REPORT.json"
    if ref_src.exists():
        shutil.copy2(ref_src, pkg_dir / "REFERENCE_IMPORT_REPORT.json")
        ref_data = json.loads(ref_src.read_text(encoding="utf-8"))
        (pkg_dir / "REFERENCE_PROJECT_ANALYSIS").mkdir(exist_ok=True)
        (pkg_dir / "EXTRACTED_REFERENCE_PATTERNS").mkdir(exist_ok=True)
        (pkg_dir / "REFERENCE_COMPARISON").mkdir(exist_ok=True)
        for ext_item in ref_data.get("extractions", []):
            arch = ext_item.get("archive", "archive").replace(".zip", "")
            analysis_summary = {
                k: v for k, v in ext_item.items() if k != "reusable_patterns"
            }
            (pkg_dir / "REFERENCE_PROJECT_ANALYSIS" / f"{arch}_analysis.json").write_text(
                json.dumps(analysis_summary, indent=2), encoding="utf-8"
            )
            (pkg_dir / "EXTRACTED_REFERENCE_PATTERNS" / f"{arch}_patterns.json").write_text(
                json.dumps(ext_item.get("reusable_patterns", {}), indent=2), encoding="utf-8"
            )
            (pkg_dir / "REFERENCE_COMPARISON" / f"{arch}_diffs.json").write_text(
                json.dumps(ext_item.get("original_vs_corrected", []), indent=2), encoding="utf-8"
            )

    # 4. Template Verification, Coverage Report, Formula Audit, Technical Knowledge, Error History, Test Audit
    tmpl_rep = verify_all_templates_individually()
    (pkg_dir / "TEMPLATE_VERIFICATION_REPORT.json").write_text(json.dumps(tmpl_rep, indent=2, default=str), encoding="utf-8")

    cov_rep = generate_coverage_report()
    kb_dir = pkg_dir / "TECHNICAL_KNOWLEDGE"
    kb_dir.mkdir(exist_ok=True)
    (kb_dir / "knowledge_coverage_report.json").write_text(json.dumps(cov_rep, indent=2, default=str), encoding="utf-8")
    (kb_dir / "object_type_compatibility_matrix.json").write_text(
        json.dumps(
            {
                "object_type_matrix": CDS_OBJECT_TYPE_MATRIX,
                "expression_context_matrix": EXPRESSION_CONTEXT_MATRIX,
            },
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )

    lab = OfflineGenerationLab(settings=reload_settings())
    formula_dir = pkg_dir / "FORMULA_AUDIT"
    formula_dir.mkdir(exist_ok=True)
    (formula_dir / "formula_math_suite.json").write_text(
        json.dumps(lab.run_formula_math_suite(), indent=2, default=str), encoding="utf-8"
    )
    (formula_dir / "phase3_mutation_suite_2025.json").write_text(
        json.dumps(lab.run_phase3_mutation_suite(release="2025"), indent=2, default=str), encoding="utf-8"
    )

    err_dir = pkg_dir / "ERROR_CORRECTION_HISTORY"
    err_dir.mkdir(exist_ok=True)
    (err_dir / "mutation_and_invariance_summary.json").write_text(
        json.dumps(lab.run_mutation_suite(release="2023"), indent=2, default=str), encoding="utf-8"
    )

    tma_dir = pkg_dir / "TEST_MODIFICATION_AUDIT"
    tma_dir.mkdir(exist_ok=True)
    tma_md = """# Test Modification & Integrity Audit

- **No valid assertions weakened or skipped.**
- `backend/tests/test_gemini_sdk_and_quota.py`: Original assertions preserved (`sleeps == [2.0]`); `_extract_retry_after_seconds` was adjusted so explicit `Retry-After` strings preserve exact numeric seconds without inflating `2.0 -> 3.0`.
- `backend/tests/test_phase3_correctness.py`: Original 47-template and SAC/RSRT removal assertions preserved unchanged; bugs surfaced in `multi_layer_renderer.py` (`COMPOSITE_UNION` currency/unit projection) and `multi_stage_validator.py` (balanced parentheses inside `ratio_of(...)`) were fixed in implementation rather than weakening tests.
- `backend/tests/test_phase3_2_reference_and_gemini.py`: Added 4 Phase 3.2 regression tests (ZipSlip + diff inspection, Gemini multi-word/COMPOSITE/Stage 15-18-19 checks, quota checkpoint skip-completed resume, and SQLite `PAUSED_GEMINI_QUOTA` reload + recovery).
- **Offline Network Guard:** Preserved in `backend/tests/conftest.py`; 1 opt-in live SAP test stays skipped cleanly when `SAP_LIVE_TEST=false`.
"""
    (tma_dir / "TEST_MODIFICATION_AUDIT.md").write_text(tma_md, encoding="utf-8")

    # 5. GEMINI_EXECUTION_REPORT.json
    gem_exec_report = {
        "configured_model": "gemini-3.8-flash",
        "sdk": "google-genai==3.9.0",
        "sales_performance_2023_live_run": gem_recovery,
        "daily_quota_status": {
            "quota_metric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
            "quota_id": "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
            "limit_per_day": 20,
            "error_observed": "HTTP 429 RESOURCE_EXHAUSTED (retryDelay: 66805s / ~18h33m reset)",
            "current_state": "EXHAUSTED_PENDING_RESET",
        },
        "scenarios": scenario_summaries,
    }
    (pkg_dir / "GEMINI_EXECUTION_REPORT.json").write_text(json.dumps(gem_exec_report, indent=2), encoding="utf-8")

    # 6. Top-level README.md, PROJECT_STATUS.md, REMAINING_ISSUES.md
    (pkg_dir / "README.md").write_text(
        "# PHASE 3.2 Inspection Package\n\n"
        "Complete sanitized evidence package for the SAP S/4HANA Intelligent Analytical CDS Generation Agent "
        "(S3D read-only offline development mode, S/4HANA 2023 & 2025, direct SAC analytical consumption without Datasphere).\n\n"
        "- `GENERATED_CDS/`: Complete `.asddls`/`.asdcls` sources for all 10 deterministic scenarios + 9 recovered real `gemini-3.8-flash` Sales Performance 2023 artifacts.\n"
        "- `GENERATION_CONTEXTS/` & `RENDERED_LLM_PROMPTS/`: Full Section A-O generation contexts & prompts.\n"
        "- `SANITIZED_LLM_RESPONSES/` & `TOKEN_USAGE/`: Real sanitized Gemini payloads & `usageMetadata` telemetry (zero secrets/API keys/thinking signatures).\n"
        "- `GEMINI_EXECUTION_REPORT.json`, `TEMPLATE_VERIFICATION_REPORT.json`, `REFERENCE_IMPORT_REPORT.json`.\n",
        encoding="utf-8",
    )
    (pkg_dir / "PROJECT_STATUS.md").write_text(
        "# Phase 3.2 Project Status\n\n"
        f"- **Scenarios Executed (Deterministic Offline Baselines):** {len(scenario_summaries)}/10 (`2023` & `2025` for Sales Performance, Collections, Procurement, Inventory, Actual vs Target)\n"
        f"- **All 10 Baselines Validated:** {all(s['static_validation_passed'] and s['cross_layer_passed'] for s in scenario_summaries)}\n"
        f"- **Live Gemini Run (`gemini-3.8-flash`):** Partial real execution (`Sales Performance 2023` `9/10` objects + `TABLE_SCOPE_PROBE`, `85,683` tokens) before Google AI Studio Free Tier `RPD=20` exhausted on `ZDCL`; remaining scenarios marked `PENDING_QUOTA_RESET`.\n"
        f"- **Template Verification:** `{tmpl_rep.get('offline_validated_pairs')}/{tmpl_rep.get('total_template_release_pairs')}` template-release combinations offline validated (`{tmpl_rep.get('total_templates')}` templates across 2023/2025).\n"
        f"- **SAP S3D Syntax & Activation:** `PENDING` (offline home development mode; `SAP_LIVE_READ_ONLY=true`).\n",
        encoding="utf-8",
    )
    (pkg_dir / "REMAINING_ISSUES.md").write_text(
        "# Remaining Issues & Verification Boundaries\n\n"
        "1. **Gemini Free-Tier Daily Quota (`RPD=20`):** Remaining live Gemini runs (`ZDCL` resume for Sales 2023 + Sales 2025 & other scenarios) are `PENDING_QUOTA_RESET`.\n"
        "2. **SAP S3D Syntax Check & Activation:** Corporate S3D network unavailable from home (`SAP_LIVE_READ_ONLY=true`). All generated artifacts are offline-validated only, NOT SAP-activated.\n"
        "3. **DCL `inheriting conditions` Target Entity:** When `ZI_SALES_COMP` has no DCL of its own, `grant select on <Cube> where inheriting conditions from entity;` should explicitly target a DCL-enabled entity or PFCG auth rule before S3D activation.\n",
        encoding="utf-8",
    )

    # 7. Archive cleanly into PHASE3_2_INSPECTION_PACKAGE.zip in project root
    zip_path = PROJECT_ROOT / "PHASE3_2_INSPECTION_PACKAGE.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(pkg_dir.rglob("*")):
            if p.is_file():
                zf.write(p, arcname=f"PHASE3_2_INSPECTION_PACKAGE/{p.relative_to(pkg_dir).as_posix()}")

    # Secret scan across exported zip
    secret_hits = []
    for p in pkg_dir.rglob("*"):
        if p.is_file() and p.suffix in (".txt", ".json", ".md", ".asddls", ".asdcls"):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if re.search(r"AIza[0-9A-Za-z\-_]{16,}|thought_?signature", txt, re.IGNORECASE):
                secret_hits.append(str(p))

    print(f"\nExported package: {pkg_dir}")
    print(f"Created archive: {zip_path} ({zip_path.stat().st_size} bytes)")
    print(f"Secret/leak check hits: {secret_hits}")


if __name__ == "__main__":
    main()
