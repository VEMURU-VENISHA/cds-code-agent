"""End-to-end test for problem-statement-only workflow (no mandatory Basic CDS input)."""

from types import SimpleNamespace

from app.api.routes import services
from app.extraction.ddl_parser import DDLParser
from app.workflow.models import StartWorkflowRequest, WorkflowStageStatus
from app.workflow.orchestrator import WorkflowOrchestrator


SALES_DDL = """
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity I_SalesDocItem
  as select from vbap
{
  key vbeln as SalesDocument,
  key posnr as SalesDocumentItem,
      kunnr as Customer,
      @Semantics.currencyCode: true
      waerk as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      netwr as NetAmount
}
"""


def test_problem_statement_only_workflow_generates_all_three_layers(monkeypatch) -> None:
    req = StartWorkflowRequest(
        business_requirement="Create a Sales Performance analytical report for NetAmount by Customer"
    )
    assert req.basic_view_name == ""

    s = services()
    monkeypatch.setattr(s.settings, "gemini_api_key", "")
    parsed_view = DDLParser.parse(SALES_DDL)
    parsed_view.ddls_name = "I_SALESDOCITEM"
    for f in parsed_view.fields:
        if f.projected_alias == "NetAmount":
            f.abap_data_type = "CURR"
        elif f.projected_alias == "TransactionCurrency":
            f.abap_data_type = "CUKY"
        else:
            f.abap_data_type = "CHAR"

    monkeypatch.setattr(s.connector, "test_connection", lambda: {"connected": True, "system_id": "S3D", "sap_release": "2023"})
    monkeypatch.setattr(
        s.connector.client,
        "search_repository",
        lambda query, object_type="DDLS/DF", max_results=5: [{"name": "I_SalesDocItem", "ddls_name": "I_SALESDOCITEM"}],
    )
    monkeypatch.setattr(
        s.extractor,
        "get_cds_view_metadata",
        lambda name, force_refresh=False: parsed_view,
    )

    orch = WorkflowOrchestrator(s)
    session = orch.create_session(
        basic_view_name=req.basic_view_name,
        business_requirement=req.business_requirement,
    )
    final = orch.run_until_pause_or_done(session.workflow_id)

    assert final.overall_status == WorkflowStageStatus.WAITING_FOR_APPROVAL, {
        "current_stage": final.current_stage,
        "overall_status": final.overall_status,
        "failed_stage": final.stages.get(final.current_stage).model_dump() if final.stages.get(final.current_stage) else None,
        "candidate_evaluations": final.context.get("candidate_evaluations"),
        "context_keys": list(final.context.keys()),
    }
    assert "basic_artifact" in final.context
    assert "artifact" in final.context
    assert "consumption_artifact" in final.context
    assert final.context["cross_layer_validation"]["passed"] is True
    assert f"as select from {final.context['basic_artifact']['cube_name']}" in final.context["artifact"]["ddl_code"]
    assert f"as projection on {final.context['artifact']['cube_name']}" in final.context["consumption_artifact"]["ddl_code"]


def test_problem_statement_only_blocks_when_no_source_found(monkeypatch) -> None:
    s = services()
    monkeypatch.setattr(s.settings, "gemini_api_key", "")
    monkeypatch.setattr(s.connector, "test_connection", lambda: {"connected": True, "system_id": "S3D", "sap_release": "2023"})
    monkeypatch.setattr(s.connector.client, "search_repository", lambda query, object_type="DDLS/DF", max_results=5: [])

    orch = WorkflowOrchestrator(s)
    session = orch.create_session(
        basic_view_name="",
        business_requirement="Create a custom report for unknown domain",
    )
    final = orch.run_until_pause_or_done(session.workflow_id)
    assert final.overall_status == WorkflowStageStatus.BLOCKED


