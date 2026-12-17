"""Post-generation deterministic static DDL validator."""

import re

from app.analysis.field_classifier import FieldClassifier
from app.extraction.ddl_parser import DDLParser
from app.knowledge.datatypes_casts_registry import evaluate_cast_compatibility
from app.knowledge.functions_expressions_registry import check_function_usage
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.common import AnalyticalRole, CheckStatus
from app.models.planning import CubeGenerationPlan
from app.models.validation import ValidatorResult


class StaticDDLValidator:
    """Re-parses generated Cube DDL and validates syntax structure, KB rules, and plan conformance."""

    def __init__(self, kb: KnowledgeBaseService) -> None:
        self.kb = kb

    def validate(self, ddl_code: str, plan: CubeGenerationPlan, release: str = "2023") -> ValidatorResult:
        errors: list[str] = []
        warnings: list[str] = []
        evidence: list[str] = []
        suggestions: list[str] = []

        # 1. Check unresolved placeholders & empty blocks
        if re.search(r"\{\{|\}\}|<[A-Za-z0-9_ ]+>", ddl_code):
            errors.append("Generated DDL contains unresolved template placeholders.")
        if re.search(r"(?is)\bwith\s+parameters\s+as\s+select\b", ddl_code):
            errors.append("Empty 'with parameters' clause detected.")
        if re.search(r"^\s*@[^\n]+,\s*$", ddl_code, re.MULTILINE):
            errors.append("Trailing comma detected after annotation line.")

        # 2. Balanced parentheses & braces outside string literals
        paren_depth = 0
        brace_depth = 0
        in_str = False
        for ch in ddl_code:
            if ch == "'":
                in_str = not in_str
            elif not in_str:
                if ch == "(":
                    paren_depth += 1
                elif ch == ")":
                    paren_depth -= 1
                elif ch == "{":
                    brace_depth += 1
                elif ch == "}":
                    brace_depth -= 1
                if paren_depth < 0 or brace_depth < 0:
                    errors.append("Unbalanced parentheses or curly braces in generated DDL.")
                    break
        if paren_depth != 0 or brace_depth != 0:
            errors.append("Unclosed parentheses or curly braces in generated DDL.")

        # 3. Trailing comma before '}'
        if re.search(r",\s*\}", ddl_code):
            errors.append("Trailing comma detected before closing projection brace '}'.")

        # 4. Forbidden functions / annotations in Cube scope & KB function checks
        if re.search(r"(?i)\bndiv0\s*\(", ddl_code):
            fn_chk = check_function_usage("NDIV0", release=release, expression_context="ABAP_CDS_SELECT_LIST")
            errors.append("Unsupported function NDIV0() detected in ABAP CDS DDL.")
            if fn_chk.get("reason"):
                suggestions.append(fn_chk["reason"])
            else:
                suggestions.append("Use CASE WHEN divisor <> 0 THEN ... or defer ratio to Consumption.")
        if re.search(r"(?i)@Analytics\.query\s*:", ddl_code):
            errors.append("Consumption annotation @Analytics.query is forbidden inside Cube DDL.")
        if re.search(r"(?i)PERCENTAGEUNIT|CALCULATEDCURRENCYUNIT", ddl_code):
            errors.append("Unverified synthetic unit PERCENTAGEUNIT/CALCULATEDCURRENCYUNIT referenced.")
        if re.search(r"(?i)@Datasphere", ddl_code):
            errors.append("Datasphere annotations are out of scope.")

        # 4b. Direct CAST to DECFLOAT/FLTP or ABAP.CUKY checks via KB datatypes_casts_registry
        for m in re.finditer(r"(?i)cast\s*\(\s*([^)]+?)\s+as\s+abap\.([a-z0-9_]+)", ddl_code):
            inner_expr, target_type = m.group(1).strip(), m.group(2).upper()
            if target_type == "CUKY":
                allowed, _, reason = evaluate_cast_compatibility("CURR", "CUKY")
                if not allowed:
                    loc = DDLParser.find_location(ddl_code, m.group(0))
                    errors.append(
                        f"Line {loc[0] if loc else '?'}: CAST to abap.cuky on '{inner_expr}' is disallowed ({reason})."
                    )
        # Check untyped CASE zero literals when monetary/decimal branch exists
        if re.search(r"(?is)\belse\s+0\b", ddl_code) and re.search(r"(?is)\bcase\b", ddl_code):
            warnings.append("Untyped integer literal '0' inside CASE ELSE branch; cast explicitly if monetary/decimal branches coexist.")

        # 5. Re-parse DDL and verify alignment with plan
        parsed = DDLParser.parse(ddl_code, cds_name_hint=plan.cube_name, sap_system_id=plan.target_system)
        if parsed.cds_name.upper() != plan.cube_name.upper():
            errors.append(
                f"Parsed entity name '{parsed.cds_name}' does not match planned Cube '{plan.cube_name}'."
            )
        if parsed.vdm_type != "#COMPOSITE":
            errors.append(f"Expected @VDM.viewType: #COMPOSITE, found '{parsed.vdm_type}'.")
        if parsed.analytical_category != "#CUBE":
            errors.append(f"Expected @Analytics.dataCategory: #CUBE, found '{parsed.analytical_category}'.")

        # Duplicate alias, currency/unit completeness, and static #SUM role sanity check
        seen_aliases: set[str] = set()
        all_names = {fld.projected_alias.lower() for fld in parsed.fields}
        planned_dim_names = {d.target_alias.lower() for d in plan.keys + plan.dimensions}
        non_sum_types = {"CHAR", "SSTRING", "STRING", "NUMC", "CLNT", "LANG", "RAW", "DATS", "TIMS", "CUKY", "UNIT"}
        for f in parsed.fields:
            low = f.projected_alias.lower()
            if low in seen_aliases:
                errors.append(f"Duplicate projected alias '{f.projected_alias}'.")
            seen_aliases.add(low)

            # Static analytical check: #SUM must NEVER appear on keys, dimensions, dates, codes, rates, ratios, or prices
            has_sum = any(
                a.name.lower() in ("aggregation.default", "defaultaggregation")
                and str(a.value).upper() == "#SUM"
                for a in f.annotations
            )
            if has_sum:
                indep = FieldClassifier.classify_field_detailed(f)
                if f.is_key or low in planned_dim_names:
                    errors.append(
                        f"Static DDL violation: '#SUM' aggregation applied to key/dimension field '{f.projected_alias}'."
                    )
                elif indep["analytical_role"] in (
                    AnalyticalRole.KEY,
                    AnalyticalRole.DIMENSION,
                    AnalyticalRole.TIME_DIMENSION,
                    AnalyticalRole.CURRENCY_CODE,
                    AnalyticalRole.UNIT_OF_MEASURE,
                    AnalyticalRole.TEXT,
                    AnalyticalRole.TECHNICAL_FIELD,
                ):
                    errors.append(
                        f"Static DDL violation: '#SUM' applied to non-measure '{f.projected_alias}' ({indep['analytical_role'].value})."
                    )
                elif indep["measure_subtype"] in ("RATIO", "PERCENTAGE", "UNIT_PRICE", "EXCHANGE_RATE", "CATEGORICAL_CODE", "IDENTIFIER", "DISTINCT_COUNT"):
                    errors.append(
                        f"Static DDL violation: '#SUM' applied to {indep['measure_subtype']} field '{f.projected_alias}'."
                    )
                if f.abap_data_type.upper() in non_sum_types:
                    errors.append(
                        f"Static DDL violation: '#SUM' applied to ABAP type '{f.abap_data_type}' on '{f.projected_alias}'."
                    )

            # Verify currency/unit reference exists in projection
            if f.currency_reference and f.currency_reference.lower() not in all_names:
                errors.append(
                    f"Measure '{f.projected_alias}' references missing currency field '{f.currency_reference}'."
                )
            if f.quantity_unit_reference and f.quantity_unit_reference.lower() not in all_names:
                errors.append(
                    f"Measure '{f.projected_alias}' references missing unit field '{f.quantity_unit_reference}'."
                )

        # Ensure every planned key & dimension is actually present in rendered DDL
        for d in plan.keys + plan.dimensions:
            if d.target_alias.lower() not in all_names:
                errors.append(f"Planned key/dimension '{d.target_alias}' missing from generated DDL projection.")

        # Verify planned parameters are declared and referenced where mapped
        declared_params = {p.name.lower() for p in parsed.parameters}
        for p in plan.parameters:
            if p.name.lower() not in declared_params:
                errors.append(f"Planned parameter '{p.name}' missing from generated DDL.")

        # Verify source parameters are passed in select from(...)
        if plan.parameter_mappings:
            for src_param in plan.parameter_mappings:
                if src_param not in ddl_code:
                    errors.append(f"Mandatory source parameter '{src_param}' is not forwarded.")

        evidence.append(
            f"Re-parsed entity '{parsed.cds_name}' with {len(parsed.fields)} projected fields and {len(parsed.parameters)} parameters."
        )
        status = CheckStatus.FAIL if errors else (CheckStatus.WARNING if warnings else CheckStatus.PASS)
        return ValidatorResult(
            validator="StaticSyntaxValidator",
            status=status,
            errors=errors,
            warnings=warnings,
            evidence=evidence,
            suggested_correction=suggestions,
            blocking=True,
        )
