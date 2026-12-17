"""Phase 3.4 Analytical Correctness, Grain, Historical AR, Targeted Correction & Gemini Continuation Tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.activation.error_handler import ErrorCorrectionHandler
from app.analysis.business_rules import BusinessRuleExtractor
from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.config.settings import Settings
from app.connectors.gemini_client import (
    GeminiQuotaExceededError,
    QuotaAwareGeminiClient,
    _is_retryable_rate_or_transient,
)
from app.extraction.ddl_parser import DDLParser
from app.generators.context_builder import GenerationContextBuilder
from app.generators.multi_layer_renderer import MultiLayerDeterministicRenderer
from app.generators.prompt_builders import build_cds_correction_prompt, build_cds_generation_prompt
from app.knowledge.formulas_registry import get_formula_documentation_audit
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.contracts import ActualCDSOutputSchema
from app.models.planning import (
    MultiLayerArchitecturePlan,
    PlannedDimension,
    PlannedMeasure,
    PlannedObjectSpec,
    PlannedParameter,
)
from app.models.table import TableFieldMetadata, TableMetadataRecord
from app.planning.architecture_planner import ArchitecturePlanner
from app.storage.sqlite_store import SQLiteStore
from app.validators import ValidationEngine
from app.validators.lineage_and_contract_validator import validate_contract_and_lineage
from app.validators.multi_stage_validator import MultiStageValidator
from app.workflow.models import WorkflowStageStatus
from app.workflow.orchestrator import WorkflowOrchestrator


def _f(
    name: str,
    dt: str,
    *,
    key: bool = False,
    curr: str | None = None,
    unit: str | None = None,
    fk_tbl: str | None = None,
    fk_fld: str | None = None,
    lang: bool = False,
    desc: str = "",
) -> TableFieldMetadata:
    return TableFieldMetadata(
        field_name=name,
        description=desc or name,
        is_key=key,
        is_language=lang,
        is_foreign_key=bool(fk_tbl),
        foreign_key_table=fk_tbl,
        foreign_key_field=fk_fld,
        check_table=fk_tbl,
        abap_data_type=dt,
        currency_ref_field=curr,
        quantity_ref_field=unit,
    )


def _tbl(name: str, desc: str, fields: list[TableFieldMetadata]) -> dict:
    return TableMetadataRecord(
        table_name=name,
        description=desc,
        category="TRANSP",
        retrieval_status="VERIFIED",
        primary_keys=[x.field_name for x in fields if x.is_key],
        foreign_keys=[
            {"source_field": x.field_name, "target_table": x.foreign_key_table, "target_field": x.foreign_key_field or x.field_name}
            for x in fields if x.foreign_key_table
        ],
        check_tables=[x.foreign_key_table for x in fields if x.foreign_key_table],
        fields=fields,
        sap_release="2023",
    ).model_dump()


def _make_orch(tmp_path: Path, *, name: str = "p34.db", mode: str = "DETERMINISTIC", max_reqs: int = 12) -> WorkflowOrchestrator:
    db_path = tmp_path / name
    store = SQLiteStore(str(db_path))
    settings = Settings(
        _env_file=None,
        sqlite_db_path=str(db_path),
        analysis_mode=mode,
        sap_live_read_only=True,
        gemini_api_key="AIzaDummyOfflineTestKeyForMock123456" if mode == "AUTO" else "",
        gemini_model="gemini-3.8-flash",
        gemini_max_requests_per_workflow=max_reqs,
    )
    kb = KnowledgeBaseService()
    svcs = SimpleNamespace(
        settings=settings,
        store=store,
        kb=kb,
        connector=SimpleNamespace(test_connection=lambda: {"connected": False}),
        req_analyzer=RequirementAnalyzer(settings),
        planner=ArchitecturePlanner(kb),
        validation_engine=ValidationEngine(),
        renderer=MultiLayerDeterministicRenderer,
        error_handler=ErrorCorrectionHandler(kb, store=store, settings=settings),
    )
    return WorkflowOrchestrator(svcs)


def test_sales_cancellation_inner_join_and_numerical_proof(tmp_path: Path) -> None:
    """Reject LEFT OUTER JOIN neutralizing VBRK.FKSTO exclusion, verify INNER JOIN in pipeline, and prove cancelled items excluded numerically."""
    vbrk_ddl = (
        "@EndUserText.label: 'Billing Header'\n@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #BASIC\n"
        "define view entity ZI_VBRK_B as select from vbrk\n"
        "{\n  key vbeln as VBELN,\n  fkdat as BillingDate,\n  vkorg as SalesOrganization,\n  kunag as KUNAG,\n  fksto as Fksto\n}\n"
        "where fksto <> 'X'\n"
    )
    vbrp_ddl = (
        "@EndUserText.label: 'Billing Item'\n@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #BASIC\n"
        "define view entity ZI_VBRP_B as select from vbrp\n"
        "{\n  key vbeln as BillingDocument,\n  key posnr as BillingDocumentItem,\n"
        "  @Semantics.currencyCode: true\n  waerk as WAERK,\n"
        "  @Semantics.unitOfMeasure: true\n  vrkme as VRKME,\n"
        "  @Semantics.amount.currencyCode: 'WAERK'\n  netwr as TotalNetRevenue,\n"
        "  @Semantics.quantity.unitOfMeasure: 'VRKME'\n  fkimg as TotalBilledQuantity\n}\n"
    )
    bad_comp_ddl = (
        "@EndUserText.label: 'Bad Left Join Composite'\n@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #COMPOSITE\n"
        "define view entity ZI_SALES_COMP as select from ZI_VBRP_B as Source\n"
        "  left outer join ZI_VBRK_B as J1_VBRK on Source.BillingDocument = J1_VBRK.VBELN\n"
        "{\n  key Source.BillingDocument,\n  key Source.BillingDocumentItem,\n  J1_VBRK.BillingDate,\n  J1_VBRK.SalesOrganization,\n"
        "  @Semantics.currencyCode: true\n  Source.WAERK,\n  @Semantics.unitOfMeasure: true\n  Source.VRKME,\n"
        "  @Semantics.quantity.unitOfMeasure: 'VRKME'\n  Source.TotalBilledQuantity,\n"
        "  @Semantics.amount.currencyCode: 'WAERK'\n  Source.TotalNetRevenue\n}\n"
    )
    up_vbrk = DDLParser.extract_output_schema(vbrk_ddl, cds_layer="BASIC")
    up_vbrp = DDLParser.extract_output_schema(vbrp_ddl, cds_layer="BASIC")
    bad_comp = DDLParser.extract_output_schema(bad_comp_ddl, cds_layer="COMPOSITE", upstream_schemas={"ZI_VBRK_B": up_vbrk, "ZI_VBRP_B": up_vbrp})
    issues = validate_contract_and_lineage(bad_comp, upstream_schemas={"ZI_VBRK_B": up_vbrk, "ZI_VBRP_B": up_vbrp})
    assert any(i["rule_id"] == "XLYR_FILTER_NEUTRALIZED_BY_OUTER_JOIN" for i in issues)

    from app.models.contracts import RuleImplementationSpec
    cov = BusinessRuleExtractor.evaluate_rule_coverage(
        [
            RuleImplementationSpec(
                rule_id="RULE_CANCEL_VBRK",
                business_meaning="Exclude cancelled billing documents",
                rule_category="CANCELLATION",
                required_source_fields=["FKSTO"],
                applicable_cds_layer="BASIC",
                expected_expression_pattern="FKSTO <> 'X'",
            )
        ],
        {"ZI_VBRK_B": up_vbrk, "ZI_VBRP_B": up_vbrp, "ZI_SALES_COMP": bad_comp},
    )
    assert cov["passed"] is False and "neutralized" in cov["missing_rules"][0]["evidence"].lower()

    # Fixed Composite with INNER JOIN passes both lineage validator and rule coverage
    good_comp_ddl = bad_comp_ddl.replace("left outer join ZI_VBRK_B", "inner join ZI_VBRK_B")
    good_comp = DDLParser.extract_output_schema(good_comp_ddl, cds_layer="COMPOSITE", upstream_schemas={"ZI_VBRK_B": up_vbrk, "ZI_VBRP_B": up_vbrp})
    assert not any(i["rule_id"] == "XLYR_FILTER_NEUTRALIZED_BY_OUTER_JOIN" for i in validate_contract_and_lineage(good_comp, upstream_schemas={"ZI_VBRK_B": up_vbrk, "ZI_VBRP_B": up_vbrp}))
    assert BusinessRuleExtractor.evaluate_rule_coverage(
        [
            RuleImplementationSpec(
                rule_id="RULE_CANCEL_VBRK",
                business_meaning="Exclude cancelled billing documents",
                rule_category="CANCELLATION",
                required_source_fields=["FKSTO"],
                applicable_cds_layer="BASIC",
                expected_expression_pattern="FKSTO <> 'X'",
            )
        ],
        {"ZI_VBRK_B": up_vbrk, "ZI_VBRP_B": up_vbrp, "ZI_SALES_COMP": good_comp},
    )["passed"] is True

    # Deterministic pipeline produces INNER JOIN ZI_VBRK_B cleanly
    orch = _make_orch(tmp_path)
    tables = [
        _tbl("VBRP", "Billing Item", [
            _f("VBELN", "CHAR", key=True, fk_tbl="VBRK", fk_fld="VBELN", desc="Billing Document"),
            _f("POSNR", "NUMC", key=True, desc="Billing Document Item"),
            _f("NETWR", "CURR", curr="WAERK", desc="Net Revenue Amount"),
            _f("FKIMG", "QUAN", unit="VRKME", desc="Billed Quantity"),
            _f("WAERK", "CUKY", desc="Transaction Currency"),
            _f("VRKME", "UNIT", desc="Sales Unit"),
        ]),
        _tbl("VBRK", "Billing Header", [
            _f("VBELN", "CHAR", key=True, desc="Billing Document"),
            _f("FKDAT", "DATS", desc="Billing Document Date"),
            _f("VKORG", "CHAR", desc="Sales Organization"),
            _f("KUNAG", "CHAR", desc="Customer"),
            _f("FKSTO", "CHAR", desc="Billing Document Cancelled"),
        ]),
    ]
    s = orch.create_session(
        sap_release="2023",
        business_requirement="Analyze NetRevenue and BilledQuantity excluding cancelled billing documents by Customer and SalesOrganization.",
        available_tables=["VBRP", "VBRK"],
        offline_table_metadata=tables,
        authorization_policy={"pfcg_object": "V_VBRK_VKO", "auth_field": "VKORG", "pfcg_field": "SalesOrganization"},
    )
    r1 = orch.run_until_pause_or_done(s.workflow_id)
    assert r1.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL, f"Unexpected stop: {[(k, v.status.value, v.blocking_errors) for k, v in r1.stages.items() if v.blocking_errors]}"
    r2 = orch.approve_requirement_plan(s.workflow_id)
    assert r2.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL
    comp_art = next(a for a in r2.context["generated_artifacts"] if a["cds_layer"] == "COMPOSITE")
    assert "inner join zi_vbrk_b" in comp_art["ddl_source"].lower()

    # Synthetic numerical dataset proving LEFT OUTER JOIN leaks cancelled items vs INNER JOIN excludes them
    vbrk_rows = {
        "900001": {"VBELN": "900001", "FKDAT": "20240501", "KUNAG": "C1", "FKSTO": ""},
        "900002": {"VBELN": "900002", "FKDAT": "20240502", "KUNAG": "C2", "FKSTO": "X"},  # Cancelled!
        "900003": {"VBELN": "900003", "FKDAT": "20230601", "KUNAG": "C1", "FKSTO": ""},
    }
    vbrp_rows = [
        {"VBELN": "900001", "POSNR": "000010", "NETWR": 1000.0, "FKIMG": 10.0},
        {"VBELN": "900002", "POSNR": "000010", "NETWR": 500.0, "FKIMG": 5.0},
        {"VBELN": "900003", "POSNR": "000010", "NETWR": 800.0, "FKIMG": 8.0},
    ]
    filtered_vbrk = {k: v for k, v in vbrk_rows.items() if v["FKSTO"] != "X"}
    left_join_rev = sum(r["NETWR"] for r in vbrp_rows)
    inner_rows = [{**r, **filtered_vbrk[r["VBELN"]]} for r in vbrp_rows if r["VBELN"] in filtered_vbrk]
    total_rev = sum(r["NETWR"] for r in inner_rows)
    total_qty = sum(r["FKIMG"] for r in inner_rows)
    curr_yr_rev = sum(r["NETWR"] for r in inner_rows if r["FKDAT"].startswith("2024"))
    prev_yr_rev = sum(r["NETWR"] for r in inner_rows if r["FKDAT"].startswith("2023"))
    distinct_docs = len({r["VBELN"] for r in inner_rows})
    avg_inv = total_rev / distinct_docs
    asp = total_rev / total_qty
    yoy_pct = ((curr_yr_rev - prev_yr_rev) / prev_yr_rev) * 100.0
    assert left_join_rev == 2300.0  # Buggy outer join retains 500 cancelled!
    assert (total_rev, total_qty, curr_yr_rev, prev_yr_rev, distinct_docs) == (1800.0, 18.0, 1000.0, 800.0, 2)
    assert avg_inv == 900.0 and asp == 100.0 and yoy_pct == 25.0


def test_inventory_grain_t001w_dcl_bwtar_and_ratio_blocking(tmp_path: Path) -> None:
    """Enforce verified T001W mapping for Plant DCL, expose BWTAR split valuation, block blank-Plant DCL & cross-grain UNION ratios."""
    # 1. Omitting T001W under Plant DCL blocks planning cleanly
    orch_blk = _make_orch(tmp_path, name="inv_blk.db")
    mard_t = _tbl("MARD", "Storage Location Stock", [
        _f("MATNR", "CHAR", key=True, desc="Material Number"),
        _f("WERKS", "CHAR", key=True, desc="Plant"),
        _f("LGORT", "CHAR", key=True, desc="Storage Location"),
        _f("LABST", "QUAN", unit="MEINS", desc="Current Stock Quantity"),
        _f("MEINS", "UNIT", desc="Base Unit of Measure"),
    ])
    mbew_t = _tbl("MBEW", "Material Valuation", [
        _f("MATNR", "CHAR", key=True, desc="Material Number"),
        _f("BWKEY", "CHAR", key=True, desc="Valuation Area"),
        _f("BWTAR", "CHAR", key=True, desc="Valuation Type"),
        _f("LBKUM", "QUAN", unit="MEINS", desc="Valuated Stock Quantity"),
        _f("SALK3", "CURR", curr="WAERS", desc="Stock Value"),
        _f("WAERS", "CUKY", desc="Currency Key"),
        _f("MEINS", "UNIT", desc="Base Unit of Measure"),
    ])
    t001w_t = _tbl("T001W", "Plants & Branches", [
        _f("WERKS", "CHAR", key=True, desc="Plant"),
        _f("BWKEY", "CHAR", desc="Valuation Area"),
        _f("NAME1", "CHAR", desc="Plant Name"),
    ])

    s_blk = orch_blk.create_session(
        sap_release="2023",
        business_requirement="Monitor CurrentStockQuantity and StockValue by Material, Plant, ValuationArea, StorageLocation.",
        available_tables=["MARD", "MBEW"],
        offline_table_metadata=[mard_t, mbew_t],
        authorization_policy={"pfcg_object": "M_MSEG_WWA", "auth_field": "WERKS", "pfcg_field": "Plant"},
    )
    r_blk = orch_blk.run_until_pause_or_done(s_blk.workflow_id)
    assert r_blk.overall_status == WorkflowStageStatus.BLOCKED
    assert "GRAIN_DCL_AUTH_MISMATCH" in " ".join(r_blk.stages["architecture_planning"].blocking_errors)

    # 2. Validator catches blank-Plant UNION branch under Plant DCL & incompatible MARD/MBEW cross-grain ratio
    bad_union = (
        "@EndUserText.label: 'Bad Union'\n@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #COMPOSITE\n"
        "define view entity ZI_INV_COMP as select from ZI_MARD_B as Source1\n"
        "{\n  key Source1.Material as Material,\n  key Source1.Plant as Plant,\n  key Source1.StorageLocation as StorageLocation,\n"
        "  @Semantics.quantity.unitOfMeasure: 'MEINS'\n  Source1.CurrentStockQuantity as CurrentStockQuantity,\n"
        "  @Semantics.unitOfMeasure: true\n  Source1.MEINS as MEINS,\n"
        "  @Semantics.currencyCode: true\n  cast( '' as abap.cuky ) as WAERS,\n"
        "  @Semantics.amount.currencyCode: 'WAERS'\n  cast( 0 as abap.curr(15,2) ) as StockValue\n}\n"
        "union all\n"
        "  select from ZI_MBEW_B as Source2\n"
        "{\n  key Source2.MATNR as Material,\n  key cast( '' as abap.char(40) ) as Plant,\n  key cast( '' as abap.char(40) ) as StorageLocation,\n"
        "  @Semantics.quantity.unitOfMeasure: 'MEINS'\n  cast( 0 as abap.quan(13,3) ) as CurrentStockQuantity,\n"
        "  @Semantics.unitOfMeasure: true\n  cast( '' as abap.unit ) as MEINS,\n"
        "  @Semantics.currencyCode: true\n  Source2.WAERS as WAERS,\n"
        "  @Semantics.amount.currencyCode: 'WAERS'\n  Source2.StockValue as StockValue\n}\n"
    )
    bad_cube = (
        "@EndUserText.label: 'Bad Inv Cube'\n@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #COMPOSITE\n@Analytics.dataCategory: #CUBE\n"
        "define view entity ZI_INV_CUBE as select from ZI_INV_COMP as Source\n"
        "{\n  key Source.Material, key Source.Plant, key Source.StorageLocation,\n  Source.WAERS, Source.MEINS, Source.CurrentStockQuantity, Source.StockValue\n}\n"
    )
    bad_dcl = "@MappingRole: true\ndefine role ZDCL_INV {\n  grant select on ZI_INV_CUBE where (Plant) = aspect pfcg_auth( M_MSEG_WWA, WERKS, actvt = '03' );\n}\n"
    bad_q = (
        "@AccessControl.authorizationCheck: #NOT_ALLOWED\n@VDM.viewType: #CONSUMPTION\n"
        "define transient view entity ZC_INV_Q provider contract analytical_query as projection on ZI_INV_CUBE\n"
        "{\n  Material, Plant, StorageLocation, WAERS, MEINS,\n"
        "  virtual CalcPriceUnit : dd_cds_calculated_unit,\n  CurrentStockQuantity, StockValue,\n"
        "  @Aggregation.default: #FORMULA\n  @Semantics.quantity.unitOfMeasure: 'CalcPriceUnit'\n"
        "  ratio_of( portion => curr_to_decfloat_amount( StockValue ), total => CurrentStockQuantity ) as ValuationRatio\n}\n"
    )
    u_s = DDLParser.extract_output_schema(bad_union, cds_layer="COMPOSITE")
    c_s = DDLParser.extract_output_schema(bad_cube, cds_layer="CUBE", upstream_schemas={"ZI_INV_COMP": u_s})
    d_s = DDLParser.extract_output_schema(bad_dcl, cds_layer="DCL")
    q_s = DDLParser.extract_output_schema(bad_q, cds_layer="CONSUMPTION", upstream_schemas={"ZI_INV_CUBE": c_s})
    assert any(i["rule_id"] == "DCL_UNION_BRANCH_BLANK_AUTH_FIELD" for i in validate_contract_and_lineage(d_s, upstream_schemas={"ZI_INV_CUBE": c_s, "ZI_INV_COMP": u_s}))
    assert any(i["rule_id"] == "GRAIN_INCOMPATIBLE_RATIO_ACROSS_UNION" for i in validate_contract_and_lineage(q_s, upstream_schemas={"ZI_INV_CUBE": c_s, "ZI_INV_COMP": u_s}))

    # 3. Positive end-to-end with MARD + MBEW (BWTAR + LBKUM) + T001W passes cleanly without losing values under Plant DCL
    orch_ok = _make_orch(tmp_path, name="inv_ok.db")
    s_ok = orch_ok.create_session(
        sap_release="2023",
        business_requirement="Monitor CurrentStockQuantity, StockValue, and ValuationRatio by Material, Plant, ValuationArea, StorageLocation.",
        available_tables=["MARD", "MBEW", "T001W"],
        offline_table_metadata=[mard_t, mbew_t, t001w_t],
        authorization_policy={"pfcg_object": "M_MSEG_WWA", "auth_field": "WERKS", "pfcg_field": "Plant"},
    )
    r1 = orch_ok.run_until_pause_or_done(s_ok.workflow_id)
    assert r1.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL
    r2 = orch_ok.approve_requirement_plan(s_ok.workflow_id)
    assert r2.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL
    arts = {a["object_name"]: a for a in r2.context["generated_artifacts"]}
    assert "BWTAR" in arts["ZI_MBEW_B"]["ddl_source"]
    comp_ddl = next(a["ddl_source"] for a in arts.values() if a["cds_layer"] == "COMPOSITE")
    assert "ZI_T001W_B" in comp_ddl
    q_ddl = next(a["ddl_source"] for a in arts.values() if a["cds_layer"] == "CONSUMPTION")
    assert "ValuatedStockQuantity" in q_ddl

    # Synthetic multi-plant / multi-storage / split-valuation numerical authorization check:
    t001w_map = {"BW1": "P100", "BW2": "P200"}
    mbew_rows = [
        {"MATNR": "M1", "BWKEY": "BW1", "BWTAR": "VAL_A", "LBKUM": 10.0, "SALK3": 500.0},
        {"MATNR": "M1", "BWKEY": "BW1", "BWTAR": "VAL_B", "LBKUM": 20.0, "SALK3": 1000.0},
        {"MATNR": "M1", "BWKEY": "BW2", "BWTAR": "", "LBKUM": 5.0, "SALK3": 250.0},
    ]
    enriched_mbew = [{**r, "WERKS": t001w_map[r["BWKEY"]]} for r in mbew_rows]
    # Authorizing Plant=P100 retains exact P100 valuation rows (1500.0), whereas blank Plant would drop 100% -> 0.0!
    auth_p100_val = sum(r["SALK3"] for r in enriched_mbew if r["WERKS"] == "P100")
    auth_p100_qty = sum(r["LBKUM"] for r in enriched_mbew if r["WERKS"] == "P100")
    assert auth_p100_val == 1500.0 and (auth_p100_val / auth_p100_qty) == 50.0


def test_collections_historical_vs_current_aging_bucket_and_grain(tmp_path: Path) -> None:
    """Enforce BSAD/AUGDT for historical AR, block categorical AgingBucket on #COLUMNS, check SUM on DaysOverdue, and include GJAHR/BUZEI."""
    # 1. Historical request over BSID-only must BLOCK
    orch_blk = _make_orch(tmp_path, name="col_blk.db")
    bsid_full = _tbl(
        "BSID",
        "Customer Open Items",
        [
            _f("BUKRS", "CHAR", key=True, desc="Company Code"),
            _f("GJAHR", "NUMC", key=True, desc="Fiscal Year"),
            _f("BELNR", "CHAR", key=True, desc="Accounting Document Number"),
            _f("BUZEI", "NUMC", key=True, desc="Accounting Document Item"),
            _f("KUNNR", "CHAR", desc="Customer"),
            _f("BUDAT", "DATS", desc="Posting Date"),
            _f("NETDT", "DATS", desc="Net Due Date"),
            _f("DMBTR", "CURR", curr="WAERS", desc="Open Amount"),
            _f("WAERS", "CUKY", desc="Currency Key"),
        ],
    )
    s_hist_blk = orch_blk.create_session(
        sap_release="2023",
        business_requirement="Historical open items and historical outstanding balance as of key date by CompanyCode, Customer, FiscalYear.",
        available_tables=["BSID"],
        offline_table_metadata=[bsid_full],
        authorization_policy={"pfcg_object": "F_BKPF_BUK", "auth_field": "BUKRS", "pfcg_field": "CompanyCode"},
    )
    r_blk = orch_blk.run_until_pause_or_done(s_hist_blk.workflow_id)
    assert r_blk.overall_status == WorkflowStageStatus.BLOCKED
    assert "COLLECTIONS_HISTORICAL_SOURCE_UNAVAILABLE" in " ".join(r_blk.stages["architecture_planning"].blocking_errors)

    # 2. AgingBucket as dimension (#ROWS) + DaysOverdue (#NONE, never #SUM) in current open-item aging
    orch_ok = _make_orch(tmp_path, name="col_ok.db")
    s_cur = orch_ok.create_session(
        sap_release="2025",
        business_requirement="Current open items OpenAmount, DaysOverdue, and AgingBucket as of key date by CompanyCode, FiscalYear, and Customer.",
        available_tables=["BSID"],
        offline_table_metadata=[bsid_full],
        authorization_policy={"pfcg_object": "F_BKPF_BUK", "auth_field": "BUKRS", "pfcg_field": "CompanyCode"},
    )
    r1_cur = orch_ok.run_until_pause_or_done(s_cur.workflow_id)
    assert r1_cur.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL, f"Unexpected stop: {[(k, v.status.value, v.blocking_errors) for k, v in r1_cur.stages.items() if v.blocking_errors]}"
    r_cur = orch_ok.approve_requirement_plan(s_cur.workflow_id)
    assert r_cur.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL
    q_art = next(a for a in r_cur.context["generated_artifacts"] if a["cds_layer"] == "CONSUMPTION")
    q_ddl = q_art["ddl_source"]
    assert "@AnalyticsDetails.query.axis: #ROWS\n  AgingBucket" in q_ddl
    assert "@Aggregation.default: #NONE" in q_ddl
    assert "gjahr" in q_ddl.lower() or "fiscalyear" in q_ddl.lower()
    assert "buzei" in q_ddl.lower() or "accountingdocumentitem" in q_ddl.lower()

    # Validate bad mutation placing AgingBucket on #COLUMNS & SUM on DaysOverdue is rejected
    bad_q = q_ddl.replace("@AnalyticsDetails.query.axis: #ROWS\n  AgingBucket", "@AnalyticsDetails.query.axis: #COLUMNS\n  AgingBucket")
    bad_q = bad_q.replace("@Aggregation.default: #NONE\n  @AnalyticsDetails.query.axis: #COLUMNS\n  DaysOverdue", "@Aggregation.default: #SUM\n  @AnalyticsDetails.query.axis: #COLUMNS\n  DaysOverdue")
    msv = MultiStageValidator(KnowledgeBaseService())
    from app.models.planning import GeneratedObjectArtifact
    rep_bad = msv.validate_artifact_20_stages(GeneratedObjectArtifact(object_name="ZC_BAD_COL_Q", object_type="CONSUMPTION_QUERY", cds_layer="CONSUMPTION", ddl_source=bad_q, source_hash="x"))
    assert not rep_bad.passed and any(i.rule_id == "ANLY_CATEGORICAL_ON_COLUMNS_AXIS" for i in rep_bad.issues)
    assert any(i["rule_id"] == "AGG_SUM_ON_NON_ADDITIVE_DAYS" for i in validate_contract_and_lineage(DDLParser.extract_output_schema(bad_q, cds_layer="CONSUMPTION")))

    # 3. Historical source (BSAD with AUGDT clearing date) passes with explicit AUGDT snapshot logic + numerical proof
    bsad_hist = _tbl(
        "BSAD",
        "Customer Cleared Items Historical",
        [
            _f("BUKRS", "CHAR", key=True, desc="Company Code"),
            _f("GJAHR", "NUMC", key=True, desc="Fiscal Year"),
            _f("BELNR", "CHAR", key=True, desc="Accounting Document Number"),
            _f("BUZEI", "NUMC", key=True, desc="Accounting Document Item"),
            _f("KUNNR", "CHAR", desc="Customer"),
            _f("BUDAT", "DATS", desc="Posting Date"),
            _f("AUGDT", "DATS", desc="Clearing Date"),
            _f("NETDT", "DATS", desc="Net Due Date"),
            _f("DMBTR", "CURR", curr="WAERS", desc="Open Amount"),
            _f("WAERS", "CUKY", desc="Currency Key"),
        ],
    )
    orch_h = _make_orch(tmp_path, name="col_hist.db")
    s_h = orch_h.create_session(
        sap_release="2025",
        business_requirement="Historical open items OpenAmount and AgingBucket as of key date by CompanyCode, FiscalYear, and Customer.",
        available_tables=["BSAD"],
        offline_table_metadata=[bsad_hist],
        authorization_policy={"pfcg_object": "F_BKPF_BUK", "auth_field": "BUKRS", "pfcg_field": "CompanyCode"},
    )
    orch_h.run_until_pause_or_done(s_h.workflow_id)
    r_h = orch_h.approve_requirement_plan(s_h.workflow_id)
    assert r_h.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL
    b_h = next(a["ddl_source"] for a in r_h.context["generated_artifacts"] if a["cds_layer"] == "BASIC")
    assert "AUGDT > $parameters.P_KeyDate" in b_h

    # Numerical historical test: invoice cleared 2024-03-15 is OPEN as of 2024-02-28, CLOSED as of 2024-04-01
    hist_docs = [{"BELNR": "1900001", "BUDAT": "20240110", "AUGDT": "20240315", "DMBTR": 2500.0}]
    assert sum(d["DMBTR"] for d in hist_docs if d["BUDAT"] <= "20240228" and (not d["AUGDT"] or d["AUGDT"] > "20240228")) == 2500.0
    assert sum(d["DMBTR"] for d in hist_docs if d["BUDAT"] <= "20240401" and (not d["AUGDT"] or d["AUGDT"] > "20240401")) == 0.0


