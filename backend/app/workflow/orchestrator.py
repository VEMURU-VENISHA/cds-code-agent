"""Centralized automatic workflow orchestrator for the CDS Cube Generation Agent."""

import time
import uuid
from typing import Any, Optional

from app.analysis.field_classifier import FieldClassifier
from app.analysis.gap_analyzer import GapAnalyzer
from app.analysis.source_suitability import SourceSuitabilityAnalyzer
from app.extraction.ddl_parser import DDLParser
from app.models.analysis import GapAnalysisResult, StructuredRequirement
from app.models.cds import CDSViewMetadata
from app.models.common import CheckStatus
from app.models.planning import CubeGenerationPlan
from app.workflow.models import StageResult, WorkflowSession, WorkflowStageStatus


STAGE_LABELS: dict[str, str] = {
    "sap_connection": "SAP Connection & Release Detection",
    "metadata_retrieval": "CDS Source & DDIC Metadata Retrieval",
    "requirement_analysis": "Requirement Analysis (Gemini / Fallback)",
    "source_suitability": "Requirement-Aware Source Suitability",
    "gap_analysis": "Field Mapping & Gap Analysis",
    "architecture_planning": "Architecture, Knowledge & Pre-Validation",
    "code_generation": "Deterministic CDS Code Generation",
    "static_validation": "Static DDL Validation",
    "sap_syntax_check": "SAP Syntax Validation",
    "final_review": "Final Review & Approval Gate",
}


