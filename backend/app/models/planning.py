"""Pydantic models for Cube architecture planning and code generation."""

from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.models.common import AggregationBehavior, CDSEntityType, VerificationStatus


class PlannedAnnotation(BaseModel):
    """Annotation selected for the Cube header or a field with rule traceability."""

    name: str
    value: Any
    scope: str  # HEADER | FIELD
    target_field: Optional[str] = None
    reason: str
    rule_id: str
    mandatory: bool = False
    verification_status: VerificationStatus = VerificationStatus.DOCUMENTATION_VERIFIED


class PlannedParameter(BaseModel):
    """Parameter selected for the Cube DDL."""

    name: str
    data_type: str
    purpose: str
    default_value: Optional[str] = None
    source_mapping: Optional[str] = None
    annotations: list[PlannedAnnotation] = Field(default_factory=list)
    verification_status: VerificationStatus = VerificationStatus.DOCUMENTATION_VERIFIED


class PlannedDimension(BaseModel):
    """Dimension or key field in the Cube projection."""

    source_alias: Optional[str] = None
    source_field: str
    target_alias: str
    data_type: str = "UNKNOWN"
    is_key: bool = False
    foreign_key_association: Optional[str] = None
    text_association: Optional[str] = None
    label: Optional[str] = None
    annotations: list[PlannedAnnotation] = Field(default_factory=list)


class PlannedMeasure(BaseModel):
    """Additive/non-additive/calculated measure in the Cube projection."""

    source_alias: Optional[str] = None
    source_field: Optional[str] = None
    target_alias: str
    expression: Optional[str] = None
    data_type: str = "UNKNOWN"
    aggregation_behavior: AggregationBehavior = AggregationBehavior.ADDITIVE
    aggregation_default: str = "#SUM"
    currency_reference: Optional[str] = None
    quantity_reference: Optional[str] = None
    label: Optional[str] = None
    is_calculated: bool = False
    formula_id: Optional[str] = None
    annotations: list[PlannedAnnotation] = Field(default_factory=list)


class PlannedAssociation(BaseModel):
    """Verified association to declare and optionally expose in the Cube."""

    name: str
    target_entity: str
    cardinality: str
    on_condition: str
    expose: bool = True
    verified_target: bool = False


class PlannedJoin(BaseModel):
    """Verified join clause when additional source entities are required."""

    join_type: str = "LEFT OUTER"
    target_entity: str
    alias: str
    on_condition: str
    verified: bool = False


class CubeGenerationPlan(BaseModel):
    """Structured intermediate representation approved before code generation."""

    plan_id: str
    target_system: str = "S3D"
    source_view: str
    target_entity_type: CDSEntityType = CDSEntityType.VIEW_ENTITY
    target_layer: str = "CUBE"
    cube_name: str
    business_requirement: str
    grain: str
    template_name: str = "simple_cube"
    header_annotations: list[PlannedAnnotation] = Field(default_factory=list)
    parameters: list[PlannedParameter] = Field(default_factory=list)
    parameter_mappings: dict[str, str] = Field(default_factory=dict)
    keys: list[PlannedDimension] = Field(default_factory=list)
    dimensions: list[PlannedDimension] = Field(default_factory=list)
    currency_references: list[PlannedDimension] = Field(default_factory=list)
    quantity_references: list[PlannedDimension] = Field(default_factory=list)
    measures: list[PlannedMeasure] = Field(default_factory=list)
    calculations: list[PlannedMeasure] = Field(default_factory=list)
    associations: list[PlannedAssociation] = Field(default_factory=list)
    joins: list[PlannedJoin] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    authorization_plan: dict[str, Any] = Field(default_factory=dict)
    deferred_consumption_kpis: list[str] = Field(default_factory=list)
    deferred_kpi_specs: list[dict[str, Any]] = Field(default_factory=list)
    semantic_decisions: list[dict[str, Any]] = Field(default_factory=list)
    selected_annotations: list[str] = Field(default_factory=list)
    selected_functions: list[str] = Field(default_factory=list)
    selected_casts: list[str] = Field(default_factory=list)
    canonical_knowledge_ids: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    unresolved_requirements: list[str] = Field(default_factory=list)
    closure_warnings: list[str] = Field(default_factory=list)
    validation_results: list[dict[str, Any]] = Field(default_factory=list)
    approved: bool = False
    approved_at: Optional[datetime] = None
    approved_by: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class GeneratedCubeArtifact(BaseModel):
    """Generated Cube DDL with lineage, template info, and deterministic hash."""

    plan_id: str
    cube_name: str
    template_used: str
    ddl_code: str
    source_hash: str
    explanation: str
    field_lineage: list[dict[str, str]] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
