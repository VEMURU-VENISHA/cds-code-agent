"""Deterministic Jinja2 ABAP CDS Cube template renderer."""

import hashlib
import re
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.models.planning import CubeGenerationPlan, GeneratedCubeArtifact, PlannedAnnotation


class CubeTemplateRenderer:
    """Renders a validated CubeGenerationPlan into deterministic ABAP CDS DDL."""

    def __init__(self, templates_dir: Path | None = None) -> None:
        base_dir = templates_dir or Path(__file__).resolve().parent.parent / "templates" / "cube"
        self.env = Environment(
            loader=FileSystemLoader(str(base_dir)),
            undefined=StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
        )

    @staticmethod
    def format_annotation(ann: PlannedAnnotation) -> str:
        val = ann.value
        if isinstance(val, bool):
            formatted = "true" if val else "false"
        elif isinstance(val, list):
            formatted = "[" + ", ".join(str(x) for x in val) + "]"
        elif isinstance(val, dict):
            pairs = ", ".join(f"{k}: {v}" for k, v in val.items())
            formatted = "{ " + pairs + " }"
        elif isinstance(val, str) and (val.startswith("#") or val.startswith("'")):
            formatted = val
        elif isinstance(val, str):
            escaped = val.replace("'", "''")
            formatted = f"'{escaped}'"
        else:
            formatted = str(val)
        return f"@{ann.name}: {formatted}"

    @staticmethod
    def _qualify_expression(expr: str, source_alias: str = "Source") -> str:
        """Leave expressions clean; qualify simple identifiers if unambiguous."""
        return expr

    def render(self, plan: CubeGenerationPlan) -> GeneratedCubeArtifact:
        """Render the Cube DDL from CubeGenerationPlan with zero unresolved placeholders."""
        if plan.unresolved_requirements:
            raise ValueError(
                f"Cannot render Cube DDL with unresolved requirements: {', '.join(plan.unresolved_requirements)}"
            )

        header_lines = [self.format_annotation(a) for a in plan.header_annotations]

        param_items: list[dict[str, str]] = []
        for p in plan.parameters:
            param_items.append({"declaration": f"{p.name} : {p.data_type}"})

        source_param_bindings = [
            f"{src_p} : {mapped}" for src_p, mapped in plan.parameter_mappings.items()
        ]

        elements: list[dict[str, Any]] = []
        lineage: list[dict[str, str]] = []
        seen_aliases: set[str] = set()

        def add_element(anns: list[PlannedAnnotation], line: str, src: str, alias: str, role: str) -> None:
            key_low = alias.lower()
            if key_low in seen_aliases:
                return
            seen_aliases.add(key_low)
            elements.append(
                {
                    "annotations": [self.format_annotation(a) for a in anns],
                    "line": line,
                }
            )
            lineage.append({"target_field": alias, "source": src, "role": role})

        # 1. Keys
        for k in plan.keys:
            prefix = k.source_alias or "Source"
            line = f"key {prefix}.{k.source_field} as {k.target_alias}"
            add_element(k.annotations, line, f"{plan.source_view}.{k.source_field}", k.target_alias, "KEY")

        # 2. Dimensions
        for d in plan.dimensions:
            if d.source_field.startswith("$parameters."):
                line = f"{d.source_field} as {d.target_alias}"
                src_desc = d.source_field
            elif d.source_alias and d.source_alias.startswith("_"):
                line = f"Source.{d.source_alias}.{d.source_field} as {d.target_alias}"
                src_desc = f"{plan.source_view}.{d.source_alias}.{d.source_field}"
            else:
                prefix = d.source_alias or "Source"
                line = f"{prefix}.{d.source_field} as {d.target_alias}"
                src_desc = f"{plan.source_view}.{d.source_field}"
            add_element(d.annotations, line, src_desc, d.target_alias, "DIMENSION")

        # 3. Currency & Unit references
        for c in plan.currency_references:
            if c.source_field.startswith("$parameters."):
                line = f"{c.source_field} as {c.target_alias}"
                src_desc = c.source_field
            else:
                line = f"Source.{c.source_field} as {c.target_alias}"
                src_desc = f"{plan.source_view}.{c.source_field}"
            add_element(c.annotations, line, src_desc, c.target_alias, "CURRENCY_CODE")

        for u in plan.quantity_references:
            line = f"Source.{u.source_field} as {u.target_alias}"
            add_element(u.annotations, line, f"{plan.source_view}.{u.source_field}", u.target_alias, "UNIT_OF_MEASURE")

        # 4. Measures
        for m in plan.measures:
            if m.expression:
                # Prefix field references inside expression with Source. where bare
                expr = m.expression
                line = f"{expr} as {m.target_alias}"
                src_desc = expr
            else:
                prefix = m.source_alias or "Source"
                line = f"{prefix}.{m.source_field} as {m.target_alias}"
                src_desc = f"{plan.source_view}.{m.source_field}"
            add_element(m.annotations, line, src_desc, m.target_alias, "MEASURE")

        # 5. Verified Calculated Measures
        for calc in plan.calculations:
            line = f"{calc.expression} as {calc.target_alias}"
            add_element(calc.annotations, line, calc.expression or "", calc.target_alias, "CALCULATED_MEASURE")

        # 6. Exposed Associations
        assoc_items = []
        for a in plan.associations:
            on_cond = a.on_condition
            # Normalize $projection if already valid or keep exact condition
            assoc_items.append(
                {
                    "name": a.name,
                    "target_entity": a.target_entity,
                    "cardinality": a.cardinality if a.cardinality != "UNKNOWN" else "0..1",
                    "on_condition": on_cond,
                }
            )
            if a.expose:
                add_element([], a.name, f"{a.target_entity}", a.name, "ASSOCIATION")

        template = self.env.get_template("cube_view.cds.j2")
        ddl_code = template.render(
            header_annotations=header_lines,
            cube_name=plan.cube_name,
            parameters=param_items,
            source_view=plan.source_view,
            source_param_bindings=source_param_bindings,
            joins=[j.model_dump() for j in plan.joins],
            associations=assoc_items,
            elements=elements,
            conditions=plan.conditions,
        ).strip() + "\n"

        # Safety check against unresolved placeholders
        if re.search(r"<[A-Za-z0-9_]+>|\{\{|\}\}", ddl_code):
            raise ValueError("Rendered DDL contains unresolved template placeholders.")

        source_hash = hashlib.sha256(ddl_code.encode("utf-8")).hexdigest()
        explanation = (
            f"Generated {plan.template_name} Cube '{plan.cube_name}' on source '{plan.source_view}' "
            f"at grain '{plan.grain}' with {len(plan.keys)} key(s), {len(plan.dimensions)} dimension(s), "
            f"{len(plan.measures)} base measure(s), and {len(plan.calculations)} calculated measure(s)."
        )
        if getattr(plan, "canonical_knowledge_ids", None):
            explanation += f" Knowledge IDs: {', '.join(plan.canonical_knowledge_ids)}."
        if getattr(plan, "deferred_consumption_kpis", None):
            explanation += f" Deferred to Consumption: {', '.join(plan.deferred_consumption_kpis)}."

        return GeneratedCubeArtifact(
            plan_id=plan.plan_id,
            cube_name=plan.cube_name,
            template_used=plan.template_name,
            ddl_code=ddl_code,
            source_hash=source_hash,
            explanation=explanation,
            field_lineage=lineage,
            dependencies=plan.dependencies,
        )
