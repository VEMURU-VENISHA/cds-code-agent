"""Phase 3.2 offline mocked regression tests: reference archive extraction, Gemini grounding, validation, & quota resume."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.analysis.gap_analyzer import GapAnalyzer
from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.analysis.table_selector import TableSelectionAnalyzer
from app.config.settings import Settings
from app.connectors.gemini_client import GeminiQuotaExceededError
from app.extraction.ddl_parser import DDLParser
from app.generators.llm_code_generator import LLMCodeGenerator
from app.generators.prompt_builders import audit_prompt_consistency, build_cds_generation_prompt
from app.knowledge.reference_importer import ReferenceProjectImporter
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.planning import GeneratedObjectArtifact, MultiLayerArchitecturePlan, PlannedDimension, PlannedObjectSpec
from app.models.table import TableFieldMetadata, TableMetadataRecord
from app.planning.multi_layer_planner import MultiLayerArchitecturePlanner
from app.planning.relationship_discovery import RelationshipDiscoveryService
from app.validators.multi_stage_validator import MultiStageValidator


def _tf(name: str, dtype: str = "CHAR", *, key: bool = False, desc: str = "", curr: str | None = None, unit: str | None = None, fk_tbl: str | None = None, fk_fld: str | None = None, is_date: bool = False, is_lang: bool = False) -> TableFieldMetadata:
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


def test_reference_importer_zipslip_guard_and_semantic_diff(tmp_path: Path) -> None:
    imp = ReferenceProjectImporter(tmp_path)
    bad_zip = tmp_path / "malicious.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../../evil.txt", "pwned")
    bad_res = imp.safe_extract_archive(bad_zip, "out_bad")
    assert bad_res["extracted_files"] == 0
    assert "../../evil.txt" in bad_res["skipped_unsafe_paths"]
    assert not (tmp_path / "evil.txt").exists()

    good_zip = tmp_path / "ref_ok.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr(
            "04_query/ZC_DEMO_Q.asddls",
            "@AccessControl.authorizationCheck: #NOT_ALLOWED\n@VDM.viewType: #CONSUMPTION\n"
            "@ObjectModel.modelingPattern: #ANALYTICAL_QUERY\n"
            "define transient view entity ZC_DEMO_Q provider contract analytical_query as projection on ZI_CUBE {\n"
            "  @Aggregation.default: #FORMULA\n"
            "  ratio_of( portion => curr_to_decfloat_amount( NetAmt ), total => Qty ) as AvgPrice\n}\n",
        )
        zf.writestr(
            "04_query/ZC_DEMO_Q1.asddls",
            "@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #CONSUMPTION\n@Analytics.query: true\n"
            "define view entity ZC_DEMO_Q1 as select from ZI_CUBE {\n"
            "  @AnalyticsDetails.query.formula: 'NDIV0( NetAmt / Qty )'\n"
            "  1 as AvgPrice\n}\n",
        )

    ext = imp.safe_extract_archive(good_zip, "out_ok")
    assert ext["extracted_files"] == 2

    analyzed = imp.inspect_zip(good_zip)
    assert analyzed["object_count"] == 2
    assert analyzed["layer_counts"].get("CONSUMPTION") == 2
    assert analyzed["object_type_counts"].get("TRANSIENT_ANALYTICAL_QUERY") == 1
    assert analyzed["object_type_counts"].get("CLASSIC_ANALYTICAL_QUERY") == 1
    assert len(analyzed["original_vs_corrected"]) >= 1


def test_gemini_multiword_requirement_and_composite_planning_and_stage_15_18_19_validators() -> None:
    req = RequirementAnalyzer._normalize_identifiers_for_cds(
        RequirementAnalyzer._enrich_kpi_and_assumptions(
            RequirementAnalyzer(Settings(_env_file=None, analysis_mode="DETERMINISTIC"))._analyze_deterministic(
                DDLParser.parse("@VDM.viewType: #BASIC\ndefine view entity ZI_X as select from vbrp { key vbeln }"),
                "Create Sales Performance query",
            ),
            "Analyze Total Net Revenue, Total Billed Quantity, Distinct Billing Document Count, Current Year Revenue, Previous Year Revenue, YoY Revenue Growth Percentage, Average Invoice Value, Average Selling Price.",
        )
    )
    req.dimensions = ["Customer ID", "Customer Name", "Product ID", "Product Description", "Sales Organization", "Sales Organization Name", "Billing Document", "Billing Document Item"]
    req.measures = ["Total Net Revenue", "Total Billed Quantity", "Current Year Revenue", "Previous Year Revenue", "Distinct Billing Document Count"]
    req.kpis = ["YoY Revenue Growth Percentage", "Average Invoice Value", "Average Selling Price"]
    req.date_fields = ["BillingDocumentDate"]
    req.required_fields = ["BaseUnit", "TotalCancelledFlag", "TransactionCurrency"]
    req = RequirementAnalyzer._normalize_identifiers_for_cds(req)
    assert "TotalNetRevenue" in req.measures
    assert " " not in "".join(req.measures + req.kpis + req.dimensions)

    tables = [
        TableMetadataRecord(table_name="VBRP", retrieval_status="VERIFIED", primary_keys=["MANDT", "VBELN", "POSNR"], fields=[
            _tf("MANDT", "CLNT", key=True), _tf("VBELN", "CHAR", key=True, fk_tbl="VBRK", fk_fld="VBELN", desc="Billing Document"),
            _tf("POSNR", "NUMC", key=True, desc="Billing Document Item"), _tf("MATNR", "CHAR", desc="Product ID"),
            _tf("NETWR", "CURR", curr="WAERK", desc="Total Net Revenue"), _tf("WAERK", "CUKY"),
            _tf("FKIMG", "QUAN", unit="VRKME", desc="Total Billed Quantity"), _tf("VRKME", "UNIT"),
        ]),
        TableMetadataRecord(table_name="VBRK", retrieval_status="VERIFIED", primary_keys=["MANDT", "VBELN"], fields=[
            _tf("MANDT", "CLNT", key=True), _tf("VBELN", "CHAR", key=True), _tf("FKDAT", "DATS", is_date=True, desc="Billing Date"),
            _tf("VKORG", "CHAR", desc="Sales Organization"), _tf("KUNAG", "CHAR", fk_tbl="KNA1", fk_fld="KUNNR", desc="Sold-to Party"),
            _tf("FKSTO", "CHAR", desc="Cancelled Flag"),
        ]),
        TableMetadataRecord(table_name="KNA1", retrieval_status="VERIFIED", primary_keys=["MANDT", "KUNNR"], fields=[
            _tf("MANDT", "CLNT", key=True), _tf("KUNNR", "CHAR", key=True, desc="Customer ID"), _tf("NAME1", "CHAR", desc="Customer Name"),
        ]),
        TableMetadataRecord(table_name="MAKT", retrieval_status="VERIFIED", primary_keys=["MANDT", "MATNR", "SPRAS"], fields=[
            _tf("MANDT", "CLNT", key=True), _tf("MATNR", "CHAR", key=True), _tf("SPRAS", "LANG", key=True, is_lang=True), _tf("MAKTX", "CHAR", desc="Product Description"),
        ]),
        TableMetadataRecord(table_name="TVKOT", retrieval_status="VERIFIED", primary_keys=["MANDT", "SPRAS", "VKORG"], fields=[
            _tf("MANDT", "CLNT", key=True), _tf("SPRAS", "LANG", key=True, is_lang=True), _tf("VKORG", "CHAR", key=True), _tf("VTEXT", "CHAR", desc="Sales Organization Description"),
        ]),
    ]
    sel = TableSelectionAnalyzer(Settings(_env_file=None)).analyze(req, tables)
    assert "TVKOT" in sel.selected_tables
    gap = GapAnalyzer.analyze_multi_table(tables, sel.selected_tables, req, release="2023")
    assert gap.unresolved_mandatory_fields == [], gap.unresolved_mandatory_fields

    rg = RelationshipDiscoveryService.discover(tables, sel.selected_tables)
    plan = MultiLayerArchitecturePlanner().build_multi_table_plan(
        req=req, table_records=tables, selection=sel, gap=gap, relationship_graph=rg, selected_release="2023"
    )
    comp = next(o for o in plan.objects if o.cds_layer == "COMPOSITE")
    assert comp.keys and comp.measures
    assert any("SPRAS = $session.system_language" in j.on_condition for j in comp.joins)

    # Validate Stage 15/18/19 catches
    kb = KnowledgeBaseService()
    msv = MultiStageValidator(kb)
    up_cube = GeneratedObjectArtifact(
        object_name="ZI_DEMO_CUBE",
        object_type="ANALYTICAL_CUBE",
        cds_layer="CUBE",
        ddl_source=(
            "@EndUserText.label: 'Demo Cube'\n@VDM.viewType: #COMPOSITE\n@Analytics.dataCategory: #CUBE\n"
            "@AccessControl.authorizationCheck: #CHECK\n"
            "define view entity ZI_DEMO_CUBE as select from ZI_VBRP_B {\n"
            "  key BillingDocument,\n  CustomerID,\n  @Semantics.currencyCode: true\n  WAERK,\n"
            "  @Aggregation.default: #SUM\n  @Semantics.amount.currencyCode: 'WAERK'\n  TotalNetRevenue,\n"
            "  @Semantics.unitOfMeasure: true\n  VRKME,\n"
            "  @Aggregation.default: #SUM\n  @Semantics.quantity.unitOfMeasure: 'VRKME'\n  TotalBilledQuantity\n}\n"
        ),
        source_hash="up1",
        projected_fields=["BillingDocument", "CustomerID", "WAERK", "TotalNetRevenue", "VRKME", "TotalBilledQuantity"],
    )
    bad_q = GeneratedObjectArtifact(
        object_name="ZC_DEMO_Q",
        object_type="CONSUMPTION_QUERY",
        cds_layer="CONSUMPTION",
        ddl_source=(
            "@AccessControl.authorizationCheck: #NOT_ALLOWED\n@EndUserText.label: 'Bad Q'\n@VDM.viewType: #CONSUMPTION\n"
            "@ObjectModel.modelingPattern: #ANALYTICAL_QUERY\n@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]\n"
            "define transient view entity ZC_DEMO_Q\n  provider contract analytical_query\n  as projection on ZI_DEMO_CUBE\n{\n"
            "  BillingDocument,\n  CustomerID,\n  WAERK,\n"
            "  @AnalyticsDetails.query.axis: #COLUMNS\n  @Aggregation.default: #FORMULA\n"
            "  @AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregation: #COUNT_DISTINCT, exceptionAggregationElements: ['BillingDocument'] }]\n"
            "  cast( 1 as abap.int4 ) as DistinctDocCount,\n"
            "  @AnalyticsDetails.query.axis: #COLUMNS\n  @Aggregation.default: #FORMULA\n"
            "  @Semantics.amount.currencyCode: 'WAERK'\n"
            "  ratio_of( portion => TotalNetRevenue, total => $projection.DistinctDocCount ) as AvgInv\n}\n"
        ),
        source_hash="q1",
        projected_fields=["BillingDocument", "CustomerID", "WAERK", "DistinctDocCount", "AvgInv"],
    )
    planned_q = PlannedObjectSpec(
        object_name="ZC_DEMO_Q",
        object_type="CONSUMPTION_QUERY",
        cds_layer="CONSUMPTION",
        business_purpose="Query",
        source_objects=["ZI_DEMO_CUBE"],
        dimensions=[PlannedDimension(source_field="VRKME", target_alias="VRKME", data_type="UNIT")],
        dependencies=["ZI_DEMO_CUBE"],
    )
    rep = msv.validate_artifact_20_stages(
        bad_q, planned_obj=planned_q, release="2023", available_artifacts={"ZI_DEMO_CUBE": up_cube}
    )
    rule_ids = {i.rule_id for i in rep.issues if i.severity == "ERROR"}
    assert "FML_INVALID_EXC_AGG_KEY" in rule_ids
    assert "FML_UNWRAPPED_CURR_IN_RATIO_OF" in rule_ids
    assert "COV_MISSING_PLANNED_FIELD" in rule_ids


def test_quota_checkpoint_resume_skips_validated_objects_and_prompt_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None, analysis_mode="AUTO", gemini_api_key="test-key-123456", gemini_model="gemini-3.8-flash")
    gen = LLMCodeGenerator(settings)
    calls: list[str] = []

    def fake_call(obj, gen_ctx, prompt_text, **kwargs):
        calls.append(obj.object_name)
        assert "EXPOSED_UPSTREAM_FIELDS_STRICT_CONTRACT" in prompt_text
        assert audit_prompt_consistency(prompt_text, gen_ctx)["consistent"] is True
        if obj.object_name == "ZI_CUBE_C":
            raise GeminiQuotaExceededError("Simulated 429 quota checkpoint stop")
        return GeneratedObjectArtifact(
            object_name=obj.object_name,
            object_type=obj.object_type,
            cds_layer=obj.cds_layer,
            ddl_source="@EndUserText.label: 'B'\n@VDM.viewType: #BASIC\n@AccessControl.authorizationCheck: #CHECK\ndefine view entity ZI_B as select from vbak { key vbeln as BillingDocument }",
            source_hash="b1",
            projected_fields=["BillingDocument"],
            source_objects=obj.source_objects,
            generation_engine="GEMINI:gemini-3.8-flash",
            token_usage={"request_id": "gem-1", "total_token_count": 50},
        )

    monkeypatch.setattr(gen, "_call_gemini_for_object", fake_call)
    plan = MultiLayerArchitecturePlan(
        plan_id="p1",
        selected_release="2023",
        business_requirement="Test",
        approved=True,
        topological_order=["ZI_B", "ZI_CUBE_C"],
        objects=[
            PlannedObjectSpec(
                object_name="ZI_B", object_type="BASIC_TRANSACTIONAL", cds_layer="BASIC", business_purpose="B",
                source_objects=["VBAK"], keys=[PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
            ),
            PlannedObjectSpec(
                object_name="ZI_CUBE_C", object_type="ANALYTICAL_CUBE", cds_layer="CUBE", business_purpose="C",
                source_objects=["ZI_B"], dependencies=["ZI_B"],
                keys=[PlannedDimension(source_field="BillingDocument", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
            ),
        ],
    )
    saved: list[str] = []
    with pytest.raises(GeminiQuotaExceededError):
        gen.generate_all(
            arch_plan=plan,
            approved_requirement={"selected_release": "2023"},
            verified_tables=[{"table_name": "VBAK", "fields": [{"field_name": "VBELN", "abap_data_type": "CHAR", "is_key": True}]}],
            approved_mappings=[],
            relationships=[],
            release_context={"release": "2023"},
            require_llm=True,
            on_artifact_validated=lambda a: saved.append(a.object_name),
        )
    assert saved == ["ZI_B"]
    assert calls == ["ZI_B", "ZI_CUBE_C"]

    # Resume with pre-existing validated ZI_B must NOT call Gemini for ZI_B again
    calls.clear()
    existing = [
        GeneratedObjectArtifact(
            object_name="ZI_B", object_type="BASIC_TRANSACTIONAL", cds_layer="BASIC",
            ddl_source="@EndUserText.label: 'B'\n@VDM.viewType: #BASIC\n@AccessControl.authorizationCheck: #CHECK\ndefine view entity ZI_B as select from vbak { key vbeln as BillingDocument }",
            source_hash="b1",
            projected_fields=["BillingDocument"], generation_engine="GEMINI:gemini-3.8-flash",
        )
    ]
    with pytest.raises(GeminiQuotaExceededError):
        gen.generate_all(
            arch_plan=plan,
            approved_requirement={"selected_release": "2023"},
            verified_tables=[{"table_name": "VBAK", "fields": [{"field_name": "VBELN", "abap_data_type": "CHAR", "is_key": True}]}],
            approved_mappings=[],
            relationships=[],
            release_context={"release": "2023"},
            require_llm=True,
            existing_artifacts=existing,
        )
    assert calls == ["ZI_CUBE_C"]


def test_paused_gemini_quota_sqlite_persistence_invalidation_and_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.activation.activation_manager import ActivationManager
    from app.activation.approval_manager import ApprovalManager
    from app.activation.error_handler import ErrorCorrectionHandler
    from app.connectors.adt_connector import SAPADTConnector
    from app.generators.multi_layer_renderer import MultiLayerDeterministicRenderer
    from app.generators.template_renderer import CubeTemplateRenderer
    from app.storage.sqlite_store import SQLiteStore
    from app.testing.functional_tests import FunctionalTestRunner
    from app.validators import ValidationEngine
    from app.workflow.models import WorkflowStageStatus
    from app.workflow.orchestrator import WorkflowOrchestrator

    db_path = tmp_path / "resume_quota.db"
    settings = Settings(_env_file=None, analysis_mode="AUTO", gemini_api_key="test-key-123456", gemini_model="gemini-3.8-flash")
    kb = KnowledgeBaseService()

    def _make_orch():
        st = SQLiteStore(db_path)
        conn = SAPADTConnector(settings)
        err = ErrorCorrectionHandler(kb, settings=settings, store=st)
        svcs = SimpleNamespace(
            settings=settings,
            store=st,
            kb=kb,
            connector=conn,
            req_analyzer=RequirementAnalyzer(settings),
            planner=MultiLayerArchitecturePlanner(kb),
            validation_engine=ValidationEngine(),
            renderer=CubeTemplateRenderer(),
            error_handler=err,
            activation_manager=ActivationManager(settings, conn, ApprovalManager(settings, st), err, st),
            functional_runner=FunctionalTestRunner(settings, conn),
        )
        return WorkflowOrchestrator(svcs)

    # First run deterministically up to WAITING_FOR_REQUIREMENT_APPROVAL cleanly
    det_settings = Settings(_env_file=None, analysis_mode="DETERMINISTIC")
    orch = _make_orch()
    orch.services.settings = det_settings
    orch.services.req_analyzer = RequirementAnalyzer(det_settings)
    tables = [
        {
            "table_name": "VBRP",
            "retrieval_status": "VERIFIED",
            "primary_keys": ["MANDT", "VBELN", "POSNR"],
            "fields": [
                _tf("MANDT", "CLNT", key=True).model_dump(),
                _tf("VBELN", "CHAR", key=True, desc="Billing Document").model_dump(),
                _tf("POSNR", "NUMC", key=True, desc="Billing Document Item").model_dump(),
                _tf("NETWR", "CURR", curr="WAERK", desc="Net Revenue").model_dump(),
                _tf("WAERK", "CUKY").model_dump(),
            ],
        }
    ]
    sess = orch.create_session(
        sap_release="2023",
        business_requirement="Analyze BillingDocument and NetRevenue from VBRP",
        available_tables=["VBRP"],
        offline_table_metadata=tables,
        execution_mode="OFFLINE_TEST",
        require_llm=False,
        authorization_policy={"pfcg_object": "V_VBRK_VKO", "auth_field": "FKART", "pfcg_field": "BillingDocument"},
    )
    r1 = orch.run_until_pause_or_done(sess.workflow_id)
    assert r1.overall_status == WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL, (
        r1.current_stage,
        r1.stages.get(r1.current_stage),
    )

    # Simulate Gemini interrupting with 429 after validating object #1 (ZI_VBRP_B)
    seen_calls: list[str] = []
    fail_on_cube = {"flag": True}

    def fake_single(self, obj, gen_ctx, prompt_text, **kwargs):
        seen_calls.append(obj.object_name)
        if obj.cds_layer == "CUBE" and fail_on_cube["flag"]:
            raise GeminiQuotaExceededError("429 GenerateRequestsPerDayPerProjectPerModel-FreeTier exceeded")
        rendered = MultiLayerDeterministicRenderer.render_object(obj, release="2023")
        rendered.generation_engine = "GEMINI:gemini-3.8-flash"
        rendered.token_usage = {"request_id": f"gem-{obj.object_name}", "total_token_count": 100}
        return rendered

    monkeypatch.setattr(LLMCodeGenerator, "_call_gemini_for_object", fake_single)
    orch.services.settings = settings
    r1.require_llm = True
    orch._persist(r1)
    r2 = orch.approve_requirement_plan(sess.workflow_id, approved_by="UNIT_TEST")
    assert r2.overall_status == WorkflowStageStatus.PAUSED_GEMINI_QUOTA
    assert r2.context.get("gemini_quota_exhausted") is True
    assert r2.context.get("last_completed_object") == "ZI_VBRP_B"
    assert len(r2.context.get("generated_artifacts") or []) == 1
    assert r2.context.get("next_pending_object") is not None
    assert r2.context.get("approved_plan_hash") == r2.approval_hash

    # Reload from fresh SQLiteStore + Orchestrator instance and resume cleanly without repeating ZI_VBRP_B
    seen_calls.clear()
    fail_on_cube["flag"] = False
    orch2 = _make_orch()
    r3 = orch2.resume_from_blocked(sess.workflow_id)
    assert r3 is not None
    assert r3.overall_status == WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL, (
        r3.current_stage,
        r3.stages.get(r3.current_stage),
    )
    assert "ZI_VBRP_B" not in seen_calls
    assert len(r3.context.get("generated_artifacts") or []) >= 3

