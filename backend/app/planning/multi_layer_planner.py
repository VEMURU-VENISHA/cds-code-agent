"""MultiLayerArchitecturePlanner: Dynamic CDS dependency graph & topological planner (Phase 9)."""

from __future__ import annotations

import uuid
from collections import defaultdict, deque
from typing import Any, Optional

from app.knowledge.parameters_registry import ParameterDependencyPlanner
from app.knowledge.registry_service import KnowledgeBaseService
from app.knowledge.template_registry import TemplateSelector
from app.models.analysis import GapAnalysisResult, StructuredRequirement
from app.models.common import AggregationBehavior, CDSEntityType, TableDecision, TableRoleClassification
from app.models.planning import (
    CubeGenerationPlan,
    MultiLayerArchitecturePlan,
    PlannedAnnotation,
    PlannedAssociation,
    PlannedDimension,
    PlannedJoin,
    PlannedMeasure,
    PlannedObjectSpec,
    PlannedParameter,
)
from app.models.table import (
    RelationshipGraphResult,
    TableMetadataRecord,
    TableSelectionResult,
)
from app.planning.architecture_planner import ArchitecturePlanner


class MultiLayerArchitecturePlanner:
    """Dynamically determines required CDS/DCL objects, dependencies, and topological build order."""

    def __init__(self, kb: Optional[KnowledgeBaseService] = None) -> None:
        self.kb = kb or KnowledgeBaseService()
        self.cube_planner = ArchitecturePlanner(self.kb)
        self.template_selector = TemplateSelector()

    @staticmethod
    def _clean_name(raw: str, prefix: str, suffix: str) -> str:
        import re

        base = re.sub(r"[^A-Z0-9_]", "_", raw.upper()).strip("_")
        max_core = 30 - len(prefix) - len(suffix)
        core = base[:max_core].strip("_") or "OBJECT"
        return f"{prefix}{core}{suffix}"[:30]

    @staticmethod
    def topological_sort(dependency_graph: dict[str, list[str]]) -> tuple[list[str], list[str]]:
        """Return (topological_order, cycle_or_unresolved_errors). Dependencies come BEFORE dependents."""
        all_nodes = list(dependency_graph.keys())
        in_degree: dict[str, int] = {n: 0 for n in all_nodes}
        dependents: dict[str, list[str]] = defaultdict(list)
        unresolved: list[str] = []

        node_set = set(all_nodes)
        for node, deps in dependency_graph.items():
            for dep in deps:
                if dep not in node_set:
                    # External SAP table/CDS source is allowed as root leaf, not an internal cycle
                    continue
                dependents[dep].append(node)
                in_degree[node] += 1

        q: deque[str] = deque(n for n in all_nodes if in_degree[n] == 0)
        order: list[str] = []
        while q:
            curr = q.popleft()
            order.append(curr)
            for nxt in dependents[curr]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    q.append(nxt)

        if len(order) != len(all_nodes):
            remaining = [n for n in all_nodes if n not in order]
            unresolved.append(f"Circular dependency detected involving: {', '.join(remaining)}")
        return order, unresolved

    def build_multi_table_plan(
        self,
        *,
        req: StructuredRequirement,
        table_records: list[TableMetadataRecord],
        selection: TableSelectionResult,
        gap: GapAnalysisResult,
        relationship_graph: RelationshipGraphResult,
        selected_release: str = "2023",
        desired_cube_name: Optional[str] = None,
        semantic_decisions: Optional[list[dict[str, Any]]] = None,
        authorization_policy: Optional[dict[str, Any]] = None,
    ) -> MultiLayerArchitecturePlan:
        plan_id = f"mlplan-{uuid.uuid4().hex[:10]}"
        blocking: list[str] = list(gap.blockers)
        warnings: list[str] = list(gap.warnings) + list(selection.warnings)

        if relationship_graph.has_blocking_risks:
            for r in relationship_graph.risks:
                if r.severity == "ERROR":
                    blocking.append(r.description)

        by_table = {r.table_name.upper(): r for r in table_records}
        sel_items = {i.table_name.upper(): i for i in selection.items}
        selected_names = [t.upper() for t in selection.selected_tables]

        objects: list[PlannedObjectSpec] = []
        dependency_graph: dict[str, list[str]] = {}
        basic_by_table: dict[str, str] = {}
        text_by_table: dict[str, str] = {}
        dim_by_table: dict[str, str] = {}

        req_low = (req.business_objective or "").lower()
        has_hist_stock_tbl = any(t in ("MATDOC", "MARDH", "MBEWH", "MKPF", "MSEG") for t in selected_names)
        has_snapshot = (
            ("snapshot" in req_low and (has_hist_stock_tbl or "BSID" in selected_names or "BSAD" in selected_names))
            or "open amount" in req_low
            or any("snapshot" in k.lower() for k in req.calculated_measures)
        )
        if "snapshot" in req_low and "MARD" in selected_names and not has_hist_stock_tbl:
            warnings.append(
                "SNAPSHOT_SOURCE_WARNING: MARD stores current unrestricted stock only; historical snapshot reporting requires MATDOC or MARDH."
            )
        asks_hist_ar = any(
            tok in req_low
            for tok in (
                "historical open item",
                "historical receivable",
                "historical outstanding",
                "outstanding balance as of",
                "historical balance",
                "clearing date",
                "cleared items",
            )
        )
        has_clearing_ar = any(
            t in ("BSAD", "ACDOCA", "BSEG")
            or (t in by_table and any(f.field_name.upper() in ("AUGDT", "CLEARINGDATE") for f in by_table[t].fields))
            for t in selected_names
        )
        if asks_hist_ar and not has_clearing_ar:
            blocking.append(
                "COLLECTIONS_HISTORICAL_SOURCE_UNAVAILABLE: Historical open-item / outstanding balance reporting requires cleared-item history "
                "(e.g. BSAD/ACDOCA/BSEG with AUGDT clearing date); BSID holds current open items only and cannot reconstruct past snapshots."
            )
        has_aging = "aging" in req_low or "overdue" in req_low or any("aging" in k.lower() for k in req.calculated_measures)
        has_yoy = any("yoy" in k.lower() or "growth" in k.lower() for k in req.kpis)
        has_distinct = any("distinct" in k.lower() for k in req.kpis)
        has_actual_target = "actual" in req_low and "target" in req_low

        # 1. Parameters planned strictly from approved requirement
        planned_param_entries = ParameterDependencyPlanner.select_required_parameters(
            currency_conversion_required=req.currency_conversion_required,
            quantity_conversion_required=req.quantity_conversion_required,
            requires_key_date=has_snapshot or has_aging,
            requires_yoy=has_yoy,
            requires_date_range=("start date" in req_low and "end date" in req_low),
            explicit_parameters=req.runtime_parameters,
        )
        cube_params = [
            PlannedParameter(
                name=pe.parameter_name,
                data_type=pe.data_type,
                purpose=pe.business_purpose,
                default_value=pe.default_value,
            )
            for pe in planned_param_entries
            if "CUBE" in pe.applicable_layers
        ]
        cons_params = [
            PlannedParameter(
                name=pe.parameter_name,
                data_type=pe.data_type,
                purpose=pe.business_purpose,
                default_value=pe.default_value,
            )
            for pe in planned_param_entries
            if "CONSUMPTION" in pe.applicable_layers
        ]

        # 2. Build Basic / Text / Dimension views ONLY for needed selected tables
        for tname in selected_names:
            rec = by_table.get(tname)
            sitem = sel_items.get(tname)
            if not rec or not sitem:
                continue

            if sitem.decision == TableDecision.REUSE_CDS and sitem.reusable_cds_views:
                basic_by_table[tname] = sitem.reusable_cds_views[0]
                continue

            edge_fields_for_t: set[str] = set()
            for e in relationship_graph.edges:
                if e.source_table.upper() == tname:
                    edge_fields_for_t.update(sf.upper() for sf in e.source_fields)
                if e.target_table.upper() == tname:
                    edge_fields_for_t.update(tf.upper() for tf in e.target_fields)

            from app.models.common import MappingType as _MType
            table_mappings_all = [m for m in gap.mappings if (m.source_table or "").upper() == tname and m.actual_source_field]
            table_mappings = [m for m in table_mappings_all if m.mapping_type != _MType.DERIVED] or table_mappings_all
            pk_set = {pk for pk in rec.primary_keys if pk not in ("MANDT", "CLIENT")}
            keys: list[PlannedDimension] = []
            dims: list[PlannedDimension] = []
            currs: list[PlannedDimension] = []
            quans: list[PlannedDimension] = []
            measures: list[PlannedMeasure] = []
            basic_filters: list[str] = []
            seen_f: set[str] = set()
            cancel_req = any("cancel" in s.lower() for s in ([req.business_objective] + list(req.exclusion_conditions or []) + list(req.filters or [])))

            tech_refs_for_t: set[str] = set()
            for f in rec.fields:
                fn = f.field_name.upper()
                is_mapped_col = any((m.actual_source_field or "").upper() == fn for m in table_mappings)
                if (f.is_key or is_mapped_col) and f.abap_data_type in ("CURR", "QUAN"):
                    if f.currency_ref_field:
                        tech_refs_for_t.add(f.currency_ref_field.upper())
                    if f.quantity_ref_field:
                        tech_refs_for_t.add(f.quantity_ref_field.upper())

            for f in rec.fields:
                fn = f.field_name.upper()
                if fn in ("MANDT", "CLIENT"):
                    continue
                is_mapped = any((m.actual_source_field or "").upper() == fn for m in table_mappings)
                is_edge_col = fn in edge_fields_for_t
                is_tech_ref = fn in tech_refs_for_t
                is_cancel_flag = cancel_req and fn in ("FKSTO", "LOEKZ")
                is_val_qty = (
                    tname == "MBEW"
                    and fn == "LBKUM"
                    and any("valuation" in k.lower() and "ratio" in k.lower() for k in req.kpis)
                )
                is_hist_clearing = asks_hist_ar and has_clearing_ar and fn in ("AUGDT", "BUDAT", "GJAHR", "BUZEI")
                is_config_bridge = sitem.classification == TableRoleClassification.CONFIGURATION
                if not f.is_key and not is_mapped and not is_edge_col and not is_tech_ref and not is_cancel_flag and not is_val_qty and not is_hist_clearing and not is_config_bridge:
                    continue
                if fn in seen_f:
                    continue
                seen_f.add(fn)
                matching_maps = [m for m in table_mappings if (m.actual_source_field or "").upper() == fn]
                mapped_obj = min(matching_maps, key=lambda m: len(m.required_business_field or "")) if matching_maps else None
                if is_val_qty and not mapped_obj:
                    alias = "ValuatedStockQuantity"
                    if f.quantity_ref_field:
                        tech_refs_for_t.add(f.quantity_ref_field.upper())
                elif fn == "AUGDT" and not mapped_obj:
                    alias = "ClearingDate"
                else:
                    alias = mapped_obj.required_business_field if (mapped_obj and mapped_obj.required_business_field and mapped_obj.required_business_field[0].isalpha()) else fn.title().replace("_", "")
                if fn in ("KUNAG", "VBELN", "VKORG", "MATNR", "KUNNR", "POSNR", "SPRAS", "WAERK", "VRKME", "MEINS") and not mapped_obj:
                    alias = fn
                if is_cancel_flag:
                    basic_filters.append(f"{fn} <> 'X'")
                if f.is_key or fn in pk_set:
                    keys.append(PlannedDimension(source_field=fn, target_alias=alias, data_type=f.abap_data_type, is_key=True))
                elif f.abap_data_type == "CUKY":
                    currs.append(PlannedDimension(source_field=fn, target_alias=alias, data_type="CUKY"))
                elif f.abap_data_type == "UNIT":
                    quans.append(PlannedDimension(source_field=fn, target_alias=alias, data_type="UNIT"))
                elif f.abap_data_type in ("CURR", "QUAN"):
                    measures.append(
                        PlannedMeasure(
                            source_field=fn,
                            target_alias=alias,
                            data_type=f.abap_data_type,
                            aggregation_behavior=AggregationBehavior.ADDITIVE,
                            aggregation_default="#SUM",
                            currency_reference=f.currency_ref_field,
                            quantity_reference=f.quantity_ref_field,
                        )
                    )
                else:
                    dims.append(PlannedDimension(source_field=fn, target_alias=alias, data_type=f.abap_data_type))
            if tname == "MBEW" and "LBKUM" in seen_f and "MEINS" not in seen_f:
                meins_f = next((rf for rf in rec.fields if rf.field_name.upper() == "MEINS"), None)
                if meins_f:
                    seen_f.add("MEINS")
                    quans.append(PlannedDimension(source_field="MEINS", target_alias="MEINS", data_type="UNIT"))
            if asks_hist_ar and has_clearing_ar and any(k.source_field.upper() == "AUGDT" for k in dims) and any(k.source_field.upper() == "BUDAT" for k in dims):
                basic_filters.append("BUDAT <= $parameters.P_KeyDate and ( AUGDT is initial or AUGDT > $parameters.P_KeyDate )")

            if sitem.classification == TableRoleClassification.TEXT:
                obj_name = self._clean_name(tname, "ZI_", "_T")
                text_by_table[tname] = obj_name
                tmpls = self.template_selector.select_for_object(cds_layer="TEXT", release=selected_release)
                objects.append(
                    PlannedObjectSpec(
                        object_name=obj_name,
                        object_type="TEXT",
                        cds_layer="TEXT",
                        business_purpose=f"Language-dependent text view for {tname}",
                        source_objects=[tname],
                        keys=keys,
                        dimensions=dims,
                        dependencies=[],
                        template_candidates=[t.template_id for t in tmpls],
                        authorization_policy={"check": "#NOT_REQUIRED"},
                    )
                )
                dependency_graph[obj_name] = []
            elif sitem.classification in (TableRoleClassification.MASTER_DATA, TableRoleClassification.DIMENSION):
                basic_name = self._clean_name(tname, "ZI_", "_B")
                basic_by_table[tname] = basic_name
                b_tmpls = self.template_selector.select_for_object(cds_layer="BASIC", object_type="BASIC_MASTER_DATA", release=selected_release)
                objects.append(
                    PlannedObjectSpec(
                        object_name=basic_name,
                        object_type="BASIC_MASTER_DATA",
                        cds_layer="BASIC",
                        business_purpose=f"Basic master-data view for {tname}",
                        source_objects=[tname],
                        keys=keys,
                        dimensions=dims,
                        dependencies=[],
                        template_candidates=[t.template_id for t in b_tmpls],
                        authorization_policy={"check": "#CHECK"},
                    )
                )
                dependency_graph[basic_name] = []

                dim_name = self._clean_name(tname, "ZI_", "_D")
                dim_by_table[tname] = dim_name
                d_tmpls = self.template_selector.select_for_object(cds_layer="DIMENSION", release=selected_release)
                dim_keys = [k.model_copy(update={"source_field": k.target_alias}) for k in keys]
                dim_dims = [d.model_copy(update={"source_field": d.target_alias}) for d in dims]
                objects.append(
                    PlannedObjectSpec(
                        object_name=dim_name,
                        object_type="DIMENSION",
                        cds_layer="DIMENSION",
                        business_purpose=f"Analytical Dimension view for {tname}",
                        source_objects=[basic_name],
                        keys=dim_keys,
                        dimensions=dim_dims,
                        dependencies=[basic_name],
                        template_candidates=[t.template_id for t in d_tmpls],
                        authorization_policy={"check": "#CHECK"},
                    )
                )
                dependency_graph[dim_name] = [basic_name]
            else:
                basic_name = self._clean_name(tname, "ZI_", "_B")
                basic_by_table[tname] = basic_name
                otype = f"BASIC_{sitem.classification.value}" if sitem.classification.value in ("HEADER", "ITEM", "TARGET_PLANNING", "CONFIGURATION", "CALENDAR") else "BASIC_TRANSACTIONAL"
                if otype == "BASIC_TARGET_PLANNING":
                    otype = "BASIC_TARGET"
                b_tmpls = self.template_selector.select_for_object(cds_layer="BASIC", object_type=otype, release=selected_release)
                hist_params = [
                    p for p in cube_params if p.name == "P_KeyDate"
                ] if any("P_KeyDate" in bf for bf in basic_filters) else []
                objects.append(
                    PlannedObjectSpec(
                        object_name=basic_name,
                        object_type=otype,
                        cds_layer="BASIC",
                        business_purpose=f"Basic view over {tname} ({sitem.classification.value})",
                        source_objects=[tname],
                        keys=keys,
                        dimensions=dims,
                        currency_references=currs,
                        quantity_references=quans,
                        measures=measures,
                        filters=basic_filters,
                        parameters=hist_params,
                        dependencies=[],
                        template_candidates=[t.template_id for t in b_tmpls],
                        authorization_policy={"check": "#CHECK"},
                    )
                )
                dependency_graph[basic_name] = []

        # 3. Composite / Helper / Snapshot / Union layer when multiple tables or multi-source logic exist
        all_basic_tx = [
            t for t in selected_names
            if t in basic_by_table and t not in text_by_table and t not in dim_by_table
        ]
        # Keep non-measure CONFIGURATION / mapping tables (e.g. T001W Plant<->ValuationArea) separate from transactional UNION streams
        fact_tx = [
            t for t in all_basic_tx
            if sel_items[t].classification != TableRoleClassification.CONFIGURATION
            and any(f.abap_data_type in ("CURR", "QUAN") for f in by_table[t].fields)
        ]
        tx_table_names = fact_tx or all_basic_tx
        lookup_config_basics = [
            basic_by_table[t] for t in all_basic_tx if t not in tx_table_names
        ]
        tx_basics = [basic_by_table[t] for t in tx_table_names]
        primary_tx_table = tx_table_names[0] if tx_table_names else (selected_names[0] if selected_names else "")
        cube_source_name = tx_basics[0] if tx_basics else (list(basic_by_table.values())[0] if basic_by_table else "SOURCE_MISSING")

        # Build (table_or_entity -> {RAW_FIELD: target_alias}) lookup for join ON condition translation
        cds_for_table: dict[str, str] = {}
        table_for_cds: dict[str, str] = {}
        raw_to_alias: dict[str, dict[str, str]] = {}
        for tname_k, cds_k in basic_by_table.items():
            cds_for_table[tname_k] = cds_k
            table_for_cds[cds_k] = tname_k
        for tname_k, cds_k in text_by_table.items():
            cds_for_table[tname_k] = cds_k
            table_for_cds[cds_k] = tname_k
        for tname_k, cds_k in dim_by_table.items():
            # Prefer DIMENSION view for lookup dimensions when Composite exposes master attributes
            cds_for_table[tname_k] = cds_k
            table_for_cds[cds_k] = tname_k
        for po in objects:
            fmap: dict[str, str] = {}
            for fd in po.keys + po.dimensions + po.currency_references + po.quantity_references:
                fmap[fd.source_field.upper()] = fd.target_alias
            for fm in po.measures:
                if fm.source_field:
                    fmap[fm.source_field.upper()] = fm.target_alias
            raw_to_alias[po.object_name] = fmap
            src_tbl = po.source_objects[0].upper() if po.source_objects else ""
            if src_tbl in by_table and po.cds_layer in ("BASIC", "TEXT"):
                raw_to_alias[src_tbl] = fmap

        grain_mismatch = any(r.risk_type == "GRAIN_MISMATCH_FANOUT" for r in relationship_graph.risks)
        obj_by_name = {o.object_name: o for o in objects}
        if len(tx_basics) > 1 or has_snapshot or has_actual_target or relationship_graph.edges:
            dom_comp_map = {"ACTUALTARGET": "ACTUAL_TGT", "COLLECTIONS": "COLLECTIONS"}
            raw_dom = (req.business_domain or "ANALYTICS").strip().upper()
            comp_tag = dom_comp_map.get(raw_dom, raw_dom)
            comp_name = self._clean_name(comp_tag, "ZI_", "_COMP")

            # If two transactional/fact tables have incompatible key grains (e.g. MARD storage location vs MBEW valuation area),
            # combine them using COMPOSITE_UNION separate-fact strategy so measures never multiply across grains.
            tx_set_u = set(tx_table_names)
            fact_to_fact_edges = [
                e for e in relationship_graph.edges
                if e.source_table.upper() in tx_set_u and e.target_table.upper() in tx_set_u
            ]
            use_fact_union = (len(tx_basics) > 1 and grain_mismatch) or (len(tx_basics) > 1 and not fact_to_fact_edges)
            if use_fact_union:
                comp_joins = []
                comp_deps = list(tx_basics) + [lb for lb in lookup_config_basics if lb not in tx_basics]
                comp_srcs = list(tx_basics)
                warnings.append(
                    f"SEPARATE_FACT_GRAIN_STRATEGY: Combining {tx_basics} via UNION ALL inside '{comp_name}' to prevent row/measure multiplication across differing key grains."
                )
                # Inventory Plant-to-ValuationArea & DCL authorization guard
                auth_fld_name = str((authorization_policy or {}).get("pfcg_field") or "").strip().lower()
                if auth_fld_name == "plant" and "MBEW" in tx_table_names and "T001W" not in by_table:
                    blocking.append(
                        "GRAIN_DCL_AUTH_MISMATCH: DCL authorizes by 'Plant' (WERKS), but MBEW valuation stream lacks Plant without verified T001W Plant-to-ValuationArea mapping; stock value rows would be blank/dropped by authorization."
                    )
                if (
                    "MARD" in tx_table_names
                    and "MBEW" in tx_table_names
                    and any("valuation" in k.lower() and "ratio" in k.lower() for k in req.kpis)
                    and "LBKUM" not in {f.field_name.upper() for f in by_table["MBEW"].fields}
                ):
                    blocking.append(
                        "GRAIN_INCOMPATIBLE_RATIO: ValuationRatio requires same-grain valuated stock (e.g. MBEW.LBKUM) or plant-level pre-aggregation; dividing MBEW.SALK3 (ValuationArea) by MARD.LABST (StorageLocation) across mixed-grain UNION rows is invalid."
                    )
            else:
                comp_joins = []
                # Topologically order joins starting from primary_tx_table so left-hand join alias is always defined first
                alias_by_table: dict[str, str] = {primary_tx_table: "Source"}
                cds_by_table_in_comp: dict[str, str] = {primary_tx_table: cube_source_name}
                remaining_edges = list(relationship_graph.edges)
                progressed = True
                join_idx = 0
                while remaining_edges and progressed:
                    progressed = False
                    next_remaining = []
                    for edge in remaining_edges:
                        s_tbl = edge.source_table.upper()
                        t_tbl = edge.target_table.upper()
                        if s_tbl in alias_by_table and t_tbl not in alias_by_table:
                            tgt_cds = cds_for_table.get(t_tbl) or t_tbl
                            if tgt_cds == cube_source_name:
                                continue
                            join_idx += 1
                            j_alias = f"J{join_idx}_{t_tbl[:8]}"
                            alias_by_table[t_tbl] = j_alias
                            cds_by_table_in_comp[t_tbl] = tgt_cds
                            progressed = True
                        elif t_tbl in alias_by_table and s_tbl not in alias_by_table:
                            tgt_cds = cds_for_table.get(s_tbl) or s_tbl
                            if tgt_cds == cube_source_name:
                                continue
                            join_idx += 1
                            j_alias = f"J{join_idx}_{s_tbl[:8]}"
                            alias_by_table[s_tbl] = j_alias
                            cds_by_table_in_comp[s_tbl] = tgt_cds
                            progressed = True
                        elif s_tbl in alias_by_table and t_tbl in alias_by_table:
                            continue
                        else:
                            next_remaining.append(edge)
                            continue

                        translated_conds: list[str] = []
                        for cond_str in edge.join_conditions:
                            parts_out = cond_str
                            for tbl_tok, j_al in alias_by_table.items():
                                cds_ent = cds_by_table_in_comp.get(tbl_tok, tbl_tok)
                                fmap = raw_to_alias.get(cds_ent) or raw_to_alias.get(tbl_tok) or {}
                                import re as _re
                                def _repl_tok(m_tok: Any, _jal: str = j_al, _fmap: dict[str, str] = fmap) -> str:
                                    raw_f = m_tok.group(1)
                                    return f"{_jal}.{_fmap.get(raw_f.upper(), raw_f)}"
                                parts_out = _re.sub(rf"\b{_re.escape(tbl_tok)}\.([A-Za-z0-9_]+)", _repl_tok, parts_out)
                            translated_conds.append(parts_out)

                        tgt_added_tbl = t_tbl
                        for added_t, added_al in list(alias_by_table.items()):
                            if added_al == f"J{join_idx}_{added_t[:8]}":
                                tgt_added_tbl = added_t
                        tgt_added_cds = cds_by_table_in_comp[tgt_added_tbl]
                        tgt_uo = obj_by_name.get(tgt_added_cds)
                        # Enforce INNER JOIN when joined header/parent view carries mandatory exclusion WHERE filters (e.g. FKSTO <> 'X')
                        eff_join_type = (
                            "INNER"
                            if (tgt_uo and (tgt_uo.filters or tgt_uo.object_type == "BASIC_HEADER"))
                            else (edge.join_type if edge.join_type != "ASSOCIATION" else "LEFT OUTER")
                        )
                        comp_joins.append(
                            PlannedJoin(
                                join_type=eff_join_type,
                                target_entity=tgt_added_cds,
                                alias=f"J{join_idx}_{tgt_added_tbl[:8]}",
                                on_condition=" and ".join(translated_conds),
                                verified=True,
                            )
                        )
                    remaining_edges = next_remaining

                comp_deps = [cube_source_name] + [j.target_entity for j in comp_joins]
                comp_srcs = [cube_source_name]

            requested_norm = {m.lower() for m in (req.dimensions + req.identifiers + req.date_fields)}
            comp_keys: list[PlannedDimension] = []
            comp_dims: list[PlannedDimension] = []
            comp_currs: list[PlannedDimension] = []
            comp_quans: list[PlannedDimension] = []
            comp_meas: list[PlannedMeasure] = []
            seen_comp_f: set[str] = set()
            comp_srcs_with_alias = (
                [(s_ent, "Source") for s_ent in comp_srcs]
                if use_fact_union
                else [(cube_source_name, "Source")] + [(j.target_entity, j.alias) for j in comp_joins]
            )
            seen_comp_raw_keys: set[str] = set()
            for src_cds, src_al in comp_srcs_with_alias:
                uo = obj_by_name.get(src_cds)
                if not uo:
                    continue
                is_primary_tx = (src_cds == cube_source_name)
                src_tbl_for_uo = uo.source_objects[0].upper() if uo.source_objects else ""
                for k in uo.keys:
                    if use_fact_union:
                        al_k = k.target_alias
                        if al_k.upper() == "BWKEY":
                            al_k = "ValuationArea"
                        if k.source_field.upper() in seen_comp_raw_keys:
                            if src_tbl_for_uo in raw_to_alias:
                                raw_to_alias[src_tbl_for_uo][k.source_field.upper()] = next(
                                    (ck.target_alias for ck in comp_keys if ck.source_field.upper() == k.source_field.upper() or (k.source_field.upper() == "MATNR" and ck.target_alias == "Material")),
                                    al_k,
                                )
                            continue
                        if al_k.lower() not in seen_comp_f:
                            seen_comp_f.add(al_k.lower())
                            seen_comp_raw_keys.add(k.source_field.upper())
                            comp_keys.append(PlannedDimension(source_field=al_k if is_primary_tx else k.target_alias, target_alias=al_k, data_type=k.data_type, is_key=True))
                            if src_tbl_for_uo in raw_to_alias:
                                raw_to_alias[src_tbl_for_uo][k.source_field.upper()] = al_k
                    elif is_primary_tx:
                        if k.target_alias.lower() not in seen_comp_f:
                            seen_comp_f.add(k.target_alias.lower())
                            comp_keys.append(PlannedDimension(source_field=f"{src_al}.{k.target_alias}", target_alias=k.target_alias, data_type=k.data_type, is_key=True))
                    elif k.target_alias.upper() not in ("SPRAS", "LANGU") and k.target_alias.lower() in requested_norm:
                        if k.target_alias.lower() not in seen_comp_f:
                            seen_comp_f.add(k.target_alias.lower())
                            comp_dims.append(PlannedDimension(source_field=f"{src_al}.{k.target_alias}", target_alias=k.target_alias, data_type=k.data_type))
                for d in uo.dimensions:
                    if d.target_alias.lower() not in seen_comp_f:
                        seen_comp_f.add(d.target_alias.lower())
                        sf = d.target_alias if use_fact_union else f"{src_al}.{d.target_alias}"
                        comp_dims.append(PlannedDimension(source_field=sf, target_alias=d.target_alias, data_type=d.data_type))
                for c in uo.currency_references:
                    if c.target_alias.lower() not in seen_comp_f:
                        seen_comp_f.add(c.target_alias.lower())
                        sf = c.target_alias if use_fact_union else f"{src_al}.{c.target_alias}"
                        comp_currs.append(PlannedDimension(source_field=sf, target_alias=c.target_alias, data_type="CUKY"))
                for q in uo.quantity_references:
                    if q.target_alias.lower() not in seen_comp_f:
                        seen_comp_f.add(q.target_alias.lower())
                        sf = q.target_alias if use_fact_union else f"{src_al}.{q.target_alias}"
                        comp_quans.append(PlannedDimension(source_field=sf, target_alias=q.target_alias, data_type="UNIT"))
                for m in uo.measures:
                    if m.target_alias.lower() not in seen_comp_f:
                        seen_comp_f.add(m.target_alias.lower())
                        sf = m.target_alias if use_fact_union else f"{src_al}.{m.target_alias}"
                        comp_meas.append(
                            PlannedMeasure(
                                source_field=sf,
                                target_alias=m.target_alias,
                                data_type=m.data_type,
                                aggregation_behavior=m.aggregation_behavior,
                                aggregation_default=m.aggregation_default,
                                currency_reference=m.currency_reference,
                                quantity_reference=m.quantity_reference,
                            )
                        )

            prim_obj = obj_by_name.get(cube_source_name)
            prim_param_names = {p.name.lower() for p in (prim_obj.parameters if prim_obj else [])}
            comp_fwd = {p.name: f"$parameters.{p.name}" for p in cube_params if p.name.lower() in prim_param_names}
            comp_declared_params = [p for p in cube_params if p.name.lower() in prim_param_names]
            comp_tmpls = self.template_selector.select_for_object(
                cds_layer="COMPOSITE",
                release=selected_release,
                has_parameters=bool(comp_declared_params),
                has_snapshot=has_snapshot and bool(comp_declared_params),
                has_union=has_actual_target or use_fact_union,
                has_joins=bool(comp_joins),
            )
            comp_obj = PlannedObjectSpec(
                    object_name=comp_name,
                    object_type="COMPOSITE_UNION" if use_fact_union else "COMPOSITE",
                    cds_layer="COMPOSITE",
                    business_purpose=(
                        "Separate-fact grain UNION ALL Composite preserving non-overlapping StorageLocation and ValuationArea fact grains."
                        if use_fact_union
                        else "Multi-source Composite view combining verified transactional, master, and text sources."
                    ),
                    source_objects=comp_srcs,
                    keys=comp_keys,
                    dimensions=comp_dims,
                    currency_references=comp_currs,
                    quantity_references=comp_quans,
                    measures=comp_meas,
                    joins=comp_joins,
                    parameters=comp_declared_params,
                    parameter_forwarding=comp_fwd,
                    dependencies=comp_deps,
                    template_candidates=[t.template_id for t in comp_tmpls],
                    authorization_policy={"check": "#CHECK"},
                )
            objects.append(comp_obj)
            obj_by_name[comp_name] = comp_obj
            dependency_graph[comp_name] = comp_deps
            cube_source_name = comp_name

        # 4. Analytical Cube
        cube_name = desired_cube_name or self.cube_planner.default_cube_name(
            cube_source_name,
            business_domain=req.business_domain,
            business_requirement=req.business_objective,
        )
        cube_keys: list[PlannedDimension] = []
        cube_dims: list[PlannedDimension] = []
        cube_currs: list[PlannedDimension] = []
        cube_quans: list[PlannedDimension] = []
        cube_measures: list[PlannedMeasure] = []
        cube_calcs: list[PlannedMeasure] = []
        seen_cube_aliases: set[str] = set()
        requested_norm = {m.lower() for m in (req.dimensions + req.identifiers + req.date_fields)}
        from app.models.common import MappingType as _MappingType

        date_alias_map: dict[str, str] = {}
        meas_alias_map: dict[str, str] = {}
        for t_k, col_map in raw_to_alias.items():
            for raw_col, exp_al in col_map.items():
                meas_alias_map.setdefault(raw_col.upper(), exp_al)
        for m in gap.mappings:
            t_u = (m.source_table or "").upper()
            f_u = (m.actual_source_field or "").upper() if m.actual_source_field else ""
            up_al = raw_to_alias.get(t_u, {}).get(f_u) if (t_u and f_u) else None
            if m.data_type == "DATS" and f_u:
                da = up_al or (m.required_business_field if m.required_business_field[0].isalpha() else m.actual_source_field)
                date_alias_map[f_u] = da
            if m.role in ("MEASURE", "DIMENSION") and f_u and m.mapping_type != _MappingType.DERIVED:
                ma = up_al or (m.required_business_field if m.required_business_field[0].isalpha() else m.actual_source_field)
                meas_alias_map[f_u] = ma

        for m in gap.mappings:
            if not m.actual_source_field:
                continue
            alias = m.required_business_field if m.required_business_field[0].isalpha() else m.actual_source_field
            src_tbl_u = (m.source_table or "").upper()
            src_fld_u = m.actual_source_field.upper()
            src_alias_up = raw_to_alias.get(src_tbl_u, {}).get(src_fld_u) or alias
            if alias.lower() in seen_cube_aliases:
                continue
            if m.role == "TECHNICAL_DEP" or (
                m.role == "IDENTIFIER"
                and alias.lower() not in requested_norm
                and src_tbl_u != primary_tx_table
            ):
                # Skip language keys (SPRAS) and duplicate raw lookup/header PKs already exposed via business alias / filtered via $session.system_language
                if alias.upper() in ("SPRAS", "LANGU") or src_tbl_u in (set(dim_by_table) | set(text_by_table) | (set(all_basic_tx) - {primary_tx_table})):
                    continue
            seen_cube_aliases.add(alias.lower())
            if m.is_key or m.role == "IDENTIFIER":
                cube_keys.append(PlannedDimension(source_field=src_alias_up, target_alias=alias, data_type=m.data_type, is_key=True))
            elif m.role == "CURRENCY_CODE" or m.data_type == "CUKY":
                cube_currs.append(PlannedDimension(source_field=src_alias_up, target_alias=alias, data_type="CUKY"))
            elif m.role == "UNIT_OF_MEASURE" or m.data_type == "UNIT":
                cube_quans.append(PlannedDimension(source_field=src_alias_up, target_alias=alias, data_type="UNIT"))
            elif m.role == "MEASURE":
                cube_measures.append(
                    PlannedMeasure(
                        source_field=src_alias_up,
                        target_alias=alias,
                        data_type=m.data_type,
                        aggregation_behavior=m.aggregation_behavior,
                        aggregation_default="#SUM" if m.aggregation_behavior == AggregationBehavior.ADDITIVE else "#NONE",
                        currency_reference=m.currency_reference,
                        quantity_reference=m.quantity_reference,
                    )
                )
            elif m.role == "CALCULATED_MEASURE":
                calc_expr = m.required_transformation or m.actual_source_field
                if m.required_transformation:
                    import re as _re
                    for raw_col, exp_al in {**meas_alias_map, **date_alias_map}.items():
                        calc_expr = _re.sub(rf"(?<!\.)\b{_re.escape(raw_col)}\b", f"Source.{exp_al}", calc_expr)
                if alias.lower() in ("agingbucket",) or (m.data_type or "").upper() in ("CHAR", "SSTRING"):
                    cube_dims.append(PlannedDimension(source_field=calc_expr, target_alias=alias, data_type=m.data_type or "CHAR"))
                    continue
                is_period_curr = any(tok in alias.lower() for tok in ("currentyear", "previousyear", "prioryear", "ytd"))
                curr_ref_eff = m.currency_reference
                if is_period_curr and req.currency_conversion_required and cube_currs and "p_displaycurrency" in {p.name.lower() for p in cube_params}:
                    src_curr_al = cube_currs[0].target_alias
                    date_dim_c = next((d.target_alias for d in cube_dims if d.data_type == "DATS" or "date" in d.target_alias.lower()), "")
                    c_param_set = {p.name.lower() for p in cube_params}
                    exch_arg_c = "exchange_rate_type => $parameters.P_ExchangeRateType" if "p_exchangeratetype" in c_param_set else "exchange_rate_type => 'M'"
                    d_arg_c = f"exchange_rate_date => Source.{date_dim_c}" if date_dim_c else "exchange_rate_date => $session.system_date"
                    calc_expr = (
                        f"currency_conversion( amount => {calc_expr}, "
                        f"source_currency => Source.{src_curr_al}, "
                        f"target_currency => $parameters.P_DisplayCurrency, "
                        f"{d_arg_c}, {exch_arg_c}, error_handling => 'SET_TO_NULL' )"
                    )
                    curr_ref_eff = "DisplayCurrency"
                cube_calcs.append(
                    PlannedMeasure(
                        target_alias=alias,
                        expression=calc_expr,
                        data_type=m.data_type,
                        currency_reference=curr_ref_eff,
                        quantity_reference=m.quantity_reference,
                        aggregation_behavior=AggregationBehavior.ADDITIVE if (m.data_type == "CURR" or curr_ref_eff) else AggregationBehavior.NONE,
                        aggregation_default="#SUM" if (m.data_type == "CURR" or curr_ref_eff) else "#NONE",
                        is_calculated=True,
                    )
                )
            elif m.role == "DIMENSION":
                if m.mapping_type == _MappingType.DERIVED and m.required_transformation:
                    src_raw = m.actual_source_field.upper()
                    src_alias = date_alias_map.get(src_raw, src_alias_up)
                    expr_rewritten = m.required_transformation.replace(m.actual_source_field, f"Source.{src_alias}")
                    cube_dims.append(PlannedDimension(source_field=expr_rewritten, target_alias=alias, data_type=m.data_type))
                else:
                    cube_dims.append(PlannedDimension(source_field=src_alias_up, target_alias=alias, data_type=m.data_type))

        cube_up_obj = obj_by_name.get(cube_source_name)
        if cube_up_obj:
            if cube_up_obj.object_type == "COMPOSITE_UNION":
                for uk in cube_up_obj.keys:
                    if uk.target_alias.lower() not in seen_cube_aliases:
                        seen_cube_aliases.add(uk.target_alias.lower())
                        cube_keys.append(
                            PlannedDimension(
                                source_field=uk.target_alias,
                                target_alias=uk.target_alias,
                                data_type=uk.data_type,
                                is_key=True,
                            )
                        )
            for um in cube_up_obj.measures:
                if um.target_alias.lower() not in seen_cube_aliases:
                    seen_cube_aliases.add(um.target_alias.lower())
                    cube_measures.append(
                        PlannedMeasure(
                            source_field=um.target_alias,
                            target_alias=um.target_alias,
                            data_type=um.data_type,
                            aggregation_behavior=um.aggregation_behavior,
                            aggregation_default=um.aggregation_default,
                            currency_reference=um.currency_reference,
                            quantity_reference=um.quantity_reference,
                        )
                    )

        # Auto-wire real parameter-consuming expressions when approved requirements request currency conversion or YoY comparison
        curr_param_names = {p.name.lower() for p in cube_params}
        if req.currency_conversion_required and cube_measures and cube_currs and "p_displaycurrency" in curr_param_names:
            primary_m = next((m for m in cube_measures if m.data_type == "CURR"), cube_measures[0])
            src_curr_alias = cube_currs[0].target_alias
            date_dim = next((d.target_alias for d in cube_dims if d.data_type == "DATS" or "date" in d.target_alias.lower()), "")
            exch_rate_arg = (
                "exchange_rate_type => $parameters.P_ExchangeRateType"
                if "p_exchangeratetype" in curr_param_names
                else "exchange_rate_type => 'M'"
            )
            date_arg = f"exchange_rate_date => Source.{date_dim}" if date_dim else "exchange_rate_date => $session.system_date"
            if not any("displaycurrency" in c.target_alias.lower() for c in cube_calcs):
                if not any(cc.target_alias.lower() == "displaycurrency" for cc in cube_currs):
                    cube_currs.append(
                        PlannedDimension(
                            source_field="$parameters.P_DisplayCurrency",
                            target_alias="DisplayCurrency",
                            data_type="CUKY",
                        )
                    )
                cube_calcs.append(
                    PlannedMeasure(
                        source_field=primary_m.target_alias,
                        target_alias=f"{primary_m.target_alias}InDisplayCurrency",
                        expression=(
                            f"currency_conversion( amount => Source.{primary_m.target_alias}, "
                            f"source_currency => Source.{src_curr_alias}, "
                            f"target_currency => $parameters.P_DisplayCurrency, "
                            f"{date_arg}, {exch_rate_arg}, error_handling => 'SET_TO_NULL' )"
                        ),
                        data_type="CURR",
                        currency_reference="DisplayCurrency",
                        aggregation_behavior=AggregationBehavior.ADDITIVE,
                        aggregation_default="#SUM",
                        is_calculated=True,
                    )
                )

        if has_yoy and cube_measures:
            primary_m = next((m for m in cube_measures if m.data_type == "CURR"), cube_measures[0])
            date_dim = next((d.target_alias for d in cube_dims if d.data_type == "DATS" or "date" in d.target_alias.lower()), "")
            yr_expr = f"substring( cast( Source.{date_dim} as abap.char(8) ), 1, 4 )" if date_dim else "substring( cast( $session.system_date as abap.char(8) ), 1, 4 )"
            use_disp_conv = bool(req.currency_conversion_required and cube_currs and "p_displaycurrency" in curr_param_names)
            if use_disp_conv:
                src_curr_al = cube_currs[0].target_alias
                exch_arg = "exchange_rate_type => $parameters.P_ExchangeRateType" if "p_exchangeratetype" in curr_param_names else "exchange_rate_type => 'M'"
                d_arg = f"exchange_rate_date => Source.{date_dim}" if date_dim else "exchange_rate_date => $session.system_date"
                conv_val_expr = (
                    f"currency_conversion( amount => Source.{primary_m.target_alias}, "
                    f"source_currency => Source.{src_curr_al}, "
                    f"target_currency => $parameters.P_DisplayCurrency, "
                    f"{d_arg}, {exch_arg}, error_handling => 'SET_TO_NULL' )"
                )
                curr_ref = "DisplayCurrency"
            else:
                conv_val_expr = f"Source.{primary_m.target_alias}"
                curr_ref = primary_m.currency_reference or (cube_currs[0].target_alias if cube_currs else None)

            for p_yoy in cons_params:
                if p_yoy.name in ("P_CurrentYear", "P_PreviousYear") and not any(p.name == p_yoy.name for p in cube_params):
                    cube_params.append(p_yoy)
            if any(p.name == "P_CurrentYear" for p in cube_params) and not any("currentyear" in c.target_alias.lower() for c in cube_calcs):
                cube_calcs.append(
                    PlannedMeasure(
                        target_alias=f"CurrentYear{primary_m.target_alias}",
                        expression=f"case when {yr_expr} = $parameters.P_CurrentYear then {conv_val_expr} else cast( 0 as abap.curr(15,2) ) end",
                        data_type="CURR" if curr_ref else "DEC",
                        currency_reference=curr_ref,
                        aggregation_behavior=AggregationBehavior.ADDITIVE,
                        aggregation_default="#SUM",
                        is_calculated=True,
                    )
                )
            if any(p.name == "P_PreviousYear" for p in cube_params) and not any("previousyear" in c.target_alias.lower() for c in cube_calcs):
                cube_calcs.append(
                    PlannedMeasure(
                        target_alias=f"PreviousYear{primary_m.target_alias}",
                        expression=f"case when {yr_expr} = $parameters.P_PreviousYear then {conv_val_expr} else cast( 0 as abap.curr(15,2) ) end",
                        data_type="CURR" if curr_ref else "DEC",
                        currency_reference=curr_ref,
                        aggregation_behavior=AggregationBehavior.ADDITIVE,
                        aggregation_default="#SUM",
                        is_calculated=True,
                    )
                )

        # Ensure snapshot / aging parameters (P_KeyDate) have an explicit filter or calculation consumer
        if any(p.name == "P_KeyDate" for p in cube_params) and "p_keydate" not in " ".join([(c.expression or "") for c in cube_calcs] + [(d.source_field or "") for d in cube_dims]).lower():
            d_field = next((d.target_alias for d in cube_dims if d.data_type == "DATS" or "date" in d.target_alias.lower()), "")
            due_f = next((d.target_alias for d in cube_dims if "due" in d.target_alias.lower() or "netdt" in d.target_alias.lower()), d_field)
            if has_aging and due_f:
                cube_calcs.append(
                    PlannedMeasure(
                        target_alias="AgingDays",
                        expression=f"dats_days_between( Source.{due_f}, $parameters.P_KeyDate )",
                        data_type="INT4",
                        aggregation_behavior=AggregationBehavior.NONE,
                        aggregation_default="#NONE",
                        is_calculated=True,
                    )
                )
            elif d_field and has_snapshot:
                cube_calcs.append(
                    PlannedMeasure(
                        target_alias="SnapshotPeriodFlag",
                        expression=f"case when Source.{d_field} <= $parameters.P_KeyDate then cast( 1 as abap.int4 ) else cast( 0 as abap.int4 ) end",
                        data_type="INT4",
                        aggregation_behavior=AggregationBehavior.NONE,
                        aggregation_default="#NONE",
                        is_calculated=True,
                    )
                )

        # Keep only parameters actually consumed in Cube calculations/dims or upstream parameter forwarding
        src_has_params = cube_source_name in dependency_graph and any(o.parameters for o in objects if o.object_name == cube_source_name)
        cube_calc_blob = " ".join([(c.expression or "") for c in cube_calcs] + [(d.source_field or "") for d in cube_dims]).lower()
        if not src_has_params:
            cube_params = [p for p in cube_params if f"$parameters.{p.name.lower()}" in cube_calc_blob]
            cons_params = [p for p in cons_params if any(cp.name == p.name for cp in cube_params)]

        cube_tmpls = self.template_selector.select_for_object(
            cds_layer="CUBE",
            release=selected_release,
            has_parameters=bool(cube_params),
            currency_conversion=req.currency_conversion_required,
            quantity_conversion=req.quantity_conversion_required,
            has_aging=has_aging,
            has_snapshot=has_snapshot,
            has_restricted_measures=bool(req.kpis),
        )
        deferred_specs = [
            {
                "kpi_name": kd.kpi_name,
                "operation": kd.business_formula,
                "measure_category": kd.measure_category,
                "required_inputs": kd.required_input_fields,
                "intended_target_layer": "CONSUMPTION_QUERY",
            }
            for kd in req.kpi_definitions
        ]
        cube_plan = CubeGenerationPlan(
            plan_id=f"{plan_id}-cube",
            target_system="S3D",
            source_view=cube_source_name,
            target_entity_type=CDSEntityType.VIEW_ENTITY,
            target_layer="CUBE",
            cube_name=cube_name,
            business_requirement=req.business_objective,
            grain=gap.detected_grain,
            template_name=cube_tmpls[0].template_id if cube_tmpls else "CUBE_STANDARD",
            header_annotations=[
                PlannedAnnotation(name="EndUserText.label", value=f"{req.business_domain} Analytical Cube", scope="HEADER", reason="Mandatory Cube label", rule_id="ANN_HEADER_ENDUSERTEXT_LABEL", mandatory=True),
                PlannedAnnotation(name="VDM.viewType", value="#COMPOSITE", scope="HEADER", reason="Cube uses VDM #COMPOSITE", rule_id="ANN_HEADER_VDM_VIEWTYPE", mandatory=True),
                PlannedAnnotation(name="Analytics.dataCategory", value="#CUBE", scope="HEADER", reason="Analytical Cube category", rule_id="ANN_HEADER_ANALYTICS_CUBE", mandatory=True),
                PlannedAnnotation(name="AccessControl.authorizationCheck", value="#CHECK", scope="HEADER", reason="Enforce DCL authorization", rule_id="ANN_HEADER_ACCESS_CONTROL", mandatory=True),
            ],
            parameters=cube_params,
            parameter_mappings={p.name: f"$parameters.{p.name}" for p in cube_params} if src_has_params else {},
            keys=cube_keys,
            dimensions=cube_dims,
            currency_references=cube_currs,
            quantity_references=cube_quans,
            measures=cube_measures,
            calculations=cube_calcs,
            dependencies=[cube_source_name],
            deferred_consumption_kpis=list(req.kpis),
            deferred_kpi_specs=deferred_specs,
            semantic_decisions=semantic_decisions or [],
            blocking_reasons=blocking,
        )
        objects.append(
            PlannedObjectSpec(
                object_name=cube_name,
                object_type="ANALYTICAL_CUBE",
                cds_layer="CUBE",
                business_purpose=f"Analytical Cube for {req.analytical_subject or req.business_domain}",
                source_objects=[cube_source_name],
                keys=cube_keys,
                dimensions=cube_dims,
                currency_references=cube_currs,
                quantity_references=cube_quans,
                measures=cube_measures,
                calculations=cube_calcs,
                parameters=cube_params,
                parameter_forwarding=cube_plan.parameter_mappings,
                dependencies=[cube_source_name],
                template_candidates=[t.template_id for t in cube_tmpls],
                authorization_policy={"check": "#CHECK"},
                functional_tests=[kd.kpi_name for kd in req.kpi_definitions],
            )
        )
        dependency_graph[cube_name] = [cube_source_name]

        # 5. Consumption Analytical Query (designed for direct SAC Live InA consumption)
        cons_name = self._clean_name(cube_name.removeprefix("ZI_").removesuffix("_CUBE"), "ZC_", "_Q")
        cons_tmpls = self.template_selector.select_for_object(
            cds_layer="CONSUMPTION",
            release=selected_release,
            has_parameters=bool(cons_params),
            has_formulas=bool(req.kpis),
            has_distinct_count=has_distinct,
            has_time_comparison=has_yoy,
        )
        objects.append(
            PlannedObjectSpec(
                object_name=cons_name,
                object_type="CONSUMPTION_QUERY",
                cds_layer="CONSUMPTION",
                entity_type=CDSEntityType.PROJECTION_VIEW,
                business_purpose=f"Analytical Query over {cube_name} (intended SAC Live InA data source)",
                source_objects=[cube_name],
                keys=cube_keys,
                dimensions=cube_dims,
                currency_references=cube_currs,
                quantity_references=cube_quans,
                measures=cube_measures + cube_calcs,
                parameters=cons_params,
                parameter_forwarding={p.name: f"$parameters.{p.name}" for p in cube_params},
                formulas=[kd.model_dump() for kd in req.kpi_definitions],
                dependencies=[cube_name],
                template_candidates=[t.template_id for t in cons_tmpls],
                authorization_policy={"check": "#NOT_ALLOWED", "inherited_from": cube_name},
                functional_tests=[kd.kpi_name for kd in req.kpi_definitions],
            )
        )
        dependency_graph[cons_name] = [cube_name]

        # 6. DCL Access Control Object (strictly requires approved PFCG mapping or verified inheritance entity)
        auth_cfg = dict(authorization_policy or {})
        dcl_stem = cube_name.removeprefix("ZI_").removesuffix("_CUBE")
        dcl_name = self._clean_name(dcl_stem, "ZDCL_", "")
        pfcg_obj = str(auth_cfg.get("pfcg_object") or "").strip()
        auth_fld = str(auth_cfg.get("auth_field") or "").strip()
        pfcg_fld = str(auth_cfg.get("pfcg_field") or "").strip()
        inh_ent = str(auth_cfg.get("inherit_from_entity") or "").strip()
        verified_inh = bool(auth_cfg.get("verified_inheritance_source", False))

        arch_auth_policy: dict[str, Any] = {"dcl_required": True, "dcl_object": dcl_name}
        if pfcg_obj and auth_fld and pfcg_fld:
            dcl_tmpls = self.template_selector.select_for_object(cds_layer="DCL", release=selected_release)
            dcl_pol = {
                "grant_select_on": cube_name,
                "pfcg_object": pfcg_obj,
                "auth_field": auth_fld,
                "pfcg_field": pfcg_fld,
            }
            objects.append(
                PlannedObjectSpec(
                    object_name=dcl_name,
                    object_type="DCL",
                    cds_layer="DCL",
                    business_purpose=f"CDS Access Control role protecting {cube_name} via PFCG {pfcg_obj}",
                    source_objects=[cube_name],
                    dependencies=[cube_name],
                    template_candidates=[t.template_id for t in dcl_tmpls],
                    authorization_policy=dcl_pol,
                )
            )
            dependency_graph[dcl_name] = [cube_name]
            arch_auth_policy.update({"status": "APPROVED", **dcl_pol})
        elif inh_ent and verified_inh:
            dcl_tmpls = self.template_selector.select_for_object(cds_layer="DCL", release=selected_release)
            dcl_pol = {
                "grant_select_on": cube_name,
                "inherit_from_entity": inh_ent,
                "verified_inheritance_source": True,
            }
            objects.append(
                PlannedObjectSpec(
                    object_name=dcl_name,
                    object_type="DCL",
                    cds_layer="DCL",
                    business_purpose=f"CDS Access Control role protecting {cube_name} inheriting from {inh_ent}",
                    source_objects=[cube_name],
                    dependencies=[cube_name],
                    template_candidates=[t.template_id for t in dcl_tmpls],
                    authorization_policy=dcl_pol,
                )
            )
            dependency_graph[dcl_name] = [cube_name]
            arch_auth_policy.update({"status": "APPROVED", **dcl_pol})
        else:
            arch_auth_policy.update({
                "status": "BLOCKED",
                "required_input": (
                    "Provide approved authorization_policy (pfcg_object, auth_field, pfcg_field) "
                    "or an existing DCL-enabled inheritance entity (inherit_from_entity with verified_inheritance_source=True)."
                ),
            })
            blocking.append(
                "AUTHORIZATION_METADATA_MISSING: No approved PFCG object/fields or verified DCL inheritance entity supplied; "
                "DCL planning is blocked (never invent PFCG objects or emit incomplete 'inheriting conditions from entity;')."
            )

        topo_order, topo_errors = self.topological_sort(dependency_graph)
        blocking.extend(topo_errors)

        param_errors = ParameterDependencyPlanner.validate_propagation([o.model_dump() for o in objects])
        if param_errors:
            warnings.extend(param_errors)

        param_matrix = [
            {
                "object_name": o.object_name,
                "cds_layer": o.cds_layer,
                "parameters": [p.name for p in o.parameters],
                "forwarding": o.parameter_forwarding,
            }
            for o in objects
            if o.parameters or o.parameter_forwarding
        ]

        return MultiLayerArchitecturePlan(
            plan_id=plan_id,
            target_system="S3D",
            selected_release=selected_release,
            business_requirement=req.business_objective,
            objects=objects,
            dependency_graph=dependency_graph,
            topological_order=topo_order,
            parameter_forwarding_matrix=param_matrix,
            cube_plans=[cube_plan],
            primary_cube_plan=cube_plan,
            authorization_policy=arch_auth_policy,
            sac_requirements=list(req.sac_requirements),
            release_compatibility="SUPPORTED",
            blocking_reasons=list(dict.fromkeys(blocking)),
            warnings=list(dict.fromkeys(warnings)),
        )
