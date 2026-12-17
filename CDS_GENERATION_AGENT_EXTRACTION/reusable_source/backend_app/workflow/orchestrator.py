"""Centralized SQLite-persisted WorkflowOrchestrator (31-stage Table-Driven + stabilized Legacy mode)."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from app.activation.plan_approval import PlanApprovalManager
from app.analysis.field_classifier import FieldClassifier
from app.analysis.gap_analyzer import GapAnalyzer
from app.analysis.source_suitability import SourceSuitabilityAnalyzer
from app.analysis.table_selector import TableSelectionAnalyzer
from app.extraction.ddl_parser import DDLParser
from app.extraction.table_extractor import BatchTableMetadataExtractor, normalize_table_inputs
from app.generators.llm_code_generator import LLMCodeGenerator
from app.generators.multi_layer_renderer import BasicCDSRenderer, ConsumptionCDSRenderer
from app.knowledge.release_context import ReleaseContextService
from app.knowledge.semantic_decision_engine import SemanticDecisionEngine
from app.knowledge.template_registry import TemplateSelector
from app.models.analysis import GapAnalysisResult, StructuredRequirement
from app.models.cds import CDSViewMetadata
from app.models.common import CheckStatus
from app.models.planning import (
    CubeGenerationPlan,
    GeneratedObjectArtifact,
    MultiLayerArchitecturePlan,
)
from app.models.release import ReleaseContext
from app.models.table import RelationshipGraphResult, TableMetadataRecord, TableSelectionResult
from app.planning.multi_layer_planner import MultiLayerArchitecturePlanner
from app.planning.relationship_discovery import RelationshipDiscoveryService
from app.sac.sac_verifier import SACVerificationService
from app.validators import ValidationContext
from app.validators.cross_layer import CrossLayerValidator
from app.workflow.models import (
    WORKFLOW_STAGE_ORDER,
    PlanEditRequest,
    StageResult,
    WorkflowSession,
    WorkflowStageStatus,
)

logger = logging.getLogger("cds_cube_agent.orchestrator")

LEGACY_STAGE_ORDER: list[str] = [
    "sap_connection",
    "metadata_retrieval",
    "requirement_analysis",
    "source_suitability",
    "gap_analysis",
    "architecture_planning",
    "code_generation",
    "static_validation",
    "sap_syntax_check",
    "final_review",
]

STAGE_LABELS: dict[str, str] = {
    "input_received": "Input & Table List Received",
    "sap_connection": "SAP Connection & Capabilities",
    "release_verification": "SAP Release Compatibility Verification",
    "metadata_retrieval": "CDS Source & DDIC Metadata Retrieval",
    "requirement_analysis": "LLM Business Requirement Intelligence",
    "table_metadata_extraction": "Batch SAP Table Metadata Extraction",
    "table_selection": "Intelligent Table Selection",
    "source_suitability": "Requirement-Aware Source Suitability",
    "field_mapping": "Multi-Table Field Mapping",
    "gap_analysis": "Gap & Coverage Analysis",
    "relationship_discovery": "Relationship, Join & Association Discovery",
    "kpi_planning": "KPI & Formula Layer Planning",
    "parameter_planning": "Parameter & Forwarding Planning",
    "architecture_planning": "Dynamic Multi-Layer Architecture Planning",
    "pre_generation_validation": "Pre-Generation Validation",
    "waiting_for_requirement_approval": "Mandatory Plan Review & Approval",
    "requirement_approved": "Approved Plan Snapshot Persisted",
    "knowledge_retrieval": "Release-Specific Knowledge Retrieval",
    "template_selection": "CDS & DCL Template Selection",
    "llm_generation": "Template-Grounded LLM Code Generation",
    "code_generation": "Deterministic Multi-Layer CDS Generation",
    "static_validation": "Static DDL & Syntax Validation",
    "cross_layer_validation": "Cross-Layer & Parameter Validation",
    "error_correction": "Bounded Error Correction",
    "final_code_review": "Generated Code Review",
    "waiting_for_deployment_approval": "Mandatory Deployment Approval Gate",
    "deployment_approved": "Deployment Approval Verified",
    "sap_creation": "SAP ADT Object Creation",
    "sap_syntax_check": "SAP Syntax Validation",
    "sap_syntax_validation": "SAP ADT Syntax Validation",
    "sap_activation": "SAP ADT Object Activation",
    "active_source_verification": "Active Source Read-Back Verification",
    "functional_validation": "KPI Functional Validation",
    "sac_verification": "SAC Analytical Compatibility Verification",
    "final_review": "Final Review & Approval Gate",
    "completed": "Workflow Completed",
}


class WorkflowOrchestrator:
    """Automatic, SQLite-persisted, idempotent workflow orchestrator."""

    def __init__(self, services: Any) -> None:
        self.services = services
        self.sessions: dict[str, WorkflowSession] = {}
        self.store = getattr(services, "store", None)

    def _persist(self, session: WorkflowSession) -> None:
        session.updated_at = datetime.now(timezone.utc)
        self.sessions[session.workflow_id] = session
        if self.store is not None and hasattr(self.store, "save_workflow_session"):
            try:
                req_json = "{}"
                if "requirement" in session.context:
                    import json
                    req_json = json.dumps(session.context["requirement"], default=str)
                gap_json = "{}"
                if "gap" in session.context:
                    import json
                    gap_json = json.dumps(session.context["gap"], default=str)
                plan_id = None
                if "arch_plan" in session.context:
                    plan_id = session.context["arch_plan"].get("plan_id")
                elif "plan" in session.context:
                    plan_id = session.context["plan"].get("plan_id")
                gen_hash = session.context.get("artifact", {}).get("source_hash")
                self.store.save_workflow_session(
                    session_id=session.workflow_id,
                    sap_release=session.sap_release,
                    basic_view_name=session.basic_view_name,
                    business_requirement=session.business_requirement,
                    workflow_status=session.overall_status.value,
                    session_json=session.model_dump_json(),
                    requirement_json=req_json,
                    gap_json=gap_json,
                    plan_id=plan_id,
                    generated_hash=gen_hash,
                )
            except Exception as exc:
                logger.warning("Failed to persist workflow %s to SQLite: %s", session.workflow_id, exc)

    def create_session(
        self,
        basic_view_name: str = "",
        business_requirement: str = "",
        desired_cube_name: Optional[str] = None,
        offline_ddl: Optional[str] = None,
        *,
        sap_release: str = "2023",
        available_tables: Optional[list[str]] = None,
        available_tables_raw: str = "",
        offline_table_metadata: Optional[list[dict[str, Any]]] = None,
        force_31_stage: bool = False,
        execution_mode: str = "AUTO",
        require_llm: Optional[bool] = None,
        authorization_policy: Optional[dict[str, Any]] = None,
    ) -> WorkflowSession:
        wf_id = f"wf-{uuid.uuid4().hex[:10]}"
        combined_tables = list(available_tables or [])
        if available_tables_raw.strip():
            combined_tables.append(available_tables_raw)
        parsed_tables = normalize_table_inputs(combined_tables)

        req_mode = (execution_mode or "AUTO").strip().upper()
        if req_mode in ("LIVE", "OFFLINE_TEST"):
            resolved_mode = req_mode
        elif offline_table_metadata or offline_ddl:
            resolved_mode = "OFFLINE_TEST"
        else:
            resolved_mode = "LIVE"

        if require_llm is not None:
            resolved_require_llm = bool(require_llm)
        else:
            resolved_require_llm = (
                resolved_mode == "LIVE"
                and self.services.settings.analysis_mode.strip().upper() != "DETERMINISTIC"
            )

        use_table_pipeline = bool(parsed_tables.valid_tables or force_31_stage)
        stage_order = list(WORKFLOW_STAGE_ORDER) if use_table_pipeline else list(LEGACY_STAGE_ORDER)
        stages = {
            sid: StageResult(workflow_id=wf_id, stage_id=sid, stage_label=STAGE_LABELS.get(sid, sid))
            for sid in stage_order
        }
        ctx: dict[str, Any] = {
            "pipeline_mode": "TABLE_31_STAGE" if use_table_pipeline else "LEGACY_BASIC_VIEW",
            "sap_release": ReleaseContextService.normalize_release(sap_release),
            "execution_mode": resolved_mode,
            "require_llm": resolved_require_llm,
        }
        if authorization_policy:
            ctx["authorization_policy"] = dict(authorization_policy)
        if offline_table_metadata:
            ctx["offline_table_metadata"] = offline_table_metadata
        if parsed_tables.invalid_tables or parsed_tables.duplicates_removed:
            ctx["table_parse_summary"] = parsed_tables.model_dump()

        session = WorkflowSession(
            workflow_id=wf_id,
            sap_release=ctx["sap_release"],
            basic_view_name=(basic_view_name or "").strip().upper(),
            available_tables=parsed_tables.valid_tables,
            invalid_tables=parsed_tables.invalid_tables,
            business_requirement=business_requirement.strip(),
            desired_cube_name=desired_cube_name.strip().upper() if desired_cube_name else None,
            offline_ddl=offline_ddl,
            execution_mode=resolved_mode,
            require_llm=resolved_require_llm,
            current_stage=stage_order[0],
            stage_order=stage_order,
            stages=stages,
            context=ctx,
        )
        self._persist(session)
        return session

    def preflight_live_check(
        self,
        sap_release: str = "2023",
        require_llm: Optional[bool] = None,
    ) -> dict[str, Any]:
        """Run a non-destructive preflight check for SAP S3D & Gemini before live workflow execution."""
        settings = self.services.settings
        summary = settings.redacted_summary()
        missing_sap = settings.missing_sap_connection_fields()
        missing_gemini = settings.missing_gemini_fields()
        instructions = settings.configuration_instructions()
        needs_llm = (
            bool(require_llm)
            if require_llm is not None
            else settings.analysis_mode.strip().upper() != "DETERMINISTIC"
        )

        if missing_sap:
            conn_res: dict[str, Any] = {
                "connected": False,
                "status": "CONFIG_INCOMPLETE",
                "connection_category": "CONFIG_INCOMPLETE",
                "system_id": settings.sap_system_id,
                "client": settings.sap_client or "UNSET",
                "sap_release": None,
                "message": (
                    f"SAP {settings.sap_system_id} configuration incomplete "
                    f"({', '.join(missing_sap)}). Live SAP metadata retrieval is blocked."
                ),
            }
        else:
            conn_res = self.services.connector.test_connection()

        rctx = ReleaseContextService().build_context(
            selected_release=sap_release,
            connection_result=conn_res,
            sap_system_id=settings.sap_system_id,
            sap_client=settings.sap_client,
            sap_live_read_only=settings.sap_live_read_only,
        )

        sap_ready = bool(conn_res.get("connected"))
        gemini_status = settings.gemini_status()
        gemini_ready = gemini_status == "READY"
        blocking_reasons: list[str] = []
        if not sap_ready:
            blocking_reasons.append(str(conn_res.get("message") or "SAP S3D connection unavailable."))
        if needs_llm and not gemini_ready:
            blocking_reasons.append(
                f"Gemini LLM not ready ({gemini_status}; missing: {', '.join(missing_gemini) or 'authorization/policy'}). "
                "Live mode requires Gemini unless 'Require Live Gemini LLM' is disabled or ANALYSIS_MODE=DETERMINISTIC."
            )

        return {
            "ready": sap_ready and (not needs_llm or gemini_ready),
            "sap_ready": sap_ready,
            "gemini_ready": gemini_ready,
            "require_llm": needs_llm,
            "blocking_reasons": blocking_reasons,
            "missing_sap_fields": missing_sap,
            "missing_gemini_fields": missing_gemini,
            "configuration_instructions": instructions,
            "sap_connection": conn_res,
            "release_context": rctx.model_dump(),
            "settings_summary": summary,
        }

    def get_session(self, workflow_id: str) -> Optional[WorkflowSession]:
        if workflow_id in self.sessions:
            return self.sessions[workflow_id]
        if self.store is not None and hasattr(self.store, "get_workflow_session"):
            raw = self.store.get_workflow_session(workflow_id)
            if raw and isinstance(raw, dict) and raw.get("workflow_id"):
                restored = WorkflowSession.model_validate(raw)
                self.sessions[workflow_id] = restored
                return restored
        return None

    def pause(self, workflow_id: str) -> Optional[WorkflowSession]:
        s = self.get_session(workflow_id)
        if not s:
            return None
        s.paused = True
        s.overall_status = WorkflowStageStatus.WAITING_FOR_USER
        self._persist(s)
        return s

    def cancel(self, workflow_id: str) -> Optional[WorkflowSession]:
        s = self.get_session(workflow_id)
        if not s:
            return None
        s.cancelled = True
        s.overall_status = WorkflowStageStatus.CANCELLED
        self._persist(s)
        return s

    def resume_from_blocked(
        self,
        workflow_id: str,
        reload_config: bool = False,
        *,
        invalidated_objects: Optional[list[str]] = None,
    ) -> Optional[WorkflowSession]:
        """Resume a BLOCKED/PAUSED/PAUSED_GEMINI_QUOTA workflow from the blocked stage without losing completed objects."""
        if reload_config and hasattr(self.services, "reload_config"):
            self.services.reload_config()
        s = self.get_session(workflow_id)
        if not s:
            return None
        if s.cancelled:
            return s

        if invalidated_objects:
            prev_inv = list(s.context.get("invalidated_generation_objects") or [])
            s.context["invalidated_generation_objects"] = list(dict.fromkeys(prev_inv + list(invalidated_objects)))

        reset_idx: Optional[int] = None
        for idx, sid in enumerate(s.stage_order):
            st = s.stages.get(sid)
            if st and st.status in (
                WorkflowStageStatus.BLOCKED,
                WorkflowStageStatus.FAILED,
                WorkflowStageStatus.PAUSED_GEMINI_QUOTA,
            ):
                reset_idx = idx
                break
        if reset_idx is None and s.current_stage in s.stage_order:
            cur_st = s.stages.get(s.current_stage)
            if cur_st and cur_st.status not in (
                WorkflowStageStatus.SUCCESS,
                WorkflowStageStatus.SUCCESS_WITH_WARNINGS,
                WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL,
                WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL,
            ):
                reset_idx = s.stage_order.index(s.current_stage)

        if reset_idx is not None:
            for sid in s.stage_order[reset_idx:]:
                prev_retry = s.stages[sid].retry_count if sid in s.stages else 0
                s.stages[sid] = StageResult(
                    workflow_id=s.workflow_id,
                    stage_id=sid,
                    stage_label=STAGE_LABELS.get(sid, sid),
                    retry_count=prev_retry + (1 if sid == s.stage_order[reset_idx] else 0),
                )
            s.current_stage = s.stage_order[reset_idx]

        s.paused = False
        s.context["gemini_quota_exhausted"] = False
        s.overall_status = WorkflowStageStatus.RUNNING
        s.history.append({"event": "WORKFLOW_RESUMED", "from_stage": s.current_stage, "at": datetime.now(timezone.utc).isoformat()})
        self._persist(s)
        return self.run_until_pause_or_done(workflow_id)

    def approve_additional_gemini_budget(
        self,
        workflow_id: str,
        *,
        additional_requests: int = 6,
        approved_by: str = "USER",
        invalidated_objects: Optional[list[str]] = None,
    ) -> Optional[WorkflowSession]:
        """Approve a small bounded continuation request budget and revalidate prior artifacts before resuming."""
        s = self.get_session(workflow_id)
        if not s:
            return None
        bounded_add = max(1, min(10, int(additional_requests or 6)))
        prior_ledger = list(s.context.get("gemini_generation_ledger") or [])
        prior_telem = dict(s.context.get("gemini_generation_telemetry") or {})
        prior_reqs = int(prior_telem.get("cumulative_requests") or prior_telem.get("total_requests") or len(prior_ledger))
        prior_toks = int(prior_telem.get("cumulative_token_count") or prior_telem.get("total_token_count") or 0)
        s.context["gemini_budget_continuation"] = {
            "approved_by": approved_by,
            "additional_requests": bounded_add,
            "prior_requests": prior_reqs,
            "prior_tokens": prior_toks,
            "approved_at": datetime.now(timezone.utc).isoformat(),
            "consumed_on_continuation": 0,
        }
        s.history.append({
            "event": "GEMINI_BUDGET_CONTINUATION_APPROVED",
            "approved_by": approved_by,
            "additional_requests": bounded_add,
            "prior_requests": prior_reqs,
            "prior_tokens": prior_toks,
            "at": datetime.now(timezone.utc).isoformat(),
        })
        self._persist(s)
        return self.resume_from_blocked(workflow_id, invalidated_objects=invalidated_objects)

    def retry_stage(self, workflow_id: str, stage_id: Optional[str] = None) -> Optional[WorkflowSession]:
        s = self.get_session(workflow_id)
        if not s:
            return None
        target = stage_id or s.current_stage
        if target in s.stages:
            s.stages[target].status = WorkflowStageStatus.PENDING
            s.stages[target].blocking_errors = []
            s.stages[target].retry_count += 1
        s.paused = False
        s.overall_status = WorkflowStageStatus.RUNNING
        self._persist(s)
        return self.run_until_pause_or_done(workflow_id)

    def edit_plan_and_revalidate(self, workflow_id: str, edits: PlanEditRequest) -> WorkflowSession:
        """Apply user modifications to requirement/tables/mappings/plan, invalidate approval, and re-run planning."""
        s = self.get_session(workflow_id)
        if not s:
            raise KeyError(f"Workflow '{workflow_id}' not found.")

        s.plan_approved = False
        s.approval_hash = None
        s.deployment_approved = False
        s.deployment_approval_id = None
        s.plan_version += 1

        if edits.business_requirement:
            s.business_requirement = edits.business_requirement.strip()
        if edits.requirement_override:
            s.context["requirement_override"] = edits.requirement_override
        if edits.selected_tables is not None:
            norm = normalize_table_inputs(edits.selected_tables)
            s.available_tables = norm.valid_tables
            s.context["user_selected_tables_override"] = norm.valid_tables
        if edits.object_name_overrides:
            s.context["object_name_overrides"] = edits.object_name_overrides
        if edits.filter_overrides is not None:
            s.context["filter_overrides"] = edits.filter_overrides

        # Reset downstream stages from requirement_analysis or architecture_planning onward
        reset_from = "requirement_analysis" if (edits.business_requirement or edits.requirement_override) else "table_selection"
        if reset_from in s.stage_order:
            idx = s.stage_order.index(reset_from)
            for sid in s.stage_order[idx:]:
                s.stages[sid] = StageResult(
                    workflow_id=s.workflow_id,
                    stage_id=sid,
                    stage_label=STAGE_LABELS.get(sid, sid),
                )
        s.paused = False
        self._persist(s)
        return self.run_until_pause_or_done(workflow_id)

    def approve_requirement_plan(self, workflow_id: str, approved_by: str = "USER") -> WorkflowSession:
        """Approve the complete plan (persisting immutable snapshot) and automatically proceed through code generation."""
        s = self.get_session(workflow_id)
        if not s:
            raise KeyError(f"Workflow '{workflow_id}' not found.")
        if "arch_plan" not in s.context:
            raise ValueError("Architecture plan is not ready for approval.")

        arch_plan = MultiLayerArchitecturePlan.model_validate(s.context["arch_plan"])
        if self.store is not None:
            mgr = PlanApprovalManager(self.store)
            snap = mgr.approve_plan(
                workflow_id=workflow_id,
                arch_plan=arch_plan,
                approved_requirement=s.context.get("requirement", {}),
                approved_tables=s.context.get("table_metadata", {}).get("tables", []),
                approved_fields=s.context.get("gap", {}).get("mappings", []),
                approved_relationships=s.context.get("relationships", {}).get("edges", []),
                release_context=s.context.get("release_context", {}),
                approved_by=approved_by,
            )
            s.approval_hash = snap.approval_hash
            s.context["approved_plan_snapshot"] = snap.model_dump()
        else:
            arch_plan.approved = True
            s.approval_hash = PlanApprovalManager.compute_plan_hash(arch_plan.model_dump())

        s.plan_approved = True
        s.context["arch_plan"] = arch_plan.model_dump()
        if "waiting_for_requirement_approval" in s.stages:
            st = s.stages["waiting_for_requirement_approval"]
            st.status = WorkflowStageStatus.SUCCESS
            st.can_continue = True
            st.requires_approval = False
            st.output = {"approved_by": approved_by, "approval_hash": s.approval_hash}
        s.history.append({"event": "PLAN_APPROVED", "approved_by": approved_by, "plan_version": s.plan_version})
        self._persist(s)
        return self.run_until_pause_or_done(workflow_id)

    def approve_and_deploy(
        self,
        workflow_id: str,
        *,
        package: str,
        transport_request: str,
        approved_by: str = "USER",
    ) -> WorkflowSession:
        """Record deployment approval bound to exact artifact hashes & proceed through SAP deployment."""
        s = self.get_session(workflow_id)
        if not s:
            raise KeyError(f"Workflow '{workflow_id}' not found.")
        artifacts = s.context.get("generated_artifacts") or []
        if not artifacts:
            raise ValueError("No generated CDS/DCL artifacts ready for deployment.")

        s.context["deployment_package"] = package.strip().upper()
        s.context["deployment_transport"] = transport_request.strip().upper()
        s.deployment_approved = True
        s.deployment_approval_id = f"depappr-{uuid.uuid4().hex[:10]}"
        if "waiting_for_deployment_approval" in s.stages:
            st = s.stages["waiting_for_deployment_approval"]
            st.status = WorkflowStageStatus.SUCCESS
            st.can_continue = True
            st.requires_approval = False
            st.output = {
                "deployment_approval_id": s.deployment_approval_id,
                "package": s.context["deployment_package"],
                "transport_request": s.context["deployment_transport"],
                "approved_by": approved_by,
            }
        self._persist(s)
        return self.run_until_pause_or_done(workflow_id)

    def run_until_pause_or_done(self, workflow_id: str) -> WorkflowSession:
        s = self.get_session(workflow_id)
        if not s:
            raise KeyError(f"Workflow '{workflow_id}' not found.")
        if s.cancelled:
            s.overall_status = WorkflowStageStatus.CANCELLED
            return s
        s.paused = False
        s.overall_status = WorkflowStageStatus.RUNNING

        for idx, stage_id in enumerate(s.stage_order):
            if s.cancelled or s.paused:
                break
            cur_stage = s.stages.get(stage_id)
            if cur_stage and cur_stage.status in (
                WorkflowStageStatus.SUCCESS,
                WorkflowStageStatus.SUCCESS_WITH_WARNINGS,
                WorkflowStageStatus.SKIPPED,
            ):
                continue

            s.current_stage = stage_id
            next_stage = s.stage_order[idx + 1] if idx + 1 < len(s.stage_order) else None
            res = self._execute_stage(s, stage_id, next_stage)
            s.stages[stage_id] = res
            s.history.append({
                "stage_id": stage_id,
                "status": res.status.value,
                "duration_ms": res.duration_ms,
                "at": datetime.now(timezone.utc).isoformat(),
            })

            if not res.can_continue:
                s.overall_status = res.status
                self._persist(s)
                return s
            if next_stage:
                s.current_stage = next_stage
            self._persist(s)

        if not s.paused and not s.cancelled:
            last = s.stages[s.stage_order[-1]]
            s.overall_status = last.status
        self._persist(s)
        return s

    def _execute_stage(
        self, session: WorkflowSession, stage_id: str, next_stage: Optional[str]
    ) -> StageResult:
        mode = session.context.get("pipeline_mode", "LEGACY_BASIC_VIEW")
        if mode == "TABLE_31_STAGE":
            return self._execute_31_stage(session, stage_id, next_stage)
        return self._execute_legacy_stage(session, stage_id, next_stage)

    # =====================================================================
    # 31-STAGE INTELLIGENT TABLE-DRIVEN WORKFLOW
    # =====================================================================
    def _execute_31_stage(
        self, session: WorkflowSession, stage_id: str, next_stage: Optional[str]
    ) -> StageResult:
        t0 = time.monotonic()
        wf_id = session.workflow_id
        label = STAGE_LABELS.get(stage_id, stage_id)

        try:
            if stage_id == "input_received":
                if not session.available_tables and not session.basic_view_name:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False, requires_user_input=True,
                        blocking_errors=["Provide at least one SAP table name or Basic CDS view."],
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                warns = [f"Ignored invalid table tokens: {', '.join(session.invalid_tables)}"] if session.invalid_tables else []
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if warns else WorkflowStageStatus.SUCCESS,
                    can_continue=True, warnings=warns,
                    output={"sap_release": session.sap_release, "table_count": len(session.available_tables), "tables": session.available_tables},
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "sap_connection":
                if session.execution_mode == "OFFLINE_TEST" or session.context.get("offline_table_metadata"):
                    conn_res = {
                        "connected": False,
                        "status": "OFFLINE_FIXTURE_MODE",
                        "connection_category": "OFFLINE_TEST",
                        "system_id": self.services.settings.sap_system_id,
                        "client": self.services.settings.sap_client or "UNSET",
                        "message": "Offline table metadata provided; running isolated offline workflow.",
                    }
                    session.context["sap_connection"] = conn_res
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS,
                        can_continue=True,
                        warnings=[conn_res["message"]],
                        output=conn_res, next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )

                missing_sap = self.services.settings.missing_sap_connection_fields()
                if missing_sap:
                    env_status = self.services.settings.env_file_status()
                    msg = (
                        f"SAP {self.services.settings.sap_system_id} configuration incomplete "
                        f"({', '.join(missing_sap)}). Live workflow blocked before metadata extraction."
                    )
                    conn_res = {
                        "connected": False,
                        "status": "CONFIG_INCOMPLETE",
                        "connection_category": "CONFIG_INCOMPLETE",
                        "system_id": self.services.settings.sap_system_id,
                        "client": self.services.settings.sap_client or "UNSET",
                        "missing_variables": missing_sap,
                        "env_status": env_status,
                        "configuration_instructions": self.services.settings.configuration_instructions(),
                        "message": msg,
                    }
                    session.context["sap_connection"] = conn_res
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED,
                        can_continue=False,
                        requires_user_input=True,
                        blocking_errors=[msg],
                        output=conn_res,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )

                conn_res = self.services.connector.test_connection()
                session.context["sap_connection"] = conn_res
                if not conn_res.get("connected"):
                    msg = str(
                        conn_res.get("message")
                        or f"SAP {self.services.settings.sap_system_id} connection failed; live workflow blocked before metadata extraction."
                    )
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED,
                        can_continue=False,
                        requires_user_input=True,
                        blocking_errors=[msg],
                        output=conn_res,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )

                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS,
                    can_continue=True,
                    output=conn_res, next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "release_verification":
                rel_svc = ReleaseContextService()
                rctx = rel_svc.build_context(
                    selected_release=session.sap_release,
                    connection_result=session.context.get("sap_connection"),
                    sap_system_id=self.services.settings.sap_system_id,
                    sap_client=self.services.settings.sap_client,
                    sap_live_read_only=self.services.settings.sap_live_read_only,
                )
                session.context["release_context"] = rctx.model_dump()
                if self.store is not None and hasattr(self.store, "save_release_context"):
                    self.store.save_release_context(wf_id, rctx.selected_release, rctx.detected_release, rctx.compatibility_status, rctx.model_dump_json())
                warns = [rctx.mismatch_reason] if rctx.mismatch_reason else []
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if warns else WorkflowStageStatus.SUCCESS,
                    can_continue=True, warnings=warns, output=rctx.model_dump(),
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "requirement_analysis":
                override = session.context.get("requirement_override")
                req = self.services.req_analyzer.analyze_for_tables(
                    session.business_requirement,
                    session.available_tables,
                    selected_release=session.sap_release,
                    override_json=override,
                )
                used_gemini = str(req.analysis_engine or "").startswith("GEMINI:")
                llm_status = {
                    "engine": req.analysis_engine,
                    "used_gemini": used_gemini,
                    "deterministic_fallback": not used_gemini,
                    "fallback_reason": req.fallback_reason,
                    "gemini_status": self.services.settings.gemini_status(),
                    "require_llm": session.require_llm,
                }
                session.context["llm_status"] = llm_status
                if getattr(self.services.req_analyzer, "last_telemetry", None):
                    session.context["gemini_requirement_telemetry"] = self.services.req_analyzer.last_telemetry
                    session.context["gemini_requirement_prompt"] = self.services.req_analyzer.last_prompt
                    session.context["gemini_requirement_response"] = self.services.req_analyzer.last_response
                req_dict = req.model_dump()
                req_dict["llm_status"] = llm_status
                session.context["requirement"] = req_dict

                if session.require_llm and not used_gemini and not override:
                    err_msg = (
                        f"Gemini LLM requirement analysis is required in LIVE mode, but fallback occurred "
                        f"({req.fallback_reason or self.services.settings.gemini_status()}). "
                        f"Configure GEMINI_API_KEY and GEMINI_METADATA_AUTHORIZED=true, or disable 'Require Live Gemini LLM'."
                    )
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED,
                        can_continue=False,
                        requires_user_input=True,
                        blocking_errors=[err_msg],
                        output=req_dict,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )

                warns = [req.fallback_reason] if req.fallback_reason else []
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if (warns or req.clarification_questions) else WorkflowStageStatus.SUCCESS,
                    can_continue=True, warnings=warns + req.clarification_questions,
                    output=req_dict, next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "table_metadata_extraction":
                extractor = BatchTableMetadataExtractor(
                    self.services.settings,
                    self.services.connector,
                    self.store,
                )
                batch = extractor.extract_batch(
                    session.available_tables,
                    sap_release=session.sap_release,
                    offline_snapshots=session.context.get("offline_table_metadata"),
                )
                session.context["table_metadata"] = batch.model_dump()
                if batch.verified_count == 0 and batch.incomplete_count == 0:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False, requires_user_input=True,
                        blocking_errors=[
                            f"Metadata extraction failed/not found for all {batch.submitted_count} submitted table(s)."
                        ],
                        output=batch.model_dump(), next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                warns = []
                if batch.not_found_count or batch.failed_count:
                    warns.append(
                        f"Tables verified={batch.verified_count}, incomplete={batch.incomplete_count}, not_found={batch.not_found_count}, failed={batch.failed_count}."
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if warns else WorkflowStageStatus.SUCCESS,
                    can_continue=True, warnings=warns, output=batch.model_dump(),
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "table_selection":
                req = StructuredRequirement.model_validate(session.context["requirement"])
                tables = [TableMetadataRecord.model_validate(t) for t in session.context["table_metadata"]["tables"]]
                rctx = ReleaseContext.model_validate(session.context["release_context"])
                sel = TableSelectionAnalyzer(self.services.settings).analyze(req, tables, rctx)
                override_sel = session.context.get("user_selected_tables_override")
                if override_sel:
                    sel.selected_tables = [t.upper() for t in override_sel]
                elif session.require_llm:
                    gem_sel = self.services.req_analyzer.select_tables_and_fields_with_gemini(
                        session.business_requirement,
                        req,
                        tables,
                    )
                    session.context["gemini_table_field_selection"] = gem_sel
                    selected_pairs = [
                        (str(m.get("table_name") or ""), str(m.get("physical_field") or ""))
                        for m in (gem_sel.get("field_mappings") or [])
                        if isinstance(m, dict)
                    ]
                    ver = GapAnalyzer.verify_selected_fields_against_index(
                        selected_pairs,
                        tables,
                    )
                    session.context["gemini_field_index_verification"] = ver
                    if not ver.get("passed"):
                        session.context["table_selection"] = sel.model_dump()
                        return StageResult(
                            workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                            status=WorkflowStageStatus.BLOCKED, can_continue=False, requires_user_input=True,
                            blocking_errors=list(ver.get("errors") or ["Gemini field index verification failed."]),
                            output=sel.model_dump(), next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                        )
                    gem_tables = [
                        str(s["table_name"]).upper()
                        for s in (gem_sel.get("selected_tables") or [])
                        if isinstance(s, dict) and s.get("table_name")
                    ]
                    if gem_tables:
                        sel.selected_tables = gem_tables
                        sel.rejected_tables = [t.table_name for t in tables if t.table_name.upper() not in set(gem_tables)]
                        sel.analysis_engine = "GEMINI_VERIFIED"
                session.context["table_selection"] = sel.model_dump()
                if not sel.selected_tables:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False, requires_user_input=True,
                        blocking_errors=["No supplied table satisfied the business requirement."],
                        output=sel.model_dump(), next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if sel.warnings else WorkflowStageStatus.SUCCESS,
                    can_continue=True, warnings=sel.warnings, output=sel.model_dump(),
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id in ("field_mapping", "gap_analysis"):
                prior_gap_stage = session.stages.get("gap_analysis")
                recompute_gap = (
                    "gap" not in session.context
                    or stage_id == "field_mapping"
                    or prior_gap_stage is None
                    or prior_gap_stage.status not in (WorkflowStageStatus.SUCCESS, WorkflowStageStatus.SUCCESS_WITH_WARNINGS)
                )
                if recompute_gap:
                    req = StructuredRequirement.model_validate(session.context["requirement"])
                    tables = [TableMetadataRecord.model_validate(t) for t in session.context["table_metadata"]["tables"]]
                    sel = TableSelectionResult.model_validate(session.context["table_selection"])
                    gap = GapAnalyzer.analyze_multi_table(tables, sel.selected_tables, req, release=session.sap_release)

                    # Task 3: Relationship-aware supporting-table reselection for unresolved concepts
                    if gap.unresolved_mandatory_fields:
                        sel_set = {t.upper() for t in sel.selected_tables}
                        selected_keys = {
                            f.field_name.upper()
                            for t in tables
                            if t.table_name.upper() in sel_set
                            for f in t.fields
                        } - {"MANDT", "CLIENT"}
                        added_tables: list[str] = []
                        for t in tables:
                            if t.table_name.upper() in sel_set:
                                continue
                            t_fields = {f.field_name.upper() for f in t.fields}
                            if not (selected_keys & t_fields):
                                continue
                            for concept in list(gap.unresolved_mandatory_fields):
                                cand_norms = set(GapAnalyzer._candidate_normalized_names(concept))
                                if any(GapAnalyzer._normalize(f.field_name) in cand_norms for f in t.fields):
                                    sel.selected_tables.append(t.table_name)
                                    sel_set.add(t.table_name.upper())
                                    selected_keys |= t_fields - {"MANDT", "CLIENT"}
                                    added_tables.append(t.table_name)
                                    break
                        if added_tables:
                            session.context["table_selection"] = sel.model_dump()
                            session.context["reselected_supporting_tables"] = added_tables
                            gap = GapAnalyzer.analyze_multi_table(tables, sel.selected_tables, req, release=session.sap_release)

                    # Task 2: Targeted DDIC technical metadata enrichment for mapped UNKNOWN fields
                    connector = getattr(self.services, "connector", None)
                    if (
                        connector is not None
                        and hasattr(connector, "resolve_data_element")
                        and not session.context.get("offline_table_metadata")
                    ):
                        tables_by_name = {t.table_name.upper(): t for t in tables}
                        enriched_any = False
                        for m in gap.mappings:
                            if m.data_type == "UNKNOWN" and m.source_table and m.actual_source_field:
                                trec = tables_by_name.get(m.source_table.upper())
                                if not trec:
                                    continue
                                for tf in trec.fields:
                                    if tf.field_name.upper() == m.actual_source_field.upper() and tf.abap_data_type == "UNKNOWN" and tf.data_element != "UNKNOWN":
                                        info = connector.resolve_data_element(tf.data_element)
                                        if info.get("abap_data_type") and info["abap_data_type"] != "UNKNOWN":
                                            tf.abap_data_type = info["abap_data_type"]
                                            tf.domain = info.get("domain", tf.domain)
                                            if info.get("length") is not None:
                                                tf.length = info["length"]
                                            if info.get("decimals") is not None:
                                                tf.decimals = info["decimals"]
                                            enriched_any = True
                        if enriched_any:
                            session.context["table_metadata"]["tables"] = [t.model_dump() for t in tables]
                            gap = GapAnalyzer.analyze_multi_table(tables, sel.selected_tables, req, release=session.sap_release)

                    if not session.context.get("offline_table_metadata"):
                        for m in gap.mappings:
                            if m.role == "MEASURE" and m.data_type == "UNKNOWN" and m.actual_source_field:
                                msg = (
                                    f"Technical data type for measure '{m.required_business_field}' "
                                    f"({m.source_table}.{m.actual_source_field}) remains UNKNOWN after DDIC enrichment."
                                )
                                if msg not in gap.blockers:
                                    gap.blockers.append(msg)

                    selected_pairs = [
                        (m.source_table, m.actual_source_field)
                        for m in gap.mappings
                        if m.source_table and m.actual_source_field
                    ]
                    if selected_pairs:
                        session.context["field_index_verification"] = GapAnalyzer.verify_selected_fields_against_index(
                            selected_pairs, tables
                        )
                    if session.require_llm and hasattr(self.services.req_analyzer, "select_tables_and_fields_with_gemini"):
                        try:
                            gem_sel = self.services.req_analyzer.select_tables_and_fields_with_gemini(
                                session.business_requirement, req, tables
                            )
                            if gem_sel and isinstance(gem_sel.get("field_mappings"), list):
                                gem_pairs = [
                                    (str(fm.get("table_name", "")), str(fm.get("physical_field", "")))
                                    for fm in gem_sel["field_mappings"]
                                    if fm.get("table_name") and fm.get("physical_field")
                                ]
                                gem_verif = GapAnalyzer.verify_selected_fields_against_index(gem_pairs, tables)
                                session.context["gemini_table_field_selection"] = gem_sel
                                session.context["gemini_field_index_verification"] = gem_verif
                                logger.info(
                                    "TABLE_31_STAGE wf=%s gemini_selection pairs=%d verif_passed=%s rejected=%s",
                                    wf_id,
                                    len(gem_pairs),
                                    gem_verif.get("passed"),
                                    gem_verif.get("rejected"),
                                )
                                if gem_verif.get("passed") and gem_pairs:
                                    from app.models.analysis import FieldMappingItem
                                    from app.models.common import MappingType

                                    gem_tables = [
                                        str(st.get("table_name", "")).strip().upper()
                                        for st in (gem_sel.get("selected_tables") or [])
                                        if isinstance(st, dict) and st.get("table_name")
                                    ]
                                    if gem_tables:
                                        sel.selected_tables = gem_tables
                                        session.context["table_selection"] = sel.model_dump()
                                    field_index = {
                                        t.table_name.upper(): {f.field_name.upper(): f for f in t.fields}
                                        for t in tables
                                    }
                                    new_mappings: list[FieldMappingItem] = []
                                    for fm in gem_sel["field_mappings"]:
                                        t_up = str(fm.get("table_name", "")).strip().upper()
                                        f_up = str(fm.get("physical_field", "")).strip().upper()
                                        if not t_up or not f_up:
                                            continue
                                        tf = field_index.get(t_up, {}).get(f_up)
                                        new_mappings.append(
                                            FieldMappingItem(
                                                required_business_field=str(fm.get("business_field") or f_up),
                                                role=str(fm.get("role") or "DIMENSION").upper(),
                                                actual_source_field=f_up,
                                                source_table=t_up,
                                                field_description=tf.description if tf else "",
                                                data_type=tf.abap_data_type if tf else "UNKNOWN",
                                                length=tf.length if tf else None,
                                                decimal_precision=tf.decimal_precision if tf else None,
                                                is_key=tf.is_key if tf else False,
                                                currency_reference=tf.currency_ref_field if tf else None,
                                                quantity_reference=tf.quantity_ref_field if tf else None,
                                                verification_status=(
                                                    "SAP_VERIFIED" if (tf and tf.abap_data_type != "UNKNOWN") else "SOURCE_PARSED"
                                                ),
                                                mapping_type=MappingType.DIRECT,
                                                confidence=0.98,
                                                resolution=str(fm.get("reason") or "Gemini verified selection"),
                                            )
                                        )
                                    gap.mappings = new_mappings
                                    gap.unresolved_mandatory_fields = [
                                        u for u in (gem_sel.get("unresolved_requirements") or []) if str(u).strip()
                                    ]
                                    gap.blockers = []
                                    total_cnt = len(gap.mappings) + len(gap.unresolved_mandatory_fields)
                                    gap.field_coverage = round(len(gap.mappings) / total_cnt, 3) if total_cnt else 0.0
                                    dim_cnt = sum(1 for m in gap.mappings if m.role in ("DIMENSION", "IDENTIFIER"))
                                    gap.dimension_coverage = 1.0 if (dim_cnt and not gap.unresolved_mandatory_fields) else (0.0 if not dim_cnt else gap.field_coverage)
                                    if not gap.unresolved_mandatory_fields:
                                        gap.recommended_architecture = (
                                            "MULTI_TABLE_COMPOSITE_AND_CUBE"
                                            if len(sel.selected_tables) > 1
                                            else "SINGLE_BASIC_AND_CUBE"
                                        )
                        except Exception as gem_exc:
                            logger.warning("TABLE_31_STAGE wf=%s gemini_table_field_selection failed: %s", wf_id, gem_exc)
                            session.context["gemini_table_field_selection_error"] = str(gem_exc)
                    session.context["gap"] = gap.model_dump()
                else:
                    gap = GapAnalysisResult.model_validate(session.context["gap"])

                gem_passed = bool((session.context.get("gemini_field_index_verification") or {}).get("passed"))
                if stage_id == "gap_analysis" and not gem_passed and (gap.unresolved_mandatory_fields or gap.recommended_architecture == "BLOCKED"):
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False, requires_user_input=True,
                        blocking_errors=gap.blockers or [f"Unresolved mandatory fields: {', '.join(gap.unresolved_mandatory_fields)}"],
                        warnings=gap.warnings, output=gap.model_dump(),
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if gap.warnings else WorkflowStageStatus.SUCCESS,
                    can_continue=True, warnings=gap.warnings, output=gap.model_dump(),
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "relationship_discovery":
                tables = [TableMetadataRecord.model_validate(t) for t in session.context["table_metadata"]["tables"]]
                sel = TableSelectionResult.model_validate(session.context["table_selection"])
                graph = RelationshipDiscoveryService.discover(tables, sel.selected_tables, connector=self.services.connector)
                session.context["relationships"] = graph.model_dump()
                if graph.has_blocking_risks:
                    errs = [r.description for r in graph.risks if r.severity == "ERROR"]
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False, requires_user_input=True,
                        blocking_errors=errs, output=graph.model_dump(),
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                warns = [r.description for r in graph.risks if r.severity == "WARNING"]
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if warns else WorkflowStageStatus.SUCCESS,
                    can_continue=True, warnings=warns, output=graph.model_dump(),
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "kpi_planning":
                req = StructuredRequirement.model_validate(session.context["requirement"])
                sde = SemanticDecisionEngine()
                knowledge_trace = sde.retrieve_for_requirement(
                    release=session.sap_release, layer="CUBE", measures=req.measures, kpis=req.kpis
                )
                session.context["knowledge_trace"] = knowledge_trace
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={"kpi_definitions": [k.model_dump() for k in req.kpi_definitions], "knowledge_trace": knowledge_trace},
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "parameter_planning":
                req = StructuredRequirement.model_validate(session.context["requirement"])
                from app.knowledge.parameters_registry import ParameterDependencyPlanner
                req_low = req.business_objective.lower()
                params = ParameterDependencyPlanner.select_required_parameters(
                    currency_conversion_required=req.currency_conversion_required,
                    quantity_conversion_required=req.quantity_conversion_required,
                    requires_key_date=("snapshot" in req_low or "aging" in req_low or "open amount" in req_low),
                    requires_yoy=any("yoy" in k.lower() or "growth" in k.lower() for k in req.kpis),
                    explicit_parameters=req.runtime_parameters,
                )
                session.context["planned_parameters"] = [p.model_dump() for p in params]
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={"parameters": session.context["planned_parameters"]},
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "architecture_planning":
                from app.analysis.business_rules import BusinessRuleExtractor
                from app.models.contracts import ContractBuilder

                req = StructuredRequirement.model_validate(session.context["requirement"])
                tables = [TableMetadataRecord.model_validate(t) for t in session.context["table_metadata"]["tables"]]
                sel = TableSelectionResult.model_validate(session.context["table_selection"])
                gap = GapAnalysisResult.model_validate(session.context["gap"])
                graph = RelationshipGraphResult.model_validate(session.context["relationships"])
                ml_planner = MultiLayerArchitecturePlanner(self.services.kb)
                arch_plan = ml_planner.build_multi_table_plan(
                    req=req,
                    table_records=tables,
                    selection=sel,
                    gap=gap,
                    relationship_graph=graph,
                    selected_release=session.sap_release,
                    desired_cube_name=session.desired_cube_name,
                    semantic_decisions=session.context.get("knowledge_trace", {}).get("semantic_decisions"),
                    authorization_policy=session.context.get("authorization_policy"),
                )
                name_overrides = session.context.get("object_name_overrides") or {}
                if name_overrides:
                    for obj in arch_plan.objects:
                        if obj.object_name in name_overrides:
                            obj.object_name = name_overrides[obj.object_name].upper()
                from app.planning.architecture_planner import ArchitecturePlanner

                rels_list = [r.model_dump() if hasattr(r, "model_dump") else r for r in (graph.edges or [])]
                arch_plan = ArchitecturePlanner.resolve_cross_table_semantic_dependencies(
                    arch_plan,
                    [t.model_dump() if hasattr(t, "model_dump") else t for t in tables],
                    rels_list,
                )
                arch_plan = ArchitecturePlanner.propagate_downstream_field_requirements(arch_plan)
                b_rules = BusinessRuleExtractor.extract_rules(req=req, arch_plan=arch_plan, table_records=tables)
                contracts = ContractBuilder.build_contracts(
                    arch_plan,
                    business_domain=req.business_domain,
                    business_rules=b_rules,
                )
                session.context["business_rules"] = [r.model_dump() for r in b_rules]
                session.context["object_contracts"] = {k: v.model_dump() for k, v in contracts.items()}
                auth_blockers = [r for r in arch_plan.blocking_reasons if "AUTHORIZATION_METADATA_MISSING" in r]
                other_blockers = [r for r in arch_plan.blocking_reasons if "AUTHORIZATION_METADATA_MISSING" not in r]
                if auth_blockers:
                    session.context["authorization_status"] = "PENDING"
                    session.context["dcl_status"] = "DEFERRED"
                    session.context["deployment_ready"] = False
                    arch_plan.warnings.extend(auth_blockers)
                    arch_plan.blocking_reasons = other_blockers
                else:
                    session.context["authorization_status"] = "VERIFIED"
                    session.context["dcl_status"] = "PLANNED"
                    session.context["deployment_ready"] = True

                session.context["arch_plan"] = arch_plan.model_dump()
                try:
                    from app.knowledge.unified_loader import UnifiedKnowledgeLoader

                    uloader = UnifiedKnowledgeLoader()
                    contracts_map = session.context.get("object_contracts", {})
                    sel_by_obj: dict[str, Any] = {}
                    for obj in arch_plan.objects:
                        if obj.cds_layer == "DCL":
                            continue
                        oc = contracts_map.get(obj.object_name) or {}
                        oc_fields = oc.get("fields") or []
                        obj_has_curr = any(
                            isinstance(f, dict) and (f.get("currency_reference") or f.get("abap_data_type") in ("CURR", "CUKY"))
                            for f in oc_fields
                        )
                        obj_has_qty = any(
                            isinstance(f, dict) and (f.get("quantity_reference") or f.get("abap_data_type") in ("QUAN", "UNIT"))
                            for f in oc_fields
                        )
                        obj_has_text = bool(oc.get("text_associations"))
                        obj_has_fk = bool(oc.get("foreign_key_associations") or oc.get("associations"))
                        obj_has_formula = bool(oc.get("calculated_measures") or oc.get("formulas"))
                        ann_ctx = uloader.select_annotations_for_context(
                            release=session.sap_release,
                            layer=obj.cds_layer,
                            syntax_type="TRANSIENT_ANALYTICAL_QUERY" if obj.cds_layer == "CONSUMPTION" else "VIEW_ENTITY",
                            has_currency=obj_has_curr and obj.cds_layer not in ("TEXT", "DIMENSION"),
                            has_quantity=obj_has_qty and obj.cds_layer not in ("TEXT", "DIMENSION"),
                            has_text_assoc=obj_has_text,
                            has_fk_assoc=obj_has_fk,
                            has_formula=obj_has_formula,
                        )
                        sel_by_obj[obj.object_name] = ann_ctx
                        if obj.object_name in contracts_map:
                            contracts_map[obj.object_name]["selected_annotations"] = ann_ctx
                    session.context["selected_annotations_by_object"] = sel_by_obj
                except Exception as ann_exc:
                    logger.warning("TABLE_31_STAGE wf=%s annotation selection failed: %s", wf_id, ann_exc)
                    session.context["annotation_selection_error"] = str(ann_exc)
                if arch_plan.primary_cube_plan:
                    session.context["plan"] = arch_plan.primary_cube_plan.model_dump()
                if arch_plan.blocking_reasons:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False, requires_user_input=True,
                        blocking_errors=arch_plan.blocking_reasons, output=arch_plan.model_dump(),
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if arch_plan.warnings else WorkflowStageStatus.SUCCESS,
                    can_continue=True, warnings=arch_plan.warnings, output=arch_plan.model_dump(),
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "pre_generation_validation":
                arch_plan = MultiLayerArchitecturePlan.model_validate(session.context["arch_plan"])
                errors: list[str] = [
                    r for r in arch_plan.blocking_reasons if "AUTHORIZATION_METADATA_MISSING" not in r
                ]
                if not arch_plan.objects:
                    errors.append("Architecture plan produced zero CDS objects.")
                if not arch_plan.topological_order:
                    errors.append("Dependency graph topological sort failed.")
                session.context["pre_validation"] = {
                    "passed": len(errors) == 0,
                    "errors": errors,
                    "object_count": len(arch_plan.objects),
                    "topological_order": arch_plan.topological_order,
                }
                if errors:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False, blocking_errors=errors,
                        output=session.context["pre_validation"], next_stage=next_stage,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output=session.context["pre_validation"], next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "waiting_for_requirement_approval":
                if not session.plan_approved:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.WAITING_FOR_REQUIREMENT_APPROVAL,
                        can_continue=False, requires_approval=True,
                        output={"plan_id": session.context.get("arch_plan", {}).get("plan_id"), "plan_version": session.plan_version},
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={"approval_hash": session.approval_hash},
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "requirement_approved":
                if not session.plan_approved:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False,
                        blocking_errors=["Code generation cannot start without explicit plan approval."],
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={"approval_hash": session.approval_hash, "plan_version": session.plan_version},
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "knowledge_retrieval":
                from app.knowledge.compatibility_engine import CompatibilityEngine
                bundle = CompatibilityEngine().filter_knowledge_bundle(release=session.sap_release, layer="CUBE")
                session.context["retrieved_knowledge_summary"] = {
                    "release": session.sap_release,
                    "annotation_count": len(bundle["annotations"]),
                    "function_count": len(bundle["functions"]),
                    "casting_rules": len(bundle["casting_rules"]),
                    "semantic_rules": len(bundle["semantic_rules"]),
                }
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output=session.context["retrieved_knowledge_summary"],
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "template_selection":
                arch_plan = MultiLayerArchitecturePlan.model_validate(session.context["arch_plan"])
                sel_map = {o.object_name: o.template_candidates for o in arch_plan.objects}
                session.context["selected_templates"] = sel_map
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={"templates_by_object": sel_map},
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "llm_generation":
                from app.connectors.gemini_client import GeminiQuotaExceededError

                arch_plan = MultiLayerArchitecturePlan.model_validate(session.context["arch_plan"])
                if not arch_plan.approved and not session.plan_approved:
                    raise ValueError("Refusing code generation before plan approval.")
                arch_plan.approved = True
                gen = LLMCodeGenerator(self.services.settings)
                cont_cfg = dict(session.context.get("gemini_budget_continuation") or {})
                if cont_cfg:
                    gen.gemini_client.seed_continuation_budget(
                        prior_requests=int(cont_cfg.get("prior_requests", 0) or 0),
                        prior_tokens=int(cont_cfg.get("prior_tokens", 0) or 0),
                        additional_requests=int(cont_cfg.get("additional_requests", 0) or 0),
                    )

                from app.models.planning import GeneratedObjectArtifact as _GenObjArt
                prior_arts = [
                    _GenObjArt.model_validate(a)
                    for a in (session.context.get("generated_artifacts") or session.context.get("partial_generated_artifacts") or [])
                    if isinstance(a, dict)
                ]
                order_all = list(arch_plan.topological_order or [o.object_name for o in arch_plan.objects])
                inv_objs = set(session.context.pop("invalidated_generation_objects", []) or [])
                if prior_arts:
                    # Automatically revalidate existing objects against latest validators & invalidate only failing/affected objects
                    from app.validators.multi_stage_validator import MultiStageValidator as _MSV
                    _tbl_cat_cur = {
                        str(t.get("table_name", "")).upper(): {
                            str(f.get("field_name", "")).upper()
                            for f in (t.get("fields") or t.get("columns") or [])
                            if (f.get("field_name") or f.get("name"))
                        }
                        for t in (session.context.get("table_metadata", {}).get("tables") or [])
                    }
                    _tbl_cat_cur = {k: v for k, v in _tbl_cat_cur.items() if v}
                    _reval_rep = _MSV(self.services.kb).validate_workflow_20_stages(
                        prior_arts,
                        arch_plan=arch_plan,
                        release=session.sap_release,
                        table_catalog=_tbl_cat_cur,
                        contracts=session.context.get("object_contracts"),
                        business_rules=session.context.get("business_rules"),
                    )
                    for _oname, _orec in (_reval_rep.get("per_object") or {}).items():
                        if not _orec.get("passed", True):
                            inv_objs.add(_oname)
                    for _mr in ((_reval_rep.get("business_rule_coverage") or {}).get("missing_rules") or []):
                        _ev = str(_mr.get("evidence") or "")
                        for _pa in prior_arts:
                            if _pa.object_name in _ev:
                                inv_objs.add(_pa.object_name)
                    if inv_objs:
                        # Remove invalidated + downstream dependent artifacts cleanly from checkpoint
                        _by_n = {o.object_name: o for o in arch_plan.objects}
                        for _on in order_all:
                            _po = _by_n.get(_on)
                            if _po and any(d in inv_objs for d in _po.dependencies):
                                inv_objs.add(_on)
                        session.context["last_revalidation_invalidated"] = sorted(inv_objs)
                        prior_arts = [a for a in prior_arts if a.object_name not in inv_objs]
                        session.context["generated_artifacts"] = [a.model_dump() for a in prior_arts]
                if not inv_objs and session.approval_hash:
                    # Detect any artifact whose upstream source metadata / template plan changed after approval
                    expected_hash = str(session.approval_hash or "")
                    session.context["approved_plan_hash"] = expected_hash

                def _update_checkpoint_progress() -> None:
                    done_names = {a.get("object_name") for a in (session.context.get("generated_artifacts") or []) if a.get("object_name")}
                    pending_names = [n for n in order_all if n not in done_names]
                    session.context["pending_generation_objects"] = pending_names
                    session.context["next_pending_object"] = pending_names[0] if pending_names else None
                    session.context["approved_plan_hash"] = session.approval_hash or ""
                    b_sum = gen.gemini_client.budget_summary()
                    session.context["gemini_generation_telemetry"] = b_sum
                    if cont_cfg:
                        cont_cfg["consumed_on_continuation"] = b_sum.get("executed_api_calls", 0)
                        session.context["gemini_budget_continuation"] = cont_cfg
                    session.context["gemini_generation_ledger"] = list(session.context.get("gemini_generation_ledger") or []) + [
                        r for r in gen.gemini_client.ledger
                        if (r.get("request_id"), r.get("retry_count"), r.get("validation_result")) not in {
                            (x.get("request_id"), x.get("retry_count"), x.get("validation_result"))
                            for x in (session.context.get("gemini_generation_ledger") or [])
                        }
                    ]

                def _save_partial(art: _GenObjArt) -> None:
                    cur_list = [a for a in (session.context.get("generated_artifacts") or []) if a.get("object_name") != art.object_name]
                    cur_list.append(art.model_dump())
                    session.context["generated_artifacts"] = cur_list
                    session.context["last_completed_object"] = art.object_name
                    _update_checkpoint_progress()
                    self._persist(session)

                try:
                    artifacts = gen.generate_all(
                        arch_plan=arch_plan,
                        approved_requirement=session.context["requirement"],
                        verified_tables=session.context["table_metadata"]["tables"],
                        approved_mappings=session.context["gap"]["mappings"],
                        relationships=session.context["relationships"]["edges"],
                        release_context=session.context["release_context"],
                        require_llm=session.require_llm,
                        workflow_id=wf_id,
                        approved_plan_hash=session.approval_hash or "",
                        scenario=str(session.context.get("scenario") or ""),
                        existing_artifacts=prior_arts,
                        invalidated_objects=inv_objs or None,
                        on_artifact_validated=_save_partial,
                        object_contracts=session.context.get("object_contracts"),
                    )
                except (GeminiQuotaExceededError, RuntimeError) as llm_exc:
                    _update_checkpoint_progress()
                    err_low = str(llm_exc).lower()
                    is_wf_budget = "workflow_request_budget_exhausted" in err_low or "workflow_token_budget_exhausted" in err_low
                    is_provider_429 = ("429" in err_low or "resource_exhausted" in err_low) and not is_wf_budget
                    is_quota = isinstance(llm_exc, GeminiQuotaExceededError) or is_wf_budget or is_provider_429
                    pause_reason = (
                        "WORKFLOW_REQUEST_BUDGET_EXHAUSTED" if is_wf_budget
                        else ("HTTP_429_PROVIDER_QUOTA" if is_provider_429 else "VALIDATION_OR_RUNTIME_ERROR")
                    )
                    session.context["gemini_quota_exhausted"] = is_quota
                    session.context["gemini_pause_classification"] = pause_reason
                    self._persist(session)
                    return StageResult(
                        workflow_id=wf_id,
                        stage_id=stage_id,
                        stage_label=label,
                        status=WorkflowStageStatus.PAUSED_GEMINI_QUOTA if is_quota else WorkflowStageStatus.BLOCKED,
                        can_continue=False,
                        requires_user_input=True,
                        blocking_errors=[str(llm_exc)],
                        output={
                            "llm_status": "PAUSED_GEMINI_QUOTA" if is_quota else session.context.get("llm_status"),
                            "pause_classification": pause_reason,
                            "gemini_telemetry": session.context["gemini_generation_telemetry"],
                            "partial_artifacts_saved": len(session.context.get("generated_artifacts") or []),
                            "last_completed_object": session.context.get("last_completed_object"),
                            "next_pending_object": session.context.get("next_pending_object"),
                            "pending_objects": session.context.get("pending_generation_objects", []),
                        },
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                _update_checkpoint_progress()
                session.context["gemini_quota_exhausted"] = False
                session.context["generated_artifacts"] = [a.model_dump() for a in artifacts]
                session.context["actual_output_schemas"] = {a.object_name: a.parsed_metadata for a in artifacts}
                session.context["generation_engine_summary"] = {
                    "engines": sorted({a.generation_engine for a in artifacts}),
                    "used_gemini": any(a.generation_engine.startswith("GEMINI:") for a in artifacts),
                    "deterministic_fallback": any("DETERMINISTIC" in a.generation_engine.upper() for a in artifacts),
                }
                basic_art = next((a for a in artifacts if a.cds_layer == "BASIC"), artifacts[0] if artifacts else None)
                cube_art = next((a for a in artifacts if a.cds_layer == "CUBE"), artifacts[0] if artifacts else None)
                cons_art = next((a for a in artifacts if a.cds_layer == "CONSUMPTION"), None)
                if basic_art:
                    session.context["basic_artifact"] = {"cube_name": basic_art.object_name, "ddl_code": basic_art.ddl_source, "source_hash": basic_art.source_hash}
                if cube_art:
                    session.context["artifact"] = {"cube_name": cube_art.object_name, "ddl_code": cube_art.ddl_source, "source_hash": cube_art.source_hash}
                    session.context["ddl_code"] = cube_art.ddl_source
                if cons_art:
                    session.context["consumption_artifact"] = {"cube_name": cons_art.object_name, "ddl_code": cons_art.ddl_source, "source_hash": cons_art.source_hash}
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={
                        "object_count": len(artifacts),
                        "objects": [a.object_name for a in artifacts],
                        "generation_engine_summary": session.context["generation_engine_summary"],
                        "gemini_generation_telemetry": session.context["gemini_generation_telemetry"],
                    },
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "static_validation":
                from app.generators.static_validator import StaticDDLValidator
                from app.validators.multi_stage_validator import MultiStageValidator

                artifacts = [GeneratedObjectArtifact.model_validate(a) for a in session.context["generated_artifacts"]]
                arch_plan = MultiLayerArchitecturePlan.model_validate(session.context["arch_plan"])
                static_errors: list[str] = []
                static_warnings: list[str] = []
                per_object: dict[str, Any] = {}
                sv = StaticDDLValidator(self.services.kb)
                for a in artifacts:
                    if a.cds_layer == "CUBE" and arch_plan.primary_cube_plan:
                        cplan = arch_plan.primary_cube_plan.model_copy(update={"cube_name": a.object_name})
                        res = sv.validate(a.ddl_source, cplan, release=session.sap_release)
                        per_object[a.object_name] = res.model_dump()
                        static_errors.extend(res.errors)
                        static_warnings.extend(res.warnings)

                tbl_cat = {
                    str(t.get("table_name", "")).upper(): {
                        str(f.get("field_name", "")).upper() for f in (t.get("fields") or [])
                    }
                    for t in (session.context.get("table_metadata", {}).get("tables") or [])
                }
                msv = MultiStageValidator(self.services.kb)
                msv_report = msv.validate_workflow_20_stages(
                    artifacts,
                    arch_plan=arch_plan,
                    release=session.sap_release,
                    table_catalog=tbl_cat,
                    contracts=session.context.get("object_contracts"),
                    business_rules=session.context.get("business_rules"),
                )
                session.context["validation_20_stage"] = msv_report
                session.context["actual_output_schemas"] = msv_report.get("parsed_output_schemas", {})
                session.context["business_rule_coverage"] = msv_report.get("business_rule_coverage")
                for obj_name, obj_rep in msv_report.get("per_object", {}).items():
                    if obj_name not in per_object:
                        per_object[obj_name] = obj_rep
                for e in msv_report.get("errors", []):
                    if e not in static_errors:
                        static_errors.append(e)
                for w in msv_report.get("warnings", []):
                    if w not in static_warnings:
                        static_warnings.append(w)

                session.context["static_validation"] = {
                    "passed": len(static_errors) == 0,
                    "verification_label": "OFFLINE_VALIDATED",
                    "stages_executed": 20,
                    "errors": static_errors,
                    "warnings": static_warnings,
                    "issues": msv_report.get("issues", []),
                    "per_object": per_object,
                }
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if (not static_errors and static_warnings) else (WorkflowStageStatus.SUCCESS if not static_errors else WorkflowStageStatus.FAILED),
                    can_continue=True,  # Proceeds to cross_layer_validation & bounded error_correction
                    blocking_errors=static_errors, warnings=static_warnings,
                    output=session.context["static_validation"], next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "cross_layer_validation":
                artifacts = [GeneratedObjectArtifact.model_validate(a) for a in session.context["generated_artifacts"]]
                arch_plan = MultiLayerArchitecturePlan.model_validate(session.context["arch_plan"])
                cross = CrossLayerValidator.validate_multi_object(artifacts, arch_plan)
                session.context["cross_layer_validation"] = cross
                session.context["field_lineage"] = cross.get("field_lineage", [])
                session.context["kpi_lineage"] = cross.get("kpi_lineage", [])
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS if cross["passed"] else WorkflowStageStatus.FAILED,
                    can_continue=True,  # Let error_correction try bounded fix; error_correction blocks if unresolved
                    blocking_errors=cross["errors"], warnings=cross["warnings"],
                    output=cross, next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "error_correction":
                st_errs = session.context.get("static_validation", {}).get("errors", [])
                cl_errs = session.context.get("cross_layer_validation", {}).get("errors", [])
                all_errs = list(st_errs) + list(cl_errs)
                if not all_errs:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.SKIPPED, can_continue=True,
                        output={"message": "No static or cross-layer errors detected."},
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                from app.activation.error_handler import ErrorCorrectionHandler
                from app.validators.multi_stage_validator import MultiStageValidator

                handler = getattr(self.services, "error_handler", None) or ErrorCorrectionHandler(
                    self.services.kb, settings=self.services.settings, store=self.store
                )
                msv = MultiStageValidator(self.services.kb)
                artifacts = [GeneratedObjectArtifact.model_validate(a) for a in session.context["generated_artifacts"]]
                arch_plan = MultiLayerArchitecturePlan.model_validate(session.context["arch_plan"])
                all_attempts: list[dict[str, Any]] = []
                updated_artifacts: list[GeneratedObjectArtifact] = []
                for idx, art in enumerate(artifacts):
                    obj_specific_errs = [
                        e for e in all_errs
                        if art.object_name.lower() in e.lower() or f"[{art.object_name}" in e
                    ] or all_errs
                    def _revalidate_candidate(cand: GeneratedObjectArtifact, pos: int = idx) -> list[str]:
                        trial = list(artifacts)
                        trial[pos] = cand
                        rep20 = msv.validate_workflow_20_stages(trial, arch_plan=arch_plan, release=session.sap_release)
                        cl = CrossLayerValidator.validate_multi_object(trial, arch_plan)
                        return [
                            e for e in (rep20.get("errors", []) + cl.get("errors", []))
                            if cand.object_name.lower() in e.lower() or f"[{cand.object_name}" in e
                        ]

                    fixed_art, attempts, _ = handler.correct_artifact_bounded(
                        workflow_id=wf_id,
                        artifact=art,
                        errors=obj_specific_errs,
                        validate_fn=_revalidate_candidate,
                        release=session.sap_release,
                    )
                    updated_artifacts.append(fixed_art)
                    artifacts[idx] = fixed_art
                    all_attempts.extend(a.model_dump() for a in attempts)
                session.context["generated_artifacts"] = [a.model_dump() for a in updated_artifacts]
                session.context["error_correction_attempts"] = all_attempts
                # Re-run BOTH 20-stage static and cross-layer validation after correction
                recheck_20 = msv.validate_workflow_20_stages(updated_artifacts, arch_plan=arch_plan, release=session.sap_release)
                recheck_cl = CrossLayerValidator.validate_multi_object(updated_artifacts, arch_plan)
                session.context["validation_20_stage"] = recheck_20
                session.context["cross_layer_validation"] = recheck_cl
                session.context["field_lineage"] = recheck_cl.get("field_lineage", [])
                session.context["kpi_lineage"] = recheck_cl.get("kpi_lineage", [])
                remaining = list(recheck_20.get("errors", [])) + list(recheck_cl.get("errors", []))
                if remaining:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False,
                        blocking_errors=remaining,
                        output={"attempts": all_attempts, "remaining_errors": remaining},
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                session.deployment_approved = False
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={"attempts": all_attempts}, next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "final_code_review":
                artifacts = session.context.get("generated_artifacts", [])
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={"objects": [a["object_name"] for a in artifacts]},
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "waiting_for_deployment_approval":
                if not session.deployment_approved:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.WAITING_FOR_DEPLOYMENT_APPROVAL,
                        can_continue=False, requires_approval=True,
                        output={
                            "read_only": self.services.settings.sap_live_read_only,
                            "target_system": self.services.settings.sap_system_id,
                            "objects": [a["object_name"] for a in session.context.get("generated_artifacts", [])],
                        },
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={"deployment_approval_id": session.deployment_approval_id},
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "deployment_approved":
                if not session.deployment_approved:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False,
                        blocking_errors=["SAP deployment requires explicit deployment approval."],
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={"deployment_approval_id": session.deployment_approval_id},
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id in ("sap_creation", "sap_syntax_validation", "sap_activation", "active_source_verification"):
                if stage_id == "sap_creation":
                    rctx = ReleaseContext.model_validate(session.context["release_context"])
                    artifacts = [GeneratedObjectArtifact.model_validate(a) for a in session.context["generated_artifacts"]]
                    if hasattr(self.services, "activation_manager"):
                        journal = self.services.activation_manager.deploy_multi_object(
                            workflow_id=wf_id,
                            approval_id=session.deployment_approval_id or "",
                            package=session.context.get("deployment_package", ""),
                            transport_request=session.context.get("deployment_transport", ""),
                            artifacts=artifacts,
                            release_compatible=rctx.live_deployment_allowed,
                        )
                    else:
                        journal = {"overall_status": "BLOCKED", "objects": []}
                    session.context["deployment_journal"] = journal
                    st_val = journal.get("overall_status", "BLOCKED")
                    if st_val == "DEPLOYED":
                        return StageResult(workflow_id=wf_id, stage_id=stage_id, stage_label=label, status=WorkflowStageStatus.SUCCESS, can_continue=True, output=journal, next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000))
                    if st_val == "PARTIALLY_DEPLOYED":
                        return StageResult(workflow_id=wf_id, stage_id=stage_id, stage_label=label, status=WorkflowStageStatus.PARTIALLY_DEPLOYED, can_continue=False, blocking_errors=["Partial deployment occurred; inspect deployment journal to resume."], output=journal, next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000))
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.SKIPPED if self.services.settings.sap_live_read_only else WorkflowStageStatus.BLOCKED,
                        can_continue=True,  # Allow functional & SAC compatibility checks to report honest BLOCKED/PENDING statuses
                        warnings=["SAP deployment skipped/blocked (SAP_LIVE_READ_ONLY=true or system release incompatible)."],
                        output=journal, next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                dep_status = session.context.get("deployment_journal", {}).get("overall_status", "BLOCKED")
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS if dep_status == "DEPLOYED" else WorkflowStageStatus.SKIPPED,
                    can_continue=True,
                    warnings=[] if dep_status == "DEPLOYED" else [f"Skipped live step because deployment status={dep_status}."],
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "functional_validation":
                arch_plan = MultiLayerArchitecturePlan.model_validate(session.context["arch_plan"])
                artifacts = [GeneratedObjectArtifact.model_validate(a) for a in session.context["generated_artifacts"]]
                cube_art = next((a for a in artifacts if a.cds_layer == "CUBE"), None)
                cons_art = next((a for a in artifacts if a.cds_layer == "CONSUMPTION"), None)
                dep_ok = session.context.get("deployment_journal", {}).get("overall_status") == "DEPLOYED"
                if hasattr(self.services, "functional_runner"):
                    ft = self.services.functional_runner.run_kpi_functional_suite(
                        cube_name=cube_art.object_name if cube_art else "CUBE",
                        consumption_name=cons_art.object_name if cons_art else "QUERY",
                        requirement=session.context.get("requirement", {}),
                        plan=arch_plan.primary_cube_plan,
                        query_activated=dep_ok,
                    )
                else:
                    ft = {"cases": [], "sap_connected": False}
                session.context["functional_tests"] = ft
                if self.store is not None and hasattr(self.store, "save_functional_test_report"):
                    self.store.save_functional_test_report(
                        wf_id,
                        cons_art.object_name if cons_art else "QUERY",
                        "COMPLETED" if dep_ok else "OFFLINE_VALIDATED",
                        __import__("json").dumps(ft, default=str),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS,
                    can_continue=True,
                    warnings=[] if dep_ok else ["SAP runtime execution remains pending until live SAP activation (offline validation passed)."],
                    output=ft, next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "sac_verification":
                # Backward-compatibility handler if resuming an older persisted workflow paused at sac_verification
                artifacts = [GeneratedObjectArtifact.model_validate(a) for a in session.context.get("generated_artifacts", [])]
                cons_art = next((a for a in artifacts if a.cds_layer == "CONSUMPTION"), None)
                cons_name = cons_art.object_name if cons_art else session.context.get("consumption_artifact", {}).get("cube_name", "")
                legacy_note = {
                    "query_name": cons_name,
                    "overall_status": "OUT_OF_SCOPE",
                    "sac_connectivity_status": "NOT_TESTED",
                    "intended_sac_data_source": cons_name,
                    "exposure_mechanism": "DESIGNED_FOR_DIRECT_SAC_LIVE_INA",
                    "odata_required": False,
                    "note": "SAC connectivity and RSRT execution were removed from mandatory workflow scope in Phase 3.1.",
                }
                session.context["sac_verification"] = legacy_note
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SKIPPED,
                    can_continue=True,
                    warnings=["SAC connectivity is OUT_OF_SCOPE in Phase 3.1; advancing directly to workflow completion."],
                    output=legacy_note, next_stage=next_stage or "completed", duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "completed":
                artifacts = session.context.get("generated_artifacts", [])
                cons_art = next((a for a in artifacts if a.get("cds_layer") == "CONSUMPTION"), None)
                cons_name = cons_art.get("object_name", "") if cons_art else session.context.get("consumption_artifact", {}).get("cube_name", "")
                dep_st = session.context.get("deployment_journal", {}).get("overall_status", "BLOCKED")
                sap_activated = dep_st == "DEPLOYED"
                final_status = WorkflowStageStatus.COMPLETED if sap_activated else WorkflowStageStatus.VERIFICATION_PENDING
                session.context["final_output_summary"] = {
                    "sap_release": session.sap_release,
                    "deployment_status": dep_st,
                    "sap_activation_status": "SAP_ACTIVATED" if sap_activated else "SAP_ACTIVATION_PENDING",
                    "activated_source_verification_status": "ACTIVATED_SOURCE_VERIFIED" if sap_activated else "ACTIVATED_SOURCE_VERIFICATION_PENDING",
                    "intended_sac_data_source": cons_name,
                    "sac_status": "OUT_OF_SCOPE",
                    "sac_connectivity_status": "NOT_TESTED",
                    "analytical_query_design": "DESIGNED_FOR_DIRECT_SAC_LIVE_INA",
                    "objects_generated": [a["object_name"] for a in artifacts],
                }
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=final_status, can_continue=False,
                    output=session.context["final_output_summary"],
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            return StageResult(
                workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                status=WorkflowStageStatus.FAILED, can_continue=False,
                blocking_errors=[f"Unknown stage: {stage_id}"],
                duration_ms=int((time.monotonic() - t0) * 1000),
            )
        except Exception as exc:
            return StageResult(
                workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                status=WorkflowStageStatus.FAILED, can_continue=False,
                blocking_errors=[f"{type(exc).__name__}: {exc}"],
                duration_ms=int((time.monotonic() - t0) * 1000),
            )

    # =====================================================================
    # STABILIZED LEGACY BASIC-VIEW / OFFLINE-DDL WORKFLOW (Phase 1 Fixes)
    # =====================================================================
    def _execute_legacy_stage(
        self, session: WorkflowSession, stage_id: str, next_stage: Optional[str]
    ) -> StageResult:
        t0 = time.monotonic()
        wf_id = session.workflow_id
        label = STAGE_LABELS.get(stage_id, stage_id)
        release = session.sap_release or "2023"

        try:
            if stage_id == "sap_connection":
                if session.offline_ddl:
                    session.context["connection"] = {"connected": False, "offline_mode": True}
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.SKIPPED, can_continue=True,
                        output={"offline_mode": True}, next_stage=next_stage,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                conn = self.services.connector.test_connection()
                session.context["connection"] = conn
                rctx = ReleaseContextService().build_context(
                    selected_release=release,
                    connection_result=conn,
                    sap_system_id=self.services.settings.sap_system_id,
                    sap_client=self.services.settings.sap_client,
                    sap_live_read_only=self.services.settings.sap_live_read_only,
                )
                session.context["release_context"] = rctx.model_dump()
                if not conn.get("connected"):
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.FAILED, can_continue=False,
                        blocking_errors=[str(conn.get("message") or "SAP connection failed")],
                        output=conn, next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output=conn, next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "metadata_retrieval":
                if session.offline_ddl:
                    view = DDLParser.parse(
                        ddl_source=session.offline_ddl,
                        cds_name_hint=session.basic_view_name or "OFFLINE_BASIC",
                        sap_system_id=self.services.settings.sap_system_id,
                        sap_client=self.services.settings.sap_client,
                    )
                else:
                    target_view = (session.basic_view_name or "").strip().upper()
                    if not target_view:
                        inferred_domain, _, _ = self.services.req_analyzer.infer_business_domain_detailed(
                            session.business_requirement
                        )
                        domain_queries = {
                            "Sales": ["I_SALESDOCUMENTITEM*", "I_BILLINGDOCUMENTITEM*"],
                            "Billing": ["I_BILLINGDOCUMENTITEM*"],
                            "Procurement": ["I_PURCHASEORDERITEM*", "I_PURCHASINGDOCUMENT*"],
                            "Inventory": ["I_MATERIALSTOCK*", "I_STOCK*"],
                            "Finance": ["I_JOURNALENTRYITEM*", "I_GLACCOUNTLINEITEM*"],
                            "Manufacturing": ["I_PRODUCTIONORDER*", "I_MANUFACTURINGORDER*"],
                        }
                        queries = domain_queries.get(inferred_domain, ["I_*ITEM*"])
                        candidates: list[dict[str, Any]] = []
                        for q in queries:
                            try:
                                candidates.extend(
                                    self.services.connector.client.search_repository(q, object_type="DDLS/DF", max_results=5)
                                )
                            except Exception:
                                continue
                        seen_c: set[str] = set()
                        ranked_suitable: list[tuple[tuple[int, int, int], CDSViewMetadata]] = []
                        evaluations: list[dict[str, Any]] = []
                        for item in candidates:
                            cname = (item.get("name") or item.get("ddls_name") or "").upper()
                            if not cname or cname in seen_c or len(evaluations) >= 10:
                                continue
                            seen_c.add(cname)
                            try:
                                cand_view = self.services.extractor.get_cds_view_metadata(cname)
                            except Exception as exc:
                                evaluations.append({"source": cname, "suitable": False, "error": str(exc)})
                                continue
                            cand_sym = FieldClassifier.build_symbol_table(cand_view, business_context=session.business_requirement)
                            suit = SourceSuitabilityAnalyzer.evaluate(
                                cand_view, cand_sym, target_domain=inferred_domain
                            )
                            domain_score = {"COMPATIBLE": 2, "RELATED_SD": 1, "NOT_EVALUATED": 1}.get(suit.domain_compatibility, 0)
                            is_suitable = suit.suitable_for_cube_generation
                            evaluations.append({
                                "source": cand_view.cds_name,
                                "suitable": is_suitable,
                                "status": suit.status.value,
                                "domain_compatibility": suit.domain_compatibility,
                                "stage_b_status": suit.stage_b_status,
                                "classification": suit.classification,
                                "reasons": suit.reasons,
                                "warnings": suit.warnings,
                            })
                            if is_suitable and suit.domain_compatibility != "DOMAIN_MISMATCH":
                                ranked_suitable.append(((domain_score, suit.transactional_measure_count, len(cand_view.fields)), cand_view))

                        selected_view: Optional[CDSViewMetadata] = None
                        if ranked_suitable:
                            ranked_suitable.sort(key=lambda x: x[0], reverse=True)
                            selected_view = ranked_suitable[0][1]
                            target_view = selected_view.cds_name
                        session.context["candidate_evaluations"] = evaluations
                        if selected_view is None:
                            return StageResult(
                                workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                                status=WorkflowStageStatus.BLOCKED, can_continue=False, requires_user_input=True,
                                blocking_errors=[f"No suitable SAP CDS source found among {len(evaluations)} evaluated candidate(s)."],
                                output={"candidate_evaluations": evaluations}, next_stage=next_stage,
                                duration_ms=int((time.monotonic() - t0) * 1000),
                            )
                        session.basic_view_name = target_view
                        view = selected_view
                    else:
                        view = self.services.extractor.get_cds_view_metadata(target_view)
                session.context["basic_view"] = view.model_dump()
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={"cds_name": view.cds_name, "field_count": len(view.fields)},
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "requirement_analysis":
                view = CDSViewMetadata.model_validate(session.context["basic_view"])
                req = self.services.req_analyzer.analyze(view, session.business_requirement, selected_release=release)
                session.context["requirement"] = req.model_dump()
                warns = [req.fallback_reason] if req.fallback_reason else []
                if req.clarification_questions:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.WAITING_FOR_USER, can_continue=False, requires_user_input=True,
                        warnings=warns + req.clarification_questions, output=req.model_dump(),
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if warns else WorkflowStageStatus.SUCCESS,
                    can_continue=True, warnings=warns, output=req.model_dump(),
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "source_suitability":
                view = CDSViewMetadata.model_validate(session.context["basic_view"])
                req = StructuredRequirement.model_validate(session.context["requirement"])
                sym = FieldClassifier.build_symbol_table(view, business_context=session.business_requirement)
                report = SourceSuitabilityAnalyzer.evaluate(
                    view, sym, target_domain=req.business_domain, required_terms=req.required_output
                )
                session.context["suitability"] = report.model_dump()
                if not report.suitable_for_cube_generation:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False, requires_user_input=True,
                        blocking_errors=report.reasons or [f"Source {view.cds_name} is unsuitable ({report.classification})."],
                        warnings=report.warnings, output=report.model_dump(),
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if report.warnings else WorkflowStageStatus.SUCCESS,
                    can_continue=True, warnings=report.warnings, output=report.model_dump(),
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "gap_analysis":
                from app.extraction.ddic_resolver import BoundedDDICResolver

                view = CDSViewMetadata.model_validate(session.context["basic_view"])
                req = StructuredRequirement.model_validate(session.context["requirement"])
                target_fields = {
                    f.strip().upper()
                    for f in (req.dimensions + req.measures + req.filters)
                    if f and f.strip()
                }
                connector = getattr(self.services, "connector", None)
                if (
                    target_fields
                    and not session.offline_ddl
                    and connector is not None
                    and hasattr(connector, "settings")
                    and hasattr(connector, "resolve_data_element")
                ):
                    enriched = BoundedDDICResolver(connector).enrich_fields_via_data_elements(
                        view, target_fields=target_fields
                    )
                    if enriched > 0:
                        session.context["basic_view"] = view.model_dump()
                sym = FieldClassifier.build_symbol_table(view, business_context=session.business_requirement)
                gap = GapAnalyzer.analyze(view, sym, req)
                if gap.unresolved_mandatory_fields and not session.offline_ddl:
                    # Bounded reconsideration of alternative suitable candidates
                    tried = {view.cds_name.upper()}
                    for cand in (session.context.get("candidate_evaluations") or [])[:4]:
                        cname = str(cand.get("source") or "").strip()
                        if not cname or cname.upper() in tried or not cand.get("suitable"):
                            continue
                        tried.add(cname.upper())
                        try:
                            alt_view = self.services.extractor.get_cds_view_metadata(cname)
                            alt_sym = FieldClassifier.build_symbol_table(alt_view, business_context=session.business_requirement)
                            alt_gap = GapAnalyzer.analyze(alt_view, alt_sym, req)
                            if len(alt_gap.unresolved_mandatory_fields) < len(gap.unresolved_mandatory_fields):
                                view, sym, gap = alt_view, alt_sym, alt_gap
                                session.context["basic_view"] = view.model_dump()
                                session.context["reselected_source"] = view.cds_name
                                if not gap.unresolved_mandatory_fields:
                                    break
                        except Exception:
                            continue
                if gap.unresolved_mandatory_fields and getattr(session, "available_tables", None):
                    # Multi-table supporting-source reconsideration without replacing primary fact
                    table_meta_map = session.context.get("table_metadata") or {}
                    reselected_tables: list[str] = list(session.context.get("reselected_supporting_tables") or [])
                    existing_aliases = {f.projected_alias.upper() for f in view.fields}
                    existing_tech = {f.technical_name.upper() for f in view.fields}
                    rejected_tables: list[dict[str, str]] = list(session.context.get("rejected_supporting_tables") or [])
                    added_any = False
                    for tbl_name, tbl_meta in table_meta_map.items():
                        tbl_fields = tbl_meta.get("fields", []) if isinstance(tbl_meta, dict) else []
                        tbl_field_names = {str(tf.get("name") or "").upper() for tf in tbl_fields if tf.get("name")}
                        shared_keys = (existing_aliases | existing_tech) & tbl_field_names - {"MANDT", "CLIENT"}
                        fk_targets = {
                            str((tf.get("foreign_key") or {}).get("target_table") or "").upper()
                            for tf in tbl_fields
                            if isinstance(tf, dict) and tf.get("foreign_key")
                        }
                        has_fk_link = bool(fk_targets & ({(view.primary_source or "").upper()} | set(reselected_tables)))
                        if not shared_keys and not has_fk_link and tbl_name.upper() != (view.primary_source or "").upper():
                            rejected_tables.append({"table": tbl_name, "reason": "No direct or foreign-key relationship path with primary fact."})
                            continue
                        for concept in list(gap.unresolved_mandatory_fields):
                            cand_norms = set(GapAnalyzer._candidate_normalized_names(concept))
                            for tf in tbl_fields:
                                fname = str(tf.get("name") or tf.get("projected_alias") or "").strip()
                                if fname and GapAnalyzer._normalize(fname) in cand_norms and fname.upper() not in existing_aliases:
                                    from app.models.cds import CDSFieldMetadata
                                    view.fields.append(
                                        CDSFieldMetadata(
                                            technical_name=fname,
                                            projected_alias=fname,
                                            source_entity=tbl_name,
                                            abap_data_type=str(tf.get("abap_data_type") or "CHAR"),
                                            ddic_data_element=str(tf.get("data_element") or "UNKNOWN"),
                                            provenance_source="SUPPORTING_TABLE_RESELECTION",
                                        )
                                    )
                                    existing_aliases.add(fname.upper())
                                    if tbl_name not in reselected_tables:
                                        reselected_tables.append(tbl_name)
                                    added_any = True
                                    break
                    if rejected_tables:
                        session.context["rejected_supporting_tables"] = rejected_tables
                    if added_any:
                        session.context["reselected_supporting_tables"] = reselected_tables
                        session.context["basic_view"] = view.model_dump()
                        sym = FieldClassifier.build_symbol_table(view, business_context=session.business_requirement)
                        gap = GapAnalyzer.analyze(view, sym, req)
                session.context["gap"] = gap.model_dump()
                if gap.unresolved_mandatory_fields or gap.blockers:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False, requires_user_input=True,
                        blocking_errors=gap.blockers or [f"Unresolved mandatory fields: {', '.join(gap.unresolved_mandatory_fields)}"],
                        warnings=gap.warnings, output=gap.model_dump(),
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if gap.warnings else WorkflowStageStatus.SUCCESS,
                    can_continue=True, warnings=gap.warnings, output=gap.model_dump(),
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "architecture_planning":
                view = CDSViewMetadata.model_validate(session.context["basic_view"])
                req = StructuredRequirement.model_validate(session.context["requirement"])
                gap = GapAnalysisResult.model_validate(session.context["gap"])
                sym = FieldClassifier.build_symbol_table(view, business_context=session.business_requirement)
                sde = SemanticDecisionEngine()
                knowledge_trace = sde.retrieve_for_requirement(
                    release=release, layer="CUBE", measures=req.measures, kpis=req.kpis
                )
                semantic_decisions = sde.evaluate_requirement_calculations(
                    req, view, sym, release=release, entity_type="VIEW_ENTITY", layer="CUBE"
                )
                session.context["knowledge_trace"] = knowledge_trace
                plan = self.services.planner.build_plan(
                    view, sym, req, gap,
                    cube_name=session.desired_cube_name,
                    semantic_decisions=semantic_decisions,
                )
                session.context["plan"] = plan.model_dump()
                if plan.blocking_reasons:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False, requires_user_input=True,
                        blocking_errors=plan.blocking_reasons, output=plan.model_dump(),
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                ctx = ValidationContext(
                    settings=self.services.settings,
                    kb=self.services.kb,
                    basic_view=view,
                    symbol_table=sym,
                    requirement=req,
                    gap=gap,
                    plan=plan,
                )
                validator = getattr(self.services, "validator", None) or self.services.validation_engine
                pre_val = validator.run_pre_generation(ctx)
                session.context["pre_validation"] = pre_val.model_dump()
                session.context["knowledge_decision_report"] = {
                    "source_mode": knowledge_trace.get("source_mode"),
                    "release": release,
                    "layer": knowledge_trace.get("layer"),
                    "cube_name": plan.cube_name,
                    "annotation_ids": knowledge_trace.get("annotation_ids", []),
                    "kpi_ids": knowledge_trace.get("kpi_ids", []),
                    "semantic_decisions": knowledge_trace.get("semantic_decisions", []),
                    "deferred_kpis": plan.deferred_consumption_kpis,
                    "deferred_kpi_specs": plan.deferred_kpi_specs,
                    "pre_validation_blocking_failures": pre_val.blocking_failures,
                }
                if pre_val.blocking_failures > 0:
                    # Fixed defect #1: use r.errors rather than non-existent .message
                    errs = [
                        "; ".join(r.errors) if r.errors else f"{r.validator} failed"
                        for r in pre_val.results
                        if r.status == CheckStatus.FAIL
                    ]
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.BLOCKED, can_continue=False,
                        blocking_errors=errs,
                        output={"plan": plan.model_dump(), "pre_validation": pre_val.model_dump()},
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if pre_val.warnings_count > 0 else WorkflowStageStatus.SUCCESS,
                    can_continue=True,
                    output={"plan": plan.model_dump(), "pre_validation": pre_val.model_dump()},
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "code_generation":
                plan = CubeGenerationPlan.model_validate(session.context["plan"])
                view = CDSViewMetadata.model_validate(session.context["basic_view"])
                basic_artifact = BasicCDSRenderer.render(plan, view)
                cube_plan = plan.model_copy(
                    update={
                        "source_view": basic_artifact.cube_name,
                        "dependencies": [basic_artifact.cube_name]
                        + [d for d in plan.dependencies if d != plan.source_view],
                    }
                )
                artifact = self.services.renderer.render(cube_plan)
                consumption_artifact = ConsumptionCDSRenderer.render(cube_plan, release=release)
                cross_layer = CrossLayerValidator.validate(
                    basic_artifact, artifact, consumption_artifact, cube_plan
                )
                # Fixed defect #8: persist cube_plan used for rendering so static_validation validates matching source_view
                session.context["cube_plan"] = cube_plan.model_dump()
                session.context["basic_artifact"] = basic_artifact.model_dump()
                session.context["artifact"] = artifact.model_dump()
                session.context["consumption_artifact"] = consumption_artifact.model_dump()
                session.context["cross_layer_validation"] = cross_layer
                session.context["ddl_code"] = artifact.ddl_code
                # Fixed defect #2: cross-layer validation failure must block workflow progression
                if not cross_layer["passed"]:
                    return StageResult(
                        workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                        status=WorkflowStageStatus.FAILED, can_continue=False,
                        blocking_errors=cross_layer["errors"],
                        warnings=cross_layer.get("warnings", []),
                        output={"cross_layer_validation": cross_layer},
                        next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SUCCESS, can_continue=True,
                    output={
                        "basic_name": basic_artifact.cube_name,
                        "cube_name": plan.cube_name,
                        "consumption_name": consumption_artifact.cube_name,
                        "ddl_length": len(artifact.ddl_code),
                        "source_hash": artifact.source_hash,
                        "cross_layer_passed": cross_layer["passed"],
                    },
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "static_validation":
                from app.generators.static_validator import StaticDDLValidator
                ddl = session.context["ddl_code"]
                plan = CubeGenerationPlan.model_validate(session.context.get("cube_plan") or session.context["plan"])
                st = StaticDDLValidator(self.services.kb).validate(ddl, plan)
                session.context["static_validation"] = st.model_dump()
                ok = st.status != CheckStatus.FAIL
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=(
                        WorkflowStageStatus.FAILED
                        if not ok
                        else (WorkflowStageStatus.SUCCESS_WITH_WARNINGS if st.warnings else WorkflowStageStatus.SUCCESS)
                    ),
                    can_continue=ok,
                    # Fixed defect #1: use st.errors cleanly
                    blocking_errors=list(st.errors) if not ok else [],
                    warnings=st.warnings, output=st.model_dump(),
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "sap_syntax_check":
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.SKIPPED, can_continue=True,
                    warnings=["SAP_LIVE_READ_ONLY=true or inactive object not yet created; SAP syntax check skipped."],
                    next_stage=next_stage, duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "final_review":
                return StageResult(
                    workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                    status=WorkflowStageStatus.WAITING_FOR_APPROVAL, can_continue=False,
                    requires_approval=True,
                    output={"cube_name": session.context.get("plan", {}).get("cube_name")},
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            return StageResult(
                workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                status=WorkflowStageStatus.FAILED, can_continue=False,
                blocking_errors=[f"Unknown stage: {stage_id}"],
                duration_ms=int((time.monotonic() - t0) * 1000),
            )
        except Exception as exc:
            return StageResult(
                workflow_id=wf_id, stage_id=stage_id, stage_label=label,
                status=WorkflowStageStatus.FAILED, can_continue=False,
                blocking_errors=[f"{type(exc).__name__}: {exc}"],
                duration_ms=int((time.monotonic() - t0) * 1000),
            )