def test_workflow_orchestrator_invokes_targeted_ddic_enrichment(monkeypatch) -> None:
    from types import SimpleNamespace

    s = services()
    monkeypatch.setattr(s.settings, "gemini_api_key", "")
    parsed_view = DDLParser.parse(SALES_DDL)
    parsed_view.ddls_name = "I_SALESDOCITEM"
    # Leave NetAmount as UNKNOWN so Pass-2 targeted DDIC enrichment resolves it
    for f in parsed_view.fields:
        if f.projected_alias == "NetAmount":
            f.abap_data_type = "UNKNOWN"
            f.ddic_data_element = "NETWR_FP"
        elif f.projected_alias == "TransactionCurrency":
            f.abap_data_type = "CUKY"
        else:
            f.abap_data_type = "CHAR"

    wbobj_xml = """<dtel:wbobj xmlns:dtel="http://www.sap.com/wbobj/dictionary/dtel">
      <dtel:dataElement>
        <dtel:dataType>CURR</dtel:dataType>
        <dtel:dataTypeLength>15</dtel:dataTypeLength>
        <dtel:dataTypeDecimals>2</dtel:dataTypeDecimals>
        <dtel:typeKind>domain</dtel:typeKind>
        <dtel:typeName>WERTV8</dtel:typeName>
      </dtel:dataElement>
    </dtel:wbobj>"""

    monkeypatch.setattr(s.connector, "test_connection", lambda: {"connected": True, "system_id": "S3D", "sap_release": "2023"})
    monkeypatch.setattr(
        s.connector.client,
        "search_repository",
        lambda query, object_type="DDLS/DF", max_results=5: [{"name": "I_SalesDocItem", "ddls_name": "I_SALESDOCITEM"}],
    )
    monkeypatch.setattr(s.extractor, "get_cds_view_metadata", lambda name, force_refresh=False: parsed_view)
    monkeypatch.setattr(s.connector.session_manager, "request", lambda *a, **kw: SimpleNamespace(status_code=200, text=wbobj_xml))

    orch = WorkflowOrchestrator(s)
    session = orch.create_session(
        basic_view_name="",
        business_requirement="Create a Sales Performance analytical report for NetAmount by Customer",
    )
    final = orch.run_until_pause_or_done(session.workflow_id)
    assert final.overall_status == WorkflowStageStatus.WAITING_FOR_APPROVAL
    enriched_fields = {f["projected_alias"]: f for f in final.context["basic_view"]["fields"]}
    assert enriched_fields["NetAmount"]["abap_data_type"] == "CURR"
    assert enriched_fields["NetAmount"]["domain"] == "WERTV8"


def test_workflow_propagates_structured_sap_release_components(monkeypatch) -> None:
    s = services()
    monkeypatch.setattr(s.settings, "gemini_api_key", "")
    parsed_view = DDLParser.parse(SALES_DDL)
    parsed_view.ddls_name = "I_SALESDOCITEM"
    for f in parsed_view.fields:
        f.abap_data_type = "CURR" if f.projected_alias == "NetAmount" else ("CUKY" if f.projected_alias == "TransactionCurrency" else "CHAR")

    monkeypatch.setattr(
        s.connector,
        "test_connection",
        lambda: {
            "connected": True,
            "system_id": "S3D",
            "sap_release": "2023",
            "sap_basis_release": "758",
            "s4core_version": "108",
        },
    )
    monkeypatch.setattr(
        s.connector.client,
        "search_repository",
        lambda query, object_type="DDLS/DF", max_results=5: [{"name": "I_SalesDocItem", "ddls_name": "I_SALESDOCITEM"}],
    )
    monkeypatch.setattr(s.extractor, "get_cds_view_metadata", lambda name, force_refresh=False: parsed_view)

    orch = WorkflowOrchestrator(s)
    session = orch.create_session(
        basic_view_name="",
        business_requirement="Create a Sales Performance analytical report for NetAmount by Customer",
    )
    final = orch.run_until_pause_or_done(session.workflow_id)
    conn_out = final.stages["sap_connection"].output
    assert conn_out["sap_basis_release"] == "758"
    assert conn_out["s4core_version"] == "108"


