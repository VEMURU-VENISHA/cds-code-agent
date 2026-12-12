"""Knowledge-driven Basic and Consumption CDS View Entity renderers."""

import hashlib

from app.models.cds import CDSViewMetadata
from app.models.planning import CubeGenerationPlan, GeneratedCubeArtifact


class BasicCDSRenderer:
    """Generates a @VDM.viewType: #BASIC CDS View Entity from selected SAP source metadata."""

    @staticmethod
    def render(plan: CubeGenerationPlan, source_view: CDSViewMetadata) -> GeneratedCubeArtifact:
        basic_name = f"ZI_{plan.source_view.lstrip('I_').lstrip('P_').upper()[:20]}_B"
        lines: list[str] = [
            "@AbapCatalog.viewEnhancementCategory: [#NONE]",
            "@AccessControl.authorizationCheck: #CHECK",
            f"@EndUserText.label: 'Basic View for {plan.cube_name}'",
            "@VDM.viewType: #BASIC",
            f"define view entity {basic_name}",
            f"  as select from {source_view.cds_name}",
            "{",
        ]

        elements: list[str] = []
        lineage: list[dict[str, str]] = []
        seen_aliases: set[str] = set()
        for k in plan.keys:
            if k.target_alias.lower() not in seen_aliases:
                seen_aliases.add(k.target_alias.lower())
                elements.append(f"  key {k.source_field} as {k.target_alias}")
                lineage.append({"layer": "BASIC", "source": k.source_field, "target": k.target_alias, "role": "KEY"})
        for d in plan.dimensions:
            if d.target_alias.lower() not in seen_aliases:
                seen_aliases.add(d.target_alias.lower())
                elements.append(f"      {d.source_field} as {d.target_alias}")
                lineage.append({"layer": "BASIC", "source": d.source_field, "target": d.target_alias, "role": "DIMENSION"})
        for c in getattr(plan, "currency_references", []) or []:
            if c.target_alias.lower() not in seen_aliases:
                seen_aliases.add(c.target_alias.lower())
                elements.append(f"      @Semantics.currencyCode: true\n      {c.source_field} as {c.target_alias}")
                lineage.append({"layer": "BASIC", "source": c.source_field, "target": c.target_alias, "role": "CURRENCY_CODE"})
        for u in getattr(plan, "quantity_references", []) or []:
            if u.target_alias.lower() not in seen_aliases:
                seen_aliases.add(u.target_alias.lower())
                elements.append(f"      @Semantics.unitOfMeasure: true\n      {u.source_field} as {u.target_alias}")
                lineage.append({"layer": "BASIC", "source": u.source_field, "target": u.target_alias, "role": "UNIT_OF_MEASURE"})
        for m in plan.measures:
            if m.target_alias.lower() not in seen_aliases:
                seen_aliases.add(m.target_alias.lower())
                ann_lines: list[str] = []
                if m.currency_reference:
                    ann_lines.append(f"      @Semantics.amount.currencyCode: '{m.currency_reference}'")
                elif m.unit_reference:
                    ann_lines.append(f"      @Semantics.quantity.unitOfMeasure: '{m.unit_reference}'")
                ann_lines.append(f"      {m.source_field} as {m.target_alias}")
                elements.append("\n".join(ann_lines))
                lineage.append({"layer": "BASIC", "source": m.source_field, "target": m.target_alias, "role": "MEASURE"})

        if elements:
            lines.append(",\n".join(elements))
        lines.append("}")
        ddl = "\n".join(lines) + "\n"
        return GeneratedCubeArtifact(
            plan_id=plan.plan_id,
            cube_name=basic_name,
            template_used="basic_view_entity",
            ddl_code=ddl,
            source_hash=hashlib.sha256(ddl.encode("utf-8")).hexdigest(),
            explanation=f"Generated Basic CDS View Entity '{basic_name}' on source '{source_view.cds_name}'.",
            field_lineage=lineage,
            dependencies=[source_view.cds_name],
        )


class ConsumptionCDSRenderer:
    """Generates a @VDM.viewType: #CONSUMPTION Analytical Projection Query on top of the Cube."""

    @staticmethod
    def render(plan: CubeGenerationPlan, release: str = "2023") -> GeneratedCubeArtifact:
        cons_name = f"ZC_{plan.cube_name.lstrip('ZI_').lstrip('Z_')[:22]}"
        if not cons_name.endswith("_Q"):
            cons_name = f"{cons_name[:28]}_Q"

        lines: list[str] = [
            "@AccessControl.authorizationCheck: #CHECK",
            f"@EndUserText.label: 'Analytical Query for {plan.cube_name}'",
            "@VDM.viewType: #CONSUMPTION",
            "@Analytics.query: true",
            f"define transient view entity {cons_name}",
            "  provider contract analytical_query",
            f"  as projection on {plan.cube_name}",
            "{",
        ]

        elements: list[str] = []
        lineage: list[dict[str, str]] = []
        for d in plan.dimensions:
            elements.append(f"  @AnalyticsDetails.query.axis: #ROWS\n  {d.target_alias}")
            lineage.append({"layer": "CONSUMPTION", "source": d.target_alias, "target": d.target_alias, "role": "DIMENSION"})
        for m in plan.measures:
            elements.append(f"  @AnalyticsDetails.query.axis: #COLUMNS\n  {m.target_alias}")
            lineage.append({"layer": "CONSUMPTION", "source": m.target_alias, "target": m.target_alias, "role": "MEASURE"})

        for spec in getattr(plan, "deferred_kpi_specs", []) or []:
            kpi_name = spec.get("kpi_name", "")
            if not kpi_name:
                continue
            elements.append(
                f"  @AnalyticsDetails.query.axis: #COLUMNS\n"
                f"  // Deferred KPI ({spec.get('operation', 'FORMULA')}) for release {release}\n"
                f"  1 as {kpi_name}"
            )
            lineage.append({"layer": "CONSUMPTION", "source": plan.cube_name, "target": kpi_name, "role": "DEFERRED_KPI"})

        if elements:
            lines.append(",\n".join(elements))
        lines.append("}")
        ddl = "\n".join(lines) + "\n"
        return GeneratedCubeArtifact(
            plan_id=plan.plan_id,
            cube_name=cons_name,
            template_used="analytical_projection_query",
            ddl_code=ddl,
            source_hash=hashlib.sha256(ddl.encode("utf-8")).hexdigest(),
            explanation=(
                f"Generated Consumption Analytical Projection '{cons_name}' on Cube '{plan.cube_name}' "
                f"with {len(getattr(plan, 'deferred_kpi_specs', []) or [])} deferred KPI(s)."
            ),
            field_lineage=lineage,
            dependencies=[plan.cube_name],
        )
