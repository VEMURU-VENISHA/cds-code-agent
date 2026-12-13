"""Knowledge-driven deterministic renderers across all CDS & DCL layers (Phase 1, 13, 18)."""

from __future__ import annotations

import hashlib
from typing import Any, Optional

from app.knowledge.annotations_registry import resolve_aggregation_annotation_name
from app.knowledge.formulas_registry import FormulaCompiler
from app.models.cds import CDSViewMetadata
from app.models.common import AggregationBehavior, CDSEntityType
from app.models.planning import (
    CubeGenerationPlan,
    GeneratedCubeArtifact,
    GeneratedObjectArtifact,
    PlannedObjectSpec,
)


def _format_param_list(parameters: list[Any]) -> str:
    if not parameters:
        return ""
    decls = [f"    {p.name} : {p.data_type}" for p in parameters]
    return "  with parameters\n" + ",\n".join(decls) + "\n"


def _format_source_binding(source_name: str, forwarding: dict[str, str], alias: str = "Source") -> str:
    if forwarding:
        bindings = ", ".join(f"{k} : {v}" for k, v in forwarding.items())
        return f"  as select from {source_name}( {bindings} ) as {alias}"
    return f"  as select from {source_name} as {alias}"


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
        ]
        # Forward source parameters into Basic view if present
        if source_view.parameters:
            param_lines = [f"    {p.name} : {p.data_type}" for p in source_view.parameters]
            lines.append("  with parameters")
            lines.append(",\n".join(param_lines))
            bindings = ", ".join(f"{p.name} : $parameters.{p.name}" for p in source_view.parameters)
            lines.append(f"  as select from {source_view.cds_name}( {bindings} )")
        else:
            lines.append(f"  as select from {source_view.cds_name}")
        lines.append("{")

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
                elif m.quantity_reference:
                    ann_lines.append(f"      @Semantics.quantity.unitOfMeasure: '{m.quantity_reference}'")
                ann_lines.append(f"      {m.source_field} as {m.target_alias}")
                elements.append("\n".join(ann_lines))
                lineage.append({"layer": "BASIC", "source": m.source_field or m.target_alias, "target": m.target_alias, "role": "MEASURE"})

        if elements:
            lines.append(",\n".join(elements))
        lines.append("}")
        ddl = "\n".join(lines) + "\n"
        return GeneratedCubeArtifact(
            plan_id=plan.plan_id,
            cube_name=basic_name,
            template_used="BASIC_TRANSACTIONAL",
            ddl_code=ddl,
            source_hash=hashlib.sha256(ddl.encode("utf-8")).hexdigest(),
            explanation=f"Generated Basic CDS View Entity '{basic_name}' on source '{source_view.cds_name}'.",
            field_lineage=lineage,
            dependencies=[source_view.cds_name],
        )


