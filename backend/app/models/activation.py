"""Pydantic models for approval, SAP syntax checks, DDLS creation, and activation."""

from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.models.common import CheckStatus


class SAPDiagnostic(BaseModel):
    """Parsed diagnostic entry from SAP ADT checkrun or activation."""

    severity: str  # ERROR | WARNING | INFO
    message: str
    line: Optional[int] = None
    column: Optional[int] = None
    object_name: Optional[str] = None
    matched_error_id: Optional[str] = None
    suggested_fix: Optional[str] = None


class SAPSyntaxCheckResult(BaseModel):
    """Result of an ADT syntax check run."""

    status: CheckStatus
    http_status: Optional[int] = None
    object_name: str
    diagnostics: list[SAPDiagnostic] = Field(default_factory=list)
    requires_inactive_object: bool = False
    message: str = ""
    raw_response: Optional[str] = None


class ApprovalRequest(BaseModel):
    """Explicit approval binding code hash, target system, package, and transport."""

    plan_id: str
    target_system: str = "S3D"
    target_client: str
    cube_name: str
    package: str
    transport_request: str
    source_hash: str
    ddl_code: str
    operation: str = "CREATE_AND_ACTIVATE"  # SYNTAX_CHECK | CREATE | ACTIVATE | CREATE_AND_ACTIVATE
    approved_by: str = "USER"


class ApprovalRecord(BaseModel):
    """Persisted approval token bound to an exact code hash and target object."""

    approval_id: str
    plan_id: str
    target_system: str
    target_client: str
    cube_name: str
    package: str
    transport_request: str
    source_hash: str
    operation: str
    approved_by: str
    approved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    consumed: bool = False


class CreationActivationResult(BaseModel):
    """End-to-end result of controlled SAP DDLS creation, activation, and verification."""

    cube_name: str
    ddls_name: str
    sap_system_id: str = "S3D"
    sap_client: str = ""
    package: str = ""
    transport_request: str = ""
    adt_uri: Optional[str] = None
    creation_status: CheckStatus = CheckStatus.NOT_RUN
    lock_status: CheckStatus = CheckStatus.NOT_RUN
    upload_status: CheckStatus = CheckStatus.NOT_RUN
    syntax_check_status: CheckStatus = CheckStatus.NOT_RUN
    activation_status: CheckStatus = CheckStatus.NOT_RUN
    source_verification_status: CheckStatus = CheckStatus.NOT_RUN
    unlock_status: CheckStatus = CheckStatus.NOT_RUN
    diagnostics: list[SAPDiagnostic] = Field(default_factory=list)
    readback_source: Optional[str] = None
    expected_source_hash: Optional[str] = None
    readback_source_hash: Optional[str] = None
    inactive_object_left_behind: bool = False
    message: str = ""
    eclipse_instructions: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)
