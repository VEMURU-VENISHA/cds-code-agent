"""Annotation, parameter, data type, recursive CAST, currency, quantity, calculated-unit, and aggregation validators."""

import re

from app.analysis.field_classifier import FieldClassifier
from app.knowledge.datatypes_casts_registry import evaluate_cast_compatibility, normalize_abap_type
from app.models.common import (
    AggregationBehavior,
    AnalyticalRole,
    FieldSemanticClass,
    TypeVerificationState,
    VerificationStatus,
)
from app.models.validation import ValidatorResult
from app.validators.base import ValidationContext, make_result


class AnnotationValidator:
    name = "AnnotationValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        header_map = {a.name.lower(): a for a in ctx.plan.header_annotations}

        if header_map.get("vdm.viewtype") and header_map["vdm.viewtype"].value != "#COMPOSITE":
            errors.append("Cube @VDM.viewType must be #COMPOSITE.")
        if "vdm.viewtype" not in header_map:
            errors.append("Missing mandatory header annotation @VDM.viewType: #COMPOSITE.")
        if header_map.get("analytics.datacategory") and header_map["analytics.datacategory"].value != "#CUBE":
            errors.append("Cube @Analytics.dataCategory must be #CUBE.")
        if "analytics.datacategory" not in header_map:
            errors.append("Missing mandatory header annotation @Analytics.dataCategory: #CUBE.")
        if "endusertext.label" not in header_map:
            errors.append("Missing mandatory header annotation @EndUserText.label.")
        if "accesscontrol.authorizationcheck" not in header_map:
            errors.append("Missing mandatory header annotation @AccessControl.authorizationCheck.")
        if "analytics.query" in header_map:
            errors.append("@Analytics.query is forbidden inside a Cube view.")
        if any(k.startswith("datasphere") for k in header_map):
            errors.append("Datasphere annotations are out of scope.")

        for a in ctx.plan.header_annotations:
            if a.verification_status == VerificationStatus.PROPOSED:
                warnings.append(f"Annotation @{a.name} is PROPOSED; verify S3D release support before activation.")
        evidence.append(f"Validated {len(ctx.plan.header_annotations)} header annotations.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class ParameterValidator:
    name = "ParameterValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        declared = {p.name for p in ctx.plan.parameters}

        for sp in ctx.basic_view.parameters:
            if sp.name not in ctx.plan.parameter_mappings:
                errors.append(f"Source parameter '{sp.name}' is not mapped in CubeGenerationPlan.")
            elif sp.name not in declared:
                errors.append(f"Forwarded source parameter '{sp.name}' is missing from Cube parameter declaration.")

        for p in ctx.plan.parameters:
            if "displaycurrency" in p.data_type.lower() and p.data_type.lower() != "vdm_v_display_currency":
                errors.append(
                    f"Invalid DDIC type '{p.data_type}' for {p.name}; use 'vdm_v_display_currency' or 'abap.cuky'."
                )
            # Check usage across parameter_mappings, currency_references, measures, calculations, conditions
            used = (
                p.name in ctx.plan.parameter_mappings
                or any(p.name in (c.source_field or "") for c in ctx.plan.currency_references)
                or any(p.name in (m.expression or "") for m in ctx.plan.measures + ctx.plan.calculations)
                or any(p.name in cond for cond in ctx.plan.conditions)
            )
            if not used:
                warnings.append(f"Parameter '{p.name}' is declared but not referenced in projection or source mappings.")

        evidence.append(f"Validated {len(ctx.plan.parameters)} parameter(s) and {len(ctx.plan.parameter_mappings)} mapping(s).")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class DataTypeValidator:
    name = "DataTypeValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        unknown_fields = [
            e.field_name
            for e in ctx.symbol_table.entries.values()
            if e.data_type == "UNKNOWN"
        ]
        inferred_fields = [
            e.field_name
            for e in ctx.symbol_table.entries.values()
            if e.type_verification == TypeVerificationState.SEMANTIC_INFERRED
        ]
        sap_verified_fields = [
            e.field_name
            for e in ctx.symbol_table.entries.values()
            if e.type_verification == TypeVerificationState.SAP_VERIFIED
        ]
        if unknown_fields:
            warnings.append(
                f"DDIC/ABAP data types for {len(unknown_fields)} field(s) are UNKNOWN: {', '.join(unknown_fields[:8])}."
            )
        if inferred_fields:
            warnings.append(
                f"{len(inferred_fields)} field type(s) are SEMANTIC_INFERRED (not SAP_VERIFIED DDIC): {', '.join(inferred_fields[:8])}."
            )
        evidence.append(
            f"Type provenance: SAP_VERIFIED={len(sap_verified_fields)}, "
            f"SEMANTIC_INFERRED={len(inferred_fields)}, UNKNOWN={len(unknown_fields)}."
        )
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class CastValidator:
    """Deep recursive CAST expression validator resolving metadata, semantic types, nested casts, and release rules."""

    name = "CastValidator"
    blocking = True

    _CAST_START_RE = re.compile(r"(?is)\bcast\s*\(")

    @classmethod
    def _extract_cast_calls(cls, expr: str) -> list[tuple[str, str]]:
        """Extract balanced (inner_expr, target_type) pairs including nested cast() calls."""
        results: list[tuple[str, str]] = []
        pos = 0
        while pos < len(expr):
            m = cls._CAST_START_RE.search(expr, pos)
            if not m:
                break
            open_idx = m.end() - 1
            depth = 0
            in_str = False
            close_idx = -1
            for i in range(open_idx, len(expr)):
                ch = expr[i]
                if ch == "'":
                    in_str = not in_str
                elif not in_str:
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                        if depth == 0:
                            close_idx = i
                            break
            if close_idx == -1:
                results.append((expr[open_idx + 1 :], "UNCLOSED_CAST"))
                break
            inside = expr[open_idx + 1 : close_idx].strip()
            # Find top-level 'as <target_type>'
            top_as = cls._find_top_level_as(inside)
            if top_as != -1:
                inner_expr = inside[:top_as].strip()
                tgt_part = inside[top_as + 4 :].strip()
                tgt_type = re.sub(r"(?is)\s+preserving\s+type\s*$", "", tgt_part).strip()
                results.append((inner_expr, tgt_type))
            else:
                results.append((inside, "MISSING_AS_TARGET"))
            # Advance only past 'cast(' so nested casts inside inner_expr are also visited!
            pos = m.end()
        return results

    @staticmethod
    def _find_top_level_as(inside: str) -> int:
        depth = 0
        in_str = False
        i = 0
        while i < len(inside):
            ch = inside[i]
            if ch == "'":
                in_str = not in_str
            elif not in_str:
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth = max(0, depth - 1)
                elif depth == 0 and re.match(r"(?is)\s+as\s+", inside[i:]):
                    return i
            i += 1
        return -1

    @classmethod
    def resolve_expression_type(cls, expr: str, ctx: ValidationContext) -> tuple[str, str]:
        """Resolve an operand's ABAP data type from nested CAST, symbol table, semantic annotations, or parameters."""
        clean = expr.strip()
        if clean.lower().startswith("cast"):
            calls = cls._extract_cast_calls(clean)
            if calls:
                return normalize_abap_type(calls[0][1]), "NESTED_CAST"

        if clean.startswith("$parameters."):
            pname = clean.split(".", 1)[1].strip()
            pmeta = ctx.symbol_table.parameters.get(pname)
            if pmeta:
                return normalize_abap_type(pmeta.data_type), f"PARAMETER:{pname}"
            plan_p = next((p for p in ctx.plan.parameters if p.name == pname), None)
            if plan_p:
                return normalize_abap_type(plan_p.data_type), f"PARAMETER:{pname}"
            return "UNKNOWN", f"UNDECLARED_PARAMETER:{pname}"

        if re.match(r"(?i)^abap\.([a-z0-9_]+)", clean):
            m = re.match(r"(?i)^abap\.([a-z0-9_]+)", clean)
            return normalize_abap_type(m.group(1)), "TYPED_LITERAL"

        if clean.startswith("'") and clean.endswith("'"):
            return "CHAR", "STRING_LITERAL"
        if re.fullmatch(r"-?\d+", clean):
            return "INT4", "INT_LITERAL"
        if re.fullmatch(r"-?\d+\.\d+", clean):
            return "DEC", "DEC_LITERAL"

        if clean.lower().startswith("currency_conversion"):
            return "CURR", "FUNC_CURRENCY_CONVERSION"
        if clean.lower().startswith("curr_to_decfloat_amount"):
            return "DECFLOAT34", "FUNC_CURR_TO_DECFLOAT_AMOUNT"
        if clean.lower().startswith("division"):
            return "DEC", "FUNC_DIVISION"

        ident = clean.split(".")[-1].strip()
        if re.fullmatch(r"[A-Za-z0-9_]+", ident):
            entry = ctx.symbol_table.entries.get(ident)
            if not entry:
                return "UNRESOLVED_FIELD", f"MISSING_FIELD:{ident}"
            if entry.data_type != "UNKNOWN":
                return normalize_abap_type(entry.data_type), f"SYMBOL_TABLE:{ident}"
            if FieldSemanticClass.CURRENCY_CODE in entry.semantic_classes:
                return "CUKY", f"SEMANTIC_ANNOTATION:{ident}"
            if FieldSemanticClass.UNIT_OF_MEASURE in entry.semantic_classes:
                return "UNIT", f"SEMANTIC_ANNOTATION:{ident}"
            if FieldSemanticClass.MONETARY_AMOUNT in entry.semantic_classes:
                return "CURR", f"SEMANTIC_ANNOTATION:{ident}"
            if FieldSemanticClass.QUANTITY in entry.semantic_classes:
                return "QUAN", f"SEMANTIC_ANNOTATION:{ident}"
            if FieldSemanticClass.DATE in entry.semantic_classes:
                return "DATS", f"SEMANTIC_ANNOTATION:{ident}"
            if FieldSemanticClass.TIME in entry.semantic_classes:
                return "TIMS", f"SEMANTIC_ANNOTATION:{ident}"
            return "UNKNOWN", f"UNKNOWN_DDIC:{ident}"

        return "UNKNOWN", "COMPLEX_EXPR"

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        cast_count = 0

        for m in ctx.plan.measures + ctx.plan.calculations:
            if not m.expression:
                continue
            for inner_expr, target_t in self._extract_cast_calls(m.expression):
                cast_count += 1
                if target_t in ("UNCLOSED_CAST", "MISSING_AS_TARGET"):
                    errors.append(f"Malformed CAST syntax in '{m.target_alias}': {target_t}.")
                    continue
                src_t, provenance = self.resolve_expression_type(inner_expr, ctx)
                if src_t == "UNRESOLVED_FIELD":
                    errors.append(
                        f"CAST operand '{inner_expr}' in '{m.target_alias}' does not exist in verified symbol table."
                    )
                    continue
                allowed, compat_status, reason = evaluate_cast_compatibility(
                    source_type=src_t,
                    target_type=target_t,
                    entity_type=ctx.plan.target_entity_type,
                    sap_release=ctx.settings.sap_release,
                )
                if compat_status == "FORBIDDEN":
                    errors.append(f"In '{m.target_alias}': {reason} (source resolved via {provenance}).")
                elif compat_status == "UNKNOWN":
                    warnings.append(f"In '{m.target_alias}': {reason} (source resolved via {provenance}).")
                else:
                    evidence.append(f"CAST {src_t} -> {normalize_abap_type(target_t)} in '{m.target_alias}' verified ({provenance}).")

        if cast_count == 0:
            evidence.append("No CAST expressions in plan.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class CurrencyValidator:
    name = "CurrencyValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        curr_aliases = {c.target_alias for c in ctx.plan.currency_references}
        curr_types = {
            c.target_alias: (
                ctx.symbol_table.entries[c.source_field].data_type
                if c.source_field in ctx.symbol_table.entries
                else c.data_type
            )
            for c in ctx.plan.currency_references
        }
        for m in ctx.plan.measures + ctx.plan.calculations:
            sym_e = ctx.symbol_table.entries.get(m.source_field or "")
            requires_curr = (
                m.data_type == "CURR"
                or (sym_e and (sym_e.data_type == "CURR" or sym_e.currency_reference))
                or any(a.name == "Semantics.amount.currencyCode" for a in m.annotations)
            )
            if requires_curr and m.aggregation_default == "#SUM":
                if not m.currency_reference:
                    errors.append(f"Monetary measure '{m.target_alias}' is missing @Semantics.amount.currencyCode.")
                elif m.currency_reference not in curr_aliases:
                    errors.append(
                        f"Monetary measure '{m.target_alias}' references currency '{m.currency_reference}' which is not projected."
                    )
                elif curr_types.get(m.currency_reference, "UNKNOWN") not in ("CUKY", "CHAR", "UNKNOWN"):
                    errors.append(
                        f"Currency reference '{m.currency_reference}' for '{m.target_alias}' has invalid type '{curr_types.get(m.currency_reference)}'."
                    )
        evidence.append(f"Verified {len(curr_aliases)} currency reference field(s).")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class QuantityValidator:
    name = "QuantityValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        unit_aliases = {u.target_alias for u in ctx.plan.quantity_references}
        for m in ctx.plan.measures + ctx.plan.calculations:
            sym_e = ctx.symbol_table.entries.get(m.source_field or "")
            requires_unit = (
                m.data_type == "QUAN"
                or (sym_e and (sym_e.data_type == "QUAN" or sym_e.quantity_reference))
                or any(a.name == "Semantics.quantity.unitOfMeasure" for a in m.annotations)
            )
            if requires_unit and m.aggregation_default == "#SUM":
                if not m.quantity_reference:
                    errors.append(f"Quantity measure '{m.target_alias}' is missing @Semantics.quantity.unitOfMeasure.")
                elif m.quantity_reference not in unit_aliases:
                    errors.append(
                        f"Quantity measure '{m.target_alias}' references unit '{m.quantity_reference}' which is not projected."
                    )
        evidence.append(f"Verified {len(unit_aliases)} quantity unit reference field(s).")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class CalculatedUnitValidator:
    name = "CalculatedUnitValidator"
    blocking = True

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        seen_calc_refs: set[str] = set()
        for m in ctx.plan.calculations:
            for ref in (m.currency_reference, m.quantity_reference):
                if not ref:
                    continue
                if ref.upper() in ("PERCENTAGEUNIT", "CALCULATEDCURRENCYUNIT"):
                    errors.append(f"Forbidden synthetic unit '{ref}' on calculated field '{m.target_alias}'.")
                if ref in seen_calc_refs and m.quantity_reference == ref:
                    warnings.append(f"Calculated unit reference '{ref}' reused; confirm SAP allows shared calculated unit.")
                seen_calc_refs.add(ref)
        evidence.append("Checked calculated measures against synthetic unit & duplicate reference rules.")
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)


