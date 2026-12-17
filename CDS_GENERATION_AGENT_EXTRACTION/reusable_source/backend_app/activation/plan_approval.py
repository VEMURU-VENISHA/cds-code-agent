"""PlanApprovalManager: Editable requirement/architecture approval with immutable snapshot & hash binding (Phase 10)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.models.planning import ApprovedPlanSnapshot, MultiLayerArchitecturePlan
from app.storage.sqlite_store import SQLiteStore


class PlanApprovalManager:
    """Manages mandatory human approval before code generation and invalidates on edits."""

    def __init__(self, store: SQLiteStore) -> None:
        self.store = store

    @staticmethod
    def compute_plan_hash(payload: dict[str, Any]) -> str:
        canonical = json.dumps(payload, sort_keys=True, default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def approve_plan(
        self,
        *,
        workflow_id: str,
        arch_plan: MultiLayerArchitecturePlan,
        approved_requirement: dict[str, Any],
        approved_tables: list[dict[str, Any]],
        approved_fields: list[dict[str, Any]],
        approved_relationships: list[dict[str, Any]],
        release_context: dict[str, Any],
        approved_by: str = "USER",
    ) -> ApprovedPlanSnapshot:
        """Persist immutable approved snapshot and mark arch_plan approved."""
        if arch_plan.blocking_reasons:
            raise ValueError(
                f"Cannot approve plan with unresolved blocking reasons: {'; '.join(arch_plan.blocking_reasons)}"
            )

        approved_formulas = approved_requirement.get("kpi_definitions") or []
        approved_params = [p for p in arch_plan.parameter_forwarding_matrix]
        payload_for_hash = {
            "workflow_id": workflow_id,
            "plan_id": arch_plan.plan_id,
            "plan_version": arch_plan.plan_version,
            "approved_requirement": approved_requirement,
            "approved_tables": approved_tables,
            "approved_fields": approved_fields,
            "approved_relationships": approved_relationships,
            "approved_architecture": arch_plan.model_dump(exclude={"approved", "approved_at", "approved_by", "approval_hash"}),
            "release_context": release_context,
        }
        approval_hash = self.compute_plan_hash(payload_for_hash)
        now = datetime.now(timezone.utc)
        snap = ApprovedPlanSnapshot(
            snapshot_id=f"snap-{uuid.uuid4().hex[:12]}",
            workflow_id=workflow_id,
            plan_id=arch_plan.plan_id,
            plan_version=arch_plan.plan_version,
            approved_requirement=approved_requirement,
            approved_tables=approved_tables,
            approved_fields=approved_fields,
            approved_relationships=approved_relationships,
            approved_formulas=approved_formulas,
            approved_parameters=approved_params,
            approved_architecture=arch_plan.model_dump(),
            release_context=release_context,
            metadata_snapshot_refs=[str(t.get("table_name", "")) for t in approved_tables if t.get("table_name")],
            approved_by=approved_by,
            approved_at=now,
            approval_hash=approval_hash,
        )
        arch_plan.approved = True
        arch_plan.approval_hash = approval_hash
        arch_plan.approved_at = now
        arch_plan.approved_by = approved_by

        self.store.save_approved_plan_snapshot(
            snapshot_id=snap.snapshot_id,
            workflow_id=workflow_id,
            plan_id=arch_plan.plan_id,
            plan_version=arch_plan.plan_version,
            approval_hash=approval_hash,
            approved_by=approved_by,
            approved_at=now.isoformat(),
            snapshot_json=snap.model_dump_json(),
        )
        self.store.record_audit(
            "PLAN_APPROVED",
            arch_plan.plan_id,
            arch_plan.target_system,
            {"workflow_id": workflow_id, "plan_version": arch_plan.plan_version, "approval_hash": approval_hash},
        )
        return snap

    @staticmethod
    def invalidate_on_modification(arch_plan: MultiLayerArchitecturePlan) -> MultiLayerArchitecturePlan:
        """Invalidate any prior approval whenever upstream requirement/table/mapping/plan edits occur."""
        arch_plan.approved = False
        arch_plan.approval_hash = None
        arch_plan.approved_at = None
        arch_plan.approved_by = None
        arch_plan.plan_version += 1
        return arch_plan