class ConsumptionCDSRenderer:
    """Generates a @VDM.viewType: #CONSUMPTION Analytical Query (Modern Analytical Projection by default, Classic DDIC when specified)."""

    @staticmethod
    def _compile_kpi_element(
        spec: dict[str, Any],
        plan: CubeGenerationPlan,
        *,
        release: str = "2023",
        is_classic: bool = False,
        existing_distinct_aliases: Optional[list[str]] = None,
    ) -> tuple[str, list[str]]:
        kpi_name = str(spec.get("kpi_name") or "").strip()
        kl = kpi_name.lower()
        measures = [m.target_alias for m in plan.measures]
        calcs = [c.target_alias for c in plan.calculations]
        all_meas = measures + calcs
        meas_by_name = {m.target_alias.lower(): m for m in (plan.measures + plan.calculations)}
        has_disp_conv = any(
            "displaycurrency" in m.lower()
            or str(getattr(meas_by_name.get(m.lower()), "currency_reference", "") or "").lower() == "displaycurrency"
            for m in all_meas
        )
        disp_rev = [m for m in all_meas if "displaycurrency" in m.lower() and not any(bad in m.lower() for bad in ("profit", "margin", "cost", "currentyear", "previousyear"))]
        rev_candidates = disp_rev if (has_disp_conv and disp_rev) else [
            m for m in all_meas
            if ("net" in m.lower() or "revenue" in m.lower() or "amount" in m.lower() or "value" in m.lower())
            and not any(bad in m.lower() for bad in ("profit", "margin", "cost", "variance", "target", "currentyear", "previousyear"))
        ]
        rev_field = rev_candidates[0] if rev_candidates else (all_meas[0] if all_meas else "")
        gp_field = next((m for m in all_meas if "profit" in m.lower()), "")
        cost_field = next((m for m in all_meas if "cost" in m.lower()), "")
        qty_field = (
            next((m for m in all_meas if "valuatedstock" in m.lower() or "lbkum" in m.lower()), "")
            if "valuation" in kl
            else ""
        ) or next(
            (m for m in all_meas if "qty" in m.lower() or "quantity" in m.lower()),
            all_meas[-1] if len(all_meas) > 1 else rev_field,
        )
        curr_ref = (
            str(spec.get("currency_reference") or "").strip()
            or ("DisplayCurrency" if has_disp_conv else None)
            or (getattr(meas_by_name.get(rev_field.lower()), "currency_reference", None) if rev_field else None)
            or (plan.currency_references[0].target_alias if getattr(plan, "currency_references", None) else "")
        )
        key_field = plan.keys[0].target_alias if plan.keys else (plan.dimensions[0].target_alias if plan.dimensions else "")

        explicit_num = str(spec.get("numerator") or "").strip()
        explicit_den = str(spec.get("denominator") or "").strip()
        explicit_fid = str(spec.get("formula_id") or "").strip().upper()
        op_raw = str(spec.get("operation") or spec.get("business_formula") or "").strip()
        target_etype = "CLASSIC_ANALYTICAL_QUERY" if is_classic else "TRANSIENT_ANALYTICAL_QUERY"

        def _is_curr_field(fname: str) -> bool:
            m_obj = meas_by_name.get((fname or "").strip().lower())
            return bool(m_obj and (m_obj.data_type == "CURR" or m_obj.currency_reference))

        if "distinct" in kl or explicit_fid == "DISTINCT_COUNT" or ("count" in kl and "distinct" in op_raw.lower()):
            is_invoice = "invoice" in kl or "billingdoc" in kl or "document" in kl
            preferred_dim = (
                next((k.target_alias for k in (plan.keys + plan.dimensions) if "bill" in k.target_alias.lower() or "doc" in k.target_alias.lower() or "inv" in k.target_alias.lower()), "")
                if is_invoice
                else next((d.target_alias for d in (plan.keys + plan.dimensions) if "customer" in d.target_alias.lower()), "")
            )
            target_dim = explicit_den or (
                explicit_num if explicit_num and explicit_num.lower() in {d.target_alias.lower() for d in (plan.keys + plan.dimensions)} else ""
            ) or preferred_dim or key_field
            if not target_dim:
                raise ValueError(f"Cannot build distinct count '{kpi_name}': no dimension/key element in plan.")
            compiled = FormulaCompiler.compile(
                {
                    "formula_id": "DISTINCT_COUNT",
                    "alias": kpi_name,
                    "numerator": target_dim,
                    "operation": "DISTINCT_COUNT",
                    "calculation_phase": "POST_AGGREGATION",
                    "result_semantics": "COUNT",
                },
                release=release,
                target_layer="CONSUMPTION",
                entity_type=target_etype,
            )
            anns = "\n".join(f"  {a}" for a in compiled.get("annotations", []))
            return (
                f"  @AnalyticsDetails.query.axis: #COLUMNS\n{anns}\n  {compiled['expression']}",
                list(compiled.get("helper_elements", [])),
            )

        # Resolve semantic IR from explicit inputs or business KPI intent
        if explicit_num and explicit_den:
            is_pct = "pct" in kl or "percent" in kl or "margin" in kl or "attainment" in kl or "growth" in kl or explicit_fid in ("PERCENTAGE", "MARGIN_PCT", "FORMULA_PERCENTAGE", "FORMULA_GROSS_MARGIN_PCT", "FORMULA_YOY_GROWTH_PCT")
            op_comp = "PERCENTAGE" if is_pct else "SAFE_DIVIDE"
            is_aiv = "average" in kl and "invoice" in kl
            is_asp = ("selling" in kl and "price" in kl) or ("unit" in kl and "price" in kl) or ("price" in kl and not is_aiv)
            res_sem = "DIMENSIONLESS" if is_pct else ("QUANTITY" if is_asp else ("AMOUNT" if is_aiv else str(spec.get("result_semantics") or "DIMENSIONLESS")))
            num_expr = explicit_num
            den_expr = explicit_den
            # If dividing CURR - CURR cleanly in modern projection, wrap both CURR tokens
            if not is_classic and "-" in num_expr and "/" not in num_expr:
                parts = [p.strip() for p in num_expr.split("-", 1)]
                if len(parts) == 2 and all(_is_curr_field(p) for p in parts):
                    num_expr = f"curr_to_decfloat_amount( {parts[0]} ) - curr_to_decfloat_amount( {parts[1]} )"
            num_curr = _is_curr_field(num_expr)
            den_curr = _is_curr_field(den_expr)
        elif "margin" in kl and ("pct" in kl or "percentage" in kl) and rev_field:
            op_comp = "PERCENTAGE"
            res_sem = "DIMENSIONLESS"
            if gp_field:
                num_expr = gp_field
                num_curr = _is_curr_field(gp_field)
            elif cost_field:
                num_expr = (
                    f"curr_to_decfloat_amount( {rev_field} ) - curr_to_decfloat_amount( {cost_field} )"
                    if not is_classic and _is_curr_field(rev_field) and _is_curr_field(cost_field)
                    else f"( {rev_field} ) - ( {cost_field} )"
                )
                num_curr = False
            else:
                num_expr = rev_field
                num_curr = _is_curr_field(rev_field)
            den_expr = rev_field
            den_curr = _is_curr_field(rev_field)
        elif "average" in kl and "invoice" in kl and rev_field:
            op_comp = "SAFE_DIVIDE"
            res_sem = "AMOUNT"
            inv_cnt = next(
                (a for a in (existing_distinct_aliases or []) if any(tok in a.lower() for tok in ("invoice", "doc", "bill"))),
                "",
            ) or next(
                (m for m in all_meas if "invoice" in m.lower() and "count" in m.lower()),
                "DistinctBillingDocumentCount",
            )
            num_expr = rev_field
            den_expr = f"$projection.{inv_cnt}" if not is_classic else inv_cnt
            num_curr = _is_curr_field(rev_field)
            den_curr = False
        elif (("selling" in kl and "price" in kl) or ("average" in kl and qty_field)) and rev_field and qty_field:
            op_comp = "SAFE_DIVIDE"
            res_sem = "QUANTITY"
            num_expr = rev_field
            den_expr = qty_field
            num_curr = _is_curr_field(rev_field)
            den_curr = False
        elif ("yoy" in kl or "growth" in kl) and rev_field:
            op_comp = "PERCENTAGE"
            res_sem = "DIMENSIONLESS"
            curr_yr_f = next((m for m in all_meas if "currentyear" in m.lower()), rev_field)
            prev_yr_f = next((m for m in all_meas if "prev" in m.lower()), f"PreviousYear{rev_field}")
            if not is_classic and _is_curr_field(curr_yr_f) and _is_curr_field(prev_yr_f):
                num_expr = f"curr_to_decfloat_amount( {curr_yr_f} ) - curr_to_decfloat_amount( {prev_yr_f} )"
                num_curr = False
            else:
                num_expr = f"( {curr_yr_f} ) - ( {prev_yr_f} )"
                num_curr = False
            den_expr = prev_yr_f
            den_curr = _is_curr_field(prev_yr_f)
        elif ("attainment" in kl or "achievement" in kl or "variance" in kl) and rev_field:
            tgt_field = next((m for m in all_meas if "target" in m.lower()), "")
            if not tgt_field:
                raise ValueError(f"Cannot build target comparison KPI '{kpi_name}': no Target measure available in Cube.")
            is_pct = "pct" in kl or "percent" in kl or "attainment" in kl or "achievement" in kl
            op_comp = "PERCENTAGE" if is_pct else "VARIANCE"
            res_sem = "DIMENSIONLESS" if is_pct else "AMOUNT"
            if is_pct and "variance" in kl:
                num_expr = (
                    f"curr_to_decfloat_amount( {rev_field} ) - curr_to_decfloat_amount( {tgt_field} )"
                    if not is_classic and _is_curr_field(rev_field)
                    else f"( {rev_field} ) - ( {tgt_field} )"
                )
                num_curr = False
            else:
                num_expr = rev_field
                num_curr = _is_curr_field(rev_field)
            den_expr = tgt_field
            den_curr = _is_curr_field(tgt_field)
        elif ("profit" in kl or "margin" in kl) and cost_field and rev_field:
            op_comp = "SUBTRACT"
            res_sem = "AMOUNT"
            num_expr = rev_field
            den_expr = cost_field
            num_curr = _is_curr_field(rev_field)
            den_curr = _is_curr_field(cost_field)
        elif rev_field and qty_field and rev_field != qty_field:
            op_comp = "SAFE_DIVIDE"
            res_sem = "QUANTITY"
            num_expr = rev_field
            den_expr = qty_field
            num_curr = _is_curr_field(rev_field)
            den_curr = False
        else:
            raise ValueError(f"Cannot build analytical formula for '{kpi_name}': no verified measure/dimension operands in plan.")

        compiled = FormulaCompiler.compile(
            {
                "formula_id": explicit_fid or f"FORMULA_{op_comp}",
                "alias": kpi_name,
                "numerator": num_expr,
                "denominator": den_expr,
                "operation": op_comp,
                "calculation_phase": "POST_AGGREGATION",
                "result_semantics": res_sem,
                "currency_reference": curr_ref if res_sem == "AMOUNT" else "",
                "unit_reference": "CalcPriceUnit" if res_sem == "QUANTITY" else ("PercentUnit" if op_comp == "PERCENTAGE" else ""),
                "numerator_is_currency": num_curr,
                "denominator_is_currency": den_curr,
            },
            release=release,
            target_layer="CONSUMPTION",
            entity_type=target_etype,
        )
        if not compiled.get("compiled"):
            raise ValueError(f"Formula compilation blocked for '{kpi_name}': {compiled.get('errors')}")
        anns = "\n".join(f"  {a}" for a in compiled.get("annotations", []))
        return (
            f"  @AnalyticsDetails.query.axis: #COLUMNS\n{anns}\n  {compiled['expression']}",
            list(compiled.get("helper_elements", [])),
        )

    @classmethod
    def _build_kpi_element(cls, spec: dict[str, Any], plan: CubeGenerationPlan, release: str = "2023") -> str:
        block, _ = cls._compile_kpi_element(spec, plan, release=release, is_classic=False)
        return block

    @classmethod
    def _render_kpi_specs(
        cls,
        specs: list[dict[str, Any]],
        plan: CubeGenerationPlan,
        *,
        release: str,
        is_classic: bool,
        seen: set[str],
    ) -> tuple[list[str], list[str], list[str], list[str]]:
        """Compile all query KPI specs in dependency order, emitting DISTINCT_COUNT first and collecting helper unit elements."""
        def _sort_key(s: dict[str, Any]) -> int:
            nm = str(s.get("kpi_name") or "").lower()
            fid = str(s.get("formula_id") or "").upper()
            if "distinct" in nm or fid == "DISTINCT_COUNT":
                return 0
            if "profit" in nm and "pct" not in nm:
                return 1
            return 2

        sorted_specs = sorted(specs, key=_sort_key)
        # Ensure DistinctBillingDocumentCount exists if AverageInvoiceValue needs it
        has_aiv = any("average" in str(s.get("kpi_name") or "").lower() and "invoice" in str(s.get("kpi_name") or "").lower() for s in sorted_specs)
        has_inv_cnt = any("invoice" in str(s.get("kpi_name") or "").lower() and "count" in str(s.get("kpi_name") or "").lower() or "billingdocument" in str(s.get("kpi_name") or "").lower() for s in sorted_specs)
        if has_aiv and not has_inv_cnt and any("bill" in k.target_alias.lower() or "doc" in k.target_alias.lower() or "inv" in k.target_alias.lower() for k in plan.keys + plan.dimensions):
            doc_key = next(k.target_alias for k in plan.keys + plan.dimensions if "bill" in k.target_alias.lower() or "doc" in k.target_alias.lower() or "inv" in k.target_alias.lower())
            sorted_specs.insert(0, {"kpi_name": "DistinctBillingDocumentCount", "formula_id": "DISTINCT_COUNT", "numerator": doc_key, "denominator": doc_key})

        distinct_aliases = [
            str(s.get("kpi_name") or "").strip()
            for s in sorted_specs
            if "distinct" in str(s.get("kpi_name") or "").lower() or str(s.get("formula_id") or "").upper() == "DISTINCT_COUNT"
        ]
        helpers: list[str] = []
        kpi_elems: list[str] = []
        projected_names: list[str] = []
        formula_names: list[str] = []
        for s in sorted_specs:
            kname = str(s.get("kpi_name") or "").strip()
            if not kname or kname.lower() in seen:
                continue
            seen.add(kname.lower())
            elem_txt, req_helpers = cls._compile_kpi_element(
                s, plan, release=release, is_classic=is_classic, existing_distinct_aliases=distinct_aliases
            )
            for h in req_helpers:
                h_alias = h.split(" as ")[-1].split(":")[0].replace("virtual", "").strip().splitlines()[-1].strip().lower()
                if h_alias not in seen:
                    seen.add(h_alias)
                    helpers.append(h)
            kpi_elems.append(elem_txt)
            projected_names.append(kname)
            formula_names.append(kname)
        return helpers, kpi_elems, projected_names, formula_names

    @classmethod
    def render(cls, plan: CubeGenerationPlan, release: str = "2023") -> GeneratedCubeArtifact:
        cons_name = f"ZC_{plan.cube_name.lstrip('ZI_').lstrip('Z_')[:22]}"
        if not cons_name.endswith("_Q"):
            cons_name = f"{cons_name[:28]}_Q"

        lines: list[str] = [
            "@AccessControl.authorizationCheck: #NOT_ALLOWED",
            f"@EndUserText.label: 'Analytical Query for {plan.cube_name}'",
            "@VDM.viewType: #CONSUMPTION",
            "@ObjectModel.modelingPattern: #ANALYTICAL_QUERY",
            "@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]",
            f"define transient view entity {cons_name}",
            "  provider contract analytical_query",
        ]
        if plan.parameters:
            lines.append(_format_param_list(plan.parameters).rstrip("\n"))
            bindings = ", ".join(f"{p.name} : $parameters.{p.name}" for p in plan.parameters)
            lines.append(f"  as projection on {plan.cube_name}( {bindings} )")
        else:
            lines.append(f"  as projection on {plan.cube_name}")
        lines.append("{")

        elements: list[str] = []
        lineage: list[dict[str, str]] = []
        seen: set[str] = set()
        for k in plan.keys:
            if k.target_alias.lower() not in seen:
                seen.add(k.target_alias.lower())
                elements.append(f"  @AnalyticsDetails.query.axis: #ROWS\n  {k.target_alias}")
                lineage.append({"layer": "CONSUMPTION", "source": k.target_alias, "target": k.target_alias, "role": "KEY"})
        for d in plan.dimensions:
            if d.target_alias.lower() not in seen:
                seen.add(d.target_alias.lower())
                elements.append(f"  @AnalyticsDetails.query.axis: #ROWS\n  {d.target_alias}")
                lineage.append({"layer": "CONSUMPTION", "source": d.target_alias, "target": d.target_alias, "role": "DIMENSION"})
        for c in getattr(plan, "currency_references", []) or []:
            if c.target_alias.lower() not in seen:
                seen.add(c.target_alias.lower())
                elements.append(f"  {c.target_alias}")
        for u in getattr(plan, "quantity_references", []) or []:
            if u.target_alias.lower() not in seen:
                seen.add(u.target_alias.lower())
                elements.append(f"  {u.target_alias}")

        helpers, kpi_elems, kpi_names, _ = cls._render_kpi_specs(
            list(getattr(plan, "deferred_kpi_specs", []) or []),
            plan,
            release=release,
            is_classic=False,
            seen=seen,
        )
        elements.extend(helpers)
        for m in plan.measures + plan.calculations:
            if m.target_alias.lower() not in seen:
                seen.add(m.target_alias.lower())
                elements.append(f"  @AnalyticsDetails.query.axis: #COLUMNS\n  {m.target_alias}")
                lineage.append({"layer": "CONSUMPTION", "source": m.target_alias, "target": m.target_alias, "role": "MEASURE"})
        elements.extend(kpi_elems)
        for kname in kpi_names:
            lineage.append({"layer": "CONSUMPTION", "source": plan.cube_name, "target": kname, "role": "DEFERRED_KPI"})

        if elements:
            lines.append(",\n".join(elements))
        lines.append("}")
        ddl = "\n".join(lines) + "\n"
        return GeneratedCubeArtifact(
            plan_id=plan.plan_id,
            cube_name=cons_name,
            template_used="CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY",
            ddl_code=ddl,
            source_hash=hashlib.sha256(ddl.encode("utf-8")).hexdigest(),
            explanation=(
                f"Generated Consumption Analytical Projection '{cons_name}' on Cube '{plan.cube_name}' "
                f"with {len(kpi_names)} analytical query formula(s) for S/4HANA {release}."
            ),
            field_lineage=lineage,
            dependencies=[plan.cube_name],
        )


