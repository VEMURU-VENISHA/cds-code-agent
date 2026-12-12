"""FastAPI router implementing the complete S3D CDS Cube Generation Agent workflow."""

from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.activation import (
    ActivationManager,
    ApprovalError,
    ApprovalManager,
    ErrorCorrectionHandler,
    SAPSyntaxChecker,
)
from app.analysis import (
    CandidateBasicViewFinder,
    FieldClassifier,
    GapAnalyzer,
    RequirementAnalyzer,
    SourceSuitabilityAnalyzer,
)
from app.config import get_settings
from app.connectors import ADTClientError, ADTSessionError, SAPADTConnector
from app.extraction import OnDemandMetadataExtractor
from app.generators import CubeTemplateRenderer
from app.knowledge import KnowledgeBaseService
from app.models import (
    ApprovalRequest,
    CDSViewMetadata,
    CheckStatus,
    CubeGenerationPlan,
    FieldSymbolTable,
    GapAnalysisResult,
    RequirementAnalysisRequest,
    StructuredRequirement,
    VerificationStatus,
)
from app.planning import ArchitecturePlanner
from app.storage import SQLiteStore
from app.testing import FunctionalTestRunner
from app.validators import ValidationContext, ValidationEngine

router = APIRouter(prefix="/api", tags=["CDS Cube Agent"])


