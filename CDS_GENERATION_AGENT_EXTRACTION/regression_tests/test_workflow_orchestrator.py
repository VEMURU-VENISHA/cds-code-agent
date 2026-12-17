"""Tests for the centralized automatic WorkflowOrchestrator."""

from types import SimpleNamespace

from app.analysis.gap_analyzer import GapAnalyzer
from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.config.settings import Settings
from app.generators.template_renderer import CubeTemplateRenderer
from app.knowledge import KnowledgeBaseService
from app.planning.architecture_planner import ArchitecturePlanner
from app.validators import ValidationEngine
from app.workflow.models import WorkflowStageStatus
from app.workflow.orchestrator import WorkflowOrchestrator


def _make_services():
    settings = Settings(analysis_mode="DETERMINISTIC", sap_live_read_only=True)
    kb = KnowledgeBaseService()
    return SimpleNamespace(
        settings=settings,
        kb=kb,
        connector=SimpleNamespace(test_connection=lambda: {"connected": True, "sap_release": "758", "system_id": "S3D"}),
        req_analyzer=RequirementAnalyzer(settings),
        gap_analyzer=GapAnalyzer,
        planner=ArchitecturePlanner(kb),
        validator=ValidationEngine(),
        renderer=CubeTemplateRenderer(),
        static_validator=ValidationEngine(),
    )


def test_workflow_orchestrator_auto_progresses_to_final_review() -> None:
    ddl = """
    @VDM.viewType: #BASIC
    @Analytics.dataCategory: #FACT
    define view entity I_BillingItemFact as select from vbrp {
      key BillingDocument,
      key BillingDocumentItem,
      SalesOrganization,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      NetAmount,
      TransactionCurrency
    }
    """
    orch = WorkflowOrchestrator(_make_services())
    s = orch.create_session(
        basic_view_name="I_BILLINGITEMFACT",
        business_requirement="Analyze net amount by sales organization.",
        offline_ddl=ddl,
    )
    res = orch.run_until_pause_or_done(s.workflow_id)
    assert res.overall_status == WorkflowStageStatus.WAITING_FOR_APPROVAL, (
        f"stage={res.current_stage} errors={res.stages[res.current_stage].blocking_errors}"
    )
    assert res.stages["code_generation"].status == WorkflowStageStatus.SUCCESS
    assert res.stages["static_validation"].status in (
        WorkflowStageStatus.SUCCESS,
        WorkflowStageStatus.SUCCESS_WITH_WARNINGS,
    )
    assert res.stages["final_review"].requires_approval is True
    ddl_code = res.context.get("ddl_code", "")
    assert isinstance(ddl_code, str) and len(ddl_code) > 0
    assert "SalesOrganization" in ddl_code
    assert "NetAmount" in ddl_code
    assert "TransactionCurrency" in ddl_code
    assert res.context.get("artifact", {}).get("source_hash")


def test_workflow_orchestrator_blocks_on_missing_mandatory_field() -> None:
    ddl = """
    @VDM.viewType: #BASIC
    @Analytics.dataCategory: #FACT
    define view entity I_BillingItemFact as select from vbrp {
      key BillingDocument,
      key BillingDocumentItem,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      NetAmount,
      TransactionCurrency
    }
    """
    orch = WorkflowOrchestrator(_make_services())
    s = orch.create_session(
        basic_view_name="I_BILLINGITEMFACT",
        business_requirement="Analyze net amount by warehouse bin.",
        offline_ddl=ddl,
    )
    res = orch.run_until_pause_or_done(s.workflow_id)
    assert res.overall_status == WorkflowStageStatus.BLOCKED, (
        f"stage={res.current_stage} errors={res.stages[res.current_stage].blocking_errors}"
    )
    assert res.stages["code_generation"].status == WorkflowStageStatus.PENDING


def test_workflow_orchestrator_pause_and_cancel() -> None:
    orch = WorkflowOrchestrator(_make_services())
    s = orch.create_session(
        basic_view_name="I_BILLINGITEMFACT",
        business_requirement="Analyze net amount by sales organization.",
        offline_ddl="@VDM.viewType: #BASIC\ndefine view entity I_BillingItemFact as select from vbrp { key BillingDocument, NetAmount }",
    )
    paused = orch.pause(s.workflow_id)
    assert paused is not None
    assert paused.overall_status == WorkflowStageStatus.WAITING_FOR_USER
    cancelled = orch.cancel(s.workflow_id)
    assert cancelled is not None
    assert cancelled.overall_status == WorkflowStageStatus.CANCELLED
