"""Environment, source metadata, requirement, field reference, and naming validators."""

import re

from app.analysis.source_suitability import SourceSuitabilityAnalyzer
from app.models.common import AnalyticalRole, MappingType, VerificationStatus
from app.models.validation import ValidatorResult
from app.validators.base import ValidationContext, make_result


class SAPEnvironmentValidator:
    name = "SAPEnvironmentValidator"
    blocking = False  # Offline generation can proceed with warning when SAP creds are unconfigured

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        if ctx.settings.sap_system_id.upper() != "S3D":
            errors.append(f"Target SAP_SYSTEM_ID must be S3D, found '{ctx.settings.sap_system_id}'.")
        if ctx.settings.sap_base_url and not ctx.settings.sap_base_url.lower().startswith("https://"):
            warnings.append("SAP_BASE_URL is not using HTTPS; HTTPS (port 44301) is preferred for S3D.")
        if not ctx.settings.sap_verify_ssl:
            warnings.append("SAP_VERIFY_SSL=false; enable SSL certificate verification for production safety.")
        missing = ctx.settings.missing_sap_connection_fields()
        if missing:
            warnings.append(
                f"Live S3D connection details incomplete ({', '.join(missing)}); SAP syntax check and write operations are blocked."
            )
        else:
            evidence.append(f"S3D endpoint configured at {ctx.settings.sap_base_url} (client {ctx.settings.sap_client}).")
        evidence.append(f"Read-only guard active: {ctx.settings.sap_live_read_only}.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class SourceMetadataValidator:
    name = "SourceMetadataValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        if not ctx.basic_view.fields:
            errors.append(f"Basic View '{ctx.basic_view.cds_name}' contains zero parsed fields.")
        if not ctx.basic_view.primary_source or ctx.basic_view.primary_source == "UNKNOWN":
            errors.append(f"Basic View '{ctx.basic_view.cds_name}' primary source could not be determined.")
        suit = SourceSuitabilityAnalyzer.evaluate(ctx.basic_view, ctx.symbol_table)
        if not suit.suitable_for_cube_generation:
            errors.extend(suit.reasons)
        warnings.extend(suit.warnings)
        if ctx.basic_view.verification_status != VerificationStatus.SAP_VERIFIED:
            warnings.append(
                f"Basic View '{ctx.basic_view.cds_name}' verification status is {ctx.basic_view.verification_status.value} (not live S3D SAP_VERIFIED)."
            )
        evidence.append(
            f"Parsed {len(ctx.basic_view.fields)} fields (SAP_VERIFIED types={suit.sap_verified_type_count}, "
            f"UNKNOWN types={suit.unknown_type_count}), {len(ctx.basic_view.parameters)} parameters, "
            f"{len(ctx.basic_view.associations)} associations; suitability={suit.classification}."
        )
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class RequirementValidator:
    name = "RequirementValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        if not ctx.requirement.business_objective.strip():
            errors.append("Business objective is empty.")
        if ctx.gap.unresolved_mandatory_fields:
            errors.append(
                f"Unresolved mandatory requirements: {', '.join(ctx.gap.unresolved_mandatory_fields)}."
            )
        if ctx.plan.unresolved_requirements:
            for item in ctx.plan.unresolved_requirements:
                if item not in errors:
                    errors.append(item)
        if ctx.requirement.ambiguities:
            warnings.extend(ctx.requirement.ambiguities)

        # Verify every resolved requested dimension/date is retained as a key/dimension (not dropped or turned into a measure)
        projected_dim_sources = {
            (d.source_field or d.target_alias).lower()
            for d in ctx.plan.keys + ctx.plan.dimensions + ctx.plan.currency_references + ctx.plan.quantity_references
        }
        projected_dim_aliases = {
            d.target_alias.lower()
            for d in ctx.plan.keys + ctx.plan.dimensions + ctx.plan.currency_references + ctx.plan.quantity_references
        }
        for mapping in ctx.gap.mappings:
            if mapping.mapping_type in (MappingType.DIRECT, MappingType.ALIAS_MAPPING) and mapping.actual_source_field:
                sym_e = ctx.symbol_table.entries.get(mapping.actual_source_field)
                if sym_e and sym_e.analytical_role in (
                    AnalyticalRole.KEY,
                    AnalyticalRole.DIMENSION,
                    AnalyticalRole.TIME_DIMENSION,
                ):
                    sf_low = sym_e.field_name.lower()
                    if sf_low not in projected_dim_sources and sf_low not in projected_dim_aliases:
                        errors.append(
                            f"Required dimension '{sym_e.field_name}' (for '{mapping.required_business_field}') is missing from planned dimensions/keys."
                        )

        evidence.append(f"Requirement engine: {ctx.requirement.analysis_engine}; domain: {ctx.requirement.business_domain}.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class FieldReferenceValidator:
    name = "FieldReferenceValidator"
    blocking = True

    _SOURCE_REF_RE = re.compile(r"\bSource\.([A-Za-z0-9_]+)\b")
    _PARAM_REF_RE = re.compile(r"\$parameters\.([A-Za-z0-9_]+)\b")

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        valid_fields = set(ctx.symbol_table.entries.keys())
        valid_params = {p.name for p in ctx.plan.parameters}

        for d in ctx.plan.keys + ctx.plan.dimensions + ctx.plan.currency_references + ctx.plan.quantity_references:
            if d.source_field.startswith("$parameters."):
                pname = d.source_field.split(".", 1)[1]
                if pname not in valid_params:
                    errors.append(f"Field '{d.target_alias}' references undeclared parameter '{pname}'.")
            elif d.source_field not in valid_fields:
                errors.append(f"Dimension/Key '{d.target_alias}' references unknown source field '{d.source_field}'.")

        for m in ctx.plan.measures:
            if m.source_field and m.source_field not in valid_fields:
                errors.append(f"Measure '{m.target_alias}' references unknown source field '{m.source_field}'.")
            if m.expression:
                for ref in self._SOURCE_REF_RE.findall(m.expression):
                    if ref not in valid_fields:
                        errors.append(f"Measure '{m.target_alias}' expression references unknown field 'Source.{ref}'.")
                for pref in self._PARAM_REF_RE.findall(m.expression):
                    if pref not in valid_params:
                        errors.append(f"Measure '{m.target_alias}' expression references undeclared parameter '{pref}'.")

        for c in ctx.plan.calculations:
            if c.expression:
                for ref in self._SOURCE_REF_RE.findall(c.expression):
                    if ref not in valid_fields:
                        errors.append(f"Calculation '{c.target_alias}' references unknown field 'Source.{ref}'.")
                for pref in self._PARAM_REF_RE.findall(c.expression):
                    if pref not in valid_params:
                        errors.append(f"Calculation '{c.target_alias}' references undeclared parameter '{pref}'.")

        evidence.append(
            f"Validated {len(ctx.plan.keys) + len(ctx.plan.dimensions) + len(ctx.plan.measures) + len(ctx.plan.calculations)} field references against symbol table."
        )
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class NamingValidator:
    name = "NamingValidator"
    blocking = True

    _NAME_RE = re.compile(r"^[ZY][A-Z0-9_]{2,29}$")

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        name = ctx.plan.cube_name.upper()
        if not self._NAME_RE.match(name):
            errors.append(
                f"Cube name '{name}' must start with Z or Y, be 3-30 chars, and contain only A-Z, 0-9, '_'."
            )

        all_projected = (
            [(f.target_alias, "KEY") for f in ctx.plan.keys]
            + [(f.target_alias, "DIMENSION") for f in ctx.plan.dimensions]
            + [(f.target_alias, "CURRENCY_REF") for f in ctx.plan.currency_references]
            + [(f.target_alias, "QUANTITY_REF") for f in ctx.plan.quantity_references]
            + [(f.target_alias, "MEASURE") for f in ctx.plan.measures]
            + [(f.target_alias, "CALCULATION") for f in ctx.plan.calculations]
            + [(a.name, "ASSOCIATION") for a in ctx.plan.associations if a.expose]
        )
        seen: dict[str, tuple[str, str]] = {}
        duplicates: list[str] = []
        for alias, role in all_projected:
            low = alias.lower()
            if low in seen:
                prev_alias, prev_role = seen[low]
                duplicates.append(f"{alias} ({role}) collides with {prev_alias} ({prev_role})")
            else:
                seen[low] = (alias, role)

        if duplicates:
            errors.append(
                "Duplicate target field aliases detected in CubeGenerationPlan: "
                + "; ".join(duplicates)
            )

        for conflict in ctx.plan.unresolved_requirements:
            if "alias collision" in conflict.lower():
                errors.append(conflict)

        evidence.append(f"Checked Cube entity name '{name}' and {len(all_projected)} projected aliases.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)
