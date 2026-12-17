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
from app.config import get_settings, reload_settings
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
        self.reload_config()

    def reload_config(self) -> None:
        self.settings = reload_settings()
        self.store = SQLiteStore(self.settings.resolved_db_path())
        self.kb = getattr(self, "kb", None) or KnowledgeBaseService()
        self.connector = SAPADTConnector(self.settings)
        self.extractor = OnDemandMetadataExtractor(self.settings, self.connector, self.store)
        self.req_analyzer = RequirementAnalyzer(self.settings)
        self.planner = getattr(self, "planner", None) or ArchitecturePlanner(self.kb)
        self.renderer = getattr(self, "renderer", None) or CubeTemplateRenderer()
        self.validation_engine = getattr(self, "validation_engine", None) or ValidationEngine()
        self.approval_manager = ApprovalManager(self.settings, self.store)
        self.error_handler = ErrorCorrectionHandler(
            self.kb,
            max_attempts=self.settings.auto_correction_max_attempts,
            settings=self.settings,
            store=self.store,
        )
        self.syntax_checker = SAPSyntaxChecker(self.settings, self.connector, self.error_handler)
        self.activation_manager = ActivationManager(
            self.settings, self.connector, self.approval_manager, self.error_handler, self.store
        )
        self.functional_runner = FunctionalTestRunner(self.settings, self.connector)
        if _orchestrator is not None:
            _orchestrator.store = self.store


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


@router.post("/sap/reload-config")
def sap_reload_config() -> dict[str, Any]:
    s = services()
    s.reload_config()
    return {"reloaded": True, "settings": s.settings.redacted_summary()}


@router.post("/sap/test-connection")
def sap_test_connection() -> dict[str, Any]:
    return services().connector.test_connection()


@router.post("/gemini/test")
def gemini_test_connection() -> dict[str, Any]:
    from app.generators.llm_code_generator import LLMCodeGenerator

    s = services()
    res = LLMCodeGenerator(s.settings).test_connection()
    res["settings"] = {
        "gemini_status": s.settings.gemini_status(),
        "gemini_model": s.settings.gemini_model,
        "gemini_metadata_authorized": s.settings.gemini_metadata_authorized,
        "allow_gemini_metadata": s.settings.allow_gemini_metadata,
        "analysis_mode": s.settings.analysis_mode,
    }
    return res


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


@router.post("/workflow/preflight")
def workflow_preflight(req: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    body = req or {}
    sap_release = str(body.get("sap_release") or "2023")
    require_llm = body.get("require_llm")
    if bool(body.get("reload_config", True)):
        services().reload_config()
    return _get_orchestrator().preflight_live_check(sap_release=sap_release, require_llm=require_llm)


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
        sap_release=parsed.sap_release,
        available_tables=parsed.available_tables,
        available_tables_raw=parsed.available_tables_raw,
        offline_table_metadata=parsed.offline_table_metadata,
        execution_mode=parsed.execution_mode,
        require_llm=parsed.require_llm,
        authorization_policy=parsed.authorization_policy,
    )
    updated = orch.run_until_pause_or_done(session.workflow_id)
    return updated.model_dump()


