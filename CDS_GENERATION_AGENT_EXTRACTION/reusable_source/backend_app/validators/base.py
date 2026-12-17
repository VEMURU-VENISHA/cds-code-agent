"""Validation context and base validator contract."""

from dataclasses import dataclass
from typing import Protocol

from app.config.settings import Settings
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.analysis import GapAnalysisResult, StructuredRequirement
from app.models.cds import CDSViewMetadata, FieldSymbolTable
from app.models.common import CheckStatus
from app.models.planning import CubeGenerationPlan
from app.models.validation import ValidatorResult


@dataclass
class ValidationContext:
    settings: Settings
    kb: KnowledgeBaseService
    basic_view: CDSViewMetadata
    symbol_table: FieldSymbolTable
    requirement: StructuredRequirement
    gap: GapAnalysisResult
    plan: CubeGenerationPlan


class BaseValidator(Protocol):
    name: str
    blocking: bool

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        ...


def make_result(
    name: str,
    errors: list[str],
    warnings: list[str],
    evidence: list[str],
    suggestions: list[str] | None = None,
    blocking: bool = True,
) -> ValidatorResult:
    status = CheckStatus.FAIL if errors else (CheckStatus.WARNING if warnings else CheckStatus.PASS)
    return ValidatorResult(
        validator=name,
        status=status,
        errors=errors,
        warnings=warnings,
        evidence=evidence,
        suggested_correction=suggestions or [],
        blocking=blocking,
    )
