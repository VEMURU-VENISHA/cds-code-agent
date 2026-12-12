"""Explicit approval manager binding SAP write approvals to exact code hashes and targets."""

import hashlib
import uuid
from datetime import datetime, timezone

from app.config.settings import Settings
from app.models.activation import ApprovalRecord, ApprovalRequest
from app.storage.sqlite_store import SQLiteStore


class ApprovalError(Exception):
    """Raised when an approval request or verification fails."""


class ApprovalManager:
    """Creates and verifies hash-bound SAP write approvals."""

    def __init__(self, settings: Settings, store: SQLiteStore) -> None:
        self.settings = settings
        self.store = store

    def create_approval(self, req: ApprovalRequest) -> ApprovalRecord:
        """Issue a persisted approval bound to exact system, client, object, package, transport, and source hash."""
        if req.target_system.upper() != "S3D":
            raise ApprovalError(f"Only target system S3D is permitted, got '{req.target_system}'.")
        if self.settings.sap_client and req.target_client != self.settings.sap_client:
            raise ApprovalError(
                f"Target client '{req.target_client}' does not match configured S3D client '{self.settings.sap_client}'."
            )

        actual_hash = hashlib.sha256(req.ddl_code.encode("utf-8")).hexdigest()
        if actual_hash != req.source_hash:
            raise ApprovalError(
                "Approval rejected: submitted source_hash does not match SHA-256 of exact DDL code."
            )
        if not req.package.strip():
            raise ApprovalError("Development package is required for SAP creation approval.")
        if not req.transport_request.strip():
            raise ApprovalError("Transport request is required for SAP creation approval.")

        record = ApprovalRecord(
            approval_id=f"appr-{uuid.uuid4().hex[:14]}",
            plan_id=req.plan_id,
            target_system=req.target_system.upper(),
            target_client=req.target_client,
            cube_name=req.cube_name.upper(),
            package=req.package.upper(),
            transport_request=req.transport_request.upper(),
            source_hash=actual_hash,
            operation=req.operation,
            approved_by=req.approved_by,
            approved_at=datetime.now(timezone.utc),
            consumed=False,
        )
        self.store.save_approval(
            {
                **record.model_dump(),
                "approved_at": record.approved_at.isoformat(),
            }
        )
        return record

    def verify_and_consume(
        self,
        approval_id: str,
        target_client: str,
        cube_name: str,
        package: str,
        transport_request: str,
        ddl_code: str,
        operation: str,
    ) -> ApprovalRecord:
        """Verify an unconsumed approval matches exact DDL hash and target metadata, then consume it."""
        code_hash = hashlib.sha256(ddl_code.encode("utf-8")).hexdigest()
        rec = self.store.get_valid_approval(
            approval_id=approval_id,
            target_system="S3D",
            target_client=target_client,
            cube_name=cube_name.upper(),
            package=package.upper(),
            transport_request=transport_request.upper(),
            source_hash=code_hash,
            operation=operation,
        )
        if not rec:
            raise ApprovalError(
                "No valid unconsumed approval matches this exact DDL hash, object name, package, transport, client, and operation."
            )
        self.store.mark_approval_consumed(approval_id)
        return ApprovalRecord.model_validate(rec)