def test_problem_statement_only_procurement_e2e(monkeypatch) -> None:
    po_ddl = """
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity I_PurchaseOrderItemTest
  as select from ekpo
{
  key ebeln as PurchaseOrder,
  key ebelp as PurchaseOrderItem,
      lifnr as Supplier,
      matnr as Material,
      @Semantics.currencyCode: true
      waers as DocumentCurrency,
      @Semantics.amount.currencyCode: 'DocumentCurrency'
      netwr as NetAmount
}
"""
    s = services()
    monkeypatch.setattr(s.settings, "gemini_api_key", "")
    parsed_view = DDLParser.parse(po_ddl)
    parsed_view.ddls_name = "I_PURCHASEORDERITEMTEST"
    for f in parsed_view.fields:
        if f.projected_alias == "NetAmount":
            f.abap_data_type = "CURR"
        elif f.projected_alias == "DocumentCurrency":
            f.abap_data_type = "CUKY"
        else:
            f.abap_data_type = "CHAR"

    monkeypatch.setattr(
        s.connector,
        "test_connection",
        lambda: {"connected": True, "system_id": "S3D", "sap_release": "2023", "sap_basis_release": "758", "s4core_version": "108"},
    )
    monkeypatch.setattr(
        s.connector.client,
        "search_repository",
        lambda query, object_type="DDLS/DF", max_results=5: [{"name": "I_PurchaseOrderItemTest", "ddls_name": "I_PURCHASEORDERITEMTEST"}],
    )
    monkeypatch.setattr(s.extractor, "get_cds_view_metadata", lambda name, force_refresh=False: parsed_view)

    orch = WorkflowOrchestrator(s)
    session = orch.create_session(
        basic_view_name="",
        business_requirement="Create a Procurement Performance analytical report for NetAmount by Supplier and Material",
    )
    final = orch.run_until_pause_or_done(session.workflow_id)
    assert final.overall_status == WorkflowStageStatus.WAITING_FOR_APPROVAL
    assert final.context["cross_layer_validation"]["passed"] is True
    assert "@VDM.viewType: #BASIC" in final.context["basic_artifact"]["ddl_code"]
    assert "@Analytics.dataCategory: #CUBE" in final.context["artifact"]["ddl_code"]
    assert "@VDM.viewType: #CONSUMPTION" in final.context["consumption_artifact"]["ddl_code"]


def test_workflow_orchestrator_reselects_candidate_on_missing_mandatory_field(monkeypatch) -> None:
    partial_ddl = """
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity I_PartialSales
  as select from vbap
{
  key vbeln as SalesDocument,
      kunnr as Customer,
      @Semantics.currencyCode: true
      waerk as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      netwr as NetAmount
}
"""
    complete_ddl = """
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity I_CompleteSales
  as select from vbrp
{
  key vbeln as BillingDocument,
      kunag as Customer,
      vtweg as DistributionChannel,
      @Semantics.currencyCode: true
      waerk as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      netwr as NetAmount
}
"""
    s = services()
    monkeypatch.setattr(s.settings, "gemini_api_key", "")
    v_partial = DDLParser.parse(partial_ddl)
    v_partial.ddls_name = "I_PARTIALSALES"
    v_complete = DDLParser.parse(complete_ddl)
    v_complete.ddls_name = "I_COMPLETESALES"
    for v in (v_partial, v_complete):
        for f in v.fields:
            f.abap_data_type = "CURR" if f.projected_alias == "NetAmount" else ("CUKY" if f.projected_alias == "TransactionCurrency" else "CHAR")

    monkeypatch.setattr(
        s.connector,
        "test_connection",
        lambda: {"connected": True, "system_id": "S3D", "sap_release": "2023", "sap_basis_release": "758", "s4core_version": "108"},
    )
    monkeypatch.setattr(
        s.connector.client,
        "search_repository",
        lambda query, object_type="DDLS/DF", max_results=5: [
            {"name": "I_PartialSales", "ddls_name": "I_PARTIALSALES"},
            {"name": "I_CompleteSales", "ddls_name": "I_COMPLETESALES"},
        ],
    )
    monkeypatch.setattr(
        s.extractor,
        "get_cds_view_metadata",
        lambda name, force_refresh=False: v_complete if "COMPLETE" in name.upper() else v_partial,
    )

    orch = WorkflowOrchestrator(s)
    session = orch.create_session(
        basic_view_name="",
        business_requirement="Create a Sales Performance analytical report for NetAmount by Customer and DistributionChannel",
    )
    final = orch.run_until_pause_or_done(session.workflow_id)
    assert final.overall_status == WorkflowStageStatus.WAITING_FOR_APPROVAL
    assert final.context.get("reselected_source") == "I_CompleteSales"