class AggregationValidator:
    """Independent analytical correctness validator verifying metadata vs planned roles & aggregation."""

    name = "AggregationValidator"
    blocking = True

    _NON_ADDITIVE_TYPES = {"CHAR", "SSTRING", "STRING", "NUMC", "CLNT", "LANG", "RAW", "DATS", "TIMS", "UTCLONG", "TIMESTAMP", "CUKY", "UNIT"}
    _FORBIDDEN_SUM_SUBTYPES = {"RATIO", "PERCENTAGE", "UNIT_PRICE", "EXCHANGE_RATE", "CATEGORICAL_CODE", "IDENTIFIER", "DISTINCT_COUNT"}
    _FORBIDDEN_SUM_TOKENS = {
        "margin", "pct", "percent", "percentage", "ratio", "avg", "average",
        "exchangerate", "unitprice", "netprice", "price", "id", "code", "year",
        "month", "date", "time", "organization", "org", "company", "customer",
        "supplier", "vendor", "material", "product", "plant", "document", "status",
    }

    def validate(self, ctx: ValidationContext) -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        raw_fields_by_alias = {f.projected_alias: f for f in ctx.basic_view.fields}

        for m in ctx.plan.measures + ctx.plan.calculations:
            src_name = m.source_field or ""
            sym_e = ctx.symbol_table.entries.get(src_name) or ctx.symbol_table.entries.get(m.target_alias)
            raw_f = raw_fields_by_alias.get(src_name) or raw_fields_by_alias.get(m.target_alias)
            indep = FieldClassifier.classify_field_detailed(raw_f) if raw_f else None

            eff_type = (sym_e.data_type if sym_e else m.data_type).upper()
            tokens = set(FieldClassifier._tokenize(m.target_alias))
            has_sum_ann = m.aggregation_default == "#SUM" or any(
                a.name in ("Aggregation.default", "DefaultAggregation") and str(a.value).upper() == "#SUM"
                for a in m.annotations
            )

            # Check DDIC / classification conflicts regardless of planner role
            if sym_e and sym_e.classification_conflicts:
                errors.extend(sym_e.classification_conflicts)

            if indep and indep["conflicts"]:
                for c in indep["conflicts"]:
                    if c not in errors:
                        errors.append(c)

            if has_sum_ann:
                if eff_type in self._NON_ADDITIVE_TYPES:
                    errors.append(
                        f"Forbidden #SUM aggregation on '{m.target_alias}': ABAP type '{eff_type}' is non-additive."
                    )
                if m.aggregation_behavior in (
                    AggregationBehavior.NON_ADDITIVE,
                    AggregationBehavior.SEMI_ADDITIVE,
                    AggregationBehavior.DISTINCT_COUNT,
                    AggregationBehavior.NONE,
                ):
                    errors.append(
                        f"Non-additive/semi-additive field '{m.target_alias}' ({m.aggregation_behavior.value}) cannot carry #SUM."
                    )
                if indep:
                    role = indep["analytical_role"]
                    subtype = indep["measure_subtype"]
                    if role in (
                        AnalyticalRole.KEY,
                        AnalyticalRole.DIMENSION,
                        AnalyticalRole.TIME_DIMENSION,
                        AnalyticalRole.CURRENCY_CODE,
                        AnalyticalRole.UNIT_OF_MEASURE,
                        AnalyticalRole.TEXT,
                        AnalyticalRole.TECHNICAL_FIELD,
                    ):
                        errors.append(
                            f"Analytical role violation: '{m.target_alias}' is independently classified as {role.value}, NOT an additive MEASURE; #SUM is forbidden."
                        )
                    elif subtype in self._FORBIDDEN_SUM_SUBTYPES:
                        errors.append(
                            f"Invalid #SUM aggregation on '{m.target_alias}' (subtype={subtype}): ratios, percentages, unit prices, exchange rates, and identifiers must not be summed."
                        )
                if sym_e and sym_e.is_key:
                    errors.append(f"Source key field '{m.target_alias}' cannot be aggregated with #SUM.")
                elif (tokens & self._FORBIDDEN_SUM_TOKENS) and not (
                    eff_type in {"CURR", "QUAN"}
                    and indep is not None
                    and indep["analytical_role"] == AnalyticalRole.MEASURE
                    and indep["measure_subtype"] not in self._FORBIDDEN_SUM_SUBTYPES
                ):
                    errors.append(
                        f"Field '{m.target_alias}' carries categorical/rate/ratio/identifier semantics and must not use #SUM."
                    )

        # Verify dimensions do not accidentally carry #SUM or house additive measures
        for d in ctx.plan.keys + ctx.plan.dimensions + ctx.plan.currency_references + ctx.plan.quantity_references:
            if any(
                a.name in ("Aggregation.default", "DefaultAggregation") and str(a.value).upper() == "#SUM"
                for a in d.annotations
            ):
                errors.append(f"Dimension/key field '{d.target_alias}' cannot carry @Aggregation.default: #SUM.")

        evidence.append(
            f"Independently validated aggregation & role integrity on {len(ctx.plan.measures) + len(ctx.plan.calculations)} measure(s) and {len(ctx.plan.dimensions)} dimension(s)."
        )
        return make_result(self.name, errors, warnings, evidence, blocking=self.blocking)
