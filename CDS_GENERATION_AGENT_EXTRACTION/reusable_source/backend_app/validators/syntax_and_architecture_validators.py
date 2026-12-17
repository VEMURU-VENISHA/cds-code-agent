"""Function, expression, CASE, literal, association, join, grain, formula, dependency, auth, and compatibility validators."""

import re
from typing import Any

from app.models.validation import ValidatorResult
from app.validators.base import ValidationContext, make_result
from app.validators.semantic_and_type_validators import CastValidator


class FunctionValidator:
    name = "FunctionValidator"
    blocking = True

    _FUNC_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(([^()]*)\)")

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        for m in ctx.plan.measures + ctx.plan.calculations:
            if not m.expression:
                continue
            for match in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(", m.expression):
                fn = match.group(1).upper()
                if fn in ctx.kb.function_signatures:
                    sig = ctx.kb.function_signatures[fn]
                    if not sig.get("supported", False):
                        errors.append(f"Function {fn}() in '{m.target_alias}' is unsupported: {sig.get('reason')}")

            # Specific parameter-type check for GET_NUMERIC_VALUE(arg)
            for gmatch in re.finditer(r"(?is)\bget_numeric_value\s*\(\s*([^)]+)\)", m.expression):
                arg = gmatch.group(1).strip()
                arg_t, _ = CastValidator.resolve_expression_type(arg, ctx)
                if arg_t == "UNKNOWN":
                    warnings.append(f"GET_NUMERIC_VALUE({arg}) operand type is UNKNOWN; verify CURR/QUAN in S3D.")
                elif arg_t not in ("CURR", "QUAN"):
                    errors.append(
                        f"GET_NUMERIC_VALUE({arg}) parameter type invalid: expected CURR or QUAN, got {arg_t}."
                    )

            # Required named parameters check for currency_conversion()
            if re.search(r"(?is)\bcurrency_conversion\s*\(", m.expression):
                for req_arg in ("amount", "source_currency", "target_currency", "exchange_rate_date"):
                    if not re.search(rf"(?is)\b{req_arg}\s*=>", m.expression):
                        errors.append(f"currency_conversion() in '{m.target_alias}' is missing required argument '{req_arg}'.")

        evidence.append("Checked all expression function calls and parameter types against CDS function registry.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class ExpressionValidator:
    name = "ExpressionValidator"
    blocking = True

    _CASE_RE = re.compile(r"(?is)\bcase\b(.*?)\bend\b")

    @staticmethod
    def _type_family(abap_type: str) -> str:
        t = abap_type.upper()
        if t in ("CURR", "QUAN", "DEC", "DECFLOAT16", "DECFLOAT34", "INT1", "INT2", "INT4", "INT8", "FLTP"):
            return "NUMERIC"
        if t in ("CHAR", "SSTRING", "STRING", "CUKY", "UNIT", "NUMC", "DATS", "TIMS"):
            return "TEXT_OR_CODE"
        return "UNKNOWN"

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        for m in ctx.plan.measures + ctx.plan.calculations:
            if not m.expression:
                continue
            expr = m.expression
            if expr.count("(") != expr.count(")"):
                errors.append(f"Unbalanced parentheses in expression for '{m.target_alias}'.")
            if re.search(r"(?is)\bcase\b", expr) and not re.search(r"(?is)\bend\b", expr):
                errors.append(f"CASE expression missing END in '{m.target_alias}'.")

            # Validate CASE branch type compatibility
            for cm in self._CASE_RE.finditer(expr):
                body = cm.group(1)
                then_branches = re.findall(r"(?is)\bthen\s+(.*?)(?=\bwhen\b|\belse\b|$)", body)
                else_branch = re.findall(r"(?is)\belse\s+(.*?)$", body)
                branch_types: list[tuple[str, str]] = []
                for br in then_branches + else_branch:
                    br_clean = br.strip()
                    if br_clean:
                        t, _ = CastValidator.resolve_expression_type(br_clean, ctx)
                        branch_types.append((br_clean, self._type_family(t)))
                families = {fam for _, fam in branch_types if fam != "UNKNOWN"}
                if len(families) > 1:
                    errors.append(
                        f"Incompatible CASE branch types in '{m.target_alias}': cannot mix {sorted(families)}."
                    )

            # Check obvious division by literal zero
            if re.search(r"(?is)/\s*0+(?:\.0+)?\b", expr) or re.search(r"(?is)division\s*\([^,]+,\s*0+\s*,", expr):
                errors.append(f"Zero-denominator literal detected in '{m.target_alias}'.")

        evidence.append("Validated expression balance, CASE branch uniformity, and zero-denominator safety.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class LiteralValidator:
    name = "LiteralValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        for m in ctx.plan.measures + ctx.plan.calculations:
            if m.expression and re.search(r"(?is)\b(?:then|else)\s+0\b", m.expression):
                errors.append(
                    f"Untyped literal '0' in CASE branch of '{m.target_alias}'; use typed literal e.g. cast( 0 as abap.dec(15,2) )."
                )
        evidence.append("Checked CASE/arithmetic branches for untyped literal risks.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class AssociationValidator:
    name = "AssociationValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = list(ctx.plan.closure_warnings)
        evidence: list[str] = []
        assoc_map: dict[str, Any] = {}
        seen_assoc_lows: set[str] = set()
        for a in ctx.plan.associations:
            low = a.name.strip().lower()
            if low in seen_assoc_lows:
                errors.append(f"Duplicate association alias '{a.name}' detected in Cube plan.")
            seen_assoc_lows.add(low)
            assoc_map[low] = a

        for d in ctx.plan.keys + ctx.plan.dimensions:
            for fk in (d.foreign_key_association, d.text_association):
                if fk:
                    fk_low = fk.strip().lower()
                    if fk_low not in assoc_map:
                        errors.append(f"Field '{d.target_alias}' references association '{fk}' which is not defined in the Cube.")
                    elif not assoc_map[fk_low].expose:
                        errors.append(f"Association '{fk}' referenced by '{d.target_alias}' must be exposed in projection.")

        # Validate association path expressions (_Assoc.Field) against defined associations
        for m in ctx.plan.measures + ctx.plan.calculations:
            if m.expression:
                for path_assoc in re.findall(r"\b(?:Source\.)?(_[A-Za-z0-9_]+)\.[A-Za-z0-9_]+", m.expression):
                    if path_assoc.strip().lower() not in assoc_map:
                        errors.append(f"Expression in '{m.target_alias}' traverses undefined association '{path_assoc}'.")

        for a in ctx.plan.associations:
            if not a.on_condition.strip():
                errors.append(f"Association '{a.name}' has an empty ON condition.")
            card = (a.cardinality or "").strip()
            if card and card != "UNKNOWN":
                m_card = re.fullmatch(r"(\*|\d+)(?:\.\.(\*|\d+))?", card)
                if not m_card:
                    errors.append(f"Association '{a.name}' has invalid cardinality syntax '{card}'.")
                elif m_card.group(2) is not None and m_card.group(1).isdigit() and m_card.group(2).isdigit():
                    if int(m_card.group(1)) > int(m_card.group(2)):
                        errors.append(f"Association '{a.name}' has invalid inverted cardinality '{card}'.")
            fk_used = any(
                a.name.strip().lower() in {(d.foreign_key_association or "").lower(), (d.text_association or "").lower()}
                for d in ctx.plan.keys + ctx.plan.dimensions
            )
            if fk_used and ("*" in card or (len(card.split("..")) == 2 and card.split("..")[1].isdigit() and int(card.split("..")[1]) > 1)):
                errors.append(
                    f"Association '{a.name}' has to-many cardinality '[{card}]' and cannot be used as a dimension/foreign-key target (risk of measure multiplication)."
                )
            if not a.verified_target:
                warnings.append(f"Association '{a.name}' target '{a.target_entity}' existence/keys not yet live-verified in S3D.")
        evidence.append(f"Validated {len(ctx.plan.associations)} association(s).")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class JoinValidator:
    name = "JoinValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        has_additive_measures = any(m.aggregation_default == "#SUM" for m in ctx.plan.measures + ctx.plan.calculations)
        for j in ctx.plan.joins:
            if not j.on_condition.strip():
                errors.append(f"JOIN to '{j.target_entity}' has an empty ON condition.")
            jtype = (j.join_type or "").upper()
            if has_additive_measures and "TO ONE" not in jtype and not j.verified:
                errors.append(
                    f"Unverified '{j.join_type}' join to '{j.target_entity}' with additive measures risks join-induced measure duplication; use explicit 'LEFT OUTER TO ONE JOIN' or verify 1:1 cardinality."
                )
            elif not j.verified:
                warnings.append(f"JOIN to '{j.target_entity}' is not yet verified for cardinality/row-duplication safety.")
        evidence.append(f"Validated {len(ctx.plan.joins)} join(s).")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class GrainValidator:
    name = "GrainValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        if not ctx.plan.grain or ctx.plan.grain == "UNKNOWN":
            errors.append("Cube grain is UNKNOWN; explicit grain is mandatory.")
        if not ctx.plan.keys:
            warnings.append("No key fields identified; confirm data uniqueness and aggregation grain in S3D.")
        # Validate filter condition field references if present
        valid_fields = set(ctx.symbol_table.entries.keys())
        for cond in ctx.plan.conditions:
            for ref in re.findall(r"\bSource\.([A-Za-z0-9_]+)\b", cond):
                if ref not in valid_fields:
                    errors.append(f"Filter condition '{cond}' references unknown field 'Source.{ref}'.")
        evidence.append(f"Declared Cube grain: '{ctx.plan.grain}'.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class FormulaValidator:
    name = "FormulaValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        for c in ctx.plan.calculations:
            if not c.expression:
                errors.append(f"Calculated measure '{c.target_alias}' has no expression.")
            if c.formula_id and c.formula_id in ctx.kb.formulas_by_id:
                fdef = ctx.kb.formulas_by_id[c.formula_id]
                if fdef.calculation_stage == "POST_AGGREGATION_CONSUMPTION":
                    errors.append(
                        f"Formula '{fdef.name}' is POST_AGGREGATION_CONSUMPTION and must not be forced into Cube."
                    )
        evidence.append(f"Validated {len(ctx.plan.calculations)} Cube calculation(s) and {len(ctx.plan.deferred_consumption_kpis)} deferred KPI(s).")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class DependencyValidator:
    name = "DependencyValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        if ctx.plan.cube_name.upper() in [d.upper() for d in ctx.plan.dependencies]:
            errors.append("Circular dependency: Cube name matches one of its own source dependencies.")
        if ctx.basic_view.metadata_warnings:
            warnings.extend(ctx.basic_view.metadata_warnings)
        evidence.append(f"Checked {len(ctx.plan.dependencies)} source/association dependencies.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class AuthorizationValidator:
    name = "AuthorizationValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        src_auth = ctx.basic_view.authorization_behavior
        plan_auth = ctx.plan.authorization_plan.get("access_control_annotation")
        if src_auth == "#CHECK" and plan_auth == "#NOT_REQUIRED":
            errors.append("Security violation: cannot downgrade @AccessControl.authorizationCheck from #CHECK to #NOT_REQUIRED.")
        if plan_auth == "#CHECK":
            warnings.append("@AccessControl.authorizationCheck: #CHECK requires an explicit DCL access control role for row-level security.")
        evidence.append(f"Authorization posture: {plan_auth}.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class CompatibilityValidator:
    name = "CompatibilityValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        if ctx.plan.target_layer != "CUBE":
            errors.append(f"Current scope is Cube-only; invalid target_layer '{ctx.plan.target_layer}'.")
        if ctx.settings.sap_release:
            evidence.append(f"Target SAP release configured: {ctx.settings.sap_release}.")
        else:
            warnings.append("SAP_RELEASE not configured; verify entity type ('define view entity') compatibility in S3D.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)
