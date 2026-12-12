"""Pydantic models for the centralized automatic workflow state machine."""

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
    RETRYING = "RETRYING"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"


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


class StartWorkflowRequest(BaseModel):
    basic_view_name: str = ""
    business_requirement: str = Field(..., min_length=5)
    desired_cube_name: Optional[str] = None
    offline_ddl: Optional[str] = None


class WorkflowSession(BaseModel):
    workflow_id: str
    basic_view_name: str
    business_requirement: str
    desired_cube_name: Optional[str] = None
    offline_ddl: Optional[str] = None
    current_stage: str = "sap_connection"
    overall_status: WorkflowStageStatus = WorkflowStageStatus.PENDING
    stage_order: list[str] = Field(
        default_factory=lambda: [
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
    )
    stages: dict[str, StageResult] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)
    paused: bool = False
    cancelled: bool = False
