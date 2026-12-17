"""Typed rule schemas for the ABAP CDS Knowledge Base."""

from typing import Any, Optional

from pydantic import BaseModel, Field

from app.models.common import CDSEntityType, CDSLayer, VerificationStatus


class KnowledgeRule(BaseModel):
    """Canonical technical rule entry with provenance and verification status."""

    rule_id: str
    registry: str
    description: str
    applicable_layers: list[CDSLayer] = Field(default_factory=list)
    applicable_entity_types: list[CDSEntityType] = Field(default_factory=list)
    supported_releases: list[str] = Field(default_factory=lambda: ["S/4HANA_2020+"])
    required_conditions: list[str] = Field(default_factory=list)
    allowed_values: list[str] = Field(default_factory=list)
    data_type_restrictions: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    syntax_template: str = ""
    validation_logic: str = ""
    known_errors: list[str] = Field(default_factory=list)
    correct_examples: list[str] = Field(default_factory=list)
    test_cases: list[str] = Field(default_factory=list)
    verification_status: VerificationStatus = VerificationStatus.DOCUMENTATION_VERIFIED
    evidence_source: str = "SAP ABAP CDS Analytical Modeling Documentation"
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnownErrorEntry(BaseModel):
    """Error catalog entry for prevention, diagnosis, and minimal safe correction."""

    error_id: str
    actual_message: str
    message_patterns: list[str] = Field(default_factory=list)
    category: str
    sap_release: str = "S/4HANA"
    entity_type: str = "VIEW_ENTITY"
    applicable_layer: str = "CUBE"
    possible_causes: list[str] = Field(default_factory=list)
    verified_root_cause: Optional[str] = None
    invalid_code_example: str = ""
    verified_corrected_code: str = ""
    prevention_rule: str
    validation_stage: str
    severity: str = "ERROR"
    auto_fix_eligible: bool = False
    functional_test: str = ""
    evidence_source: str = "SAP ABAP CDS Known Error Catalog & Documentation"
    requires_plan_reapproval: bool = False
    verification_status: VerificationStatus = VerificationStatus.REFERENCE_VERIFIED


class FormulaDefinition(BaseModel):
    """Reusable formula knowledge definition with grain, stage, release, and provenance governance."""

    formula_id: str
    name: str
    business_definition: str
    required_inputs: list[str]
    input_data_types: dict[str, list[str]] = Field(default_factory=dict)
    result_type: str
    currency_or_unit_semantics: str
    required_parameters: list[str] = Field(default_factory=list)
    applicable_layer: CDSLayer
    calculation_grain: str
    calculation_stage: str  # ROW_LEVEL_CUBE | POST_AGGREGATION_CONSUMPTION
    aggregation_behavior: str
    zero_denominator_policy: str
    null_handling: str
    supported_syntax: str
    supported_releases: list[str] = Field(default_factory=lambda: ["2023", "2025"])
    known_errors: list[str] = Field(default_factory=list)
    correct_examples: list[str] = Field(default_factory=list)
    invalid_examples: list[str] = Field(default_factory=list)
    test_cases: list[str] = Field(default_factory=list)
    evidence_source: str = "SAP ABAP CDS Analytical Query Documentation"
    verification_status: VerificationStatus = VerificationStatus.DOCUMENTATION_VERIFIED
