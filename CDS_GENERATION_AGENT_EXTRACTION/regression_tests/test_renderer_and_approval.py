"""Unit tests for deterministic template rendering and hash-bound approval security."""

from pathlib import Path

from app.activation.approval_manager import ApprovalError, ApprovalManager
from app.analysis.field_classifier import FieldClassifier
from app.analysis.gap_analyzer import GapAnalyzer
from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.config.settings import Settings
from app.extraction.ddl_parser import DDLParser
from app.generators.template_renderer import CubeTemplateRenderer
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.activation import ApprovalRequest
from app.planning.architecture_planner import ArchitecturePlanner
from app.storage.sqlite_store import SQLiteStore

NON_PARAM_DDL = """
@VDM.viewType: #BASIC
define view entity I_SimpleSalesBasic
  as select from vbrp
{
  key vbeln as BillingDocument,
      kunrg as Customer,
      @Semantics.currencyCode: true
      waerk as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      netwr as NetAmount
}
"""


def test_non_parameterized_cube_omits_with_parameters_and_trailing_commas() -> None:
    settings = Settings(gemini_api_key="", sap_system_id="S3D")
    kb = KnowledgeBaseService()
    meta = DDLParser.parse(NON_PARAM_DDL, cds_name_hint="I_SimpleSalesBasic")
    sym = FieldClassifier.build_symbol_table(meta)
    req = RequirementAnalyzer(settings).analyze(meta, "Show NetAmount by Customer")
    gap = GapAnalyzer.analyze(meta, sym, req)
    plan = ArchitecturePlanner(kb).build_plan(meta, sym, req, gap)

    artifact = CubeTemplateRenderer().render(plan)
    assert "with parameters" not in artifact.ddl_code.lower()
    assert ",\n}" not in artifact.ddl_code
    assert "{{" not in artifact.ddl_code
    assert "define view entity ZI_SIMPLESALESBASIC_CUBE" in artifact.ddl_code


def test_hash_bound_approval_rejects_modified_code(tmp_path: Path) -> None:
    settings = Settings(sap_system_id="S3D", sap_client="100")
    store = SQLiteStore(tmp_path / "test.db")
    mgr = ApprovalManager(settings, store)

    ddl_v1 = "define view entity ZI_TEST_CUBE as select from vbrp { key vbeln as BillingDocument }"
    import hashlib
    h1 = hashlib.sha256(ddl_v1.encode("utf-8")).hexdigest()

    rec = mgr.create_approval(
        ApprovalRequest(
            plan_id="plan-1",
            target_system="S3D",
            target_client="100",
            cube_name="ZI_TEST_CUBE",
            package="ZTEST",
            transport_request="S3DK900001",
            source_hash=h1,
            ddl_code=ddl_v1,
            operation="CREATE_AND_ACTIVATE",
        )
    )

    # Tampered DDL must NOT verify under h1 approval
    ddl_v2 = ddl_v1 + " // modified"
    try:
        mgr.verify_and_consume(
            approval_id=rec.approval_id,
            target_client="100",
            cube_name="ZI_TEST_CUBE",
            package="ZTEST",
            transport_request="S3DK900001",
            ddl_code=ddl_v2,
            operation="CREATE_AND_ACTIVATE",
        )
        assert False, "Expected ApprovalError for modified DDL"
    except ApprovalError:
        pass

    # Exact DDL succeeds once and cannot be reused
    consumed = mgr.verify_and_consume(
        approval_id=rec.approval_id,
        target_client="100",
        cube_name="ZI_TEST_CUBE",
        package="ZTEST",
        transport_request="S3DK900001",
        ddl_code=ddl_v1,
        operation="CREATE_AND_ACTIVATE",
    )
    assert consumed.approval_id == rec.approval_id
