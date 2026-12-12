"""Deterministic ValidationEngine orchestrating all 23 pre-generation validators plus static DDL validation."""

from app.generators.static_validator import StaticDDLValidator
from app.models.common import CheckStatus
from app.models.validation import ValidationReport, ValidatorResult
from app.validators.base import ValidationContext
from app.validators.environment_and_metadata_validators import (
    FieldReferenceValidator,
    NamingValidator,
    RequirementValidator,
    SAPEnvironmentValidator,
    SourceMetadataValidator,
)
from app.validators.semantic_and_type_validators import (
    AggregationValidator,
    AnnotationValidator,
    CalculatedUnitValidator,
    CastValidator,
    CurrencyValidator,
    DataTypeValidator,
    ParameterValidator,
    QuantityValidator,
)
from app.validators.syntax_and_architecture_validators import (
    AssociationValidator,
    AuthorizationValidator,
    CompatibilityValidator,
    DependencyValidator,
    ExpressionValidator,
    FormulaValidator,
    FunctionValidator,
    GrainValidator,
    JoinValidator,
    LiteralValidator,
)


class ValidationEngine:
    """Runs all 23 pre-generation validators and optional post-generation static validation."""

    def __init__(self) -> None:
        self.pre_validators = [
            SAPEnvironmentValidator(),
            SourceMetadataValidator(),
            RequirementValidator(),
            FieldReferenceValidator(),
            AnnotationValidator(),
            ParameterValidator(),
            DataTypeValidator(),
            CastValidator(),
            FunctionValidator(),
            ExpressionValidator(),
            LiteralValidator(),
            CurrencyValidator(),
            QuantityValidator(),
            CalculatedUnitValidator(),
            AggregationValidator(),
            AssociationValidator(),
            JoinValidator(),
            GrainValidator(),
            FormulaValidator(),
            DependencyValidator(),
            AuthorizationValidator(),
            NamingValidator(),
            CompatibilityValidator(),
        ]

    def run_pre_generation(self, ctx: ValidationContext) -> ValidationReport:
        results: list[ValidatorResult] = [v.validate(ctx) for v in self.pre_validators]
        return self._summarize(ctx.plan.plan_id, ctx.plan.cube_name, results)

    def run_full(self, ctx: ValidationContext, ddl_code: str | None) -> ValidationReport:
        results: list[ValidatorResult] = [v.validate(ctx) for v in self.pre_validators]
        if ddl_code is not None:
            static_res = StaticDDLValidator(ctx.kb).validate(ddl_code, ctx.plan)
            results.append(static_res)
        return self._summarize(ctx.plan.plan_id, ctx.plan.cube_name, results)

    @staticmethod
    def _summarize(plan_id: str, cube_name: str, results: list[ValidatorResult]) -> ValidationReport:
        blocking_failures = sum(1 for r in results if r.blocking and r.status == CheckStatus.FAIL)
        warnings_count = sum(len(r.warnings) for r in results)

        if blocking_failures > 0:
            overall = CheckStatus.FAIL
        elif any(r.status == CheckStatus.FAIL for r in results):
            overall = CheckStatus.FAIL
        elif warnings_count > 0:
            overall = CheckStatus.WARNING
        else:
            overall = CheckStatus.PASS

        static_passed = any(
            r.validator == "StaticSyntaxValidator" and r.status != CheckStatus.FAIL
            for r in results
        )
        return ValidationReport(
            plan_id=plan_id,
            cube_name=cube_name,
            overall_status=overall,
            blocking_failures=blocking_failures,
            warnings_count=warnings_count,
            results=results,
            can_proceed_to_generation=(blocking_failures == 0),
            can_proceed_to_sap_check=(blocking_failures == 0 and static_passed),
        )