def test_multi_table_supporting_source_reselection_resolves_excluded_text_table(monkeypatch) -> None:
    s = services()
    monkeypatch.setattr(s.settings, "gemini_api_key", "")
    monkeypatch.setattr(
        s.connector,
        "test_connection",
        lambda: {"connected": True, "system_id": "S3D", "sap_release": "2023", "sap_basis_release": "758", "s4core_version": "108"},
    )

    orch = WorkflowOrchestrator(s)
    session = orch.create_session(
        basic_view_name="",
        business_requirement="Create a Sales Performance analytical report for total NetAmount by SalesOrganizationName",
        available_tables=["VBRP", "TVKOT"],
        execution_mode="OFFLINE_TEST",
        require_llm=False,
    )
    assert session.context.get("pipeline_mode") == "TABLE_31_STAGE"
    assert session.execution_mode == "OFFLINE_TEST"
    assert session.require_llm is False
    session.context["offline_table_metadata"] = [
        {
            "table_name": "VBRP",
            "table_role": "FACT",
            "retrieval_status": "VERIFIED",
            "fields": [
                {"field_name": "MANDT", "abap_data_type": "CLNT", "is_key": True},
                {"field_name": "VBELN", "abap_data_type": "CHAR", "is_key": True},
                {"field_name": "POSNR", "abap_data_type": "NUMC", "is_key": True},
                {"field_name": "VKORG", "abap_data_type": "CHAR"},
                {"field_name": "WAERK", "abap_data_type": "CUKY"},
                {"field_name": "NETWR", "abap_data_type": "CURR", "currency_reference": "WAERK"},
            ],
        },
        {
            "table_name": "TVKOT",
            "table_role": "TEXT",
            "retrieval_status": "VERIFIED",
            "fields": [
                {"field_name": "MANDT", "abap_data_type": "CLNT", "is_key": True},
                {"field_name": "SPRAS", "abap_data_type": "LANG", "is_key": True},
                {"field_name": "VKORG", "abap_data_type": "CHAR", "is_key": True},
                {"field_name": "VTEXT", "abap_data_type": "CHAR"},
            ],
        },
    ]
    final = orch.run_until_pause_or_done(session.workflow_id)
    assert "TVKOT" in (final.context.get("reselected_supporting_tables") or [])
    assert (final.context.get("gap") or {}).get("unresolved_mandatory_fields") == []
    assert final.stages["gap_analysis"].status in (
        WorkflowStageStatus.SUCCESS,
        WorkflowStageStatus.SUCCESS_WITH_WARNINGS,
    )
    assert final.overall_status in (
        WorkflowStageStatus.WAITING_FOR_APPROVAL,
        WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL,
        WorkflowStageStatus.BLOCKED,
    )


def test_real_select_tables_and_fields_with_gemini_procurement(monkeypatch) -> None:
    """Execute real RequirementAnalyzer.select_tables_and_fields_with_gemini with mocked Gemini transport."""
    import json
    from types import SimpleNamespace
    from app.analysis.gap_analyzer import GapAnalyzer
    from app.analysis.requirement_analyzer import RequirementAnalyzer
    from app.config.settings import Settings
    from app.models.analysis import StructuredRequirement
    from app.models.table import TableFieldMetadata, TableMetadataRecord

    settings = Settings(gemini_api_key="offline-test-key")
    analyzer = RequirementAnalyzer(settings)
    req = StructuredRequirement(
        business_domain="Procurement",
        business_objective="Procurement Executive Overview",
        dimensions=["PurchasingOrganization", "Vendor"],
        measures=["NetOrderValue"],
        required_data_grain="PurchaseOrderItem",
    )
    tables = [
        TableMetadataRecord(table_name="EKKO", description="PO Header", fields=[TableFieldMetadata(field_name="EBELN", abap_data_type="CHAR", is_key=True), TableFieldMetadata(field_name="EKORG", abap_data_type="CHAR")]),
        TableMetadataRecord(table_name="EKPO", description="PO Item", fields=[TableFieldMetadata(field_name="EBELN", abap_data_type="CHAR", is_key=True), TableFieldMetadata(field_name="EBELP", abap_data_type="NUMC", is_key=True), TableFieldMetadata(field_name="NETWR", abap_data_type="CURR")]),
        TableMetadataRecord(table_name="EBAN", description="Purchase Requisition", fields=[TableFieldMetadata(field_name="BANFN", abap_data_type="CHAR", is_key=True)]),
        TableMetadataRecord(table_name="EKET", description="Schedule Lines", fields=[TableFieldMetadata(field_name="EBELN", abap_data_type="CHAR", is_key=True)]),
        TableMetadataRecord(table_name="EKBE", description="PO History", fields=[TableFieldMetadata(field_name="EBELN", abap_data_type="CHAR", is_key=True)]),
        TableMetadataRecord(table_name="RBKP", description="Invoice Header", fields=[TableFieldMetadata(field_name="BELNR", abap_data_type="CHAR", is_key=True)]),
        TableMetadataRecord(table_name="RSEG", description="Invoice Item", fields=[TableFieldMetadata(field_name="BELNR", abap_data_type="CHAR", is_key=True)]),
    ]

    fake_json = json.dumps({
        "reporting_grain": "PurchaseOrderItem",
        "primary_fact_table": "EKPO",
        "selected_tables": [{"table_name": "EKPO", "role": "PRIMARY_FACT", "reason": "PO item net value"}],
        "field_mappings": [{"business_field": "NetOrderValue", "table_name": "EKPO", "physical_field": "NETWR", "role": "MEASURE", "reason": "Net value"}],
        "excluded_tables": ["EBAN"],
        "unresolved_requirements": [],
    })
    monkeypatch.setattr(
        "app.analysis.requirement_analyzer.QuotaAwareGeminiClient.generate_content",
        lambda self, **kw: (SimpleNamespace(text=fake_json), {"request_id": "req-proc"}),
    )

    gem_sel = analyzer.select_tables_and_fields_with_gemini("Procurement Executive Overview", req, tables)
    assert gem_sel is not None
    assert gem_sel["primary_fact_table"] == "EKPO"
    pairs = [(m["table_name"], m["physical_field"]) for m in gem_sel["field_mappings"]]
    ver = GapAnalyzer.verify_selected_fields_against_index(pairs, tables)
    assert ver["passed"] is True


