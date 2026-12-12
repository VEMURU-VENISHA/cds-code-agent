"""Pydantic models for requirement analysis, field mapping, and gap analysis."""

from typing import Optional

from pydantic import BaseModel, Field

from app.models.common import AggregationBehavior, MappingType


class RequirementAnalysisRequest(BaseModel):
    """Input to analyze a business requirement against a Basic CDS View."""

    basic_view_name: str = Field(..., min_length=2)
    business_requirement: str = Field(..., min_length=5)
    override_json: Optional[dict] = None


class StructuredRequirement(BaseModel):
    """Strict structured JSON schema produced by the Requirement Analyzer."""

    business_domain: str = "General"
    business_process: str = ""
    analytical_subject: str = ""
    output_type: str = "ANALYTICAL_CUBE"
    business_objective: str = ""
    mandatory_requirements: list[str] = Field(default_factory=list)
    optional_requirements: list[str] = Field(default_factory=list)
    required_output: list[str] = Field(default_factory=list)
    required_fields: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    measures: list[str] = Field(default_factory=list)
    monetary_measures: list[str] = Field(default_factory=list)
    quantity_measures: list[str] = Field(default_factory=list)
    identifiers: list[str] = Field(default_factory=list)
    date_fields: list[str] = Field(default_factory=list)
    time_dimensions: list[str] = Field(default_factory=list)
    calculated_measures: list[str] = Field(default_factory=list)
    kpis: list[str] = Field(default_factory=list)
    required_formulas: list[str] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
    runtime_parameters: list[str] = Field(default_factory=list)
    currency_conversion_required: bool = False
    target_currency: Optional[str] = None
    quantity_conversion_required: bool = False
    target_unit: Optional[str] = None
    aggregation_requirements: dict[str, str] = Field(default_factory=dict)
    required_data_grain: str = "UNKNOWN"
    business_conditions: list[str] = Field(default_factory=list)
    required_associations: list[str] = Field(default_factory=list)
    authorization_requirements: list[str] = Field(default_factory=list)
    required_additional_sources: list[str] = Field(default_factory=list)
    technical_requirements: dict[str, bool] = Field(default_factory=dict)
    measure_specs: list[dict[str, str]] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    analysis_engine: str = "DETERMINISTIC_FALLBACK"
    prompt_version: str = "v1.1"
    fallback_reason: Optional[str] = None


class FieldMappingItem(BaseModel):
    """Mapping result between a required business concept and SAP source metadata."""

    required_business_field: str
    role: str  # DIMENSION | MEASURE | CALCULATED_MEASURE | PARAMETER | FILTER | IDENTIFIER
    actual_source_field: Optional[str] = None
    source_cds: Optional[str] = None
    data_type: str = "UNKNOWN"
    mapping_type: MappingType = MappingType.UNRESOLVED
    aggregation_behavior: AggregationBehavior = AggregationBehavior.NONE
    currency_reference: Optional[str] = None
    quantity_reference: Optional[str] = None
    verification_status: str = "UNVERIFIED"
    alternative_candidates: list[str] = Field(default_factory=list)
    mapping_evidence: list[str] = Field(default_factory=list)
    user_approved: bool = False
    missing_dependency: Optional[str] = None
    resolution: str = ""
    confidence: float = 0.0


class GapAnalysisResult(BaseModel):
    """Gap and dependency assessment across the requirement and Basic View metadata."""

    basic_view_name: str
    can_generate_from_basic_view_alone: bool
    recommended_architecture: str  # DIRECT_CUBE | CUBE_WITH_ASSOCIATIONS | COMPOSITE_HELPER_NEEDED | BLOCKED
    detected_grain: str
    mappings: list[FieldMappingItem] = Field(default_factory=list)
    unresolved_mandatory_fields: list[str] = Field(default_factory=list)
    additional_sources_needed: list[str] = Field(default_factory=list)
    deferred_consumption_kpis: list[str] = Field(default_factory=list)
    selected_field_ddic_warnings: list[str] = Field(default_factory=list)
    unrelated_source_ddic_warnings: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
