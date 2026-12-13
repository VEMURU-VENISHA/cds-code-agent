"""RelationshipDiscoveryService: DDIC FK, check-table, primary-key, and CDS association graph (Phase 8)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Optional

from app.models.common import VerificationStatus
from app.models.table import (
    RelationshipEdge,
    RelationshipGraphResult,
    RelationshipRisk,
    TableMetadataRecord,
)


class RelationshipDiscoveryService:
    """Discovers verified table relationships and flags fan-out, cycle, language, and grain risks."""

    @staticmethod
    def _detect_cycles(adj: dict[str, list[str]]) -> list[list[str]]:
        cycles: list[list[str]] = []
        visited: set[str] = set()
        stack: list[str] = []
        on_stack: set[str] = set()

        def dfs(node: str) -> None:
            visited.add(node)
            stack.append(node)
            on_stack.add(node)
            for nxt in adj.get(node, []):
                if nxt not in visited:
                    dfs(nxt)
                elif nxt in on_stack:
                    idx = stack.index(nxt)
                    cycles.append(stack[idx:] + [nxt])
            stack.pop()
            on_stack.remove(node)

        for n in adj:
            if n not in visited:
                dfs(n)
        return cycles

    @classmethod
    def discover(
        cls,
        table_records: list[TableMetadataRecord],
        selected_tables: Optional[list[str]] = None,
        connector: Any = None,
    ) -> RelationshipGraphResult:
        """Build relationship graph across selected tables using verified DDIC FKs, keys, and CDS metadata."""
        selected_set = {t.upper() for t in (selected_tables or [r.table_name for r in table_records])}
        records = [r for r in table_records if r.table_name.upper() in selected_set]
        by_name = {r.table_name.upper(): r for r in records}
        nodes = [r.table_name.upper() for r in records]
        edges: list[RelationshipEdge] = []
        risks: list[RelationshipRisk] = []
        seen_pairs: set[tuple[str, str, tuple[str, ...]]] = set()

        # 1. Explicit DDIC Foreign Keys & Check Tables (grouped per source->target table pair so composite FKs stay intact)
        for src in records:
            src_name = src.table_name.upper()
            src_fields_by_name = {f.field_name.upper(): f for f in src.fields}

            fks_by_target: dict[str, list[tuple[str, str]]] = {}
            for fk in src.foreign_keys:
                tgt_name = str(fk.get("target_table", "")).upper()
                if tgt_name not in by_name or tgt_name == src_name:
                    continue
                src_fld = str(fk.get("source_field", "")).upper()
                tgt_fld = str(fk.get("target_field") or src_fld).upper()
                fks_by_target.setdefault(tgt_name, []).append((src_fld, tgt_fld))

            for tgt_name, fk_pairs in fks_by_target.items():
                tgt = by_name[tgt_name]
                tgt_pks = [k for k in tgt.primary_keys if k not in ("MANDT", "CLIENT")]
                src_flds: list[str] = []
                tgt_flds: list[str] = []
                for s_f, t_f in fk_pairs:
                    if t_f not in tgt_flds:
                        src_flds.append(s_f)
                        tgt_flds.append(t_f)

                for pk in tgt_pks:
                    if pk in tgt_flds:
                        continue
                    if pk in src_fields_by_name and (
                        src_fields_by_name[pk].is_foreign_key
                        or src_fields_by_name[pk].is_key
                        or src_fields_by_name[pk].data_element == next(
                            (tf.data_element for tf in tgt.fields if tf.field_name == pk), "UNKNOWN"
                        )
                    ):
                        src_flds.append(pk)
                        tgt_flds.append(pk)

                sig = (src_name, tgt_name, tuple(src_flds))
                if sig in seen_pairs:
                    continue
                seen_pairs.add(sig)

                # Language-dependent text table check
                tgt_has_lang = any(f.is_language for f in tgt.fields)
                lang_field = next((f.field_name for f in tgt.fields if f.is_language), None)
                conditions = [f"{src_name}.{sf} = {tgt_name}.{tf}" for sf, tf in zip(src_flds, tgt_flds)]
                lang_handling = None
                if tgt_has_lang and lang_field:
                    conditions.append(f"{tgt_name}.{lang_field} = $session.system_language")
                    lang_handling = f"Filter {tgt_name}.{lang_field} = $session.system_language to prevent multi-language row multiplication"

                tgt_non_lang_pks = [pk for pk in tgt_pks if pk != lang_field]
                src_non_lang_pks = [k for k in src.primary_keys if k not in ("MANDT", "CLIENT") and not any(f.field_name == k and f.is_language for f in src.fields)]
                all_tgt_pks_covered = bool(tgt_non_lang_pks) and all(pk in tgt_flds for pk in tgt_non_lang_pks)
                src_has_finer_grain = (
                    any(f.abap_data_type in ("CURR", "QUAN") for f in src.fields)
                    and any(f.abap_data_type in ("CURR", "QUAN") for f in tgt.fields)
                    and len(src_non_lang_pks) > len(tgt_non_lang_pks)
                )
                cardinality = "0..1" if all_tgt_pks_covered else "0..*"
                grain_impact = "MAY_MULTIPLY" if (not all_tgt_pks_covered or src_has_finer_grain) else "PRESERVED"
                dup_risk = "HIGH" if src_has_finer_grain else ("NONE" if all_tgt_pks_covered else "MEDIUM")

                if src_has_finer_grain:
                    risks.append(
                        RelationshipRisk(
                            risk_type="GRAIN_MISMATCH_FANOUT",
                            severity="WARNING",
                            affected_tables=[src_name, tgt_name],
                            description=(
                                f"Both {src_name} (PK={src_non_lang_pks}) and {tgt_name} (PK={tgt_non_lang_pks}) contain measures at different grains; "
                                f"direct join duplicates {tgt_name} measures across finer {src_name} rows."
                            ),
                            recommendation=f"Use separate-fact UNION ALL or pre-aggregate {src_name} before joining {tgt_name}.",
                        )
                    )
                elif not all_tgt_pks_covered and tgt_non_lang_pks:
                    risks.append(
                        RelationshipRisk(
                            risk_type="INCOMPLETE_JOIN_KEYS_FANOUT",
                            severity="WARNING",
                            affected_tables=[src_name, tgt_name],
                            description=(
                                f"Join from {src_name} to {tgt_name} covers {tgt_flds} out of target PK {tgt_non_lang_pks}; "
                                "may multiply measures if target rows are not unique."
                            ),
                            recommendation=f"Use association or pre-aggregate {tgt_name} before joining.",
                        )
                    )

                edges.append(
                    RelationshipEdge(
                        source_table=src_name,
                        target_table=tgt_name,
                        source_fields=src_flds,
                        target_fields=tgt_flds,
                        join_conditions=conditions,
                        join_type="LEFT OUTER",
                        association_name=f"_{tgt_name.title().replace('_', '')}",
                        proposed_cardinality=cardinality,
                        cardinality_evidence=(
                            f"Target primary key(s) {tgt_non_lang_pks} matched by DDIC FK"
                            if all_tgt_pks_covered
                            else f"Partial key match against target PK {tgt_non_lang_pks}"
                        ),
                        client_handling="Implicit client handling in ABAP CDS view entity" if tgt.client_dependent else "Cross-client / standard",
                        language_handling=lang_handling,
                        optionality="OPTIONAL",
                        null_handling="LEFT OUTER preserves primary transactional rows",
                        grain_impact=grain_impact,
                        duplicate_record_risk=dup_risk,
                        relationship_evidence=[f"DDIC FK {src_name}.{s_f} -> {tgt_name}.{t_f}" for s_f, t_f in fk_pairs],
                        verification_status=VerificationStatus.SAP_VERIFIED
                        if src.verification_status == VerificationStatus.SAP_VERIFIED
                        else VerificationStatus.REFERENCE_VERIFIED,
                    )
                )

        # 2. Composite Primary Key / Data-Element Verified Links (never match non-key plain field names alone)
        for i, a in enumerate(records):
            for b in records[i + 1 :]:
                an, bn = a.table_name.upper(), b.table_name.upper()
                if any((e.source_table == an and e.target_table == bn) or (e.source_table == bn and e.target_table == an) for e in edges):
                    continue
                a_pks = [k for k in a.primary_keys if k not in ("MANDT", "CLIENT")]
                b_pks = [k for k in b.primary_keys if k not in ("MANDT", "CLIENT")]
                if not a_pks or not b_pks:
                    continue

                a_fields = {f.field_name: f for f in a.fields}
                b_fields = {f.field_name: f for f in b.fields}
                # Check if B's full primary key is embedded in A's primary/FK/data-element fields
                b_in_a = [
                    pk
                    for pk in b_pks
                    if pk in a_fields
                    and (
                        a_fields[pk].is_key
                        or a_fields[pk].is_foreign_key
                        or (
                            a_fields[pk].data_element != "UNKNOWN"
                            and a_fields[pk].data_element == b_fields[pk].data_element
                        )
                    )
                ]
                a_in_b = [
                    pk
                    for pk in a_pks
                    if pk in b_fields
                    and (
                        b_fields[pk].is_key
                        or b_fields[pk].is_foreign_key
                        or (
                            b_fields[pk].data_element != "UNKNOWN"
                            and b_fields[pk].data_element == a_fields[pk].data_element
                        )
                    )
                ]

                src_rec, tgt_rec, shared_pks = (None, None, [])
                if len(b_in_a) == len(b_pks):
                    src_rec, tgt_rec, shared_pks = a, b, b_pks
                elif len(a_in_b) == len(a_pks):
                    src_rec, tgt_rec, shared_pks = b, a, a_pks
                else:
                    # Handle language-dependent TEXT tables where language key (SPRAS/LANGU) is filtered via $session.system_language
                    b_non_lang = [f.field_name for f in b.fields if f.is_key and not f.is_language and f.field_name not in ("MANDT", "CLIENT")]
                    a_non_lang = [f.field_name for f in a.fields if f.is_key and not f.is_language and f.field_name not in ("MANDT", "CLIENT")]
                    if b_non_lang and len(b_non_lang) < len(b_pks) and all(pk in b_in_a for pk in b_non_lang):
                        src_rec, tgt_rec, shared_pks = a, b, b_non_lang
                    elif a_non_lang and len(a_non_lang) < len(a_pks) and all(pk in a_in_b for pk in a_non_lang):
                        src_rec, tgt_rec, shared_pks = b, a, a_non_lang

                if src_rec and tgt_rec and shared_pks:
                    sn, tn = src_rec.table_name.upper(), tgt_rec.table_name.upper()
                    tgt_has_lang = any(f.is_language for f in tgt_rec.fields)
                    lang_field = next((f.field_name for f in tgt_rec.fields if f.is_language), None)
                    conds = [f"{sn}.{k} = {tn}.{k}" for k in shared_pks]
                    if tgt_has_lang and lang_field:
                        conds.append(f"{tn}.{lang_field} = $session.system_language")
                    edges.append(
                        RelationshipEdge(
                            source_table=sn,
                            target_table=tn,
                            source_fields=shared_pks,
                            target_fields=shared_pks,
                            join_conditions=conds,
                            join_type="LEFT OUTER",
                            association_name=f"_{tn.title().replace('_', '')}",
                            proposed_cardinality="0..1",
                            cardinality_evidence=f"Target full PK {shared_pks} verified by key & data-element alignment",
                            language_handling=f"Filter {tn}.{lang_field} = $session.system_language" if lang_field else None,
                            grain_impact="PRESERVED",
                            duplicate_record_risk="NONE",
                            relationship_evidence=[f"Composite PK/DataElement alignment on {shared_pks}"],
                            verification_status=VerificationStatus.REFERENCE_VERIFIED,
                        )
                    )

        # 3. Graph diagnostics: disconnected nodes, cycles, ambiguous multiple paths
        connected: set[str] = set()
        adj: dict[str, list[str]] = defaultdict(list)
        pair_counts: dict[tuple[str, str], int] = defaultdict(int)
        for e in edges:
            connected.add(e.source_table)
            connected.add(e.target_table)
            adj[e.source_table].append(e.target_table)
            pair_counts[(e.source_table, e.target_table)] += 1

        disconnected = [n for n in nodes if len(nodes) > 1 and n not in connected]
        for dn in disconnected:
            risks.append(
                RelationshipRisk(
                    risk_type="DISCONNECTED_TABLE",
                    severity="WARNING",
                    affected_tables=[dn],
                    description=f"Selected table '{dn}' has no verified foreign-key or primary-key link to other selected tables.",
                    recommendation="Either specify an explicit join/bridge table or exclude if unneeded.",
                )
            )

        cycles = cls._detect_cycles(adj)
        for cyc in cycles:
            risks.append(
                RelationshipRisk(
                    risk_type="CIRCULAR_DEPENDENCY",
                    severity="ERROR",
                    affected_tables=cyc,
                    description=f"Circular relationship path detected: {' -> '.join(cyc)}.",
                    recommendation="Break cycle by removing redundant reverse association.",
                )
            )

        ambiguous = [
            {"source": k[0], "target": k[1], "path_count": cnt}
            for k, cnt in pair_counts.items()
            if cnt > 1
        ]
        for amb in ambiguous:
            risks.append(
                RelationshipRisk(
                    risk_type="AMBIGUOUS_JOIN_PATH",
                    severity="WARNING",
                    affected_tables=[amb["source"], amb["target"]],
                    description=f"Multiple candidate join paths ({amb['path_count']}) between {amb['source']} and {amb['target']}.",
                    recommendation="Select the intended business role join explicitly during plan review.",
                )
            )

        has_blocking = any(r.severity == "ERROR" for r in risks)
        return RelationshipGraphResult(
            nodes=nodes,
            edges=edges,
            disconnected_tables=disconnected,
            circular_dependencies=cycles,
            ambiguous_paths=ambiguous,
            risks=risks,
            has_blocking_risks=has_blocking,
            sap_uniqueness_checks_run=False,
        )