def test_formula_documentation_audit_currency_target_and_projection() -> None:
    """Verify formula audit metadata & rejection of @Semantics.amount.currencyCode pointing to CalcPriceUnit."""
    audit = get_formula_documentation_audit()
    feats = {a["feature"] for a in audit}
    assert any("ratio_of" in f for f in feats)
    assert any("NDIV0" in f for f in feats)
    assert any("CURR_TO_DECFLOAT_AMOUNT" in f for f in feats)
    assert any("GET_NUMERIC_VALUE" in f for f in feats)
    assert all(a["requires_sap_syntax_verification"] is True for a in audit)

    bad_calc_curr_ddl = (
        "@AccessControl.authorizationCheck: #NOT_ALLOWED\n@VDM.viewType: #CONSUMPTION\n"
        "define transient view entity ZC_BAD_SEM_Q provider contract analytical_query as projection on ZI_CUBE\n"
        "{\n  BillingDocument,\n  virtual CalcPriceUnit : dd_cds_calculated_unit,\n"
        "  @Semantics.currencyCode: true\n  DisplayCurrency,\n  TotalNetRevenueInDisplayCurrency,\n  TotalBilledQuantity,\n"
        "  @Aggregation.default: #FORMULA\n  @Semantics.amount.currencyCode: 'CalcPriceUnit'\n"
        "  ratio_of( portion => curr_to_decfloat_amount( TotalNetRevenueInDisplayCurrency ), total => TotalBilledQuantity ) as AverageSellingPrice\n}\n"
    )
    issues = validate_contract_and_lineage(DDLParser.extract_output_schema(bad_calc_curr_ddl, cds_layer="CONSUMPTION"))
    assert any(i["rule_id"] == "SEM_CURRENCY_UNIT_TARGET_MISMATCH" for i in issues)


