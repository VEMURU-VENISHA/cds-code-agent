"""20-Stage deterministic post-generation validator returning structured issues with line/column locations."""

from __future__ import annotations

import re
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.analysis.field_classifier import FieldClassifier
from app.extraction.ddl_parser import DDLParser
from app.knowledge.compatibility_engine import CompatibilityEngine
from app.knowledge.datatypes_casts_registry import evaluate_cast_compatibility
from app.knowledge.functions_expressions_registry import check_function_usage
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.common import AnalyticalRole
from app.models.planning import (
    GeneratedObjectArtifact,
    MultiLayerArchitecturePlan,
    PlannedObjectSpec,
)

VALIDATION_STAGE_NAMES: list[tuple[int, str]] = [
    (1, "Generation context validation"),
    (2, "CDS syntax structure validation"),
    (3, "Object-type validation"),
    (4, "Release compatibility validation"),
    (5, "Annotation validation"),
    (6, "Source and field validation"),
    (7, "Key and grain validation"),
    (8, "Join and association validation"),
    (9, "Parameter validation"),
    (10, "Function validation"),
    (11, "Expression type validation"),
    (12, "CAST validation"),
    (13, "Currency and quantity validation"),
    (14, "Aggregation validation"),
    (15, "Formula validation"),
    (16, "Authorization validation"),
    (17, "Dependency validation"),
    (18, "Cross-layer validation"),
    (19, "Business requirement coverage validation"),
    (20, "Analytical query and SAC design compatibility validation"),
]


class StructuredValidationIssue(BaseModel):
    """Granular 20-stage issue payload with line/column, knowledge links, and correction hint."""

    stage_number: int
    stage_name: str
    rule_id: str
    severity: str  # ERROR | WARNING | INFO
    object_name: str
    line: Optional[int] = None
    column: Optional[int] = None
    description: str
    root_cause: str = ""
    expected_implementation: str = ""
    related_knowledge_ids: list[str] = Field(default_factory=list)
    suggested_correction: str = ""
    blocking: bool = True
    verification_label: str = "OFFLINE_VALIDATED"


class MultiStageValidationReport(BaseModel):
    """Result of executing all 20 deterministic stages on one artifact or an entire architecture."""

    passed: bool
    verification_label: str = "OFFLINE_VALIDATED"
    stages_executed: int = 20
    blocking_error_count: int = 0
    warning_count: int = 0
    issues: list[StructuredValidationIssue] = Field(default_factory=list)
    stage_summary: list[dict[str, Any]] = Field(default_factory=list)


def _loc(ddl: str, needle: str) -> tuple[Optional[int], Optional[int]]:
    pos = DDLParser.find_location(ddl, needle)
    return pos if pos else (None, None)


def _strip_calc_query_formulas(ddl: str) -> str:
    """Remove string contents inside @AnalyticsDetails.query.formula quotes when checking SQL-level syntax."""
    return re.sub(
        r"@AnalyticsDetails\.query\.formula\s*:\s*'[^']*'",
        "@AnalyticsDetails.query.formula: '<FORMULA>'",
        ddl,
        flags=re.IGNORECASE,
    )