class WorkflowOrchestrator:
    """Executes eligible CDS Cube generation stages automatically in dependency order."""

    def __init__(self, services: Any) -> None:
        self.services = services
        self.sessions: dict[str, WorkflowSession] = {}

    def create_session(
        self,
        basic_view_name: str,
        business_requirement: str,
        desired_cube_name: Optional[str] = None,
        offline_ddl: Optional[str] = None,
    ) -> WorkflowSession:
        wf_id = f"wf-{uuid.uuid4().hex[:10]}"
        session = WorkflowSession(
            workflow_id=wf_id,
            basic_view_name=basic_view_name.strip(),
            business_requirement=business_requirement.strip(),
            desired_cube_name=desired_cube_name.strip() if desired_cube_name else None,
            offline_ddl=offline_ddl.strip() if offline_ddl else None,
        )
        for sid in session.stage_order:
            session.stages[sid] = StageResult(
                workflow_id=wf_id,
                stage_id=sid,
                stage_label=STAGE_LABELS.get(sid, sid),
                status=WorkflowStageStatus.PENDING,
            )
        self.sessions[wf_id] = session
        return session

    def get_session(self, workflow_id: str) -> Optional[WorkflowSession]:
        return self.sessions.get(workflow_id)

    def pause(self, workflow_id: str) -> Optional[WorkflowSession]:
        s = self.sessions.get(workflow_id)
        if s:
            s.paused = True
            s.overall_status = WorkflowStageStatus.WAITING_FOR_USER
        return s

    def cancel(self, workflow_id: str) -> Optional[WorkflowSession]:
        s = self.sessions.get(workflow_id)
        if s:
            s.cancelled = True
            s.overall_status = WorkflowStageStatus.CANCELLED
        return s

    def run_until_pause_or_done(self, workflow_id: str) -> WorkflowSession:
        session = self.sessions[workflow_id]
        session.paused = False
        if session.cancelled:
            session.overall_status = WorkflowStageStatus.CANCELLED
            return session

        session.overall_status = WorkflowStageStatus.RUNNING
        for idx, stage_id in enumerate(session.stage_order):
            if session.cancelled:
                session.overall_status = WorkflowStageStatus.CANCELLED
                return session
            if session.paused:
                session.overall_status = WorkflowStageStatus.WAITING_FOR_USER
                return session

            existing = session.stages[stage_id]
            if existing.status in (
                WorkflowStageStatus.SUCCESS,
                WorkflowStageStatus.SUCCESS_WITH_WARNINGS,
                WorkflowStageStatus.SKIPPED,
            ):
                continue

            session.current_stage = stage_id
            next_stage = session.stage_order[idx + 1] if idx + 1 < len(session.stage_order) else None
            res = self._execute_stage(session, stage_id, next_stage)
            session.stages[stage_id] = res

            if not res.can_continue:
                session.overall_status = res.status
                return session

        session.overall_status = session.stages[session.stage_order[-1]].status
        return session

    def _execute_stage(
        self, session: WorkflowSession, stage_id: str, next_stage: Optional[str]
    ) -> StageResult:
        t0 = time.monotonic()
        wf_id = session.workflow_id
        label = STAGE_LABELS.get(stage_id, stage_id)

        try:
            if stage_id == "sap_connection":
                if session.offline_ddl:
                    return StageResult(
                        workflow_id=wf_id,
                        stage_id=stage_id,
                        stage_label=label,
                        status=WorkflowStageStatus.SKIPPED,
                        can_continue=True,
                        warnings=["Offline DDL provided; SAP live connection skipped."],
                        next_stage=next_stage,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                conn = self.services.connector.test_connection()
                session.context["connection"] = conn
                ok = bool(conn.get("connected"))
                return StageResult(
                    workflow_id=wf_id,
                    stage_id=stage_id,
                    stage_label=label,
                    status=WorkflowStageStatus.SUCCESS if ok else WorkflowStageStatus.FAILED,
                    can_continue=ok,
                    blocking_errors=[] if ok else [str(conn.get("message") or "SAP connection failed.")],
                    output={"sap_release": conn.get("sap_release", "UNKNOWN"), "system_id": conn.get("system_id")},
                    next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "metadata_retrieval":
                if session.offline_ddl:
                    view = DDLParser.parse(session.offline_ddl)
                    if session.basic_view_name:
                        view.ddls_name = session.basic_view_name.upper()
                else:
                    target_view = (session.basic_view_name or "").strip()
                    if not target_view:
                        # Problem-statement-only mode: bounded multi-query discovery + suitability evaluation
                        req_low = session.business_requirement.lower()
                        queries: list[str] = []
                        if any(k in req_low for k in ("sales", "billing", "revenue", "customer", "invoice")):
                            queries.extend(["I_*Sales*Item*", "I_*Billing*Item*", "I_*Sales*"])
                        elif any(k in req_low for k in ("purchase", "procurement", "supplier", "vendor")):
                            queries.extend(["I_*PurchaseOrder*Item*", "I_*Purchase*"])
                        elif any(k in req_low for k in ("inventory", "stock", "warehouse")):
                            queries.extend(["I_*MaterialStock*", "I_*Stock*"])
                        elif any(k in req_low for k in ("finance", "journal", "accounting", "ledger")):
                            queries.extend(["I_*JournalEntry*Item*", "I_*Accounting*"])
                        elif any(k in req_low for k in ("manufacturing", "production")):
                            queries.extend(["I_*ProductionOrder*", "I_*Manufacturing*"])
                        if not queries:
                            words = [w for w in session.business_requirement.split() if len(w) > 3 and w.isalpha()][:3]
                            queries = [f"I_*{w}*" for w in words] or ["I_*"]

                        seen: set[str] = set()
                        candidates: list[dict[str, Any]] = []
                        for q in queries[:3]:
                            for item in self.services.connector.client.search_repository(
                                query=q, object_type="DDLS/DF", max_results=5
                            ):
                                cname = str(item.get("name") or item.get("ddls_name") or "").strip()
                                if cname and cname.upper() not in seen:
                                    seen.add(cname.upper())
                                    candidates.append(item)

                        if not candidates:
                            return StageResult(
                                workflow_id=wf_id,
                                stage_id=stage_id,
                                stage_label=label,
                                status=WorkflowStageStatus.BLOCKED,
                                can_continue=False,
                                requires_user_input=True,
                                blocking_errors=["No SAP CDS source found for the business problem statement."],
                                next_stage=next_stage,
                                duration_ms=int((time.monotonic() - t0) * 1000),
                            )

                        inferred_domain = "General"
                        if any(k in req_low for k in ("sales", "billing", "revenue", "customer", "invoice")):
                            inferred_domain = "Sales"
                        elif any(k in req_low for k in ("purchase", "procurement", "supplier", "vendor")):
                            inferred_domain = "Procurement"
                        elif any(k in req_low for k in ("inventory", "stock", "warehouse")):
                            inferred_domain = "Inventory"
                        elif any(k in req_low for k in ("finance", "journal", "accounting", "ledger")):
                            inferred_domain = "Finance"
                        elif any(k in req_low for k in ("manufacturing", "production")):
                            inferred_domain = "Manufacturing"

                        evaluations: list[dict[str, Any]] = []
                        ranked_suitable: list[tuple[tuple[int, int, int], CDSViewMetadata]] = []
                        for cand in candidates[:10]:
                            cname = str(cand.get("name") or cand.get("ddls_name") or "")
                            try:
                                cand_view = self.services.extractor.get_cds_view_metadata(cname)
                            except Exception as exc:
                                evaluations.append({"source": cname, "suitable": False, "status": "RETRIEVAL_ERROR", "reason": str(exc)})
                                continue
                            cand_sym = FieldClassifier.build_symbol_table(
                                cand_view, business_context=session.business_requirement
                            )
                            suit = SourceSuitabilityAnalyzer.evaluate(
                                cand_view, cand_sym, target_domain=inferred_domain
                            )
                            is_suitable = suit.suitable_for_cube_generation and suit.status != CheckStatus.FAIL
                            domain_score = 2 if suit.domain_compatibility == "COMPATIBLE" else (1 if suit.domain_compatibility == "RELATED_SD" else 0)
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
                                score = (domain_score, suit.transactional_measure_count, len(cand_view.fields))
                                ranked_suitable.append((score, cand_view))

                        import logging
                        logging.getLogger("cds_cube_agent.orchestrator").info(
                            "Discovery wf=%s domain=%s queries=%s candidates=%d evaluated=%d",
                            wf_id,
                            inferred_domain,
                            queries[:3],
                            len(candidates),
                            len(evaluations),
                        )

                        selected_view: Optional[CDSViewMetadata] = None
                        if ranked_suitable:
                            ranked_suitable.sort(key=lambda x: x[0], reverse=True)
                            selected_view = ranked_suitable[0][1]
                            target_view = selected_view.cds_name

                        session.context["candidate_evaluations"] = evaluations
                        if selected_view is None:
                            return StageResult(
                                workflow_id=wf_id,
                                stage_id=stage_id,
                                stage_label=label,
                                status=WorkflowStageStatus.BLOCKED,
                                can_continue=False,
                                requires_user_input=True,
                                blocking_errors=[
                                    f"No suitable SAP CDS source found among {len(evaluations)} evaluated candidate(s)."
                                ],
                                output={"candidate_evaluations": evaluations},
                                next_stage=next_stage,
                                duration_ms=int((time.monotonic() - t0) * 1000),
                            )
                        session.basic_view_name = target_view
                        view = selected_view
                    else:
                        view = self.services.extractor.get_cds_view_metadata(target_view)
                session.context["basic_view"] = view.model_dump()
                return StageResult(
                    workflow_id=wf_id,
                    stage_id=stage_id,
                    stage_label=label,
                    status=WorkflowStageStatus.SUCCESS,
                    can_continue=True,
                    output={"cds_name": view.cds_name, "field_count": len(view.fields)},
                    next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "requirement_analysis":
                view = CDSViewMetadata.model_validate(session.context["basic_view"])
                req = self.services.req_analyzer.analyze(view, session.business_requirement)
                session.context["requirement"] = req.model_dump()
                warns = [req.fallback_reason] if req.fallback_reason else []
                if req.clarification_questions:
                    return StageResult(
                        workflow_id=wf_id,
                        stage_id=stage_id,
                        stage_label=label,
                        status=WorkflowStageStatus.WAITING_FOR_USER,
                        can_continue=False,
                        requires_user_input=True,
                        warnings=warns + req.clarification_questions,
                        output=req.model_dump(),
                        next_stage=next_stage,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id,
                    stage_id=stage_id,
                    stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if warns else WorkflowStageStatus.SUCCESS,
                    can_continue=True,
                    warnings=warns,
                    output=req.model_dump(),
                    next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "source_suitability":
                view = CDSViewMetadata.model_validate(session.context["basic_view"])
                req = StructuredRequirement.model_validate(session.context["requirement"])
                sym = FieldClassifier.build_symbol_table(view, business_context=session.business_requirement)
                report = SourceSuitabilityAnalyzer.evaluate(
                    view,
                    sym,
                    target_domain=req.business_domain,
                    required_terms=req.required_output,
                )
                session.context["suitability"] = report.model_dump()
                if not report.suitable_for_cube_generation:
                    return StageResult(
                        workflow_id=wf_id,
                        stage_id=stage_id,
                        stage_label=label,
                        status=WorkflowStageStatus.BLOCKED,
                        can_continue=False,
                        requires_user_input=True,
                        blocking_errors=report.reasons or [f"Source {view.cds_name} is unsuitable ({report.classification})."],
                        warnings=report.warnings,
                        output=report.model_dump(),
                        next_stage=next_stage,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id,
                    stage_id=stage_id,
                    stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if report.warnings else WorkflowStageStatus.SUCCESS,
                    can_continue=True,
                    warnings=report.warnings,
                    output=report.model_dump(),
                    next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "gap_analysis":
                view = CDSViewMetadata.model_validate(session.context["basic_view"])
                req = StructuredRequirement.model_validate(session.context["requirement"])
                sym = FieldClassifier.build_symbol_table(view, business_context=session.business_requirement)
                gap = GapAnalyzer.analyze(view, sym, req)
                session.context["gap"] = gap.model_dump()
                if gap.unresolved_mandatory_fields or gap.recommended_architecture == "BLOCKED":
                    return StageResult(
                        workflow_id=wf_id,
                        stage_id=stage_id,
                        stage_label=label,
                        status=WorkflowStageStatus.BLOCKED,
                        can_continue=False,
                        requires_user_input=True,
                        blocking_errors=gap.blockers or [f"Unresolved mandatory fields: {', '.join(gap.unresolved_mandatory_fields)}"],
                        warnings=gap.warnings,
                        output=gap.model_dump(),
                        next_stage=next_stage,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id,
                    stage_id=stage_id,
                    stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if gap.warnings else WorkflowStageStatus.SUCCESS,
                    can_continue=True,
                    warnings=gap.warnings,
                    output=gap.model_dump(),
                    next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "architecture_planning":
                from app.knowledge.semantic_decision_engine import SemanticDecisionEngine
                from app.validators import ValidationContext

                view = CDSViewMetadata.model_validate(session.context["basic_view"])
                req = StructuredRequirement.model_validate(session.context["requirement"])
                gap = GapAnalysisResult.model_validate(session.context["gap"])
                sym = FieldClassifier.build_symbol_table(view, business_context=session.business_requirement)
                sde = SemanticDecisionEngine()
                knowledge_trace = sde.retrieve_for_requirement(
                    release="2023",
                    layer="CUBE",
                    measures=req.measures,
                    kpis=req.kpis,
                )
                semantic_decisions = sde.evaluate_requirement_calculations(
                    req, view, sym, release="2023", entity_type="VIEW_ENTITY", layer="CUBE"
                )
                session.context["knowledge_trace"] = knowledge_trace
                plan = self.services.planner.build_plan(
                    view,
                    sym,
                    req,
                    gap,
                    cube_name=session.desired_cube_name,
                    semantic_decisions=semantic_decisions,
                )
                session.context["plan"] = plan.model_dump()
                if plan.blocking_reasons:
                    return StageResult(
                        workflow_id=wf_id,
                        stage_id=stage_id,
                        stage_label=label,
                        status=WorkflowStageStatus.BLOCKED,
                        can_continue=False,
                        requires_user_input=True,
                        blocking_errors=plan.blocking_reasons,
                        output=plan.model_dump(),
                        next_stage=next_stage,
                        duration_ms=int((time.monotonic() - t0) * 1000),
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
                    "release": knowledge_trace.get("release"),
                    "layer": knowledge_trace.get("layer"),
                    "cube_name": plan.cube_name,
                    "annotation_ids": knowledge_trace.get("annotation_ids", []),
                    "kpi_ids": knowledge_trace.get("kpi_ids", []),
                    "semantic_decisions": knowledge_trace.get("semantic_decisions", []),
                    "deferred_kpis": getattr(plan, "deferred_kpis", []),
                    "pre_validation_blocking_failures": pre_val.blocking_failures,
                }
                if pre_val.blocking_failures > 0:
                    errs = [r.message for r in pre_val.results if r.status == CheckStatus.FAIL]
                    return StageResult(
                        workflow_id=wf_id,
                        stage_id=stage_id,
                        stage_label=label,
                        status=WorkflowStageStatus.BLOCKED,
                        can_continue=False,
                        blocking_errors=errs,
                        output={"plan": plan.model_dump(), "pre_validation": pre_val.model_dump()},
                        next_stage=next_stage,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                    )
                return StageResult(
                    workflow_id=wf_id,
                    stage_id=stage_id,
                    stage_label=label,
                    status=WorkflowStageStatus.SUCCESS_WITH_WARNINGS if pre_val.warnings_count > 0 else WorkflowStageStatus.SUCCESS,
                    can_continue=True,
                    output={"plan": plan.model_dump(), "pre_validation": pre_val.model_dump()},
                    next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "code_generation":
                from app.generators.multi_layer_renderer import BasicCDSRenderer, ConsumptionCDSRenderer
                from app.validators.cross_layer import CrossLayerValidator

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
                consumption_artifact = ConsumptionCDSRenderer.render(cube_plan)
                cross_layer = CrossLayerValidator.validate(
                    basic_artifact, artifact, consumption_artifact, cube_plan
                )
                session.context["basic_artifact"] = basic_artifact.model_dump()
                session.context["artifact"] = artifact.model_dump()
                session.context["consumption_artifact"] = consumption_artifact.model_dump()
                session.context["cross_layer_validation"] = cross_layer
                session.context["ddl_code"] = artifact.ddl_code
                return StageResult(
                    workflow_id=wf_id,
                    stage_id=stage_id,
                    stage_label=label,
                    status=WorkflowStageStatus.SUCCESS,
                    can_continue=True,
                    output={
                        "basic_name": basic_artifact.cube_name,
                        "cube_name": plan.cube_name,
                        "consumption_name": consumption_artifact.cube_name,
                        "ddl_length": len(artifact.ddl_code),
                        "source_hash": artifact.source_hash,
                        "cross_layer_passed": cross_layer["passed"],
                    },
                    next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "static_validation":
                from app.generators.static_validator import StaticDDLValidator

                ddl = session.context["ddl_code"]
                plan = CubeGenerationPlan.model_validate(session.context["plan"])
                st = StaticDDLValidator(self.services.kb).validate(ddl, plan)
                session.context["static_validation"] = st.model_dump()
                ok = st.status != CheckStatus.FAIL
                return StageResult(
                    workflow_id=wf_id,
                    stage_id=stage_id,
                    stage_label=label,
                    status=(
                        WorkflowStageStatus.FAILED
                        if not ok
                        else (WorkflowStageStatus.SUCCESS_WITH_WARNINGS if st.warnings else WorkflowStageStatus.SUCCESS)
                    ),
                    can_continue=ok,
                    blocking_errors=[st.message] if not ok else [],
                    warnings=st.warnings,
                    output=st.model_dump(),
                    next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "sap_syntax_check":
                return StageResult(
                    workflow_id=wf_id,
                    stage_id=stage_id,
                    stage_label=label,
                    status=WorkflowStageStatus.SKIPPED,
                    can_continue=True,
                    warnings=["SAP_LIVE_READ_ONLY=true or inactive object not yet created; SAP syntax check skipped."],
                    next_stage=next_stage,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            if stage_id == "final_review":
                return StageResult(
                    workflow_id=wf_id,
                    stage_id=stage_id,
                    stage_label=label,
                    status=WorkflowStageStatus.WAITING_FOR_APPROVAL,
                    can_continue=False,
                    requires_approval=True,
                    output={"cube_name": session.context.get("plan", {}).get("cube_name")},
                    duration_ms=int((time.monotonic() - t0) * 1000),
                )

            return StageResult(
                workflow_id=wf_id,
                stage_id=stage_id,
                stage_label=label,
                status=WorkflowStageStatus.FAILED,
                can_continue=False,
                blocking_errors=[f"Unknown stage: {stage_id}"],
                duration_ms=int((time.monotonic() - t0) * 1000),
            )
        except Exception as exc:
            return StageResult(
                workflow_id=wf_id,
                stage_id=stage_id,
                stage_label=label,
                status=WorkflowStageStatus.FAILED,
                can_continue=False,
                blocking_errors=[f"{type(exc).__name__}: {exc}"],
                duration_ms=int((time.monotonic() - t0) * 1000),
            )
