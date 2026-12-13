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


class PlannedObjectSpec(BaseModel):
    """Specification for any CDS or DCL object in a dynamically planned multi-layer architecture."""

    object_name: str
    object_type: str  # BASIC_TRANSACTIONAL | BASIC_MASTER_DATA | BASIC_HEADER | BASIC_ITEM | BASIC_CONFIG | BASIC_CALENDAR | BASIC_TARGET | TEXT | DIMENSION | COMPOSITE | HELPER | UNION | SNAPSHOT | PRE_AGGREGATION | ANALYTICAL_CUBE | CONSUMPTION_QUERY | DCL
    cds_layer: str  # BASIC | TEXT | DIMENSION | COMPOSITE | HELPER | UNION | SNAPSHOT | PRE_AGGREGATION | CUBE | CONSUMPTION | DCL
    entity_type: CDSEntityType = CDSEntityType.VIEW_ENTITY
    business_purpose: str = ""
    source_objects: list[str] = Field(default_factory=list)
    projected_fields: list[dict[str, Any]] = Field(default_factory=list)
    keys: list[PlannedDimension] = Field(default_factory=list)
    dimensions: list[PlannedDimension] = Field(default_factory=list)
    currency_references: list[PlannedDimension] = Field(default_factory=list)
    quantity_references: list[PlannedDimension] = Field(default_factory=list)
    measures: list[PlannedMeasure] = Field(default_factory=list)
    calculations: list[PlannedMeasure] = Field(default_factory=list)
    joins: list[PlannedJoin] = Field(default_factory=list)
    associations: list[PlannedAssociation] = Field(default_factory=list)
    parameters: list[PlannedParameter] = Field(default_factory=list)
    parameter_forwarding: dict[str, str] = Field(default_factory=dict)
    filters: list[str] = Field(default_factory=list)
    formulas: list[dict[str, Any]] = Field(default_factory=list)
    aggregation_rules: list[str] = Field(default_factory=list)
    currency_references_names: list[str] = Field(default_factory=list)
    unit_references_names: list[str] = Field(default_factory=list)
    required_annotations: list[PlannedAnnotation] = Field(default_factory=list)
    authorization_policy: dict[str, Any] = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)
    template_candidates: list[str] = Field(default_factory=list)
    release_compatibility: str = "SUPPORTED"
    functional_tests: list[str] = Field(default_factory=list)


class MultiLayerArchitecturePlan(BaseModel):
    """Complete dynamically determined multi-layer CDS architecture with topological order."""

    plan_id: str
    plan_version: int = 1
    target_system: str = "S3D"
    selected_release: str = "2023"
    business_requirement: str = ""
    objects: list[PlannedObjectSpec] = Field(default_factory=list)
    dependency_graph: dict[str, list[str]] = Field(default_factory=dict)
    topological_order: list[str] = Field(default_factory=list)
    parameter_forwarding_matrix: list[dict[str, Any]] = Field(default_factory=list)
    cube_plans: list[CubeGenerationPlan] = Field(default_factory=list)
    primary_cube_plan: Optional[CubeGenerationPlan] = None
    authorization_policy: dict[str, Any] = Field(default_factory=dict)
    sac_requirements: list[str] = Field(default_factory=list)
    release_compatibility: str = "SUPPORTED"
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    approved: bool = False
    approval_hash: Optional[str] = None
    approved_at: Optional[datetime] = None
    approved_by: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ApprovedPlanSnapshot(BaseModel):
    """Immutable snapshot persisted on requirement/architecture plan approval."""

    snapshot_id: str
    workflow_id: str
    plan_id: str
    plan_version: int
    approved_requirement: dict[str, Any]
    approved_tables: list[dict[str, Any]] = Field(default_factory=list)
    approved_fields: list[dict[str, Any]] = Field(default_factory=list)
    approved_relationships: list[dict[str, Any]] = Field(default_factory=list)
    approved_formulas: list[dict[str, Any]] = Field(default_factory=list)
    approved_parameters: list[dict[str, Any]] = Field(default_factory=list)
    approved_architecture: dict[str, Any]
    release_context: dict[str, Any] = Field(default_factory=dict)
    metadata_snapshot_refs: list[str] = Field(default_factory=list)
    approved_by: str = "USER"
    approved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    approval_hash: str