@router.get("/workflow/history/list")
def workflow_history(limit: int = 25) -> dict[str, Any]:
    return {"sessions": services().store.list_workflow_sessions(limit=limit)}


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
def workflow_resume(workflow_id: str, req: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    orch = _get_orchestrator()
    reload_cfg = bool((req or {}).get("reload_config", True))
    s = orch.resume_from_blocked(workflow_id, reload_config=reload_cfg)
    if not s:
        raise HTTPException(status_code=404, detail=f"Workflow {workflow_id} not found.")
    return s.model_dump()


@router.post("/workflow/{workflow_id}/cancel")
def workflow_cancel(workflow_id: str) -> dict[str, Any]:
    s = _get_orchestrator().cancel(workflow_id)
    if not s:
        raise HTTPException(status_code=404, detail=f"Workflow {workflow_id} not found.")
    return s.model_dump()


@router.post("/workflow/{workflow_id}/retry")
def workflow_retry(workflow_id: str, req: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    stage_id = (req or {}).get("stage_id")
    s = _get_orchestrator().retry_stage(workflow_id, stage_id=stage_id)
    if not s:
        raise HTTPException(status_code=404, detail=f"Workflow {workflow_id} not found.")
    return s.model_dump()


@router.post("/workflow/{workflow_id}/plan/edit")
def workflow_plan_edit(workflow_id: str, req: dict[str, Any]) -> dict[str, Any]:
    from app.workflow.models import PlanEditRequest

    edits = PlanEditRequest.model_validate(req)
    try:
        return _get_orchestrator().edit_plan_and_revalidate(workflow_id, edits).model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/workflow/{workflow_id}/plan/approve")
def workflow_plan_approve(workflow_id: str, req: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    approved_by = str((req or {}).get("approved_by") or "USER")
    try:
        return _get_orchestrator().approve_requirement_plan(workflow_id, approved_by=approved_by).model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/workflow/{workflow_id}/plan/reject")
def workflow_plan_reject(workflow_id: str) -> dict[str, Any]:
    s = _get_orchestrator().pause(workflow_id)
    if not s:
        raise HTTPException(status_code=404, detail=f"Workflow {workflow_id} not found.")
    return s.model_dump()


@router.post("/workflow/{workflow_id}/deploy/approve")
def workflow_deploy_approve(workflow_id: str, req: dict[str, Any]) -> dict[str, Any]:
    package = str(req.get("package") or "").strip()
    transport = str(req.get("transport_request") or "").strip()
    approved_by = str(req.get("approved_by") or "USER")
    if not package or not transport:
        raise HTTPException(status_code=400, detail="Package and transport_request are required for deployment approval.")
    try:
        return _get_orchestrator().approve_and_deploy(
            workflow_id,
            package=package,
            transport_request=transport,
            approved_by=approved_by,
        ).model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/workflow/{workflow_id}/download")
def workflow_download_bundle(workflow_id: str) -> dict[str, Any]:
    s = _get_orchestrator().get_session(workflow_id)
    if not s:
        raise HTTPException(status_code=404, detail=f"Workflow {workflow_id} not found.")
    return {
        "workflow_id": workflow_id,
        "sap_release": s.sap_release,
        "artifacts": s.context.get("generated_artifacts", []),
        "architecture_report": s.context.get("arch_plan", {}),
        "table_selection_report": s.context.get("table_selection", {}),
        "field_mapping_report": s.context.get("gap", {}),
        "relationship_report": s.context.get("relationships", {}),
        "validation_report": {
            "static": s.context.get("static_validation", {}),
            "cross_layer": s.context.get("cross_layer_validation", {}),
        },
        "final_output_summary": s.context.get("final_output_summary", {}),
        "sac_connectivity": "OUT_OF_SCOPE",
        "sac_verification": s.context.get("sac_verification", {}),
    }


@router.post("/tables/parse")
def parse_table_list(req: dict[str, Any]) -> dict[str, Any]:
    from app.extraction.table_extractor import normalize_table_inputs

    raw = req.get("tables") if "tables" in req else req.get("raw", "")
    return normalize_table_inputs(raw or "").model_dump()


@router.post("/tables/upload")
def upload_table_list(req: dict[str, Any]) -> dict[str, Any]:
    import base64
    from app.extraction.table_extractor import parse_uploaded_table_file

    filename = str(req.get("filename") or "tables.txt")
    content_b64 = req.get("content_base64")
    content_text = req.get("content_text")
    if content_b64:
        raw_bytes = base64.b64decode(content_b64)
    else:
        raw_bytes = str(content_text or "").encode("utf-8")
    return parse_uploaded_table_file(filename, raw_bytes).model_dump()


@router.post("/tables/metadata/batch")
def batch_table_metadata(req: dict[str, Any]) -> dict[str, Any]:
    from app.extraction.table_extractor import BatchTableMetadataExtractor

    s = services()
    tables = req.get("tables") or []
    release = str(req.get("sap_release") or "2023")
    force = bool(req.get("force_refresh", False))
    offline_snaps = req.get("offline_table_metadata")
    ext = BatchTableMetadataExtractor(s.settings, s.connector, s.store)
    return ext.extract_batch(tables, sap_release=release, force_refresh=force, offline_snapshots=offline_snaps).model_dump()


@router.post("/tables/select")
def select_tables(req: dict[str, Any]) -> dict[str, Any]:
    from app.analysis.table_selector import TableSelectionAnalyzer
    from app.models.table import TableMetadataRecord

    s = services()
    parsed_req = StructuredRequirement.model_validate(req["requirement"])
    tables = [TableMetadataRecord.model_validate(t) for t in req.get("tables", [])]
    return TableSelectionAnalyzer(s.settings).analyze(parsed_req, tables).model_dump()


@router.post("/relationships/discover")
def discover_relationships(req: dict[str, Any]) -> dict[str, Any]:
    from app.models.table import TableMetadataRecord
    from app.planning.relationship_discovery import RelationshipDiscoveryService

    tables = [TableMetadataRecord.model_validate(t) for t in req.get("tables", [])]
    sel = req.get("selected_tables")
    return RelationshipDiscoveryService.discover(tables, selected_tables=sel, connector=services().connector).model_dump()


@router.post("/release/context")
def build_release_context(req: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    from app.knowledge.release_context import ReleaseContextService

    s = services()
    rel = str((req or {}).get("selected_release") or "2023")
    check_live = bool((req or {}).get("check_live", False))
    conn_res = s.connector.test_connection() if check_live else None
    return ReleaseContextService().build_context(
        selected_release=rel,
        connection_result=conn_res,
        sap_system_id=s.settings.sap_system_id,
        sap_client=s.settings.sap_client,
        sap_live_read_only=s.settings.sap_live_read_only,
    ).model_dump()


@router.get("/templates")
def list_templates(layer: Optional[str] = None, release: str = "2023") -> dict[str, Any]:
    from app.knowledge.template_registry import TemplateRegistry

    reg = TemplateRegistry()
    if layer:
        items = [t.model_dump() for t in reg.list_by_layer(layer, release=release)]
    else:
        items = [t.model_dump() for t in reg.templates if release in t.supported_sap_releases]
    return {"release": release, "count": len(items), "templates": items, "summary": reg.summary()}


@router.get("/knowledge/object-types")
def list_cds_object_types(release: Optional[str] = None) -> dict[str, Any]:
    from app.knowledge.compatibility_engine import CompatibilityEngine

    otypes = CompatibilityEngine.list_object_types()
    if release:
        otypes = [
            {**ot, "release_status": ot.get("release_support", {}).get(release, "UNKNOWN")}
            for ot in otypes
        ]
    return {"release": release or "ALL", "count": len(otypes), "object_types": otypes}


@router.get("/knowledge/coverage")
def get_knowledge_coverage_report(release: Optional[str] = None) -> dict[str, Any]:
    from app.knowledge.coverage_report import generate_knowledge_coverage_report

    return generate_knowledge_coverage_report(release=release)


@router.get("/knowledge/explorer")
def get_knowledge_explorer(
    release: str = "2023",
    layer: Optional[str] = None,
    object_type: Optional[str] = None,
) -> dict[str, Any]:
    from pathlib import Path
    from app.knowledge.compatibility_engine import CompatibilityEngine
    from app.knowledge.datatypes_casts_registry import ABAP_DATA_TYPES, CAST_MATRIX
    from app.knowledge.formulas_registry import FormulaRegistry
    from app.knowledge.functions_expressions_registry import CDS_FUNCTION_SIGNATURES, check_function_usage
    from app.knowledge.parameters_registry import PARAMETER_CATALOG
    from app.knowledge.template_registry import TemplateRegistry
    from app.knowledge.unified_loader import UnifiedKnowledgeLoader

    s = services()
    tmpl_reg = TemplateRegistry()
    formula_reg = FormulaRegistry()
    loader = UnifiedKnowledgeLoader()
    bundle = loader.load_bundle(release=release)

    templates = tmpl_reg.list_by_layer(layer, release=release) if layer else [
        t for t in tmpl_reg.templates if release in t.supported_sap_releases
    ]
    if object_type:
        templates = [
            t for t in templates
            if object_type.upper() in str(t.applicable_cds_definition_type).upper()
            or object_type.upper() in t.applicable_cds_layer.upper()
            or object_type.upper() in t.template_id.upper()
        ]

    annotations = [r.model_dump() for r in s.kb.get_rules_by_registry("annotations")]
    if layer:
        annotations = [
            a for a in annotations
            if any(str(al).upper() in (layer.upper(), "COMMON") for al in a.get("applicable_layers", []))
        ]

    formulas = [f.model_dump() for f in formula_reg.list_for_release(release=release, layer=layer)]
    parameters = [p.model_dump() for p in PARAMETER_CATALOG]
    functions = [
        {**sig, "compatibility": check_function_usage(fn_name, release=release)}
        for fn_name, sig in CDS_FUNCTION_SIGNATURES.items()
    ]
    data_types = list(ABAP_DATA_TYPES.values())
    errors = [e.model_dump() for e in s.kb.known_errors]
    object_types = CompatibilityEngine.list_object_types()

    repo_root = Path(__file__).resolve().parents[3]
    ref_dir = repo_root / "reference_examples"
    ref_files = []
    if ref_dir.exists():
        for fpath in sorted(ref_dir.rglob("*")):
            if fpath.is_file():
                ref_files.append(
                    {
                        "name": fpath.name,
                        "relative_path": str(fpath.relative_to(repo_root)),
                        "size_bytes": fpath.stat().st_size,
                        "preview": fpath.read_text(encoding="utf-8", errors="ignore")[:1200],
                    }
                )

    tmpl_payload = []
    for t in templates:
        ok, missing = tmpl_reg.is_generation_ready(t)
        tmpl_payload.append(
            {
                **t.model_dump(),
                "name": t.template_name,
                "description": t.template_description,
                "cds_layer": t.applicable_cds_layer,
                "required_inputs": t.required_fields,
                "known_errors": t.known_error_conditions,
                "generation_ready": ok,
                "missing_fields": missing,
            }
        )

    return {
        "release": release,
        "layer_filter": layer or "ALL",
        "object_type_filter": object_type or "ALL",
        "templates": tmpl_payload,
        "annotations": annotations,
        "consolidated_annotation_count": len(bundle.get("annotations", [])),
        "formulas": formulas,
        "parameters": parameters,
        "functions": functions,
        "data_types": data_types,
        "cast_matrix": CAST_MATRIX,
        "errors": errors,
        "object_types": object_types,
        "reference_examples": ref_files,
        "external_archives_present": {
            "Sales Performance-1.zip": (repo_root / "Sales Performance-1.zip").exists(),
            "Collections_Spec_Package.zip": (repo_root / "Collections_Spec_Package.zip").exists(),
        },
        "offline_notice": "Knowledge explorer combines documentation-verified and offline-tested rules; SAP live verification remains SAP_VERIFICATION_PENDING.",
    }


@router.get("/workflow/{workflow_id}/context-inspector")
def get_workflow_context_inspector(workflow_id: str) -> dict[str, Any]:
    s = _get_orchestrator().get_session(workflow_id)
    if not s:
        raise HTTPException(status_code=404, detail=f"Workflow '{workflow_id}' not found.")
    artifacts = s.context.get("generated_artifacts", [])
    inspected_objects = []
    for a in artifacts:
        gctx = dict(a.get("generation_context") or {})
        inspected_objects.append(
            {
                "object_name": a.get("object_name"),
                "cds_layer": a.get("cds_layer"),
                "object_type": a.get("object_type"),
                "generation_engine": a.get("generation_engine"),
                "template_ids_used": a.get("template_ids_used", []),
                "knowledge_rules_used": a.get("knowledge_rules_used", []),
                "sap_verified": False,
                "ddl_source": a.get("ddl_source", ""),
                "prompt_preview": a.get("prompt_preview") or gctx.get("prompt_preview", ""),
                "generation_context": gctx,
            }
        )
    return {
        "workflow_id": workflow_id,
        "sap_release": s.sap_release,
        "approval_hash": s.approval_hash,
        "secrets_sanitized": True,
        "objects": inspected_objects,
        "validation_20_stage": s.context.get("validation_20_stage") or s.context.get("static_validation", {}),
        "cross_layer_validation": s.context.get("cross_layer_validation", {}),
        "field_lineage": s.context.get("field_lineage", []),
        "kpi_lineage": s.context.get("kpi_lineage", []),
        "error_correction_attempts": s.context.get("error_correction_attempts", []),
    }


@router.get("/offline-lab/fixtures")
def list_offline_lab_fixtures() -> dict[str, Any]:
    from app.testing.offline_lab import OfflineGenerationLab

    lab = OfflineGenerationLab(settings=services().settings, kb=services().kb)
    return {"OFFLINE_TEST_ONLY": True, "DEPLOYMENT_ALLOWED": False, "fixtures": lab.list_fixtures()}


@router.post("/offline-lab/run")
def run_offline_lab_experiment(req: dict[str, Any]) -> dict[str, Any]:
    from app.testing.offline_lab import OfflineGenerationLab

    lab = OfflineGenerationLab(settings=services().settings, kb=services().kb)
    return lab.run_experiment(
        fixture_id=str(req.get("fixture_id") or "SALES_PERFORMANCE"),
        sap_release=str(req.get("sap_release") or "2023"),
        template_id=req.get("template_id"),
        layer=req.get("layer"),
        mode=str(req.get("mode") or "DETERMINISTIC"),
        run_error_correction=bool(req.get("run_error_correction", True)),
    )


@router.post("/offline-lab/mutate")
def run_offline_lab_mutations(req: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    from app.testing.offline_lab import OfflineGenerationLab

    lab = OfflineGenerationLab(settings=services().settings, kb=services().kb)
    rel = str((req or {}).get("sap_release") or "2023")
    return lab.run_mutation_suite(release=rel)


@router.post("/offline-lab/formula-math-test")
def run_offline_formula_math_suite() -> dict[str, Any]:
    from app.testing.offline_lab import OfflineGenerationLab

    lab = OfflineGenerationLab(settings=services().settings, kb=services().kb)
    return lab.run_formula_math_suite()

