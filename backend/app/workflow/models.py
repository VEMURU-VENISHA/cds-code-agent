"""Pydantic models for the centralized automatic 31-stage workflow state machine."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class WorkflowStageStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    SUCCESS_WITH_WARNINGS = "SUCCESS_WITH_WARNINGS"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    WAITING_FOR_USER = "WAITING_FOR_USER"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    WAITING_FOR_REQUIREMENT_APPROVAL = "WAITING_FOR_REQUIREMENT_APPROVAL"
    WAITING_FOR_DEPLOYMENT_APPROVAL = "WAITING_FOR_DEPLOYMENT_APPROVAL"
    WAITING_FOR_CLARIFICATION = "WAITING_FOR_CLARIFICATION"
    RETRYING = "RETRYING"
    SKIPPED = "SKIPPED"
    PAUSED = "PAUSED"
    PAUSED_GEMINI_QUOTA = "PAUSED_GEMINI_QUOTA"
    CANCELLED = "CANCELLED"
    PARTIALLY_DEPLOYED = "PARTIALLY_DEPLOYED"
    VERIFICATION_PENDING = "VERIFICATION_PENDING"
    COMPLETED = "COMPLETED"


WORKFLOW_STAGE_ORDER: list[str] = [
    "input_received",
    "sap_connection",
    "release_verification",
    "requirement_analysis",
    "table_metadata_extraction",
    "table_selection",
    "field_mapping",
    "gap_analysis",
    "relationship_discovery",
    "kpi_planning",
    "parameter_planning",
    "architecture_planning",
    "pre_generation_validation",
    "waiting_for_requirement_approval",
    "requirement_approved",
    "knowledge_retrieval",
    "template_selection",
    "llm_generation",
    "static_validation",
    "cross_layer_validation",
    "error_correction",
    "final_code_review",
    "waiting_for_deployment_approval",
    "deployment_approved",
    "sap_creation",
    "sap_syntax_validation",
    "sap_activation",
    "active_source_verification",
    "functional_validation",
    "completed",
]


class StageResult(BaseModel):
    workflow_id: str
    stage_id: str
    stage_label: str = ""
    status: WorkflowStageStatus = WorkflowStageStatus.PENDING
    can_continue: bool = False
    requires_user_input: bool = False
    requires_approval: bool = False
    blocking_errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    output: dict[str, Any] = Field(default_factory=dict)
    next_stage: Optional[str] = None
    duration_ms: int = 0
    retry_count: int = 0
    executed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class StartWorkflowRequest(BaseModel):
    sap_release: str = "2023"
    business_requirement: str = Field(..., min_length=5)
    available_tables: list[str] = Field(default_factory=list)
    available_tables_raw: str = ""
    basic_view_name: str = ""
    desired_cube_name: Optional[str] = None
    offline_ddl: Optional[str] = None
    offline_table_metadata: Optional[list[dict[str, Any]]] = None
    auto_approve_plan: bool = False
    execution_mode: str = "AUTO"  # AUTO | LIVE | OFFLINE_TEST
    require_llm: Optional[bool] = None
    authorization_policy: dict[str, Any] = Field(default_factory=dict)


class PlanEditRequest(BaseModel):
    """Editable fields the user can adjust during Requirement/Architecture Plan Review."""

    business_requirement: Optional[str] = None
    requirement_override: Optional[dict[str, Any]] = None
    selected_tables: Optional[list[str]] = None
    field_mapping_overrides: Optional[dict[str, dict[str, Any]]] = None
    kpi_overrides: Optional[list[dict[str, Any]]] = None
    parameter_overrides: Optional[list[dict[str, Any]]] = None
    filter_overrides: Optional[list[str]] = None
    join_overrides: Optional[list[dict[str, Any]]] = None
    object_name_overrides: Optional[dict[str, str]] = None
    regenerate_architecture: bool = False


class WorkflowSession(BaseModel):
    workflow_id: str
    sap_release: str = "2023"
    basic_view_name: str = ""
    available_tables: list[str] = Field(default_factory=list)
    invalid_tables: list[str] = Field(default_factory=list)
    business_requirement: str
    desired_cube_name: Optional[str] = None
    offline_ddl: Optional[str] = None
    execution_mode: str = "LIVE"
    require_llm: bool = True
    current_stage: str = "input_received"
    overall_status: WorkflowStageStatus = WorkflowStageStatus.PENDING
    stage_order: list[str] = Field(default_factory=lambda: list(WORKFLOW_STAGE_ORDER))
    stages: dict[str, StageResult] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)
    plan_version: int = 1
    plan_approved: bool = False
    approval_hash: Optional[str] = None
    deployment_approved: bool = False
    deployment_approval_id: Optional[str] = None
    paused: bool = False
    cancelled: bool = False
    history: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
