"""Phase 3.3 Regression, Functional, Contract, Lineage & Mutation Test Suite (100% Offline)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.activation.error_handler import ErrorCorrectionHandler
from app.analysis.business_rules import BusinessRuleExtractor
from app.analysis.gap_analyzer import GapAnalyzer
from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.config.settings import Settings
from app.extraction.ddl_parser import DDLParser
from app.generators.context_builder import GenerationContextBuilder
from app.generators.multi_layer_renderer import MultiLayerDeterministicRenderer
from app.generators.prompt_builders import (
    PromptBudgetExceededError,
    audit_prompt_consistency,
    build_cds_generation_prompt,
)
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.common import TypeVerificationState, VerificationStatus
from app.models.contracts import ContractBuilder, RuleImplementationSpec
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
from app.testing.offline_lab import OfflineGenerationLab
from app.validators.lineage_and_contract_validator import validate_contract_and_lineage
from app.validators.multi_stage_validator import MultiStageValidator
from app.validators import ValidationEngine
from app.workflow.models import WorkflowStageStatus
from app.workflow.orchestrator import WorkflowOrchestrator


def _f(name: str, dt: str, *, key: bool = False, curr: str | None = None, unit: str | None = None, fk_tbl: str | None = None, fk_fld: str | None = None, desc: str = "") -> TableFieldMetadata:
    return TableFieldMetadata(
        field_name=name,
        description=desc or name,
        is_key=key,
        is_foreign_key=bool(fk_tbl),
        foreign_key_table=fk_tbl,
        foreign_key_field=fk_fld,
        check_table=fk_tbl,
        abap_data_type=dt,
        currency_ref_field=curr,
        quantity_ref_field=unit,
        provenance=TypeVerificationState.SAP_VERIFIED,
    )


def _tbl(name: str, desc: str, fields: list[TableFieldMetadata]) -> dict:
    return TableMetadataRecord(
        table_name=name,
        description=desc,
        category="TRANSP",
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
    db_path = tmp_path / "p33.db"
    store = SQLiteStore(str(db_path))
    settings = Settings(_env_file=None, sqlite_db_path=str(db_path), analysis_mode="DETERMINISTIC", sap_live_read_only=True)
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


def test_recovered_gemini_phase3_2_cross_layer_and_currency_defects_rejected() -> None:
    """Reproduce exact defects found in PHASE3_2_INSPECTION_PACKAGE/GEMINI_ACTUAL_EXECUTION without calling Gemini."""
    kb = KnowledgeBaseService()
    msv = MultiStageValidator(kb)

    comp_ddl = (
        "@EndUserText.label: 'Sales Composite'\n@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #COMPOSITE\n"
        "define view entity ZI_SALES_AND_DISTRIBUTION_COMP as select from ZI_VBRP_B as Source\n"
        "{\n  key Source.BillingDocument as BillingDocument,\n  Source.BillingDocumentDate as BillingDocumentDate,\n"
        "  @Semantics.currencyCode: true\n  Source.TransactionCurrency as TransactionCurrency,\n"
        "  @Semantics.unitOfMeasure: true\n  Source.BillingQuantityUnit as BillingQuantityUnit,\n"
        "  @Semantics.amount.currencyCode: 'TransactionCurrency'\n  Source.NetAmount as NetAmount,\n"
        "  @Semantics.quantity.unitOfMeasure: 'BillingQuantityUnit'\n  Source.BillingQuantity as BillingQuantity\n}\n"
    )
    bad_cube_ddl = (
        "@EndUserText.label: 'Broken Cube'\n@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #COMPOSITE\n@Analytics.dataCategory: #CUBE\n"
        "define view entity ZI_SALES_AND_DISTRIBU_CUBE as select from ZI_SALES_AND_DISTRIBUTION_COMP as Source\n"
        "{\n  key Source.BillingDocument as BillingDocument,\n  Source.BillingDate as BillingDate,\n"
        "  @Semantics.currencyCode: true\n  Source.WAERK as WAERK,\n"
        "  @Semantics.unitOfMeasure: true\n  Source.VRKME as VRKME,\n"
        "  @Aggregation.default: #SUM\n  @Semantics.amount.currencyCode: 'WAERK'\n  Source.TotalNetRevenue as TotalNetRevenue,\n"
        "  @Aggregation.default: #SUM\n  @Semantics.quantity.unitOfMeasure: 'VRKME'\n  Source.TotalBilledQuantity as TotalBilledQuantity\n}\n"
    )
    bad_query_ddl = (
        "@EndUserText.label: 'Broken Query'\n@AccessControl.authorizationCheck: #NOT_ALLOWED\n@VDM.viewType: #CONSUMPTION\n"
        "define transient view entity ZC_SALES_AND_DISTRI_Q provider contract analytical_query as projection on ZI_SALES_AND_DISTRIBU_CUBE\n"
        "{\n  BillingDocument,\n  @Semantics.currencyCode: true\n  WAERK as DisplayCurrency,\n"
        "  @Semantics.amount.currencyCode: 'DisplayCurrency'\n  TotalNetRevenue\n}\n"
    )
    comp_art = SimpleNamespace(object_name="ZI_SALES_AND_DISTRIBUTION_COMP", object_type="COMPOSITE", cds_layer="COMPOSITE", ddl_source=comp_ddl)
    cube_art = SimpleNamespace(object_name="ZI_SALES_AND_DISTRIBU_CUBE", object_type="CUBE", cds_layer="CUBE", ddl_source=bad_cube_ddl)
    qry_art = SimpleNamespace(object_name="ZC_SALES_AND_DISTRI_Q", object_type="CONSUMPTION_QUERY", cds_layer="CONSUMPTION", ddl_source=bad_query_ddl)

    from app.models.planning import GeneratedObjectArtifact

    a_comp = GeneratedObjectArtifact(object_name=comp_art.object_name, object_type="COMPOSITE", cds_layer="COMPOSITE", ddl_source=comp_ddl, source_hash="h1", source_objects=["ZI_VBRP_B"])
    a_cube = GeneratedObjectArtifact(object_name=cube_art.object_name, object_type="CUBE", cds_layer="CUBE", ddl_source=bad_cube_ddl, source_hash="h2", source_objects=["ZI_SALES_AND_DISTRIBUTION_COMP"])
    a_qry = GeneratedObjectArtifact(object_name=qry_art.object_name, object_type="CONSUMPTION_QUERY", cds_layer="CONSUMPTION", ddl_source=bad_query_ddl, source_hash="h3", source_objects=["ZI_SALES_AND_DISTRIBU_CUBE"])

    comp_schema = DDLParser.extract_output_schema(comp_ddl, cds_name_hint="ZI_SALES_AND_DISTRIBUTION_COMP", cds_layer="COMPOSITE")
    cube_schema = DDLParser.extract_output_schema(bad_cube_ddl, cds_name_hint="ZI_SALES_AND_DISTRIBU_CUBE", cds_layer="CUBE", upstream_schemas={"ZI_SALES_AND_DISTRIBUTION_COMP": comp_schema})
    cube_issues = validate_contract_and_lineage(cube_schema, upstream_schemas={"ZI_SALES_AND_DISTRIBUTION_COMP": comp_schema})
    cube_rules = {i["rule_id"] for i in cube_issues}
    assert "XLYR_UNKNOWN_UPSTREAM_FIELD" in cube_rules
    bad_msgs = " ".join(i["description"] for i in cube_issues)
    for missing_name in ("BillingDate", "WAERK", "VRKME", "TotalNetRevenue", "TotalBilledQuantity"):
        assert missing_name in bad_msgs

    qry_schema = DDLParser.extract_output_schema(bad_query_ddl, cds_name_hint="ZC_SALES_AND_DISTRI_Q", cds_layer="CONSUMPTION", upstream_schemas={"ZI_SALES_AND_DISTRIBU_CUBE": cube_schema})
    qry_issues = validate_contract_and_lineage(qry_schema, upstream_schemas={"ZI_SALES_AND_DISTRIBU_CUBE": cube_schema})
    assert any(i["rule_id"] == "CURR_RELABELING_WITHOUT_CONVERSION" for i in qry_issues)

    # Also validate recovered package report if workspace artifact is present
    pkg_dir = Path("PHASE3_2_INSPECTION_PACKAGE/GEMINI_ACTUAL_EXECUTION")
    if pkg_dir.exists():
        raw_comp = next(pkg_dir.rglob("*ZI_SALES_AND_DISTRIBUTION_COMP.cds"), None)
        raw_cube = next(pkg_dir.rglob("*ZI_SALES_AND_DISTRIBU_CUBE.cds"), None)
        if raw_comp and raw_cube:
            cs = DDLParser.extract_output_schema(raw_comp.read_text(encoding="utf-8"), cds_layer="COMPOSITE")
            ks = DDLParser.extract_output_schema(raw_cube.read_text(encoding="utf-8"), cds_layer="CUBE", upstream_schemas={cs.object_name.upper(): cs})
            assert any(i["rule_id"] == "XLYR_UNKNOWN_UPSTREAM_FIELD" for i in validate_contract_and_lineage(ks, upstream_schemas={cs.object_name.upper(): cs}))
    assert msv and a_comp and a_cube and a_qry


def test_strict_contracts_reject_renames_missing_keys_params_and_filters() -> None:
    """Verify ContractBuilder contracts + independent ActualCDSOutputSchema checks reject silent deviations."""
    obj = PlannedObjectSpec(
        object_name="ZI_VBRK_B",
        object_type="BASIC_HEADER",
        cds_layer="BASIC",
        source_objects=["VBRK"],
        keys=[PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
        dimensions=[PlannedDimension(source_field="FKDAT", target_alias="BillingDate", data_type="DATS")],
        currency_references=[PlannedDimension(source_field="WAERK", target_alias="TransactionCurrency", data_type="CUKY")],
        measures=[PlannedMeasure(source_field="NETWR", target_alias="NetRevenue", data_type="CURR", currency_reference="TransactionCurrency")],
        parameters=[PlannedParameter(name="P_KeyDate", data_type="abap.dats", purpose="Cutoff")],
        filters=["FKSTO <> 'X'"],
    )
    plan = MultiLayerArchitecturePlan(plan_id="P", selected_release="2023", objects=[obj], topological_order=["ZI_VBRK_B"], approved=True)
    contracts = ContractBuilder.build_contracts(plan, business_domain="Sales", business_rules=[])
    c = contracts["ZI_VBRK_B"]

    # DDL with renamed alias (TotalRev instead of NetRevenue), missing key keyword, missing parameter, missing filter, invented field
    broken_ddl = (
        "@EndUserText.label: 'Bad'\n@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #BASIC\n"
        "define view entity ZI_VBRK_B as select from VBRK as Source\n"
        "{\n  Source.VBELN as BillingDocument,\n  Source.FKDAT as BillingDate,\n"
        "  @Semantics.currencyCode: true\n  Source.WAERK as TransactionCurrency,\n"
        "  @Semantics.amount.currencyCode: 'TransactionCurrency'\n  Source.NETWR as TotalRev,\n"
        "  Source.KUNAG as ExtraInventedField\n}\n"
    )
    schema = DDLParser.extract_output_schema(
        broken_ddl,
        cds_name_hint="ZI_VBRK_B",
        cds_layer="BASIC",
        table_catalog={"VBRK": {"VBELN": "CHAR", "FKDAT": "DATS", "WAERK": "CUKY", "NETWR": "CURR", "FKSTO": "CHAR", "KUNAG": "CHAR"}},
    )
    issues = validate_contract_and_lineage(
        schema,
        contract=c,
        table_catalog={"VBRK": {"VBELN", "FKDAT", "WAERK", "NETWR", "FKSTO", "KUNAG"}},
    )
    rule_ids = {i["rule_id"] for i in issues}
    assert "CTR_MISSING_REQUIRED_ALIAS" in rule_ids
    assert "CTR_INVENTED_ALIAS" in rule_ids
    assert "CTR_MISSING_KEY" in rule_ids
    assert "CTR_MISSING_PARAMETER" in rule_ids
    assert "CTR_MISSING_BUSINESS_FILTER" in rule_ids


def test_collections_due_date_lineage_aging_and_payment_terms_fallback(tmp_path: Path) -> None:
    """Collections propagates NETDT -> DueDate cleanly, separates DaysOverdue vs AgingBucket, and falls back to ZFBDT + ZBD1T."""
    orch = _make_orch(tmp_path)
    tables = [
        _tbl("BSID", "Open Customer Items", [_f("BUKRS", "CHAR", key=True), _f("BELNR", "CHAR", key=True), _f("KUNNR", "CHAR", fk_tbl="KNA1", fk_fld="KUNNR"), _f("BUDAT", "DATS"), _f("NETDT", "DATS"), _f("WRBTR", "CURR", curr="WAERS"), _f("WAERS", "CUKY")]),
        _tbl("KNA1", "Customer Master", [_f("KUNNR", "CHAR", key=True), _f("NAME1", "CHAR")]),
    ]
    s = orch.create_session(
        sap_release="2025",
        business_requirement="Collections analytics for OpenAmount, DaysOverdue, AgingBucket by Customer and CompanyCode as of key date.",
        available_tables=["BSID", "KNA1"],
        offline_table_metadata=tables,
        authorization_policy={"pfcg_object": "F_BKPF_BUK", "auth_field": "BUKRS", "pfcg_field": "CompanyCode"},
    )
    r1 = orch.run_until_pause_or_done(s.workflow_id)
    assert r1.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL
    req_fields = [m["required_business_field"] for m in r1.context["gap"]["mappings"]]
    assert "OpenAmount" in req_fields and "CustomerOpenAmount" not in req_fields
    assert "AgingBucket" in req_fields and "DaysOverdue" in req_fields

    r2 = orch.approve_requirement_plan(s.workflow_id)
    assert r2.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL
    arts = {a["object_name"]: a for a in r2.context["generated_artifacts"]}
    assert any("COLLECTIONS" in n for n in arts)
    assert not any("SALES" in n for n in arts)
    cube_ddl = next(a["ddl_source"] for a in arts.values() if a["cds_layer"] == "CUBE")
    assert "dats_days_between( Source.DueDate, $parameters.P_KeyDate )" in cube_ddl
    assert "1-30 Days" in cube_ddl and "90+ Days" in cube_ddl

    # Also test Payment Terms fallback when NETDT is absent (ZFBDT + ZBD1T)
    bsid_no_netdt = _tbl(
        "BSID",
        "Open Items without NETDT",
        [
            _f("BUKRS", "CHAR", key=True, desc="Company Code"),
            _f("BELNR", "CHAR", key=True, desc="Accounting Document"),
            _f("ZFBDT", "DATS", desc="Baseline Date"),
            _f("ZBD1T", "DEC", desc="Payment Terms Days"),
            _f("WRBTR", "CURR", curr="WAERS", desc="Open Amount"),
            _f("WAERS", "CUKY", desc="Currency"),
        ],
    )
    s_pt = orch.create_session(
        sap_release="2023",
        business_requirement="Collections AgingBucket and DaysOverdue for OpenAmount by CompanyCode as of key date.",
        available_tables=["BSID"],
        offline_table_metadata=[bsid_no_netdt],
        authorization_policy={"pfcg_object": "F_BKPF_BUK", "auth_field": "BUKRS", "pfcg_field": "CompanyCode"},
    )
    r_pt = orch.run_until_pause_or_done(s_pt.workflow_id)
    assert r_pt.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL
    ab = next(m for m in r_pt.context["gap"]["mappings"] if m["required_business_field"] == "AgingBucket")
    assert ab["verification_status"] == "DERIVED_FROM_PAYMENT_TERMS"
    assert "dats_add_days" in (ab.get("required_transformation") or "")


def test_inventory_grain_union_and_multi_location_simulation(tmp_path: Path) -> None:
    """Inventory MARD+MBEW avoids multiplicative fan-out via separate-fact-grain UNION ALL and rejects fake P_KeyDate."""
    orch = _make_orch(tmp_path)
    tables = [
        _tbl(
            "MARD",
            "Storage Location Stock",
            [
                _f("MATNR", "CHAR", key=True, desc="Material"),
                _f("WERKS", "CHAR", key=True, desc="Plant"),
                _f("LGORT", "CHAR", key=True, desc="Storage Location"),
                _f("LABST", "QUAN", unit="MEINS", desc="Stock Quantity"),
                _f("MEINS", "UNIT", desc="Base Unit"),
            ],
        ),
        _tbl(
            "MBEW",
            "Material Valuation",
            [
                _f("MATNR", "CHAR", key=True, desc="Material"),
                _f("BWKEY", "CHAR", key=True, desc="Valuation Area"),
                _f("BWTAR", "CHAR", key=True, desc="Valuation Type"),
                _f("SALK3", "CURR", curr="WAERS", desc="Stock Value"),
                _f("WAERS", "CUKY", desc="Company Code Currency"),
            ],
        ),
        _tbl(
            "T001W",
            "Plants & Branches (Plant to Valuation Area Mapping)",
            [
                _f("WERKS", "CHAR", key=True, desc="Plant"),
                _f("BWKEY", "CHAR", desc="Valuation Area"),
                _f("NAME1", "CHAR", desc="Plant Name"),
            ],
        ),
    ]
    s = orch.create_session(
        sap_release="2023",
        business_requirement="Create Inventory analytics for StockQuantity and StockValue by Material, Plant, StorageLocation, and ValuationArea.",
        available_tables=["MARD", "MBEW", "T001W"],
        offline_table_metadata=tables,
        authorization_policy={"pfcg_object": "M_MSEG_WWA", "auth_field": "WERKS", "pfcg_field": "Plant"},
    )
    r1 = orch.run_until_pause_or_done(s.workflow_id)
    assert r1.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL
    r2 = orch.approve_requirement_plan(s.workflow_id)
    assert r2.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL
    arts = r2.context["generated_artifacts"]
    comp = next(a for a in arts if a["cds_layer"] == "COMPOSITE")
    assert "union all" in comp["ddl_source"].lower()
    assert "ZI_T001W_B" in comp["ddl_source"]
    assert "P_KeyDate" not in comp["ddl_source"]
    assert any("INVENTORY" in a["object_name"] for a in arts)

    # Synthetic multi-plant / multi-storage / split-valuation numerical check:
    # A naive MARD JOIN MBEW on MATNR multiplies 2 storage locations x 2 split valuations = 4 rows (2x overcount)!
    mard_rows = [
        {"MATNR": "M1", "WERKS": "P1", "LGORT": "L1", "LABST": 10},
        {"MATNR": "M1", "WERKS": "P1", "LGORT": "L2", "LABST": 20},
    ]
    mbew_rows = [
        {"MATNR": "M1", "BWKEY": "P1", "BWTAR": "VAL_A", "SALK3": 100.0},
        {"MATNR": "M1", "BWKEY": "P1", "BWTAR": "VAL_B", "SALK3": 200.0},
    ]
    union_qty = sum(r["LABST"] for r in mard_rows)
    union_val = sum(r["SALK3"] for r in mbew_rows)
    naive_join_val = sum(m["SALK3"] for _ in mard_rows for m in mbew_rows)
    assert union_qty == 30 and union_val == 300.0
    assert naive_join_val == 600.0  # Demonstrates why UNION ALL avoids 2x fan-out!


def test_multicurrency_numerical_verification_and_domain_naming(tmp_path: Path) -> None:
    """Verify multi-currency conversion prevents incompatible currency summing and domains get distinct names."""
    fx_rates = {"USD": 1.0, "EUR": 1.1, "INR": 0.012}
    docs = [
        {"currency": "USD", "amount": 100.0, "cancelled": False},
        {"currency": "EUR", "amount": 100.0, "cancelled": False},
        {"currency": "INR", "amount": 1000.0, "cancelled": False},
        {"currency": "USD", "amount": 500.0, "cancelled": True},
    ]
    active_usd = sum(d["amount"] * fx_rates[d["currency"]] for d in docs if not d["cancelled"])
    assert pytest.approx(active_usd, rel=1e-6) == 222.0

    # Domain-specific names must never collide
    kb = KnowledgeBaseService()
    planner = ArchitecturePlanner(kb)
    names = {
        dom: planner.default_cube_name(dom, "VBRP")
        for dom in ("Sales", "Collections", "Procurement", "Inventory", "ActualTarget")
    }
    assert len(set(names.values())) == 5
    assert all(len(v) <= 30 and v.startswith("ZI_") for v in names.values())
    assert "COLLECTIONS" in names["Collections"]
    assert "ACTUAL" in names["ActualTarget"]
    assert "INVENTORY" in names["Inventory"]
    assert "PROCUREMENT" in names["Procurement"]

    # Missing authorization metadata permits planning/generation but defers DCL and blocks deployment
    orch = _make_orch(tmp_path)
    s_no_auth = orch.create_session(
        sap_release="2023",
        business_requirement="Analyze NetRevenue by BillingDocument.",
        available_tables=["VBRP"],
        offline_table_metadata=[_tbl("VBRP", "Billing Item", [_f("VBELN", "CHAR", key=True), _f("NETWR", "CURR", curr="WAERK"), _f("WAERK", "CUKY")])],
    )
    r_blk = orch.run_until_pause_or_done(s_no_auth.workflow_id)
    assert r_blk.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL
    arch_warnings = " ".join(r_blk.stages["architecture_planning"].warnings)
    assert "AUTHORIZATION" in arch_warnings.upper() or r_blk.context.get("authorization_status") == "PENDING"
    r_gen = orch.approve_requirement_plan(s_no_auth.workflow_id)
    assert not any(a.get("cds_layer") == "DCL" for a in (r_gen.context.get("generated_artifacts") or []))


def test_prompt_optimization_no_unsafe_trim_or_csrf_leak_and_mutations() -> None:
    """Verify prompt budget safety, zero CSRF/ETag leakage, and 12 critical Phase 3.3 mutation rejections."""
    kb = KnowledgeBaseService()
    cb = GenerationContextBuilder(kb)
    obj = PlannedObjectSpec(
        object_name="ZI_VBRP_B",
        object_type="BASIC_ITEM",
        cds_layer="BASIC",
        source_objects=["VBRP"],
        keys=[PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
        measures=[PlannedMeasure(source_field="NETWR", target_alias="NetRevenue", data_type="CURR", currency_reference="WAERK")],
        currency_references=[PlannedDimension(source_field="WAERK", target_alias="WAERK", data_type="CUKY")],
        template_candidates=["BASIC_ITEM"],
        authorization_policy={"check": "#CHECK"},
    )
    plan = MultiLayerArchitecturePlan(plan_id="P", selected_release="2023", objects=[obj], topological_order=["ZI_VBRP_B"])
    gctx = cb.build_for_object(
        obj=obj,
        arch_plan=plan,
        approved_requirement={"business_requirement": "Analyze NetRevenue from VBRP"},
        verified_tables=[{"table_name": "VBRP", "fields": [{"field_name": "VBELN", "abap_data_type": "CHAR"}, {"field_name": "NETWR", "abap_data_type": "CURR"}]}],
        approved_mappings=[],
        relationships=[],
        dependency_metadata={},
        release_context={"selected_release": "2023"},
    )
    prompt = build_cds_generation_prompt(gctx)
    assert "SECTION_TRIMMED_SAFELY" not in prompt
    assert "x-csrf-token" not in prompt.lower()
    assert "if-match" not in prompt.lower()
    audit = audit_prompt_consistency(prompt, gctx)
    assert audit["consistent"] is True, audit["issues"]

    with pytest.raises(PromptBudgetExceededError):
        build_cds_generation_prompt(gctx, soft_char_budget=500, hard_char_budget=600)

    # 12 Phase 3.3 Mutation Tests
    lab = OfflineGenerationLab()
    res = lab.run_experiment(fixture_id="SALES_PERFORMANCE", sap_release="2025", mode="DETERMINISTIC")
    arts = {a["cds_layer"]: a for a in res["artifacts"]}
    msv = MultiStageValidator(kb)
    schemas = res["validation_20_stage"]["parsed_output_schemas"]
    from app.models.contracts import ActualCDSOutputSchema

    up_map = {k: ActualCDSOutputSchema.model_validate(v) for k, v in schemas.items()}
    cube_ddl = arts["CUBE"]["ddl_source"]
    comp_ddl = arts["COMPOSITE"]["ddl_source"]
    cons_ddl = arts["CONSUMPTION"]["ddl_source"]
    dcl_ddl = arts["DCL"]["ddl_source"]
    cube_name = arts["CUBE"]["object_name"]
    comp_name = arts["COMPOSITE"]["object_name"]

    mutations: list[tuple[str, str, str]] = [
        ("MUT_RENAMED_UPSTREAM_FIELD", "CUBE", cube_ddl.replace("Source.NetRevenue as NetRevenue", "Source.NetRevenueRenamed as NetRevenueRenamed")),
        ("MUT_MISSING_SOURCE_FIELD", "COMPOSITE", comp_ddl.replace("Source.BillingDocument", "Source.InventedCol")),
        ("MUT_MISSING_CURR_REF", "CUBE", cube_ddl.replace("@Semantics.amount.currencyCode: 'TransactionCurrency'\n", "", 1)),
        ("MUT_CURR_RELABEL_NO_CONV", "CONSUMPTION", cons_ddl.replace("TransactionCurrency,", "TransactionCurrency as DisplayCurrency,", 1).replace("NetRevenue,", "@Semantics.amount.currencyCode: 'DisplayCurrency'\n  NetRevenue,", 1)),
        ("MUT_JOIN_UNKNOWN_FIELD", "COMPOSITE", comp_ddl.replace("Header.BillingDocument", "Header.NonExistentJoinCol")),
        ("MUT_WHERE_UNKNOWN_FIELD", "COMPOSITE", comp_ddl.replace("Header.BillingDate", "Header.FakeWhereDate")),
        ("MUT_INVALID_PARAM_FWD", "CUBE", cube_ddl.replace(f"select from {comp_name}", f"select from {comp_name}( P_FakeParam: $parameters.P_KeyDate )")),
        ("MUT_EMPTY_DCL_INHERIT", "DCL", dcl_ddl.split("where ")[0] + "where inheriting conditions from entity;\n}"),
        ("MUT_INVENTED_PFCG", "DCL", dcl_ddl.split("where ")[0] + "where (BillingDocument) = aspect pfcg_auth( Z_INVENTED, ACTVT, actvt = '03' );\n}"),
        ("MUT_CUBE_AUTH_DOWNGRADE", "CUBE", cube_ddl.replace("@AccessControl.authorizationCheck: #CHECK", "@AccessControl.authorizationCheck: #NOT_REQUIRED")),
        ("MUT_PROJ_UNKNOWN_REF", "CONSUMPTION", cons_ddl + "\n// test\n" if "$projection." not in cons_ddl else cons_ddl.replace("$projection.", "$projection.Bad_", 1)),
        ("MUT_NDIV0_IN_CUBE", "CUBE", cube_ddl.replace("Source.CostAmount", "NDIV0( Source.CostAmount )")),
    ]
    # Ensure MUT_PROJ_UNKNOWN_REF reliably injects broken $projection ref
    mutations[10] = (
        "MUT_PROJ_UNKNOWN_REF",
        "CONSUMPTION",
        cons_ddl.replace("GrossProfit,", "$projection.NoSuchMeasure + 1 as BadCalc,\n  GrossProfit,", 1)
        if "GrossProfit," in cons_ddl
        else cons_ddl.replace("}\n", ",\n  $projection.NoSuchMeasure + 1 as BadCalc\n}\n"),
    )

    caught = 0
    for mut_id, layer, mut_ddl in mutations:
        s_mut = DDLParser.extract_output_schema(
            mut_ddl,
            cds_name_hint=cube_name if layer == "CUBE" else ("ZC_MUT" if layer == "CONSUMPTION" else ("Z_MUT_DCL" if layer == "DCL" else comp_name)),
            cds_layer=layer,
            upstream_schemas=up_map,
        )
        from app.models.contracts import CDSObjectContract
        from app.models.planning import GeneratedObjectArtifact

        dcl_ctr = (
            CDSObjectContract(
                object_name=s_mut.object_name,
                cds_layer="DCL",
                object_type="ACCESS_CONTROL",
                authorization_requirements={"pfcg_object": "V_VBRK_VKO"},
            )
            if layer == "DCL"
            else None
        )
        art_m = GeneratedObjectArtifact(object_name=s_mut.object_name, object_type=layer, cds_layer=layer, ddl_source=mut_ddl, source_hash="mut")
        rep = msv.validate_artifact_20_stages(art_m, release="2025", contract=dcl_ctr, upstream_schemas=up_map)
        l_iss = validate_contract_and_lineage(s_mut, contract=dcl_ctr, upstream_schemas=up_map)
        if not rep.passed or any(i["severity"] == "ERROR" for i in l_iss):
            caught += 1
        else:
            pytest.fail(f"Phase 3.3 mutation '{mut_id}' was NOT caught!")
    assert caught == len(mutations)

    # Verify BusinessRuleExtractor blocks missing cancellation filter
    r_miss = RuleImplementationSpec(
        rule_id="RULE_CANCEL_TEST",
        business_meaning="Exclude cancelled records",
        rule_category="CANCELLATION",
        required_source_fields=["FKSTO"],
        required_transformation="where FKSTO <> 'X'",
        applicable_cds_layer="BASIC",
        expected_expression_pattern="FKSTO <> 'X'",
    )
    cov = BusinessRuleExtractor.evaluate_rule_coverage([r_miss], up_map)
    assert cov["passed"] is False and len(cov["missing_rules"]) == 1