def test_targeted_correction_prompt_and_budget_continuation_recovery(tmp_path: Path) -> None:
    """Verify correction prompt savings, client error taxonomy, and explicit +6 continuation budget preserving prior state."""
    kb = KnowledgeBaseService()
    cb = GenerationContextBuilder(kb)
    obj = PlannedObjectSpec(
        object_name="ZC_SALES_Q",
        object_type="CONSUMPTION_QUERY",
        cds_layer="CONSUMPTION",
        source_objects=["ZI_SALES_CUBE"],
        keys=[PlannedDimension(source_field="BillingDocument", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
        measures=[PlannedMeasure(source_field="TotalNetRevenueInDisplayCurrency", target_alias="TotalNetRevenueInDisplayCurrency", data_type="CURR", currency_reference="DisplayCurrency")],
        currency_references=[PlannedDimension(source_field="DisplayCurrency", target_alias="DisplayCurrency", data_type="CUKY")],
        template_candidates=["CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY"],
        authorization_policy={"check": "#NOT_ALLOWED"},
    )
    plan = MultiLayerArchitecturePlan(plan_id="P", selected_release="2023", objects=[obj], topological_order=["ZC_SALES_Q"])
    gctx = cb.build_for_object(
        obj=obj, arch_plan=plan,
        approved_requirement={"business_requirement": "Sales Query", "kpis": ["AverageInvoiceValue"]},
        verified_tables=[], approved_mappings=[], relationships=[],
        dependency_metadata={"ZI_SALES_CUBE": {"projected_fields": ["BillingDocument", "DisplayCurrency", "TotalNetRevenueInDisplayCurrency"], "keys": ["BillingDocument"]}},
        release_context={"selected_release": "2023"},
    )
    full_p = build_cds_generation_prompt(gctx)
    corr_p = build_cds_correction_prompt(gctx, previous_ddl="define transient view entity ZC_SALES_Q ...", validation_errors=["[Stage 13:CURR_DISPLAY_INCONSISTENCY] Use DisplayCurrency"], attempt=1)
    assert len(corr_p) < len(full_p)
    assert "SECTION_TRIMMED_SAFELY" not in corr_p and "EXPOSED_UPSTREAM_FIELDS_STRICT_CONTRACT" in corr_p

    # Distinct error classifications in gemini_client
    assert _is_retryable_rate_or_transient(RuntimeError("503 UNAVAILABLE")) == (True, "TRANSIENT_SERVICE_ERROR")
    assert _is_retryable_rate_or_transient(RuntimeError("Connection reset by peer")) == (True, "NETWORK_FAILURE")
    assert _is_retryable_rate_or_transient(RuntimeError("429 RESOURCE_EXHAUSTED requestsPerDay")) == (False, "HTTP_429_DAILY_QUOTA_EXHAUSTED")
    assert _is_retryable_rate_or_transient(RuntimeError("429 rate limit exceeded")) == (True, "HTTP_429_RATE_LIMIT_TEMPORARY")

    c = QuotaAwareGeminiClient(Settings(_env_file=None, gemini_max_requests_per_workflow=12))
    c.seed_continuation_budget(prior_requests=12, prior_tokens=92998, additional_requests=6)
    summary = c.budget_summary()
    assert summary["prior_requests_preserved"] == 12 and summary["effective_max_requests"] == 18
    c._total_requests = 6
    with pytest.raises(GeminiQuotaExceededError, match="WORKFLOW_REQUEST_BUDGET_EXHAUSTED"):
        c.generate_content(prompt_text="hi")
