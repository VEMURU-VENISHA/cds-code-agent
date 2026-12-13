"""Cross-layer validation across Basic, Text, Dimension, Composite, Cube, Consumption, and DCL artifacts."""

from __future__ import annotations

import re
from typing import Any

from app.extraction.ddl_parser import DDLParser
from app.knowledge.parameters_registry import ParameterDependencyPlanner
from app.models.planning import (
    CubeGenerationPlan,
    GeneratedCubeArtifact,
    GeneratedObjectArtifact,
    MultiLayerArchitecturePlan,
)


class CrossLayerValidator:
    """Validates dependency order, parameter forwarding, KPI coverage, and forbidden expressions across CDS layers."""

    @staticmethod
    def validate(
        basic_artifact: GeneratedCubeArtifact,
        cube_artifact: GeneratedCubeArtifact,
        consumption_artifact: GeneratedCubeArtifact,
        plan: CubeGenerationPlan,
    ) -> dict[str, Any]:
        errors: list[str] = []
        warnings: list[str] = []

        if "@VDM.viewType: #BASIC" not in basic_artifact.ddl_code:
            errors.append("Basic CDS artifact is missing @VDM.viewType: #BASIC.")

        for layer_name, ddl in (
            ("Basic", basic_artifact.ddl_code),
            ("Cube", cube_artifact.ddl_code),
            ("Consumption", consumption_artifact.ddl_code),
        ):
            if re.search(r"^\s*@[^\n]+,\s*$", ddl, re.MULTILINE):
                errors.append(f"{layer_name} CDS contains an invalid trailing comma after an annotation.")

        for ref in re.findall(r"@Semantics\.(?:amount\.currencyCode|quantity\.unitOfMeasure)\s*:\s*'([^']+)'", basic_artifact.ddl_code):
            if not re.search(rf"\bas\s+{re.escape(ref)}\b", basic_artifact.ddl_code):
                errors.append(f"Basic CDS references '{ref}' in @Semantics annotation, but '{ref}' is not projected.")

        if f"as select from {basic_artifact.cube_name}" not in cube_artifact.ddl_code:
            errors.append(
                f"Cube CDS '{cube_artifact.cube_name}' must select from generated Basic '{basic_artifact.cube_name}'."
            )

        if f"as projection on {cube_artifact.cube_name}" not in consumption_artifact.ddl_code:
            errors.append(f"Consumption CDS does not project on Cube '{cube_artifact.cube_name}'.")

        if "NDIV0(" in basic_artifact.ddl_code.upper() or "NDIV0(" in cube_artifact.ddl_code.upper():
            errors.append("NDIV0 is forbidden in Basic/Cube ABAP CDS select lists.")

        if re.search(r"\b1\s+as\s+[A-Za-z0-9_]+\b", re.sub(r"cast\s*\([^)]*\)", "", consumption_artifact.ddl_code, flags=re.IGNORECASE), re.IGNORECASE):
            errors.append("Consumption CDS contains forbidden placeholder expression '1 as <KPI>'.")

        for spec in getattr(plan, "deferred_kpi_specs", []) or []:
            kpi = spec.get("kpi_name", "")
            if kpi and kpi not in consumption_artifact.ddl_code:
                errors.append(f"Deferred KPI '{kpi}' is missing from Consumption CDS.")

        return {
            "passed": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "activation_order": [
                basic_artifact.cube_name,
                cube_artifact.cube_name,
                consumption_artifact.cube_name,
            ],
        }

    @staticmethod
    def validate_multi_object(
        artifacts: list[GeneratedObjectArtifact],
        arch_plan: MultiLayerArchitecturePlan,
    ) -> dict[str, Any]:
        """Full cross-layer verification across dynamically planned multi-object CDS/DCL artifacts."""
        errors: list[str] = []
        warnings: list[str] = []
        by_name = {a.object_name.upper(): a for a in artifacts}
        parsed_by_obj: dict[str, Any] = {}
        parsed_fields_by_obj: dict[str, set[str]] = {}
        parsed_params_by_obj: dict[str, set[str]] = {}
        field_lineage: list[dict[str, Any]] = []
        kpi_lineage: list[dict[str, Any]] = []

        # Pre-parse all artifacts first so topological order references always resolve cleanly
        for art in artifacts:
            name = art.object_name.upper()
            if art.cds_layer.upper() != "DCL":
                parsed = DDLParser.parse(art.ddl_source, cds_name_hint=art.object_name)
                parsed_by_obj[name] = parsed
                parsed_fields_by_obj[name] = {f.projected_alias.lower() for f in parsed.fields}
                parsed_params_by_obj[name] = {p.name.lower() for p in parsed.parameters}

        for art in artifacts:
            name = art.object_name.upper()
            layer = art.cds_layer.upper()
            ddl = art.ddl_source

            if re.search(r"\{\{|\}\}|<[A-Za-z0-9_ ]+>", ddl):
                errors.append(f"{name}: Unresolved placeholder detected in generated code.")
            if re.search(r"^\s*@[^\n]+,\s*$", ddl, re.MULTILINE):
                errors.append(f"{name}: Invalid trailing comma after annotation.")

            if layer == "DCL":
                m = re.search(r"grant\s+select\s+on\s+([A-Za-z0-9_]+)", ddl, re.IGNORECASE)
                if not m:
                    errors.append(f"DCL '{name}' is missing 'grant select on <object>'.")
                elif m.group(1).upper() not in by_name:
                    warnings.append(f"DCL '{name}' targets '{m.group(1)}' which is outside generated bundle.")
                continue

            if layer in ("BASIC", "COMPOSITE", "HELPER", "UNION", "SNAPSHOT", "PRE_AGGREGATION", "CUBE"):
                if "NDIV0(" in ddl.upper():
                    errors.append(f"{name} ({layer}): NDIV0 is forbidden in {layer} ABAP CDS select lists.")

            if layer == "CONSUMPTION":
                is_transient_q = "define transient view entity" in ddl.lower() or "provider contract analytical_query" in ddl.lower()
                if is_transient_q:
                    if re.search(r"(?i)@Analytics\.query\s*:\s*true", ddl):
                        errors.append(f"Consumption query '{name}' mixes legacy '@Analytics.query: true' into transient analytical projection view.")
                    if re.search(r"(?i)@AnalyticsDetails\.query\.formula", ddl):
                        errors.append(f"Consumption query '{name}' mixes classic '@AnalyticsDetails.query.formula' into modern transient analytical projection view; use @Aggregation.default: #FORMULA + ratio_of/inline expression.")
                    if "@AccessControl.authorizationCheck: #NOT_ALLOWED" not in ddl:
                        errors.append(f"Consumption query '{name}' must declare '@AccessControl.authorizationCheck: #NOT_ALLOWED' on transient analytical query.")
                else:
                    if "@Analytics.query: true" not in ddl:
                        errors.append(f"Classic consumption query '{name}' is missing @Analytics.query: true.")
                    if arch_plan.selected_release == "2025":
                        warnings.append(f"Classic consumption query '{name}' is deprecated on S/4HANA 2025; prefer transient analytical projection view.")
                # Reject dummy constants: in modern transient query only allow cast(1 as abap.int4) paired with #COUNT_DISTINCT/#COUNT exceptionAggregationSteps
                for m_stub in re.finditer(r"(?i)(?:cast\s*\(\s*[01]\s+as\s+[^)]+\)|\b[01]\b)\s+as\s+([A-Za-z0-9_]+)", ddl):
                    win = ddl[max(0, m_stub.start() - 320):m_stub.start()]
                    if is_transient_q:
                        allowed_exc = "@AnalyticsDetails.exceptionAggregationSteps" in win and "@Aggregation.default: #FORMULA" in win
                        if not allowed_exc:
                            errors.append(f"Modern analytical query '{name}' contains constant placeholder '{m_stub.group(0)}' instead of inline @Aggregation.default: #FORMULA expression.")
                    else:
                        allowed_classic = (
                            ("@AnalyticsDetails.query.formula" in win and ("@Aggregation.default: #FORMULA" in win or "@DefaultAggregation: #FORMULA" in win))
                            or "@AnalyticsDetails.exceptionAggregationSteps" in win
                        )
                        if not allowed_classic:
                            errors.append(f"Classic consumption query '{name}' contains forbidden placeholder '{m_stub.group(0)}'.")

            parsed = parsed_by_obj[name]
            ps = (parsed.primary_source or "").upper()
            alias_to_entity: dict[str, str] = {"SOURCE": ps}
            for j in parsed.joins:
                if j.alias:
                    alias_to_entity[j.alias.upper()] = j.target_entity.upper()
            upstream_union: set[str] = set(parsed_fields_by_obj.get(ps, set()))
            for tgt_ent in alias_to_entity.values():
                upstream_union.update(parsed_fields_by_obj.get(tgt_ent, set()))

            for pf in parsed.fields:
                src_expr = (pf.source_expression or "").strip()
                simple_ref = ""
                qualified_fields = upstream_union
                m_simple = re.match(r"^(?:([A-Za-z0-9_]+)\.)?([A-Za-z0-9_]+)$", src_expr)
                if m_simple and (upstream_union or ps in by_name):
                    qual = (m_simple.group(1) or "").upper()
                    simple_ref = m_simple.group(2)
                    if qual and qual in alias_to_entity and alias_to_entity[qual] in by_name:
                        qualified_fields = parsed_fields_by_obj.get(alias_to_entity[qual], set())
                    if qualified_fields and simple_ref.lower() not in qualified_fields and simple_ref.lower() not in {"1", "0"}:
                        errors.append(
                            f"{name}: Projected field '{pf.projected_alias}' references '{src_expr}', which is not exposed by upstream '{alias_to_entity.get(qual, ps)}'."
                        )
                field_lineage.append(
                    {
                        "object_name": art.object_name,
                        "layer": layer,
                        "source_object": parsed.primary_source or (art.source_objects[0] if art.source_objects else ""),
                        "source_expression": src_expr or pf.projected_alias,
                        "target_alias": pf.projected_alias,
                        "currency_reference": pf.currency_reference,
                        "quantity_unit_reference": pf.quantity_unit_reference,
                        "verified_in_upstream": (not qualified_fields or not simple_ref or simple_ref.lower() in qualified_fields),
                    }
                )

            if ps in by_name:
                src_params = parsed_params_by_obj.get(ps, set())
                own_params = parsed_params_by_obj.get(name, set())
                for sp in src_params:
                    if sp not in own_params and sp not in ddl.lower():
                        errors.append(
                            f"{name}: Upstream source '{ps}' declares parameter '{sp}', which '{name}' does not forward or bind."
                        )

        # Verify parameter propagation from plan
        prop_errors = ParameterDependencyPlanner.validate_propagation(
            [o.model_dump() for o in arch_plan.objects]
        )
        errors.extend(prop_errors)

        # Verify all planned KPIs exist in Consumption artifacts and construct KPI Lineage Graph
        cons_arts = [a for a in artifacts if a.cds_layer.upper() == "CONSUMPTION"]
        cons_ddls = "\n".join(a.ddl_source for a in cons_arts)
        if arch_plan.primary_cube_plan:
            for spec in arch_plan.primary_cube_plan.deferred_kpi_specs:
                kpi = str(spec.get("kpi_name") or "").strip()
                present = bool(kpi and kpi in cons_ddls)
                if kpi and not present:
                    errors.append(f"Approved KPI '{kpi}' is missing from Consumption query DDL.")
                kpi_lineage.append(
                    {
                        "kpi_name": kpi,
                        "business_formula": spec.get("business_formula") or spec.get("operation", ""),
                        "target_layer": "CONSUMPTION",
                        "target_objects": [a.object_name for a in cons_arts if kpi and kpi in a.ddl_source],
                        "covered": present,
                    }
                )

        return {
            "passed": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "activation_order": arch_plan.topological_order or [a.object_name for a in artifacts],
            "field_lineage": field_lineage,
            "kpi_lineage": kpi_lineage,
        }