class MultiLayerDeterministicRenderer:
    """Deterministic fallback renderer supporting all 17 PlannedObjectSpec CDS & DCL types."""

    @classmethod
    def render_object(
        cls,
        obj: PlannedObjectSpec,
        *,
        release: str = "2023",
        dependency_artifacts: Optional[dict[str, GeneratedObjectArtifact]] = None,
    ) -> GeneratedObjectArtifact:
        layer = obj.cds_layer.upper()
        src = obj.source_objects[0] if obj.source_objects else "SOURCE_TABLE"
        agg_ann = resolve_aggregation_annotation_name(obj.entity_type, release)

        if layer == "DCL":
            target_cds = obj.authorization_policy.get("grant_select_on") or src
            pfcg_obj = str(obj.authorization_policy.get("pfcg_object") or "").strip()
            pfcg_field = str(obj.authorization_policy.get("pfcg_field") or "SalesOrganization").strip()
            auth_field = str(obj.authorization_policy.get("auth_field") or "VKORG").strip()
            inherit_ent = str(obj.authorization_policy.get("inherit_from_entity") or "").strip()
            if pfcg_obj:
                where_clause = f"    where ({pfcg_field}) = aspect pfcg_auth( {pfcg_obj}, {auth_field}, actvt = '03' );"
            elif inherit_ent:
                where_clause = f"    where inheriting conditions from entity {inherit_ent};"
            else:
                raise ValueError(
                    f"Cannot render DCL '{obj.object_name}': no approved PFCG mapping or explicit inherit_from_entity provided."
                )
            ddl = (
                f"@EndUserText.label: 'Access Control for {target_cds}'\n"
                "@MappingRole: true\n"
                f"define role {obj.object_name} {{\n"
                f"  grant select on {target_cds}\n"
                f"{where_clause}\n"
                "}\n"
            )
            return GeneratedObjectArtifact(
                object_name=obj.object_name,
                object_type=obj.object_type,
                cds_layer="DCL",
                ddl_source=ddl,
                source_hash=hashlib.sha256(ddl.encode("utf-8")).hexdigest(),
                source_objects=obj.source_objects,
                annotations_used=["@EndUserText.label", "@MappingRole"],
                template_ids_used=obj.template_candidates,
                dependencies=obj.dependencies,
                generation_engine="DETERMINISTIC",
            )

        if layer == "CONSUMPTION":
            is_classic = (
                obj.entity_type == CDSEntityType.DDIC_BASED_VIEW
                or "CONSUMPTION_CLASSIC_ANALYTICAL_QUERY" in obj.template_candidates
            )
            if is_classic:
                lines = [
                    f"@AbapCatalog.sqlViewName: '{obj.object_name[:16].upper()}'",
                    "@AccessControl.authorizationCheck: #CHECK",
                    f"@EndUserText.label: '{obj.business_purpose[:60] or obj.object_name}'",
                    "@VDM.viewType: #CONSUMPTION",
                    "@Analytics.query: true",
                    f"define view {obj.object_name}",
                ]
                anns_used = ["@AbapCatalog.sqlViewName", "@AccessControl.authorizationCheck", "@EndUserText.label", "@VDM.viewType", "@Analytics.query"]
            else:
                lines = [
                    "@AccessControl.authorizationCheck: #NOT_ALLOWED",
                    f"@EndUserText.label: '{obj.business_purpose[:60] or obj.object_name}'",
                    "@VDM.viewType: #CONSUMPTION",
                    "@ObjectModel.modelingPattern: #ANALYTICAL_QUERY",
                    "@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]",
                    f"define transient view entity {obj.object_name}",
                    "  provider contract analytical_query",
                ]
                anns_used = [
                    "@AccessControl.authorizationCheck",
                    "@EndUserText.label",
                    "@VDM.viewType",
                    "@ObjectModel.modelingPattern",
                    "@ObjectModel.supportedCapabilities",
                ]
            if obj.parameters:
                lines.append(_format_param_list(obj.parameters).rstrip("\n"))
            if obj.parameter_forwarding:
                fwd = ", ".join(f"{k} : {v}" for k, v in obj.parameter_forwarding.items())
                verb = "as select from" if is_classic else "as projection on"
                lines.append(f"  {verb} {src}( {fwd} )")
            else:
                verb = "as select from" if is_classic else "as projection on"
                lines.append(f"  {verb} {src}")
            lines.append("{")
            elems: list[str] = []
            seen: set[str] = set()
            projected: list[str] = []
            for k in obj.keys:
                if k.target_alias.lower() not in seen:
                    seen.add(k.target_alias.lower())
                    elems.append(f"  @AnalyticsDetails.query.axis: #ROWS\n  {k.target_alias}")
                    projected.append(k.target_alias)
            for d in obj.dimensions:
                if d.target_alias.lower() not in seen:
                    seen.add(d.target_alias.lower())
                    elems.append(f"  @AnalyticsDetails.query.axis: #ROWS\n  {d.target_alias}")
                    projected.append(d.target_alias)
            for c in obj.currency_references:
                if c.target_alias.lower() not in seen:
                    seen.add(c.target_alias.lower())
                    elems.append(f"  {c.target_alias}")
                    projected.append(c.target_alias)
            for u in obj.quantity_references:
                if u.target_alias.lower() not in seen:
                    seen.add(u.target_alias.lower())
                    elems.append(f"  {u.target_alias}")
                    projected.append(u.target_alias)

            dummy_cube = CubeGenerationPlan(
                plan_id="tmp",
                source_view=src,
                cube_name=src,
                business_requirement=obj.business_purpose,
                grain="Cube grain",
                keys=obj.keys,
                dimensions=obj.dimensions,
                currency_references=obj.currency_references,
                quantity_references=obj.quantity_references,
                measures=obj.measures,
                calculations=obj.calculations,
            )
            norm_specs = [
                {
                    "kpi_name": fspec.get("kpi_name") or fspec.get("alias") or "",
                    "operation": fspec.get("business_formula") or fspec.get("operation") or "",
                    "formula_id": fspec.get("formula_id") or "",
                    "numerator": fspec.get("numerator") or "",
                    "denominator": fspec.get("denominator") or "",
                    "currency_reference": fspec.get("currency_reference") or "",
                    "result_semantics": fspec.get("result_semantics") or "",
                }
                for fspec in obj.formulas
            ]
            helpers, kpi_elems, kpi_names, formulas_used = ConsumptionCDSRenderer._render_kpi_specs(
                norm_specs, dummy_cube, release=release, is_classic=is_classic, seen=seen
            )
            elems.extend(helpers)
            for m in obj.measures + obj.calculations:
                if m.target_alias.lower() not in seen:
                    seen.add(m.target_alias.lower())
                    if getattr(m, "aggregation_default", "") == "#NONE":
                        elems.append(f"  @Aggregation.default: #NONE\n  @AnalyticsDetails.query.axis: #COLUMNS\n  {m.target_alias}")
                    else:
                        elems.append(f"  @AnalyticsDetails.query.axis: #COLUMNS\n  {m.target_alias}")
                    projected.append(m.target_alias)
            elems.extend(kpi_elems)
            projected.extend(kpi_names)

            if elems:
                lines.append(",\n".join(elems))
            lines.append("}")
            ddl = "\n".join(lines) + "\n"
            return GeneratedObjectArtifact(
                object_name=obj.object_name,
                object_type=obj.object_type,
                cds_layer="CONSUMPTION",
                ddl_source=ddl,
                source_hash=hashlib.sha256(ddl.encode("utf-8")).hexdigest(),
                source_objects=obj.source_objects,
                projected_fields=projected,
                parameters=[p.name for p in obj.parameters],
                formulas=formulas_used,
                annotations_used=anns_used,
                template_ids_used=obj.template_candidates,
                dependencies=obj.dependencies,
                generation_engine="DETERMINISTIC",
            )

        # BASIC, TEXT, DIMENSION, COMPOSITE, HELPER, UNION, SNAPSHOT, PRE_AGGREGATION, CUBE
        headers: list[str] = [
            f"@EndUserText.label: '{(obj.business_purpose or obj.object_name)[:60]}'",
            f"@AccessControl.authorizationCheck: {obj.authorization_policy.get('check', '#CHECK')}",
        ]
        if layer == "TEXT":
            headers.extend(["@ObjectModel.dataCategory: #TEXT", "@VDM.viewType: #BASIC"])
            if obj.keys:
                headers.append(f"@ObjectModel.representativeKey: '{obj.keys[-1].target_alias}'")
        elif layer == "DIMENSION":
            rep_key = obj.keys[0].target_alias if obj.keys else (obj.dimensions[0].target_alias if obj.dimensions else "KeyField")
            headers.extend(["@Analytics.dataCategory: #DIMENSION", f"@ObjectModel.representativeKey: '{rep_key}'", "@VDM.viewType: #BASIC"])
        elif layer == "CUBE":
            headers.extend([
                "@VDM.viewType: #COMPOSITE",
                "@Analytics.dataCategory: #CUBE",
                "@Analytics.internalName: #LOCAL",
                "@Metadata.ignorePropagatedAnnotations: true",
                "@AbapCatalog.viewEnhancementCategory: [#NONE]",
            ])
        elif layer == "BASIC":
            headers.extend(["@AbapCatalog.viewEnhancementCategory: [#NONE]", "@VDM.viewType: #BASIC"])
        else:
            headers.extend(["@AbapCatalog.viewEnhancementCategory: [#NONE]", "@VDM.viewType: #COMPOSITE"])

        # Handle UNION ALL across multiple sources with per-branch schema alignment
        if (layer == "UNION" or "COMPOSITE_UNION" in obj.template_candidates) and len(obj.source_objects) >= 2:
            union_branches: list[str] = []
            projected = [f.target_alias for f in (obj.keys + obj.dimensions + obj.currency_references + obj.quantity_references + obj.measures)]
            dep_map = {k.upper(): v for k, v in (dependency_artifacts or {}).items()}
            branch_field_aliases: dict[str, tuple[str, ...]] = {
                "material": ("material", "matnr"),
                "valuationarea": ("valuationarea", "bwkey"),
                "plant": ("plant", "werks"),
                "storagelocation": ("storagelocation", "lgort"),
            }

            def _resolve_branch_col(src_ent: str, raw_sf: str, tgt_al: str) -> Optional[str]:
                dep_art = dep_map.get(src_ent.upper())
                if not dep_art or not dep_art.projected_fields:
                    return raw_sf
                pf_by_low = {pf.lower(): pf for pf in dep_art.projected_fields}
                for cand in (raw_sf, tgt_al):
                    if cand and cand.lower() in pf_by_low:
                        return pf_by_low[cand.lower()]
                for alt_cand in branch_field_aliases.get(tgt_al.lower(), ()):
                    if alt_cand in pf_by_low:
                        return pf_by_low[alt_cand]
                return None

            lookup_deps = [d for d in obj.dependencies if d.upper() not in {s.upper() for s in obj.source_objects} and d.upper() in dep_map]

            def _resolve_branch_lookup(src_ent: str, raw_sf: str, tgt_al: str, lkp_alias: str) -> tuple[Optional[str], Optional[str]]:
                """If tgt_al is missing from branch src_ent, try resolving it from a lookup dependency (e.g. ZI_T001W_B)."""
                branch_art = dep_map.get(src_ent.upper())
                if not branch_art or not branch_art.projected_fields:
                    return None, None
                b_low = {pf.lower(): pf for pf in branch_art.projected_fields}
                src_pfx = lkp_alias.replace("Lkp", "Source")
                for lkp_name in lookup_deps:
                    l_art = dep_map.get(lkp_name.upper())
                    if not l_art or not l_art.projected_fields:
                        continue
                    l_low = {pf.lower(): pf for pf in l_art.projected_fields}
                    tgt_col = l_low.get(tgt_al.lower()) or l_low.get(raw_sf.lower())
                    if not tgt_col:
                        for alt in branch_field_aliases.get(tgt_al.lower(), ()):
                            if alt in l_low:
                                tgt_col = l_low[alt]
                                break
                    if not tgt_col:
                        continue
                    # Find shared join column between branch source and lookup entity (direct or alias equivalent)
                    canon_groups = (
                        ("plant", "werks"),
                        ("valuationarea", "bwkey"),
                        ("material", "matnr"),
                        ("companycode", "bukrs"),
                    )
                    for col_l, b_col in b_low.items():
                        if col_l in ("mandt", "client", "waers", "meins"):
                            continue
                        if col_l in l_low:
                            join_sql = f"left outer join {l_art.object_name} as {lkp_alias}\n  on {src_pfx}.{b_col} = {lkp_alias}.{l_low[col_l]}"
                            return f"{lkp_alias}.{tgt_col}", join_sql
                        for grp in canon_groups:
                            if any(tok in col_l for tok in grp):
                                l_match = next((lv for lk, lv in l_low.items() if any(tok in lk for tok in grp)), None)
                                if l_match:
                                    join_sql = f"left outer join {l_art.object_name} as {lkp_alias}\n  on {src_pfx}.{b_col} = {lkp_alias}.{l_match}"
                                    return f"{lkp_alias}.{tgt_col}", join_sql
                return None, None

            for b_idx, branch_src in enumerate(obj.source_objects):
                lkp_alias = f"Lkp{b_idx + 1}"
                branch_joins: list[str] = []
                b_elems: list[str] = []
                src_pfx = f"Source{b_idx + 1}"
                for k in obj.keys:
                    col = _resolve_branch_col(branch_src, k.source_field, k.target_alias)
                    if col:
                        expr = f"{src_pfx}.{col}"
                    else:
                        lkp_expr, j_sql = _resolve_branch_lookup(branch_src, k.source_field, k.target_alias, lkp_alias)
                        if lkp_expr:
                            expr = lkp_expr
                            if j_sql and j_sql not in branch_joins:
                                branch_joins.append(j_sql)
                        else:
                            expr = "cast( '' as abap.char( 40 ) )"
                    b_elems.append(f"  key {expr} as {k.target_alias}")
                for d in obj.dimensions:
                    col = _resolve_branch_col(branch_src, d.source_field, d.target_alias)
                    if col:
                        expr = f"{src_pfx}.{col}"
                    else:
                        lkp_expr, j_sql = _resolve_branch_lookup(branch_src, d.source_field, d.target_alias, lkp_alias)
                        if lkp_expr:
                            expr = lkp_expr
                            if j_sql and j_sql not in branch_joins:
                                branch_joins.append(j_sql)
                        else:
                            expr = "cast( '00000000' as abap.dats )" if (d.data_type or "").upper() == "DATS" else "cast( '' as abap.char( 40 ) )"
                    b_elems.append(f"      {expr} as {d.target_alias}")
                for c in obj.currency_references:
                    col = _resolve_branch_col(branch_src, c.source_field, c.target_alias)
                    expr = f"{src_pfx}.{col}" if col else "cast( '' as abap.cuky )"
                    b_elems.append(f"      @Semantics.currencyCode: true\n      {expr} as {c.target_alias}")
                for u in obj.quantity_references:
                    col = _resolve_branch_col(branch_src, u.source_field, u.target_alias)
                    expr = f"{src_pfx}.{col}" if col else "cast( '' as abap.unit )"
                    b_elems.append(f"      @Semantics.unitOfMeasure: true\n      {expr} as {u.target_alias}")
                for m in obj.measures:
                    b_anns: list[str] = []
                    if m.currency_reference:
                        b_anns.append(f"      @Semantics.amount.currencyCode: '{m.currency_reference}'")
                    elif m.quantity_reference:
                        b_anns.append(f"      @Semantics.quantity.unitOfMeasure: '{m.quantity_reference}'")
                    col = _resolve_branch_col(branch_src, m.source_field, m.target_alias)
                    if col:
                        expr = f"{src_pfx}.{col}"
                    elif (m.data_type or "").upper() == "QUAN" or m.quantity_reference:
                        expr = "cast( 0 as abap.quan( 13, 3 ) )"
                    else:
                        expr = "cast( 0 as abap.curr( 15, 2 ) )"
                    b_anns.append(f"      {expr} as {m.target_alias}")
                    b_elems.append("\n".join(b_anns))
                branch_lines: list[str] = [f"select from {branch_src} as {src_pfx}"]
                for j_sql in branch_joins:
                    branch_lines.append(j_sql)
                branch_lines.append("{")
                branch_lines.append(",\n".join(b_elems))
                branch_lines.append("}")
                union_branches.append("\n".join(branch_lines))
            ddl_body = f"define view entity {obj.object_name}\n"
            if obj.parameters:
                ddl_body += _format_param_list(obj.parameters)
            ddl_body += "  as " + "\nunion all\n  ".join(union_branches) + "\n"
            ddl = "\n".join(headers) + "\n" + ddl_body
            return GeneratedObjectArtifact(
                object_name=obj.object_name,
                object_type=obj.object_type,
                cds_layer=layer,
                ddl_source=ddl,
                source_hash=hashlib.sha256(ddl.encode("utf-8")).hexdigest(),
                source_objects=obj.source_objects,
                projected_fields=projected,
                parameters=[p.name for p in obj.parameters],
                annotations_used=[h.split(":")[0] for h in headers],
                template_ids_used=obj.template_candidates,
                dependencies=obj.dependencies,
                generation_engine="DETERMINISTIC",
            )

        lines = list(headers) + [f"define view entity {obj.object_name}"]
        if obj.parameters:
            lines.append(_format_param_list(obj.parameters).rstrip("\n"))
        lines.append(_format_source_binding(src, obj.parameter_forwarding, alias="Source"))
        for j in obj.joins:
            lines.append(f"  {j.join_type.lower()} join {j.target_entity} as {j.alias}")
            lines.append(f"    on {j.on_condition}")
        for a in obj.associations:
            lines.append(f"  association [{a.cardinality}] to {a.target_entity} as {a.name}")
            lines.append(f"    on {a.on_condition}")
        lines.append("{")

        elems = []
        projected = []
        seen = set()

        # For COMPOSITE views without pre-populated fields, pull fields from dependency artifacts
        keys = list(obj.keys)
        dims = list(obj.dimensions)
        currs = list(obj.currency_references)
        quans = list(obj.quantity_references)
        meas = list(obj.measures)
        if layer in ("COMPOSITE", "HELPER", "SNAPSHOT", "PRE_AGGREGATION") and not (keys or dims or meas) and dependency_artifacts:
            join_alias_by_entity = {j.target_entity.upper(): j.alias for j in obj.joins}
            for dep in obj.dependencies:
                if dep != src and dep.upper() not in join_alias_by_entity:
                    continue
                art = dependency_artifacts.get(dep)
                if not art:
                    continue
                for pf in art.projected_fields:
                    if pf.lower() in seen:
                        continue
                    seen.add(pf.lower())
                    prefix = "Source." if dep == src else f"{join_alias_by_entity[dep.upper()]}."
                    elems.append(f"      {prefix}{pf} as {pf}")
                    projected.append(pf)

        is_pre_agg = layer == "PRE_AGGREGATION" or "COMPOSITE_PRE_AGGREGATION" in obj.template_candidates
        is_lang_indep_text = layer == "TEXT" and "TEXT_LANGUAGE_INDEPENDENT" in obj.template_candidates
        group_by_fields: list[str] = []

        def _q(sf: str) -> str:
            sf_c = (sf or "").strip()
            return sf_c if "." in sf_c else f"Source.{sf_c}"

        if not elems:
            for k in keys:
                if k.target_alias.lower() not in seen:
                    seen.add(k.target_alias.lower())
                    qfield = _q(k.source_field)
                    if layer == "TEXT" and not is_lang_indep_text and k.target_alias.lower() in ("language", "spras"):
                        elems.append(f"  @Semantics.language: true\n  key {qfield} as {k.target_alias}")
                    else:
                        elems.append(f"  key {qfield} as {k.target_alias}")
                    projected.append(k.target_alias)
                    group_by_fields.append(qfield)
            for d in dims:
                if d.target_alias.lower() not in seen:
                    seen.add(d.target_alias.lower())
                    qfield = _q(d.source_field)
                    if layer == "TEXT" and any(tok in d.target_alias.lower() for tok in ("text", "name", "desc")):
                        elems.append(f"      @Semantics.text: true\n      {qfield} as {d.target_alias}")
                    else:
                        elems.append(f"      {qfield} as {d.target_alias}")
                    projected.append(d.target_alias)
                    group_by_fields.append(qfield)
            for c in currs:
                if c.target_alias.lower() not in seen:
                    seen.add(c.target_alias.lower())
                    qfield = _q(c.source_field)
                    elems.append(f"      @Semantics.currencyCode: true\n      {qfield} as {c.target_alias}")
                    projected.append(c.target_alias)
                    group_by_fields.append(qfield)
            for u in quans:
                if u.target_alias.lower() not in seen:
                    seen.add(u.target_alias.lower())
                    qfield = _q(u.source_field)
                    elems.append(f"      @Semantics.unitOfMeasure: true\n      {qfield} as {u.target_alias}")
                    projected.append(u.target_alias)
                    group_by_fields.append(qfield)
            for m in meas:
                if m.target_alias.lower() not in seen:
                    seen.add(m.target_alias.lower())
                    anns: list[str] = []
                    if layer == "CUBE":
                        anns.append(f"      @{agg_ann}: {m.aggregation_default}")
                    if m.currency_reference:
                        anns.append(f"      @Semantics.amount.currencyCode: '{m.currency_reference}'")
                    elif m.quantity_reference:
                        anns.append(f"      @Semantics.quantity.unitOfMeasure: '{m.quantity_reference}'")
                    base_expr = m.expression or _q(m.source_field)
                    expr = f"sum( {base_expr} )" if (is_pre_agg and "sum(" not in base_expr.lower()) else base_expr
                    anns.append(f"      {expr} as {m.target_alias}")
                    elems.append("\n".join(anns))
                    projected.append(m.target_alias)
            for c in obj.calculations:
                if c.target_alias.lower() not in seen:
                    seen.add(c.target_alias.lower())
                    anns = []
                    if layer == "CUBE":
                        anns.append(f"      @{agg_ann}: {c.aggregation_default}")
                    if c.currency_reference:
                        anns.append(f"      @Semantics.amount.currencyCode: '{c.currency_reference}'")
                    expr = c.expression or f"Source.{c.source_field or c.target_alias}"
                    anns.append(f"      {expr} as {c.target_alias}")
                    elems.append("\n".join(anns))
                    projected.append(c.target_alias)

        if elems:
            lines.append(",\n".join(elems))
        lines.append("}")
        if obj.filters:
            lines.append("where " + "\n  and ".join(obj.filters))
        if is_pre_agg and meas and group_by_fields:
            lines.append("group by " + ", ".join(group_by_fields))
        ddl = "\n".join(lines) + "\n"
        return GeneratedObjectArtifact(
            object_name=obj.object_name,
            object_type=obj.object_type,
            cds_layer=layer,
            ddl_source=ddl,
            source_hash=hashlib.sha256(ddl.encode("utf-8")).hexdigest(),
            source_objects=obj.source_objects,
            projected_fields=projected,
            parameters=[p.name for p in obj.parameters],
            formulas=[c.target_alias for c in obj.calculations],
            annotations_used=[h.split(":")[0] for h in headers],
            template_ids_used=obj.template_candidates,
            dependencies=obj.dependencies,
            generation_engine="DETERMINISTIC",
        )