def test_gemini_table_and_field_selection_verified_against_field_index(monkeypatch) -> None:
    from app.models.analysis import StructuredRequirement

    s = services()
    monkeypatch.setattr(s.settings, "gemini_api_key", "")
    monkeypatch.setattr(
        s.connector,
        "test_connection",
        lambda: {"connected": True, "system_id": "S3D", "sap_release": "2023", "sap_basis_release": "758", "s4core_version": "108"},
    )
    monkeypatch.setattr(
        s.req_analyzer,
        "analyze",
        lambda *args, **kwargs: StructuredRequirement(
            business_domain="Sales",
            business_objective="Sales Performance analytical report",
            dimensions=["SalesOrganizationName"],
            measures=["TotalNetRevenue"],
            kpis=[],
            required_data_grain="BillingDocumentItem",
            analysis_engine="GEMINI:mock",
        ),
    )
    monkeypatch.setattr(
        s.req_analyzer,
        "select_tables_and_fields_with_gemini",
        lambda breq, req, tables: {
            "reporting_grain": "Billing Document Item",
            "primary_fact_table": "VBRP",
            "selected_tables": [
                {"table_name": "VBRP", "role": "PRIMARY_FACT", "reason": "Item measures"},
                {"table_name": "TVKOT", "role": "TEXT", "reason": "Sales org text"},
            ],
            "field_mappings": [
                {"business_field": "TotalNetRevenue", "table_name": "VBRP", "physical_field": "NETWR", "role": "MEASURE", "reason": "Item net value"},
                {"business_field": "SalesOrganizationName", "table_name": "TVKOT", "physical_field": "VTEXT", "role": "DIMENSION", "reason": "Sales org name"},
            ],
            "excluded_tables": [],
            "unresolved_requirements": [],
        },
    )

    orch = WorkflowOrchestrator(s)
    session = orch.create_session(
        basic_view_name="",
        business_requirement="Create a Sales Performance analytical report for total NetAmount by SalesOrganizationName",
        available_tables=["VBRP", "TVKOT"],
        execution_mode="OFFLINE_TEST",
        require_llm=True,
    )
    session.context["offline_table_metadata"] = [
        {
            "table_name": "VBRP",
            "table_role": "FACT",
            "retrieval_status": "VERIFIED",
            "fields": [
                {"field_name": "VBELN", "abap_data_type": "CHAR", "is_key": True},
                {"field_name": "POSNR", "abap_data_type": "NUMC", "is_key": True},
                {"field_name": "VKORG", "abap_data_type": "CHAR"},
                {"field_name": "WAERK", "abap_data_type": "CUKY"},
                {"field_name": "NETWR", "abap_data_type": "CURR", "currency_reference": "WAERK"},
            ],
        },
        {
            "table_name": "TVKOT",
            "table_role": "TEXT",
            "retrieval_status": "VERIFIED",
            "fields": [
                {"field_name": "SPRAS", "abap_data_type": "LANG", "is_key": True},
                {"field_name": "VKORG", "abap_data_type": "CHAR", "is_key": True},
                {"field_name": "VTEXT", "abap_data_type": "CHAR"},
            ],
        },
    ]
    final = orch.run_until_pause_or_done(session.workflow_id)
    assert final.context.get("gemini_field_index_verification", {}).get("passed") is True
    assert final.stages["gap_analysis"].status in (
        WorkflowStageStatus.SUCCESS,
        WorkflowStageStatus.SUCCESS_WITH_WARNINGS,
    )