class MultiStageValidator:
    """Executes all 20 deterministic post-generation validation stages cleanly against KB rules."""

    def __init__(self, kb: KnowledgeBaseService) -> None:
        self.kb = kb

    def validate_artifact_20_stages(
        self,
        artifact: GeneratedObjectArtifact,
        *,
        planned_obj: Optional[PlannedObjectSpec] = None,
        arch_plan: Optional[MultiLayerArchitecturePlan] = None,
        release: str = "2023",
        available_artifacts: Optional[dict[str, GeneratedObjectArtifact]] = None,
        table_catalog: Optional[dict[str, set[str]]] = None,
        contract: Optional[Any] = None,
        upstream_schemas: Optional[dict[str, Any]] = None,
        available_dcl_targets: Optional[set[str]] = None,
    ) -> MultiStageValidationReport:
        issues: list[StructuredValidationIssue] = []
        stage_counts: dict[int, dict[str, int]] = {n: {"errors": 0, "warnings": 0} for n, _ in VALIDATION_STAGE_NAMES}
        ddl = artifact.ddl_source or ""
        name = artifact.object_name
        layer = artifact.cds_layer.upper()
        ddl_no_formula_strings = _strip_calc_query_formulas(ddl)

        def add_issue(
            stage_num: int,
            rule_id: str,
            severity: str,
            description: str,
            root_cause: str,
            expected: str,
            kb_ids: list[str],
            correction: str,
            needle: str = "",
            blocking: bool = True,
        ) -> None:
            line, col = _loc(ddl, needle) if needle else (None, None)
            issues.append(
                StructuredValidationIssue(
                    stage_number=stage_num,
                    stage_name=VALIDATION_STAGE_NAMES[stage_num - 1][1],
                    rule_id=rule_id,
                    severity=severity,
                    object_name=name,
                    line=line,
                    column=col,
                    description=description,
                    root_cause=root_cause,
                    expected_implementation=expected,
                    related_knowledge_ids=kb_ids,
                    suggested_correction=correction,
                    blocking=blocking and severity == "ERROR",
                    verification_label="OFFLINE_VALIDATED",
                )
            )
            if severity == "ERROR":
                stage_counts[stage_num]["errors"] += 1
            elif severity == "WARNING":
                stage_counts[stage_num]["warnings"] += 1

        # Stage 1: Generation context validation
        if not ddl.strip():
            add_issue(
                1, "CTX_EMPTY_DDL", "ERROR", f"{name}: Empty DDL/DCL source.",
                "Generator produced empty source text.", "Complete CDS DDL or DCL role body.",
                ["ANN_HEADER_ACCESS_CONTROL"], "Regenerate artifact from GenerationContext.",
            )
            return self._finalize_report(issues, stage_counts)

        # Stage 2: CDS syntax structure validation
        for m in re.finditer(r"\{\{|\}\}|<[A-Za-z0-9_ ]+>", ddl):
            add_issue(
                2, "SYN_UNRESOLVED_PLACEHOLDER", "ERROR",
                f"Unresolved template placeholder '{m.group(0)}' found in DDL.",
                "Template slot or LLM placeholder was left unrendered.",
                "Concrete ABAP CDS identifiers/expressions.", ["ERR_UNRESOLVED_PLACEHOLDER"],
                "Replace placeholder with verified metadata identifier.", m.group(0),
            )
        if re.search(r",\s*\}", ddl):
            add_issue(
                2, "SYN_TRAILING_COMMA_BRACE", "ERROR",
                "Trailing comma before closing projection brace '}'.",
                "Extra comma after last projection element.", "Omit trailing comma on final element.",
                [], "Remove comma immediately preceding '}'.", "}",
            )
        if re.search(r"^\s*@[^\n]+,\s*$", ddl, re.MULTILINE):
            m = re.search(r"^\s*@[^\n]+,\s*$", ddl, re.MULTILINE)
            add_issue(
                2, "SYN_ANNOTATION_TRAILING_COMMA", "ERROR",
                "Trailing comma on annotation line.",
                "ABAP CDS annotations never end with commas outside arrays.",
                "Remove trailing comma from annotation line.", [],
                "Strip trailing ',' on the annotation line.", m.group(0).strip() if m else "@",
            )
        # Balanced parens & braces outside string literals
        p_depth = b_depth = 0
        in_str = False
        for ch in ddl:
            if ch == "'":
                in_str = not in_str
            elif not in_str:
                if ch == "(":
                    p_depth += 1
                elif ch == ")":
                    p_depth -= 1
                elif ch == "{":
                    b_depth += 1
                elif ch == "}":
                    b_depth -= 1
                if p_depth < 0 or b_depth < 0:
                    break
        if p_depth != 0 or b_depth != 0:
            add_issue(
                2, "SYN_UNBALANCED_DELIMITERS", "ERROR",
                "Unbalanced parentheses or curly braces in CDS DDL.",
                "Mismatched '(' / ')' or '{' / '}'.",
                "Equal open and close delimiters.", [], "Fix unclosed '(' or '{'.",
            )
        if re.search(r"(?is)\bwith\s+parameters\s+as\s+(select|projection)\b", ddl):
            add_issue(
                2, "SYN_EMPTY_PARAMETERS", "ERROR",
                "Empty 'with parameters' clause before 'as select/projection'.",
                "Parameters clause declared with zero parameters.",
                "Omit 'with parameters' when no parameters exist.", [],
                "Remove empty 'with parameters' line.", "with parameters",
            )

        parsed = DDLParser.parse(ddl, cds_name_hint=name)

        # Stage 3: Object-type validation
        if layer == "DCL":
            if "define role" not in ddl.lower() or "grant select on" not in ddl.lower():
                add_issue(
                    3, "OBJ_DCL_SYNTAX", "ERROR",
                    f"DCL '{name}' missing 'define role ... grant select on'.",
                    "Invalid DCL skeleton.", "Standard DCL role definition.",
                    ["DCL_GRANT_SELECT"], "Ensure 'define role <Name> { grant select on <Entity> ... }'.",
                )
        else:
            ot_key = parsed.entity_type.value if hasattr(parsed.entity_type, "value") else str(parsed.entity_type)
            if layer == "CONSUMPTION" and "define transient view entity" in ddl.lower():
                ot_key = "TRANSIENT_VIEW_ENTITY"
            ot_chk = CompatibilityEngine.check_object_type_compatibility(ot_key, release=release)
            if not ot_chk.get("compatible"):
                add_issue(
                    3, "OBJ_TYPE_UNSUPPORTED", "ERROR",
                    f"CDS object type '{ot_key}' issue: {ot_chk.get('reason')}",
                    "Entity type incompatible with release or syntax.",
                    f"Supported object type for S/4HANA {release}.", ["COMPAT_NO_DATASPHERE_OR_S3X"],
                    "Use VIEW_ENTITY or TRANSIENT_VIEW_ENTITY per release.",
                )

        # Stage 4: Release compatibility validation
        if layer == "CONSUMPTION" and release == "2025":
            if "define transient view entity" not in ddl.lower() or "provider contract analytical_query" not in ddl.lower():
                add_issue(
                    4, "REL_2025_CLASSIC_QUERY_DEPRECATED", "WARNING",
                    f"Consumption query '{name}' uses classic DDIC query syntax on S/4HANA 2025 (deprecated; prefer 'define transient view entity ... provider contract analytical_query').",
                    "Classic @Analytics.query: true views remain backward compatible but deprecated in 2023/2025.",
                    "define transient view entity <Name> provider contract analytical_query as projection on <Cube>",
                    [], "Consider upgrading to modern transient analytical projection view syntax.", "define",
                    blocking=False,
                )
        if re.search(r"(?i)@Datasphere", ddl):
            add_issue(
                4, "REL_DATASPHERE_FORBIDDEN", "ERROR",
                "@Datasphere annotations are forbidden (target is SAP S/4HANA S3D).",
                "Out-of-scope Datasphere annotation emitted.", "S/4HANA ABAP CDS annotations only.",
                ["COMPAT_NO_DATASPHERE_OR_S3X"], "Remove @Datasphere annotations.", "@Datasphere",
            )

        # Stage 5: Annotation validation
        if layer == "CUBE":
            if parsed.vdm_type != "#COMPOSITE":
                add_issue(
                    5, "ANN_CUBE_VDM_TYPE", "ERROR",
                    f"Cube '{name}' requires @VDM.viewType: #COMPOSITE (found '{parsed.vdm_type}').",
                    "Wrong or missing @VDM.viewType on Cube.", "@VDM.viewType: #COMPOSITE",
                    ["ANN_HEADER_VDM_COMPOSITE"], "Add '@VDM.viewType: #COMPOSITE'.", "@VDM.viewType",
                )
            if parsed.analytical_category != "#CUBE":
                add_issue(
                    5, "ANN_CUBE_CATEGORY", "ERROR",
                    f"Cube '{name}' requires @Analytics.dataCategory: #CUBE (found '{parsed.analytical_category}').",
                    "Missing analytical Cube marker.", "@Analytics.dataCategory: #CUBE",
                    ["ANN_HEADER_ANALYTICS_CUBE"], "Add '@Analytics.dataCategory: #CUBE'.", "@Analytics.dataCategory",
                )
            if re.search(r"(?i)@Analytics\.query\s*:", ddl):
                add_issue(
                    5, "ANN_QUERY_IN_CUBE", "ERROR",
                    "Consumption annotation @Analytics.query is forbidden inside a Cube view.",
                    "Query annotation leaked into #CUBE layer.", "Keep @Analytics.query strictly in Consumption view.",
                    ["ANN_FUTURE_CONSUMPTION_BOUNDARY"], "Remove @Analytics.query from Cube DDL.", "@Analytics.query",
                )
        elif layer == "BASIC" and parsed.vdm_type != "#BASIC":
            add_issue(
                5, "ANN_BASIC_VDM_TYPE", "ERROR",
                f"Basic view '{name}' requires @VDM.viewType: #BASIC.",
                "Missing or wrong @VDM.viewType.", "@VDM.viewType: #BASIC",
                [], "Set '@VDM.viewType: #BASIC'.",
            )
        elif layer == "CONSUMPTION":
            is_transient_q = (
                "define transient view entity" in ddl.lower()
                or "provider contract analytical_query" in ddl.lower()
            )
            if is_transient_q:
                if "@AccessControl.authorizationCheck: #NOT_ALLOWED" not in ddl:
                    add_issue(
                        5, "ANN_TRANSIENT_AUTH_REQUIRED", "ERROR",
                        f"Transient analytical query '{name}' MUST declare @AccessControl.authorizationCheck: #NOT_ALLOWED (authorization is inherited from underlying Cube DCL).",
                        "provider contract analytical_query prohibits direct DCL / #CHECK.",
                        "@AccessControl.authorizationCheck: #NOT_ALLOWED",
                        ["ANN_TRANSIENT_QUERY_AUTH_NOT_ALLOWED"],
                        "Set '@AccessControl.authorizationCheck: #NOT_ALLOWED' on transient analytical query.",
                        "@AccessControl.authorizationCheck",
                    )
                if re.search(r"(?i)@Analytics\.query\s*:\s*true", ddl):
                    add_issue(
                        5, "ANN_TRANSIENT_MIXED_QUERY_FLAG", "ERROR",
                        f"Transient analytical query '{name}' mixes legacy '@Analytics.query: true' with 'provider contract analytical_query'.",
                        "Incompatible classic vs transient analytical query annotations.",
                        "Use provider contract analytical_query (and recommended @VDM.viewType: #CONSUMPTION / @ObjectModel.modelingPattern: #ANALYTICAL_QUERY) without @Analytics.query: true.",
                        ["ANN_TRANSIENT_QUERY_OBJECTMODEL"],
                        "Remove '@Analytics.query: true' from transient analytical projection view.",
                        "@Analytics.query",
                    )
                if re.search(r"(?i)@AnalyticsDetails\.query\.formula", ddl):
                    add_issue(
                        5, "ANN_TRANSIENT_CLASSIC_FORMULA_FORBIDDEN", "ERROR",
                        f"Modern transient analytical query '{name}' uses classic '@AnalyticsDetails.query.formula' instead of inline '@Aggregation.default: #FORMULA' expressions.",
                        "In provider contract analytical_query, use inline expressions (ratio_of, curr_to_decfloat_amount, arithmetic, $projection) with @Aggregation.default: #FORMULA.",
                        "@Aggregation.default: #FORMULA with ratio_of( portion => ..., total => ... )",
                        ["ANN_TRANSIENT_QUERY_INLINE_FORMULA"],
                        "Replace '@AnalyticsDetails.query.formula' + constant stub with inline expression and '@Aggregation.default: #FORMULA'.",
                        "@AnalyticsDetails.query.formula",
                    )
                body_after_brace = ddl.split("{", 1)[1] if "{" in ddl else ""
                if re.search(r"(?im)^\s*key\s+[A-Za-z0-9_]+", body_after_brace):
                    add_issue(
                        5, "OBJ_TRANSIENT_NO_KEY_KEYWORD", "ERROR",
                        f"Transient analytical query '{name}' must not declare 'key' elements in projection list.",
                        "ABAP CDS analytical projection views inherit row axes via @AnalyticsDetails.query.axis: #ROWS rather than SQL 'key'.",
                        "Remove 'key' prefix inside transient analytical query.",
                        [], "Remove 'key' keyword from query projection elements.", "key ",
                    )
            else:
                if "@Analytics.query: true" not in ddl:
                    add_issue(
                        5, "ANN_CONSUMPTION_QUERY_FLAG", "ERROR",
                        f"Classic consumption view '{name}' requires '@Analytics.query: true'.",
                        "Missing analytical query flag.", "@Analytics.query: true",
                        ["ANN_FUTURE_CONSUMPTION_BOUNDARY"], "Add '@Analytics.query: true'.",
                    )

        # Stage 6: Source and field validation (skip DCL)
        all_aliases: set[str] = set()
        if layer != "DCL":
            if parsed.cds_name.upper() != name.upper():
                add_issue(
                    6, "SRC_ENTITY_NAME_MISMATCH", "ERROR",
                    f"Entity name '{parsed.cds_name}' inside DDL differs from planned '{name}'.",
                    "DDL header entity identifier mismatch.", f"define ... {name}",
                    [], f"Rename entity in DDL to '{name}'.", parsed.cds_name,
                )
            for f in parsed.fields:
                low = f.projected_alias.lower()
                if low in all_aliases:
                    add_issue(
                        6, "FLD_DUPLICATE_ALIAS", "ERROR",
                        f"Duplicate projected alias '{f.projected_alias}'.",
                        "Same alias projected twice in select list.", "Unique element aliases.",
                        [], f"Rename or remove duplicate '{f.projected_alias}'.", f.projected_alias,
                    )
                all_aliases.add(low)
            if table_catalog and parsed.primary_source and table_catalog.get(parsed.primary_source.upper()):
                valid_cols = {c.upper() for c in table_catalog[parsed.primary_source.upper()]}
                for f in parsed.fields:
                    sf_clean = (f.source_field or "").split(".")[-1].strip().upper()
                    if sf_clean and f.expression_category in ("DIRECT", "RENAMED") and sf_clean not in ("0", "1") and sf_clean not in valid_cols:
                        add_issue(
                            6, "SRC_FIELD_NOT_IN_TABLE", "ERROR",
                            f"Field '{f.source_field}' projected in '{name}' does not exist in source table '{parsed.primary_source}'.",
                            "Cross-table field hallucination or header field mapped to item table.",
                            f"Use only verified columns of '{parsed.primary_source}' or join its owning header/master table.",
                            [], f"Map '{f.source_field}' from its true owning table.", f.source_field,
                        )
            if planned_obj and planned_obj.source_objects:
                allowed_srcs = {s.upper() for s in planned_obj.source_objects}
                for d_spec in getattr(planned_obj, "dependencies", []) or []:
                    if d_spec:
                        allowed_srcs.add(str(d_spec).upper())
                for a_spec in getattr(planned_obj, "associations", []) or []:
                    if getattr(a_spec, "target_entity", None):
                        allowed_srcs.add(str(a_spec.target_entity).upper())
                for j_spec in getattr(planned_obj, "joins", []) or []:
                    if getattr(j_spec, "target_entity", None):
                        allowed_srcs.add(str(j_spec.target_entity).upper())
                parsed_sources = []
                if parsed.primary_source and parsed.primary_source.upper() != "UNKNOWN":
                    parsed_sources.append(parsed.primary_source)
                for dep in getattr(parsed, "source_dependencies", []) or []:
                    if dep and dep.upper() != "UNKNOWN" and dep not in parsed_sources:
                        parsed_sources.append(dep)
                for s in parsed_sources:
                    if s.upper() not in allowed_srcs:
                        add_issue(
                            6, "SRC_UNAPPROVED_TABLE", "ERROR",
                            f"Unapproved source '{s}' referenced in '{name}' (approved: {sorted(allowed_srcs)}).",
                            "LLM or generator introduced a table/view outside approved plan.",
                            "Reference only approved sources.", [],
                            f"Remove unapproved source '{s}' or request plan amendment.", s,
                        )

        # Stage 7: Key and grain validation
        if layer in ("BASIC", "DIMENSION", "TEXT", "COMPOSITE", "CUBE"):
            if not any(f.is_key for f in parsed.fields) and parsed.fields:
                add_issue(
                    7, "KEY_MISSING", "WARNING",
                    f"{layer} view '{name}' has no explicit 'key' elements.",
                    "Analytical/Basic entities should define explicit grain keys.",
                    "Mark grain fields with 'key'.", [],
                    "Prefix grain fields with 'key'.", blocking=False,
                )

        # Stage 8: Join and association validation
        for a in parsed.associations:
            if a.cardinality and not re.match(r"^\d+\.\.(\d+|\*)$", a.cardinality):
                add_issue(
                    8, "ASSOC_INVALID_CARDINALITY", "ERROR",
                    f"Association '{a.name}' has invalid cardinality '[{a.cardinality}]'.",
                    "Syntax requires [min..max] e.g. [0..1], [1..1], [0..*], [1..*].",
                    "[0..1] or [1..1]", [], f"Fix cardinality on association '{a.name}'.", a.name,
                )
            if not a.on_condition.strip():
                add_issue(
                    8, "ASSOC_MISSING_ON", "ERROR",
                    f"Association '{a.name}' is missing an ON condition.",
                    "Every association requires an explicit join condition.",
                    "on $projection.<Field> = <Assoc>.<Key>", [],
                    f"Add 'on' clause to association '{a.name}'.", a.name,
                )

        # Stage 9: Parameter validation (declarations + usage graph enforcement)
        declared_params = {p.name.lower(): p.data_type.lower() for p in parsed.parameters}
        for pname, ptype in declared_params.items():
            if ptype == "displaycurrency":
                add_issue(
                    9, "PARAM_INVALID_DISPLAYCURRENCY", "ERROR",
                    f"Parameter '{pname}' uses invalid type 'displaycurrency'; use 'vdm_v_display_currency'.",
                    "Typo / wrong DDIC data element for display currency.",
                    f"{pname} : vdm_v_display_currency", ["ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY"],
                    "Change parameter type to 'vdm_v_display_currency'.", "displaycurrency",
                )
        if planned_obj:
            for p in planned_obj.parameters:
                if p.name.lower() not in declared_params:
                    add_issue(
                        9, "PARAM_MISSING_DECLARATION", "ERROR",
                        f"Planned parameter '{p.name}' missing from generated DDL.",
                        "Generator omitted approved parameter.",
                        f"{p.name} : {p.data_type}", ["PARAM_MISSING"],
                        f"Declare parameter '{p.name} : {p.data_type}'.",
                    )
            ddl_usage_region = re.sub(r"(?is)^.*?\bas\s+(?:select\s+from|projection\s+on)\b", "", ddl, count=1)
            for p_raw in parsed.parameters:
                p_low = p_raw.name.lower()
                used_in_body = bool(re.search(rf"\$parameters\.{re.escape(p_low)}\b", ddl_usage_region, re.IGNORECASE))
                used_in_derivation = bool(
                    re.search(rf"type\s*:\s*#PARAMETER\s*,\s*value\s*:\s*'{re.escape(p_raw.name)}'", ddl, re.IGNORECASE)
                )
                if not used_in_body and not used_in_derivation:
                    add_issue(
                        9, "PARAM_UNUSED", "ERROR",
                        f"Declared parameter '{p_raw.name}' in '{name}' has no filter, formula, or source-forwarding consumer.",
                        "Unconsumed parameter declared across layers without business filter/formula usage.",
                        "Bind parameter in a WHERE filter, function argument, or upstream source( P : $parameters.P ), or remove it.",
                        [], f"Consume '{p_raw.name}' via $parameters.{p_raw.name} or remove unused parameter.", p_raw.name,
                    )

        # Stage 10: Function validation (release + object type + expression context aware)
        if layer != "DCL":
            is_classic_q = layer == "CONSUMPTION" and (
                "define view " in ddl.lower() and "transient" not in ddl.lower()
            )
            if re.search(r"(?i)\bndiv0\s*\(", ddl_no_formula_strings):
                fn_chk = check_function_usage("NDIV0", release=release, expression_context="ABAP_CDS_SELECT_LIST")
                add_issue(
                    10, "FN_NDIV0_IN_SELECT", "ERROR",
                    "NDIV0() is unsupported inside ABAP CDS SQL SELECT lists and modern analytical projection expressions.",
                    fn_chk.get("reason", "NDIV0 is an analytical formula string function (classic @Analytics.query: true only), not a CDS SQL scalar function."),
                    "In Modern Analytical Projection: ratio_of( portion => ..., total => ... ). In SQL SELECT: CASE WHEN denom <> 0 THEN division(...) END.",
                    ["ERR_UNKNOWN_FUNCTION_NDIV0"], "Replace SQL SELECT NDIV0() with ratio_of() or CASE WHEN <> 0.", "ndiv0",
                )
            elif layer == "CONSUMPTION" and not is_classic_q and re.search(r"(?i)\bndiv0\s*\(", ddl):
                add_issue(
                    10, "FN_NDIV0_IN_PROJECTION", "ERROR",
                    "NDIV0() must not be emitted in Modern Transient Analytical Projection View.",
                    "Modern provider contract analytical_query uses inline ratio_of( portion => ..., total => ... ) instead of NDIV0.",
                    "ratio_of( portion => ..., total => ... )",
                    ["ERR_UNKNOWN_FUNCTION_NDIV0"], "Replace NDIV0(...) with ratio_of( portion => ..., total => ... ).", "ndiv0",
                )
            if re.search(r"(?i)\bratio_of\s*\(", ddl_no_formula_strings) and (layer != "CONSUMPTION" or is_classic_q):
                add_issue(
                    10, "FN_RATIO_OF_WRONG_CONTEXT", "ERROR",
                    f"Analytical scalar function ratio_of() is supported ONLY in Modern Transient Analytical Projection Queries, not in {layer}{'/classic' if is_classic_q else ''}.",
                    "ratio_of requires provider contract analytical_query.",
                    "Move ratio_of() to Modern Transient Analytical Projection Query.",
                    [], "Replace ratio_of() in SQL/Classic layer with CASE WHEN <> 0 or move KPI to Modern Analytical Projection.", "ratio_of",
                )
            if re.search(r"(?i)get_numeric_value\s*\(", ddl_no_formula_strings):
                # Ensure currency-typed quantities/amounts aren't blindly passed if known error applies
                m_gnv = re.search(r"(?i)get_numeric_value\s*\(\s*([^)]+)\s*\)", ddl_no_formula_strings)
                if m_gnv:
                    add_issue(
                        10, "FN_GET_NUMERIC_VALUE_CHECK", "WARNING",
                        f"Verify argument '{m_gnv.group(1).strip()}' of get_numeric_value() is CURR/QUAN.",
                        "get_numeric_value fails activation if passed plain DEC/INT/CHAR.",
                        "Pass verified CURR/QUAN source field.", ["ERR_GET_NUMERIC_VALUE_TYPE"],
                        "Confirm source field DDIC type is CURR or QUAN.", m_gnv.group(0), blocking=False,
                    )

        # Stage 11: Expression type validation
        if re.search(r"(?is)\belse\s+0\b", ddl_no_formula_strings) and re.search(r"(?is)\bcase\b", ddl_no_formula_strings):
            add_issue(
                11, "EXPR_UNTYPED_ZERO_LITERAL", "ERROR",
                "Untyped 'else 0' inside CASE expression causes mixed integer/decimal type mismatch.",
                "ABAP CDS requires matching compatible literal types across CASE branches.",
                "else cast( 0 as abap.dec(15,2) )", ["ERR_TYPED_LITERAL_ZERO"],
                "Replace 'else 0' with 'else cast( 0 as abap.dec(15,2) )'.", "else 0",
            )

        # Stage 12: CAST validation
        is_union_ddl = "union all" in ddl_no_formula_strings.lower()
        for m in re.finditer(r"(?i)cast\s*\(\s*([^)]+?)\s+as\s+abap\.([a-z0-9_]+)", ddl_no_formula_strings):
            expr_in, tgt_t = m.group(1).strip(), m.group(2).upper()
            if tgt_t == "CUKY":
                if is_union_ddl and layer != "CUBE" and expr_in == "''":
                    continue
                allowed, _, reason = evaluate_cast_compatibility("CURR", "CUKY")
                if not allowed:
                    add_issue(
                        12, "CAST_TO_CUKY_FORBIDDEN", "ERROR",
                        f"CAST '{expr_in}' to abap.cuky is disallowed ({reason}).",
                        "Casting numeric/char values directly to CUKY fails in ABAP CDS.",
                        "Project a verified CUKY column or literal parameter.", ["ERR_INVALID_CAST_CUKY"],
                        "Remove CAST to abap.cuky and bind verified currency column.", m.group(0),
                    )

        # Stage 13: Currency and quantity validation
        if re.search(r"(?i)PERCENTAGEUNIT|CALCULATEDCURRENCYUNIT", ddl):
            add_issue(
                13, "SEM_SYNTHETIC_UNIT", "ERROR",
                "Unverified synthetic unit PERCENTAGEUNIT or CALCULATEDCURRENCYUNIT used.",
                "Non-existent DDIC unit identifier.", "Valid @Semantics.unitOfMeasure or @Aggregation.default: #FORMULA.",
                ["ERR_UNDEFINED_SYNTHETIC_UNIT"], "Remove synthetic unit and compute ratio cleanly.",
                "PERCENTAGEUNIT" if "PERCENTAGEUNIT" in ddl.upper() else "CALCULATEDCURRENCYUNIT",
            )
        all_names_low = {f.projected_alias.lower() for f in parsed.fields}
        for f in parsed.fields:
            alias_l = f.projected_alias.lower()
            if f.currency_reference and any(tok in alias_l for tok in ("pct", "percentage", "ratio", "marginpct")):
                add_issue(
                    13, "SEM_CURRENCY_ON_PERCENTAGE", "ERROR",
                    f"Dimensionless ratio/percentage '{f.projected_alias}' must NOT carry @Semantics.amount.currencyCode: '{f.currency_reference}'.",
                    "Percentage/ratio fields are dimensionless and fail or corrupt SAC scaling if bound to a currency unit.",
                    "Remove @Semantics.amount.currencyCode on percentage/ratio KPIs.",
                    ["ERR_PERCENTAGEUNIT_NOT_FOUND"], f"Remove @Semantics.amount.currencyCode from '{f.projected_alias}'.",
                    f.currency_reference,
                )
            if f.currency_reference and f.currency_reference.lower() not in all_names_low:
                add_issue(
                    13, "SEM_MISSING_CURR_REF", "ERROR",
                    f"Field '{f.projected_alias}' references currency field '{f.currency_reference}', which is not projected.",
                    "SAP activation fails when @Semantics.amount.currencyCode target is missing from projection.",
                    f"Project '{f.currency_reference}' cleanly alongside the amount element.",
                    ["ERR_MISSING_CURRENCY_REF"], f"Add currency field '{f.currency_reference}' to projection list.",
                    f.currency_reference,
                )
            if f.quantity_unit_reference and f.quantity_unit_reference.lower() not in all_names_low:
                add_issue(
                    13, "SEM_MISSING_UNIT_REF", "ERROR",
                    f"Field '{f.projected_alias}' references unit field '{f.quantity_unit_reference}', which is not projected.",
                    "SAP activation fails when @Semantics.quantity.unitOfMeasure target is missing from projection.",
                    f"Project '{f.quantity_unit_reference}' cleanly alongside the quantity element.",
                    ["ERR_MISSING_UNIT_REF"], f"Add unit field '{f.quantity_unit_reference}' to projection list.",
                    f.quantity_unit_reference,
                )

        # Stage 14: Aggregation validation
        planned_dim_low = (
            {d.target_alias.lower() for d in (planned_obj.keys + planned_obj.dimensions)} if planned_obj else set()
        )
        non_sum_types = {"CHAR", "SSTRING", "STRING", "NUMC", "CLNT", "LANG", "RAW", "DATS", "TIMS", "CUKY", "UNIT"}
        for f in parsed.fields:
            has_sum = any(
                a.name.lower() in ("aggregation.default", "defaultaggregation")
                and str(a.value).upper() == "#SUM"
                for a in f.annotations
            )
            if not has_sum:
                continue
            indep = FieldClassifier.classify_field_detailed(f)
            if (
                f.is_key
                or f.projected_alias.lower() in planned_dim_low
                or indep["analytical_role"] in (
                    AnalyticalRole.KEY, AnalyticalRole.DIMENSION, AnalyticalRole.TIME_DIMENSION,
                    AnalyticalRole.CURRENCY_CODE, AnalyticalRole.UNIT_OF_MEASURE, AnalyticalRole.TEXT,
                )
                or indep["measure_subtype"] in ("RATIO", "PERCENTAGE", "UNIT_PRICE", "EXCHANGE_RATE", "DISTINCT_COUNT")
                or f.abap_data_type.upper() in non_sum_types
            ):
                add_issue(
                    14, "AGG_INVALID_SUM", "ERROR",
                    f"Forbidden @Aggregation.default: #SUM on non-additive/dimension/key field '{f.projected_alias}'.",
                    "Summing keys, attributes, or ratios produces corrupt analytical results.",
                    "@Aggregation.default: #NONE or omit #SUM; compute ratios post-aggregation.",
                    ["ERR_SUM_ON_NON_ADDITIVE", "ERR_AGGREGATION_ON_RATIO"],
                    f"Remove #SUM on '{f.projected_alias}'.", f.projected_alias,
                )

        if layer == "CUBE":
            for m_cd in re.finditer(r"@(?:Aggregation\.default|DefaultAggregation)\s*:\s*#COUNT_DISTINCT\b", ddl, re.IGNORECASE):
                win_cd = ddl[max(0, m_cd.start() - 120):min(len(ddl), m_cd.end() + 200)]
                if "@Aggregation.referenceElement" not in win_cd:
                    add_issue(
                        14, "AGG_CUBE_COUNT_DISTINCT_MISSING_REFELEM", "ERROR",
                        "Cube @Aggregation.default: #COUNT_DISTINCT requires '@Aggregation.referenceElement: [ ... ]'.",
                        "Without @Aggregation.referenceElement, ABAP analytical runtime cannot identify the distinct key element.",
                        "@Aggregation.referenceElement: [ '<DimensionKey>' ]",
                        [], "Add '@Aggregation.referenceElement: [ ... ]' next to '#COUNT_DISTINCT'.", m_cd.group(0),
                    )

        # Stage 15: Formula & exception aggregation validation
        if layer == "CONSUMPTION":
            valid_exc_behaviors = {"#SUM", "#AVG", "#MIN", "#MAX", "#COUNT", "#COUNT_DISTINCT", "#FIRST", "#LAST"}
            is_transient_q = (
                "define transient view entity" in ddl.lower()
                or "provider contract analytical_query" in ddl.lower()
            )
            # 1. Classic @AnalyticsDetails.query.formula MUST pair with @Aggregation.default: #FORMULA (or @DefaultAggregation: #FORMULA)
            for m_fml in re.finditer(r"@AnalyticsDetails\.query\.formula\s*:\s*'[^']*'", ddl, flags=re.IGNORECASE):
                win = ddl[max(0, m_fml.start() - 300):m_fml.end() + 120]
                if "@Aggregation.default: #FORMULA" not in win and "@DefaultAggregation: #FORMULA" not in win:
                    add_issue(
                        15, "FML_MISSING_AGG_DEFAULT_FORMULA", "ERROR",
                        "@AnalyticsDetails.query.formula declared without paired '@Aggregation.default: #FORMULA' / '@DefaultAggregation: #FORMULA'.",
                        "Without #FORMULA, SAP Analytical Engine treats the constant fallback literally instead of evaluating the formula.",
                        "@DefaultAggregation: #FORMULA paired with @AnalyticsDetails.query.formula (classic query) or inline @Aggregation.default: #FORMULA (transient query).",
                        ["ANN_FIELD_AGGREGATION_FORMULA_PAIR"],
                        "Add '@DefaultAggregation: #FORMULA' (classic) or convert to inline '@Aggregation.default: #FORMULA' (transient).",
                        m_fml.group(0),
                    )
            # 1b. Every ratio_of() in transient query MUST carry @Aggregation.default: #FORMULA
            for m_rat in re.finditer(r"\bratio_of\s*\(", ddl, flags=re.IGNORECASE):
                win = ddl[max(0, m_rat.start() - 320):m_rat.start()]
                if "@Aggregation.default: #FORMULA" not in win:
                    add_issue(
                        15, "FML_RATIO_OF_MISSING_FORMULA_AGG", "ERROR",
                        "ratio_of() expression missing paired '@Aggregation.default: #FORMULA'.",
                        "Post-aggregation ratio_of() in provider contract analytical_query requires @Aggregation.default: #FORMULA.",
                        "@Aggregation.default: #FORMULA",
                        ["ANN_FIELD_AGGREGATION_FORMULA_PAIR"],
                        "Annotate ratio_of() measure with '@Aggregation.default: #FORMULA'.",
                        m_rat.group(0),
                    )
            # 2. Validate @AnalyticsDetails.exceptionAggregationSteps property key, behavior & target element
            for m_bad_key in re.finditer(r"exceptionAggregation\s*:", ddl):
                add_issue(
                    15, "FML_INVALID_EXC_AGG_KEY", "ERROR",
                    "Invalid property 'exceptionAggregation:' in @AnalyticsDetails.exceptionAggregationSteps; must be 'exceptionAggregationBehavior:'.",
                    "S/4HANA ABAP CDS analytical runtime requires exact key 'exceptionAggregationBehavior'.",
                    "@AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregationBehavior: #COUNT_DISTINCT, exceptionAggregationElements: ['BillingDocument'] }]",
                    ["ANN_FIELD_EXCEPTION_AGGREGATION_DISTINCT"],
                    "Replace 'exceptionAggregation:' with 'exceptionAggregationBehavior:'.",
                    m_bad_key.group(0),
                )
            for m_exc in re.finditer(
                r"exceptionAggregationBehavior\s*:\s*(#[A-Z0-9_]+)\s*,\s*exceptionAggregationElements\s*:\s*\[\s*'([^']+)'\s*\]",
                ddl,
                flags=re.IGNORECASE,
            ):
                beh, target_elem = m_exc.group(1).upper(), m_exc.group(2).strip()
                if beh not in valid_exc_behaviors:
                    add_issue(
                        15, "FML_INVALID_EXC_AGG_BEHAVIOR", "ERROR",
                        f"Unsupported exceptionAggregationBehavior '{beh}' (supported: {sorted(valid_exc_behaviors)}).",
                        "Invalid ABAP enumeration value in @AnalyticsDetails.exceptionAggregationSteps.",
                        "Use #COUNT_DISTINCT, #SUM, #AVG, #MIN, #MAX, #COUNT, #FIRST, or #LAST.",
                        ["ANN_FIELD_EXCEPTION_AGGREGATION_DISTINCT"],
                        f"Replace '{beh}' with supported exceptionAggregationBehavior.", beh,
                    )
                elif all_names_low and target_elem.lower() not in all_names_low and target_elem.lower() not in planned_dim_low:
                    add_issue(
                        15, "FML_UNKNOWN_EXC_AGG_ELEMENT", "ERROR",
                        f"exceptionAggregationElements references '{target_elem}', which is not projected in '{name}'.",
                        "Exception aggregation target dimension must exist in projection or underlying Cube.",
                        f"Project '{target_elem}' cleanly or point to an existing projected dimension.",
                        ["ANN_FIELD_EXCEPTION_AGGREGATION_DISTINCT"],
                        f"Add '{target_elem}' to projection list or fix exceptionAggregationElements.", target_elem,
                    )
            # 2b. Verify CURR operands in ratio_of() are wrapped in curr_to_decfloat_amount()
            curr_measure_names: set[str] = set()
            if available_artifacts and parsed.primary_source and parsed.primary_source.upper() in available_artifacts:
                src_up = DDLParser.parse(available_artifacts[parsed.primary_source.upper()].ddl_source, cds_name_hint=parsed.primary_source)
                curr_measure_names = {sf.projected_alias.lower() for sf in src_up.fields if sf.currency_reference}
            for m_r in re.finditer(r"ratio_of\s*\(", ddl, flags=re.IGNORECASE):
                start_p = m_r.end()
                depth = 1
                pos = start_p
                while pos < len(ddl) and depth > 0:
                    if ddl[pos] == "(":
                        depth += 1
                    elif ddl[pos] == ")":
                        depth -= 1
                    pos += 1
                r_body = ddl[start_p : max(start_p, pos - 1)]
                # Remove nested curr_to_decfloat_amount(...) calls before scanning bare identifiers
                stripped_r = re.sub(r"curr_to_decfloat_amount\s*\([^)]+\)", " ", r_body, flags=re.IGNORECASE)
                for tok in re.findall(r"(?:\$projection\.)?([A-Za-z_][A-Za-z0-9_]*)", stripped_r):
                    if tok.lower() in curr_measure_names:
                        add_issue(
                            15, "FML_UNWRAPPED_CURR_IN_RATIO_OF", "ERROR",
                            f"CURR field '{tok}' inside ratio_of() must be wrapped in curr_to_decfloat_amount( ... ).",
                            "CDS analytical projection ratio_of() requires float/decfloat34 operands, not raw CURR amounts.",
                            f"curr_to_decfloat_amount( {tok} )",
                            ["ERR_INVALID_CURR_TO_DECFLOAT_CAST"],
                            f"Wrap '{tok}' inside 'curr_to_decfloat_amount( {tok} )' in ratio_of().",
                            tok,
                        )
            # 3. Detect dummy constant KPI stubs:
            #    - In Modern Transient Query: ONLY cast(1 as abap.int4)/1 WITH @AnalyticsDetails.exceptionAggregationSteps + @Aggregation.default: #FORMULA is allowed!
            #    - In Classic DDIC Query: requires @Aggregation/@DefaultAggregation:#FORMULA + @AnalyticsDetails.query.formula OR exceptionAggregationSteps.
            for m_stub in re.finditer(r"(?i)(?:cast\s*\(\s*[01]\s+as\s+[^)]+\)|\b[01]\b)\s+as\s+([A-Za-z0-9_]+)", ddl):
                alias_stub = m_stub.group(1)
                prefix_window = ddl[max(0, m_stub.start() - 350):m_stub.start()]
                if is_transient_q:
                    has_formula = (
                        "@AnalyticsDetails.exceptionAggregationSteps" in prefix_window
                        and ("@Aggregation.default: #FORMULA" in prefix_window or "@DefaultAggregation: #FORMULA" in prefix_window)
                    )
                else:
                    has_formula = (
                        ("@AnalyticsDetails.query.formula" in prefix_window and ("@Aggregation.default: #FORMULA" in prefix_window or "@DefaultAggregation: #FORMULA" in prefix_window))
                        or "@AnalyticsDetails.exceptionAggregationSteps" in prefix_window
                    )
                if not has_formula:
                    add_issue(
                        15, "FML_PLACEHOLDER_STUB", "ERROR",
                        f"Constant placeholder expression found for '{alias_stub}' instead of verified inline formula / exception aggregation.",
                        "Unfinished or invalid constant stub '0/1 as KPI' emitted.",
                        "Modern query: inline expression + @Aggregation.default: #FORMULA (or #COUNT_DISTINCT + @AnalyticsDetails.exceptionAggregationSteps).",
                        ["ERR_PLACEHOLDER_KPI"], f"Replace constant placeholder on '{alias_stub}' with verified FormulaCompiler output.", alias_stub,
                    )

        # Stage 16: Authorization validation
        if layer != "DCL":
            if planned_obj and str(planned_obj.authorization_policy.get("check", "")).upper() == "#CHECK":
                if "@AccessControl.authorizationCheck: #NOT_REQUIRED" in ddl:
                    add_issue(
                        16, "AUTH_DOWNGRADE_FORBIDDEN", "ERROR",
                        f"{name}: Planned authorization #CHECK was silently downgraded to #NOT_REQUIRED.",
                        "Silent removal of security authorization checks is prohibited.",
                        "@AccessControl.authorizationCheck: #CHECK",
                        ["ANN_HEADER_ACCESS_CONTROL"], "Restore '#CHECK' and keep accompanying DCL role.", "#NOT_REQUIRED",
                    )

        # Stage 17 & 18: Dependency & cross-layer checks
        if available_artifacts and planned_obj:
            for dep in planned_obj.dependencies:
                if dep.upper() not in available_artifacts and (
                    not arch_plan or dep.upper() not in {o.object_name.upper() for o in arch_plan.objects}
                ):
                    add_issue(
                        17, "DEP_MISSING_UPSTREAM", "ERROR",
                        f"{name} depends on '{dep}', which is missing from available artifacts.",
                        "Topological dependency missing.", "Generate upstream dependency first.",
                        [], f"Ensure '{dep}' is generated before '{name}'.",
                    )
        if layer != "DCL" and available_artifacts and parsed.primary_source:
            alias_to_art: dict[str, Any] = {}
            src_art = available_artifacts.get(parsed.primary_source.upper())
            if src_art:
                alias_to_art["source"] = src_art
                src_parsed = DDLParser.parse(src_art.ddl_source, cds_name_hint=src_art.object_name)
                for sp in src_parsed.parameters:
                    if sp.name.lower() not in declared_params and sp.name.lower() not in ddl.lower():
                        add_issue(
                            18, "XLYR_UNFORWARDED_PARAM", "ERROR",
                            f"{name}: Upstream source '{src_art.object_name}' parameter '{sp.name}' is neither declared nor bound.",
                            "Missing runtime parameter forwarding across layers.",
                            f"{src_art.object_name}( {sp.name} : $parameters.{sp.name} )",
                            ["ERR_MISSING_PARAM_FORWARDING_RUNTIME"],
                            f"Declare or bind '{sp.name}' when selecting from '{src_art.object_name}'.",
                        )
        # Stage 18: Independent parsed output schema, contract, field/currency lineage & join key completeness
        from app.models.contracts import CDSObjectContract
        from app.validators.lineage_and_contract_validator import validate_contract_and_lineage

        tbl_type_map: dict[str, dict[str, str]] = {}
        for tname, cols in (table_catalog or {}).items():
            tbl_type_map[tname.upper()] = {c.upper(): "UNKNOWN" for c in cols}

        resolved_up_schemas: dict[str, Any] = dict(upstream_schemas or {})
        dcl_targets: set[str] = set(available_dcl_targets or set())
        if available_artifacts:
            for k, u_art in available_artifacts.items():
                if u_art.cds_layer.upper() == "DCL":
                    ds = DDLParser.extract_output_schema(u_art.ddl_source, cds_name_hint=u_art.object_name, cds_layer="DCL")
                    if ds.dcl_grant_target and not ds.dcl_incomplete_inheritance and (ds.dcl_pfcg_object or ds.dcl_inheriting_from):
                        dcl_targets.add(ds.dcl_grant_target.upper())
                elif k.upper() not in resolved_up_schemas:
                    resolved_up_schemas[k.upper()] = DDLParser.extract_output_schema(
                        u_art.ddl_source,
                        cds_name_hint=u_art.object_name,
                        cds_layer=u_art.cds_layer,
                        upstream_schemas=resolved_up_schemas,
                        table_catalog=tbl_type_map,
                    )

        parsed_out_schema = DDLParser.extract_output_schema(
            ddl,
            cds_name_hint=name,
            cds_layer=layer,
            upstream_schemas=resolved_up_schemas,
            table_catalog=tbl_type_map,
        )
        contract_obj = CDSObjectContract.model_validate(contract) if isinstance(contract, dict) else contract
        lineage_issues = validate_contract_and_lineage(
            parsed_out_schema,
            contract=contract_obj,
            planned_obj=planned_obj,
            upstream_schemas=resolved_up_schemas,
            table_catalog={k: v for k, v in (table_catalog or {}).items() if v},
            available_dcl_targets=dcl_targets,
        )
        seen_iss_sigs = {(i.stage_number, i.rule_id, i.description) for i in issues}
        for li in lineage_issues:
            sig = (li["stage_number"], li["rule_id"], li["description"])
            if sig in seen_iss_sigs:
                continue
            seen_iss_sigs.add(sig)
            add_issue(
                li["stage_number"],
                li["rule_id"],
                li["severity"],
                li["description"],
                li["root_cause"],
                li["expected_implementation"],
                li.get("related_knowledge_ids", []),
                li["suggested_correction"],
                li.get("needle", ""),
                blocking=li.get("blocking", True),
            )

        # Stage 19: Business requirement & planned field coverage validation
        if planned_obj and not contract_obj:
            for fspec in planned_obj.formulas:
                kname = str(fspec.get("kpi_name") or "").strip()
                if kname and kname.lower() not in all_names_low and kname not in ddl:
                    add_issue(
                        19, "COV_MISSING_KPI", "ERROR",
                        f"{name}: Approved KPI '{kname}' is missing from generated artifact.",
                        "Formula or KPI dropped during generation.", f"Implement '{kname}'.",
                        [], f"Add KPI '{kname}' per approved generation plan.",
                    )
            if layer != "DCL":
                expected_planned = (
                    planned_obj.keys
                    + planned_obj.dimensions
                    + planned_obj.currency_references
                    + planned_obj.quantity_references
                    + planned_obj.measures
                )
                for pf in expected_planned:
                    pal = str(pf.target_alias or "").strip()
                    if pal and pal.lower() not in all_names_low:
                        add_issue(
                            19, "COV_MISSING_PLANNED_FIELD", "ERROR",
                            f"{name}: Approved planned field '{pal}' is missing from generated projection.",
                            "Planned field was omitted or silently renamed during generation.",
                            f"Project '... as {pal}' cleanly.",
                            ["ERR_MISSING_PROJECTED_FIELD"],
                            f"Include field alias '{pal}' matching the approved plan.",
                            pal,
                        )

        # Stage 20: Analytical query design compatibility validation
        if layer == "CONSUMPTION":
            if "@AnalyticsDetails.query.axis: #COLUMNS" not in ddl:
                add_issue(
                    20, "ANLY_MISSING_COLUMNS_AXIS", "WARNING",
                    f"Query '{name}' has no measure annotated with @AnalyticsDetails.query.axis: #COLUMNS.",
                    "S/4HANA analytical runtime & direct SAC InA consumers expect measures on #COLUMNS axis.",
                    "@AnalyticsDetails.query.axis: #COLUMNS on measures.", [],
                    "Annotate analytical measures with @AnalyticsDetails.query.axis: #COLUMNS.",
                    blocking=False,
                )
            for pf in parsed.fields:
                al_l = pf.projected_alias.lower()
                is_categorical_dim = any(tok in al_l for tok in ("agingbucket", "bucket", "category")) and pf.abap_data_type in ("UNKNOWN", "CHAR", "SSTRING")
                if is_categorical_dim:
                    axis_val = ""
                    for ann in pf.annotations:
                        if ann.name.lower() == "analyticsdetails.query.axis":
                            axis_val = str(ann.value).upper()
                    if axis_val == "#COLUMNS":
                        add_issue(
                            20, "ANLY_CATEGORICAL_ON_COLUMNS_AXIS", "ERROR",
                            f"Query '{name}': Categorical dimension '{pf.projected_alias}' must not be placed on @AnalyticsDetails.query.axis: #COLUMNS.",
                            "Categorical dimensions belong on #ROWS or #FREE axis so analytical engines/SAC slice rather than treating text buckets as measures.",
                            "@AnalyticsDetails.query.axis: #ROWS",
                            [], f"Move '{pf.projected_alias}' to @AnalyticsDetails.query.axis: #ROWS.", pf.projected_alias,
                        )

        return self._finalize_report(issues, stage_counts)

    @staticmethod
    def _finalize_report(
        issues: list[StructuredValidationIssue],
        stage_counts: dict[int, dict[str, int]],
    ) -> MultiStageValidationReport:
        blocking_errors = sum(1 for i in issues if i.blocking and i.severity == "ERROR")
        warnings_count = sum(1 for i in issues if i.severity == "WARNING")
        summary = [
            {
                "stage_number": n,
                "stage_name": sname,
                "status": "FAIL" if stage_counts[n]["errors"] > 0 else ("WARNING" if stage_counts[n]["warnings"] > 0 else "PASS"),
                "errors": stage_counts[n]["errors"],
                "warnings": stage_counts[n]["warnings"],
            }
            for n, sname in VALIDATION_STAGE_NAMES
        ]
        return MultiStageValidationReport(
            passed=blocking_errors == 0,
            verification_label="OFFLINE_VALIDATED",
            stages_executed=20,
            blocking_error_count=blocking_errors,
            warning_count=warnings_count,
            issues=issues,
            stage_summary=summary,
        )

    def validate_workflow_20_stages(
        self,
        artifacts: list[GeneratedObjectArtifact],
        arch_plan: Optional[MultiLayerArchitecturePlan] = None,
        release: str = "2023",
        table_catalog: Optional[dict[str, set[str]]] = None,
        contracts: Optional[dict[str, Any]] = None,
        business_rules: Optional[list[Any]] = None,
    ) -> dict[str, Any]:
        """Run all 20 validation stages across every object in topological order with parsed schema propagation."""
        by_name = {a.object_name.upper(): a for a in artifacts}
        obj_map = {o.object_name.upper(): o for o in arch_plan.objects} if arch_plan else {}
        contract_map = {str(k).upper(): v for k, v in (contracts or {}).items()}
        tbl_type_map = {t.upper(): {c.upper(): "UNKNOWN" for c in cols} for t, cols in (table_catalog or {}).items()}
        parsed_schemas: dict[str, Any] = {}
        dcl_targets: set[str] = set()
        for a in artifacts:
            if a.cds_layer.upper() == "DCL":
                ds = DDLParser.extract_output_schema(a.ddl_source, cds_name_hint=a.object_name, cds_layer="DCL")
                if ds.dcl_grant_target and not ds.dcl_incomplete_inheritance and (ds.dcl_pfcg_object or ds.dcl_inheriting_from):
                    dcl_targets.add(ds.dcl_grant_target.upper())

        per_object: dict[str, Any] = {}
        all_issues: list[dict[str, Any]] = []
        blocking_errors: list[str] = []
        warnings: list[str] = []

        for art in artifacts:
            au = art.object_name.upper()
            rep = self.validate_artifact_20_stages(
                art,
                planned_obj=obj_map.get(au),
                arch_plan=arch_plan,
                release=release,
                available_artifacts=by_name,
                table_catalog=table_catalog,
                contract=contract_map.get(au),
                upstream_schemas=parsed_schemas,
                available_dcl_targets=dcl_targets,
            )
            parsed_schemas[au] = DDLParser.extract_output_schema(
                art.ddl_source,
                cds_name_hint=art.object_name,
                cds_layer=art.cds_layer,
                upstream_schemas=parsed_schemas,
                table_catalog=tbl_type_map,
            )
            per_object[art.object_name] = rep.model_dump()
            for iss in rep.issues:
                all_issues.append(iss.model_dump())
                prefix = f"[{iss.object_name} S{iss.stage_number}:{iss.rule_id}]"
                if iss.blocking and iss.severity == "ERROR":
                    blocking_errors.append(f"{prefix} {iss.description}")
                elif iss.severity == "WARNING":
                    warnings.append(f"{prefix} {iss.description}")

        rule_cov: Optional[dict[str, Any]] = None
        if business_rules:
            from app.analysis.business_rules import BusinessRuleExtractor
            from app.models.contracts import RuleImplementationSpec

            rule_objs = [
                RuleImplementationSpec.model_validate(r) if isinstance(r, dict) else r
                for r in business_rules
            ]
            rule_cov = BusinessRuleExtractor.evaluate_rule_coverage(rule_objs, parsed_schemas)
            for mr in rule_cov.get("missing_rules", []):
                msg = f"[{mr.get('applicable_cds_layer', 'PACKAGE')} S19:BUS_RULE_NOT_IMPLEMENTED] {mr.get('business_meaning')} ({mr.get('evidence')})"
                blocking_errors.append(msg)
                all_issues.append(
                    {
                        "stage_number": 19,
                        "stage_name": "Business requirement coverage validation",
                        "rule_id": "BUS_RULE_NOT_IMPLEMENTED",
                        "severity": "ERROR",
                        "object_name": mr.get("rule_id", "PACKAGE"),
                        "description": msg,
                        "blocking": True,
                    }
                )

        # Package-level naming collision check (Section 10)
        seen_names_ci: dict[str, str] = {}
        for art in artifacts:
            al = art.object_name.lower()
            if al in seen_names_ci:
                msg = f"[{art.object_name} S17:NAMING_COLLISION] Duplicate object name '{art.object_name}'."
                blocking_errors.append(msg)
            seen_names_ci[al] = art.object_name

        return {
            "passed": len(blocking_errors) == 0,
            "verification_label": "OFFLINE_VALIDATED",
            "stages_executed": 20,
            "errors": blocking_errors,
            "warnings": warnings,
            "issues": all_issues,
            "per_object": per_object,
            "parsed_output_schemas": {k: v.model_dump() for k, v in parsed_schemas.items()},
            "business_rule_coverage": rule_cov,
        }
