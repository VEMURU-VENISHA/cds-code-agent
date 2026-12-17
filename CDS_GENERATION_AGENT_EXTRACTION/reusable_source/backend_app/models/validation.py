"""Pydantic models for deterministic pre-generation and static DDL validators."""

from pydantic import BaseModel, Field

from app.models.common import CheckStatus


class ValidatorResult(BaseModel):
    """Standardized output contract returned by every validator."""

    validator: str
    status: CheckStatus
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    suggested_correction: list[str] = Field(default_factory=list)
    blocking: bool = True

    @property
    def message(self) -> str:
        """Human-readable summary of errors or warnings without throwing AttributeError."""
        if self.errors:
            return "; ".join(self.errors)
        if self.warnings:
            return "; ".join(self.warnings)
        return f"{self.validator}: {self.status.value}"


class ValidationReport(BaseModel):
    """Aggregated validation report across pre-generation and static checks."""

    plan_id: str
    cube_name: str
    overall_status: CheckStatus
    blocking_failures: int = 0
    warnings_count: int = 0
    results: list[ValidatorResult] = Field(default_factory=list)
    can_proceed_to_generation: bool = False
    can_proceed_to_sap_check: bool = False


class MultiLayerValidationSummary(BaseModel):
    """Separated validation status matrix so static/SAP/activation/functional/SAC are never conflated."""

    static_validation_passed: bool = False
    cross_layer_validation_passed: bool = False
    sap_syntax_validation_passed: bool = False
    activation_passed: bool = False
    functional_validation_passed: bool = False
    sac_verification_passed: bool = False
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