class GeneratedObjectArtifact(BaseModel):
    """Structured generated CDS/DCL artifact produced by LLMCodeGenerator or deterministic fallback."""

    object_name: str
    object_type: str
    cds_layer: str
    ddl_source: str
    source_hash: str
    source_objects: list[str] = Field(default_factory=list)
    projected_fields: list[str] = Field(default_factory=list)
    parameters: list[str] = Field(default_factory=list)
    formulas: list[str] = Field(default_factory=list)
    annotations_used: list[str] = Field(default_factory=list)
    template_ids_used: list[str] = Field(default_factory=list)
    knowledge_rule_ids_used: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    generation_decisions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    unresolved_issues: list[str] = Field(default_factory=list)
    generation_engine: str = "DETERMINISTIC"  # GEMINI_LLM | DETERMINISTIC
    parsed_metadata: dict[str, Any] = Field(default_factory=dict)
    generation_context: dict[str, Any] = Field(default_factory=dict)
    prompt_preview: str = ""
    full_prompt: str = ""
    sanitized_response: str = ""
    returned_model_version: Optional[str] = None
    token_usage: dict[str, Any] = Field(default_factory=dict)
    sap_verified: bool = False


class ErrorCorrectionAttempt(BaseModel):
    """Auditable record of a bounded validation/syntax error correction attempt."""

    attempt_number: int
    object_name: str
    error_category: str
    errors_before: list[str] = Field(default_factory=list)
    knowledge_rules_consulted: list[str] = Field(default_factory=list)
    fix_engine: str = "DETERMINISTIC"
    ddl_before_hash: str
    ddl_after_hash: str
    diff_summary: str = ""
    validation_passed: bool = False
    errors_after: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DeploymentObjectStatus(BaseModel):
    """Per-object status inside a multi-object SAP ADT deployment journal."""

    object_name: str
    cds_layer: str
    creation_status: str = "NOT_RUN"
    activation_status: str = "NOT_RUN"
    source_verification_status: str = "NOT_RUN"
    error_messages: list[str] = Field(default_factory=list)
    package: str = ""
    transport_request: str = ""
    source_hash: str = ""
    dependencies: list[str] = Field(default_factory=list)
    dependency_status: str = "PENDING"
    timestamp: Optional[str] = None


class DeploymentJournal(BaseModel):
    """Persistent deployment journal across all ordered CDS/DCL objects."""

    journal_id: str
    workflow_id: str
    approval_id: str
    target_system: str = "S3D"
    sap_client: str = ""
    package: str = ""
    transport_request: str = ""
    overall_status: str = "NOT_RUN"  # NOT_RUN | BLOCKED | PARTIALLY_DEPLOYED | DEPLOYED | FAILED
    objects: list[DeploymentObjectStatus] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SACVerificationResult(BaseModel):
    """Independent SAP Analytics Cloud compatibility and verification report."""

    query_name: str
    selected_release: str = "2023"
    cds_query_generated: bool = False
    static_analytical_validation_passed: bool = False
    sap_syntax_validation_passed: bool = False
    query_activated: bool = False
    analytical_engine_execution_verified: bool = False
    query_discoverability_verified: bool = False
    sac_connection_available: bool = False
    sac_query_retrieval_verified: bool = False
    sac_kpi_results_verified: bool = False
    overall_status: str = "SAC_VERIFICATION_PENDING"
    exposure_mechanism: str = "SAC_LIVE_ANALYTICAL_INA"
    odata_required: bool = False
    checks: list[dict[str, Any]] = Field(default_factory=list)
    manual_verification_steps: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

