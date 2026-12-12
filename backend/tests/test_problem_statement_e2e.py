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