class ServiceContainer:
    """Lazy-initialized singleton container for stateless/SQLite-backed services."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.store = SQLiteStore(self.settings.resolved_db_path())
        self.kb = KnowledgeBaseService()
        self.connector = SAPADTConnector(self.settings)
        self.extractor = OnDemandMetadataExtractor(self.settings, self.connector, self.store)
        self.req_analyzer = RequirementAnalyzer(self.settings)
        self.planner = ArchitecturePlanner(self.kb)
        self.renderer = CubeTemplateRenderer()
        self.validation_engine = ValidationEngine()
        self.approval_manager = ApprovalManager(self.settings, self.store)
        self.error_handler = ErrorCorrectionHandler(
            self.kb, max_attempts=self.settings.auto_correction_max_attempts
        )
        self.syntax_checker = SAPSyntaxChecker(self.settings, self.connector, self.error_handler)
        self.activation_manager = ActivationManager(
            self.settings, self.connector, self.approval_manager, self.error_handler, self.store
        )
        self.functional_runner = FunctionalTestRunner(self.settings, self.connector)


_services: ServiceContainer | None = None


def services() -> ServiceContainer:
    global _services
    if _services is None:
        _services = ServiceContainer()
    return _services


# ---- Request DTOs ----

class ParseDDLRequest(BaseModel):
    cds_name: str
    ddl_source: str


class MappingValidateRequest(BaseModel):
    basic_view: CDSViewMetadata
    requirement: StructuredRequirement


class PlanBuildRequest(BaseModel):
    basic_view: CDSViewMetadata
    requirement: StructuredRequirement
    cube_name: Optional[str] = None


class PlanApproveRequest(BaseModel):
    plan: CubeGenerationPlan
    approved_by: str = "USER"


class GenerateOrValidateRequest(BaseModel):
    basic_view: CDSViewMetadata
    requirement: StructuredRequirement
    plan: CubeGenerationPlan
    ddl_code: Optional[str] = None


class SAPCheckRequest(BaseModel):
    cube_name: str


class CubeWriteRequest(BaseModel):
    approval_id: str
    cube_name: str
    description: str = "Analytical Cube CDS View"
    package: str
    transport_request: str
    ddl_code: str


class PreviewRequest(BaseModel):
    row_count: int = Field(default=50, ge=1, le=500)


class FunctionalTestRequest(BaseModel):
    plan: Optional[CubeGenerationPlan] = None
    parameters: Optional[dict[str, str]] = None


# ---- Endpoints ----

@router.get("/health")
def health() -> dict[str, Any]:
    s = services()
    return {
        "status": "ok",
        "system_id": s.settings.sap_system_id,
        "read_only": s.settings.sap_live_read_only,
        "knowledge_base": s.kb.summary(),
    }


@router.get("/knowledge/summary")
def knowledge_summary() -> dict[str, Any]:
    s = services()
    return {
        "summary": s.kb.summary(),
        "rules": [r.model_dump() for r in s.kb.rules],
        "formulas": [f.model_dump() for f in s.kb.formulas],
        "known_errors": [e.model_dump() for e in s.kb.known_errors],
    }


@router.get("/knowledge/unified")
def unified_knowledge_summary(release: str = "2023", layer: Optional[str] = None) -> dict[str, Any]:
    from app.knowledge.unified_loader import UnifiedKnowledgeLoader

    loader = UnifiedKnowledgeLoader()
    return {
        "summary": loader.summary(),
        "release": release,
        "layer": layer,
        "annotations_count": len(loader.get_annotations(release, layer)),
        "functions_count": len(loader.get_functions(release)),
        "kpis_count": len(loader.get_kpis(release)),
        "graph": {
            "nodes": len(loader.get_graph()["nodes"]),
            "edges": len(loader.get_graph()["edges"]),
        },
    }


@router.get("/sap/status")
def sap_status() -> dict[str, Any]:
    return services().settings.redacted_summary()


@router.post("/sap/test-connection")
def sap_test_connection() -> dict[str, Any]:
    return services().connector.test_connection()


@router.get("/sap/endpoints")
def sap_endpoints_registry() -> dict[str, Any]:
    return {"endpoints": services().connector.registry.summary()}


@router.get("/sap/packages")
def sap_packages(query: str = "Z*") -> dict[str, Any]:
    s = services()
    missing = s.settings.missing_sap_connection_fields()
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"S3D connection incomplete ({', '.join(missing)}).",
        )
    try:
        items = s.connector.client.search_repository(query=query, object_type="DEVC/K", max_results=25)
        return {"packages": items}
    except (ADTSessionError, ADTClientError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/sap/transports")
def sap_transports() -> dict[str, Any]:
    s = services()
    missing = s.settings.missing_sap_connection_fields()
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"S3D connection incomplete ({', '.join(missing)}).",
        )
    try:
        items = s.connector.get_transport_requests()
        return {"transports": items}
    except (ADTSessionError, ADTClientError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/cds/candidates")
def find_candidate_basic_views(pattern: Optional[str] = None, limit: int = 5) -> dict[str, Any]:
    s = services()
    missing = s.settings.missing_sap_connection_fields()
    if missing:
        raise HTTPException(status_code=400, detail=f"S3D connection incomplete ({', '.join(missing)}).")
    patterns = [pattern] if pattern else None
    return {"candidates": CandidateBasicViewFinder.find_candidates(s.connector, query_patterns=patterns, limit=limit)}


@router.get("/cds/{name}/metadata")
def get_cds_metadata(name: str, force_refresh: bool = False) -> dict[str, Any]:
    s = services()
    missing = s.settings.missing_sap_connection_fields()
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"Live S3D ADT retrieval requires {', '.join(missing)} in .env. Use POST /api/cds/parse-ddl for offline DDL inspection.",
        )
    try:
        meta = s.extractor.get_cds_view_metadata(name, force_refresh=force_refresh)
        sym = FieldClassifier.build_symbol_table(meta)
        suit = SourceSuitabilityAnalyzer.evaluate(meta, sym)
        return {"metadata": meta.model_dump(), "symbol_table": sym.model_dump(), "suitability": suit.model_dump()}
    except (ADTSessionError, ADTClientError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


class SuitabilityRequest(BaseModel):
    basic_view: CDSViewMetadata
    allow_reviewed_override: bool = False
    override_justification: Optional[str] = None


@router.post("/cds/suitability")
def check_source_suitability(req: SuitabilityRequest) -> dict[str, Any]:
    sym = FieldClassifier.build_symbol_table(req.basic_view)
    suit = SourceSuitabilityAnalyzer.evaluate(
        req.basic_view,
        sym,
        allow_reviewed_override=req.allow_reviewed_override,
        override_justification=req.override_justification,
    )
    return suit.model_dump()


@router.post("/cds/parse-ddl")
def parse_provided_ddl(req: ParseDDLRequest) -> dict[str, Any]:
    """Parse user-supplied Basic View DDL offline; explicitly marked VerificationStatus.UNKNOWN."""
    s = services()
    meta = s.extractor.parse_provided_ddl(
        ddl_source=req.ddl_source,
        cds_name_hint=req.cds_name,
        verification_status=VerificationStatus.UNKNOWN,
    )
    sym = FieldClassifier.build_symbol_table(meta)
    suit = SourceSuitabilityAnalyzer.evaluate(meta, sym)
    return {"metadata": meta.model_dump(), "symbol_table": sym.model_dump(), "suitability": suit.model_dump()}


@router.post("/requirements/analyze")
def analyze_requirement(
    req: RequirementAnalysisRequest,
    basic_view: Optional[CDSViewMetadata] = None,
) -> dict[str, Any]:
    """Analyze natural-language requirement against retrieved or supplied Basic View metadata."""
    s = services()
    if basic_view is None:
        missing = s.settings.missing_sap_connection_fields()
        if missing:
            raise HTTPException(
                status_code=400,
                detail="Provide basic_view metadata payload or configure S3D connection in .env.",
            )
        basic_view = s.extractor.get_cds_view_metadata(req.basic_view_name)

    structured = s.req_analyzer.analyze(
        basic_view=basic_view,
        business_requirement=req.business_requirement,
        override_json=req.override_json,
    )
    sym = FieldClassifier.build_symbol_table(basic_view)
    gap = GapAnalyzer.analyze(basic_view, sym, structured)
    return {
        "requirement": structured.model_dump(),
        "symbol_table": sym.model_dump(),
        "gap_analysis": gap.model_dump(),
    }


@router.post("/mapping/validate")
def validate_mapping(req: MappingValidateRequest) -> GapAnalysisResult:
    sym = FieldClassifier.build_symbol_table(req.basic_view)
    return GapAnalyzer.analyze(req.basic_view, sym, req.requirement)


@router.post("/cube/plan")
def build_cube_plan(req: PlanBuildRequest) -> dict[str, Any]:
    s = services()
    sym = FieldClassifier.build_symbol_table(req.basic_view)
    gap = GapAnalyzer.analyze(req.basic_view, sym, req.requirement)
    plan = s.planner.build_plan(
        basic_view=req.basic_view,
        symbol_table=sym,
        req=req.requirement,
        gap=gap,
        cube_name=req.cube_name,
        target_system=s.settings.sap_system_id,
        connector=s.connector if getattr(s.connector, "_last_verified", None) else None,
    )
    ctx = ValidationContext(
        settings=s.settings,
        kb=s.kb,
        basic_view=req.basic_view,
        symbol_table=sym,
        requirement=req.requirement,
        gap=gap,
        plan=plan,
    )
    report = s.validation_engine.run_pre_generation(ctx)
    plan.validation_results = [r.model_dump() for r in report.results]
    s.store.save_plan(
        plan_id=plan.plan_id,
        target_system=plan.target_system,
        source_view=plan.source_view,
        cube_name=plan.cube_name,
        approved=False,
        plan_json=plan.model_dump_json(),
    )
    s.store.save_validation_report(
        plan_id=plan.plan_id,
        cube_name=plan.cube_name,
        overall_status=report.overall_status.value,
        report_json=report.model_dump_json(),
    )
    return {"plan": plan.model_dump(), "gap_analysis": gap.model_dump(), "validation_report": report.model_dump()}


@router.post("/cube/plan/approve")
def approve_cube_plan(req: PlanApproveRequest) -> CubeGenerationPlan:
    s = services()
    if req.plan.unresolved_requirements:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot approve plan with unresolved mandatory requirements: {', '.join(req.plan.unresolved_requirements)}",
        )
    req.plan.approved = True
    req.plan.approved_at = datetime.now(timezone.utc)
    req.plan.approved_by = req.approved_by
    s.store.save_plan(
        plan_id=req.plan.plan_id,
        target_system=req.plan.target_system,
        source_view=req.plan.source_view,
        cube_name=req.plan.cube_name,
        approved=True,
        plan_json=req.plan.model_dump_json(),
    )
    return req.plan


@router.post("/cube/generate")
def generate_cube_code(req: GenerateOrValidateRequest) -> dict[str, Any]:
    s = services()
    sym = FieldClassifier.build_symbol_table(req.basic_view)
    gap = GapAnalyzer.analyze(req.basic_view, sym, req.requirement)
    ctx = ValidationContext(
        settings=s.settings,
        kb=s.kb,
        basic_view=req.basic_view,
        symbol_table=sym,
        requirement=req.requirement,
        gap=gap,
        plan=req.plan,
    )
    pre_report = s.validation_engine.run_pre_generation(ctx)
    if not pre_report.can_proceed_to_generation:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Pre-generation validation failed; Cube DDL generation blocked.",
                "validation_report": pre_report.model_dump(),
            },
        )
    artifact = s.renderer.render(req.plan)
    full_report = s.validation_engine.run_full(ctx, artifact.ddl_code)
    s.store.save_validation_report(
        plan_id=req.plan.plan_id,
        cube_name=req.plan.cube_name,
        overall_status=full_report.overall_status.value,
        report_json=full_report.model_dump_json(),
    )
    return {
        "artifact": artifact.model_dump(),
        "validation_report": full_report.model_dump(),
        "sap_syntax_check": {
            "status": CheckStatus.NOT_RUN.value,
            "message": "SAP syntax check has not been executed yet.",
        },
    }


@router.post("/cube/validate")
def validate_cube_code(req: GenerateOrValidateRequest) -> dict[str, Any]:
    s = services()
    sym = FieldClassifier.build_symbol_table(req.basic_view)
    gap = GapAnalyzer.analyze(req.basic_view, sym, req.requirement)
    ctx = ValidationContext(
        settings=s.settings,
        kb=s.kb,
        basic_view=req.basic_view,
        symbol_table=sym,
        requirement=req.requirement,
        gap=gap,
        plan=req.plan,
    )
    report = s.validation_engine.run_full(ctx, req.ddl_code)
    return report.model_dump()


@router.post("/cube/sap-check")
def run_sap_syntax_check(req: SAPCheckRequest) -> dict[str, Any]:
    res = services().syntax_checker.check_existing_object(req.cube_name)
    return res.model_dump()


@router.post("/cube/creation/approve")
def approve_sap_creation(req: ApprovalRequest) -> dict[str, Any]:
    try:
        record = services().approval_manager.create_approval(req)
        return record.model_dump()
    except ApprovalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/cube/create")
def create_cube_in_sap(req: CubeWriteRequest) -> dict[str, Any]:
    res = services().activation_manager.create_and_activate(
        approval_id=req.approval_id,
        cube_name=req.cube_name,
        description=req.description,
        package=req.package,
        transport_request=req.transport_request,
        ddl_code=req.ddl_code,
        activate=False,
    )
    return res.model_dump()


@router.post("/cube/activate")
def create_and_activate_cube_in_sap(req: CubeWriteRequest) -> dict[str, Any]:
    res = services().activation_manager.create_and_activate(
        approval_id=req.approval_id,
        cube_name=req.cube_name,
        description=req.description,
        package=req.package,
        transport_request=req.transport_request,
        ddl_code=req.ddl_code,
        activate=True,
    )
    return res.model_dump()


@router.get("/cube/{name}/verification")
def verify_cube_in_sap(name: str) -> dict[str, Any]:
    s = services()
    missing = s.settings.missing_sap_connection_fields()
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"S3D connection incomplete ({', '.join(missing)}).",
        )
    try:
        return s.connector.verify_active_object(name)
    except (ADTSessionError, ADTClientError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/cube/{name}/preview")
def preview_cube(name: str, req: PreviewRequest) -> dict[str, Any]:
    return services().functional_runner.preview_cube(name, row_count=req.row_count)


@router.post("/cube/{name}/functional-tests")
def functional_tests(name: str, req: FunctionalTestRequest) -> dict[str, Any]:
    return services().functional_runner.run_functional_suite(
        cube_name=name, plan=req.plan, parameters=req.parameters
    )


_orchestrator: Optional[Any] = None


def _get_orchestrator() -> Any:
    global _orchestrator
    if _orchestrator is None:
        from app.workflow.orchestrator import WorkflowOrchestrator
        _orchestrator = WorkflowOrchestrator(services())
    return _orchestrator


@router.post("/workflow/start")
def workflow_start(req: dict[str, Any]) -> dict[str, Any]:
    from app.workflow.models import StartWorkflowRequest

    parsed = StartWorkflowRequest.model_validate(req)
    orch = _get_orchestrator()
    session = orch.create_session(
        basic_view_name=parsed.basic_view_name,
        business_requirement=parsed.business_requirement,
        desired_cube_name=parsed.desired_cube_name,
        offline_ddl=parsed.offline_ddl,
    )
    updated = orch.run_until_pause_or_done(session.workflow_id)
    return updated.model_dump()


@router.get("/workflow/{workflow_id}")
def workflow_status(workflow_id: str) -> dict[str, Any]:
    s = _get_orchestrator().get_session(workflow_id)
    if not s:
        raise HTTPException(status_code=404, detail=f"Workflow {workflow_id} not found.")
    return s.model_dump()


@router.post("/workflow/{workflow_id}/pause")
def workflow_pause(workflow_id: str) -> dict[str, Any]:
    s = _get_orchestrator().pause(workflow_id)
    if not s:
        raise HTTPException(status_code=404, detail=f"Workflow {workflow_id} not found.")
    return s.model_dump()


@router.post("/workflow/{workflow_id}/resume")
def workflow_resume(workflow_id: str) -> dict[str, Any]:
    orch = _get_orchestrator()
    if not orch.get_session(workflow_id):
        raise HTTPException(status_code=404, detail=f"Workflow {workflow_id} not found.")
    return orch.run_until_pause_or_done(workflow_id).model_dump()


@router.post("/workflow/{workflow_id}/cancel")
def workflow_cancel(workflow_id: str) -> dict[str, Any]:
    s = _get_orchestrator().cancel(workflow_id)
    if not s:
        raise HTTPException(status_code=404, detail=f"Workflow {workflow_id} not found.")
    return s.model_dump()
