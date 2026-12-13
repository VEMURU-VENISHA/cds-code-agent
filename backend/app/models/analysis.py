"""Pydantic models for requirement analysis, field mapping, and gap analysis."""

from typing import Optional

from pydantic import BaseModel, Field

from app.models.common import AggregationBehavior, MappingType


class RequirementAnalysisRequest(BaseModel):
    """Input to analyze a business requirement against a Basic CDS View."""

    basic_view_name: str = Field(..., min_length=2)
    business_requirement: str = Field(..., min_length=5)
    override_json: Optional[dict] = None


class KPIDefinition(BaseModel):
    """Detailed structured KPI specification extracted by RequirementAnalyzer."""

    kpi_name: str
    business_description: str = ""
    business_formula: str = ""
    required_input_fields: list[str] = Field(default_factory=list)
    required_business_entities: list[str] = Field(default_factory=list)
    aggregation_behavior: str = "FORMULA"
    calculation_timing: str = "POST_AGGREGATION"  # ROW_LEVEL | PRE_AGGREGATION | POST_AGGREGATION
    required_parameters: list[str] = Field(default_factory=list)
    currency_or_unit_semantics: str = "NONE"
    expected_output_type: str = "DECFLOAT34"
    zero_denominator_behavior: str = "RETURN_NULL_OR_ZERO"
    required_filters: list[str] = Field(default_factory=list)
    proposed_calculation_layer: str = "CONSUMPTION"
    measure_category: str = "RATIO"
    functional_test_expectations: list[str] = Field(default_factory=list)


class StructuredRequirement(BaseModel):
    """Strict structured JSON schema produced by the Requirement Analyzer."""

    selected_release: str = "2023"
    business_domain: str = "General"
    business_process: str = ""
    analytical_subject: str = ""
    output_type: str = "ANALYTICAL_CUBE"
    business_objective: str = ""
    reporting_objective: str = ""
    business_entities: list[str] = Field(default_factory=list)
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
    fiscal_calendar_logic: list[str] = Field(default_factory=list)
    date_restrictions: list[str] = Field(default_factory=list)
    calculated_measures: list[str] = Field(default_factory=list)
    kpis: list[str] = Field(default_factory=list)
    kpi_definitions: list[KPIDefinition] = Field(default_factory=list)
    required_formulas: list[str] = Field(default_factory=list)
    calculation_dependencies: dict[str, list[str]] = Field(default_factory=dict)
    filters: list[str] = Field(default_factory=list)
    exclusion_conditions: list[str] = Field(default_factory=list)
    runtime_parameters: list[str] = Field(default_factory=list)
    currency_conversion_required: bool = False
    target_currency: Optional[str] = None
    quantity_conversion_required: bool = False
    target_unit: Optional[str] = None
    aggregation_requirements: dict[str, str] = Field(default_factory=dict)
    measure_categories: dict[str, str] = Field(default_factory=dict)
    required_data_grain: str = "UNKNOWN"
    business_conditions: list[str] = Field(default_factory=list)
    required_associations: list[str] = Field(default_factory=list)
    authorization_requirements: list[str] = Field(default_factory=list)
    sac_requirements: list[str] = Field(default_factory=list)
    required_additional_sources: list[str] = Field(default_factory=list)
    technical_requirements: dict[str, bool] = Field(default_factory=dict)
    measure_specs: list[dict[str, str]] = Field(default_factory=list)
    business_assumptions: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    analysis_engine: str = "DETERMINISTIC_FALLBACK"
    prompt_version: str = "v2.0"
    fallback_reason: Optional[str] = None


class FieldMappingItem(BaseModel):
    """Mapping result between a required business concept and SAP source metadata."""

    required_business_field: str
    role: str  # DIMENSION | MEASURE | CALCULATED_MEASURE | PARAMETER | FILTER | IDENTIFIER
    actual_source_field: Optional[str] = None
    source_table: Optional[str] = None
    source_cds: Optional[str] = None
    field_description: str = ""
    data_type: str = "UNKNOWN"
    length: Optional[int] = None
    decimal_precision: Optional[int] = None
    is_key: bool = False
    field_classification: str = "UNKNOWN"
    mapping_type: MappingType = MappingType.UNRESOLVED
    aggregation_behavior: AggregationBehavior = AggregationBehavior.NONE
    currency_reference: Optional[str] = None
    quantity_reference: Optional[str] = None
    business_meaning: str = ""
    required_transformation: Optional[str] = None
    required_association: Optional[str] = None
    required_join: Optional[str] = None
    verification_status: str = "UNVERIFIED"
    alternative_candidates: list[str] = Field(default_factory=list)
    mapping_evidence: list[str] = Field(default_factory=list)
    user_approved: bool = False
    missing_dependency: Optional[str] = None
    resolution: str = ""
    confidence: float = 0.0


class GapAnalysisResult(BaseModel):
    """Gap and dependency assessment across the requirement and Basic View / multi-table metadata."""

    basic_view_name: str
    selected_release: str = "2023"
    can_generate_from_basic_view_alone: bool
    recommended_architecture: str  # DIRECT_CUBE | CUBE_WITH_ASSOCIATIONS | COMPOSITE_HELPER_NEEDED | MULTI_LAYER_FROM_TABLES | BLOCKED
    detected_grain: str
    mappings: list[FieldMappingItem] = Field(default_factory=list)
    unresolved_mandatory_fields: list[str] = Field(default_factory=list)
    additional_sources_needed: list[str] = Field(default_factory=list)
    deferred_consumption_kpis: list[str] = Field(default_factory=list)
    selected_field_ddic_warnings: list[str] = Field(default_factory=list)
    unrelated_source_ddic_warnings: list[str] = Field(default_factory=list)
    total_required_fields: int = 0
    verified_mapped_fields: int = 0
    derived_fields_count: int = 0
    conditional_mappings_count: int = 0
    unresolved_fields_count: int = 0
    field_coverage: float = 0.0
    kpi_coverage: float = 0.0
    dimension_coverage: float = 0.0
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

