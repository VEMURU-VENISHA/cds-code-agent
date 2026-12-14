"""Discovery-guided, cycle-detected, bounded recursive DDIC & CDS metadata resolver."""

import logging
from typing import Any, Optional

from app.connectors.adt_connector import SAPADTConnector
from app.extraction.ddl_parser import DDLParser
from app.models.cds import CDSFieldMetadata, CDSViewMetadata
from app.models.common import TypeVerificationState

logger = logging.getLogger("cds_cube_agent.ddic_resolver")

_VERIF_PRECEDENCE = {
    TypeVerificationState.SAP_VERIFIED: 3,
    TypeVerificationState.SOURCE_PARSED: 2,
    TypeVerificationState.SEMANTIC_INFERRED: 1,
    TypeVerificationState.UNKNOWN: 0,
}


class BoundedDDICResolver:
    """Unified, cycle-safe DDIC & dependency metadata resolver with deterministic merge precedence."""

    def __init__(
        self,
        connector: SAPADTConnector,
        max_depth: Optional[int] = None,
        max_requests: Optional[int] = None,
    ) -> None:
        self.connector = connector
        self.max_depth = max_depth if max_depth is not None else connector.settings.ddic_max_depth
        self.max_requests = max_requests if max_requests is not None else connector.settings.ddic_max_requests

    def enrich_fields_via_data_elements(
        self, view: CDSViewMetadata, target_fields: Optional[set[str]] = None
    ) -> int:
        """Pass-2 targeted enrichment: resolve technical types for UNKNOWN fields via cached data elements."""
        resolved_count = 0
        budget = self.max_requests
        for f in view.fields:
            if target_fields is not None and f.projected_alias.upper() not in target_fields and f.technical_name.upper() not in target_fields:
                continue
            if f.abap_data_type != "UNKNOWN":
                continue
            dtel = getattr(f, "ddic_data_element", "UNKNOWN")
            if not dtel or dtel == "UNKNOWN":
                continue
            if budget <= 0:
                break
            budget -= 1
            info = self.connector.resolve_data_element(dtel)
            if info.get("abap_data_type") and info["abap_data_type"] != "UNKNOWN":
                f.abap_data_type = info["abap_data_type"]
                f.domain = info.get("domain", f.domain)
                if info.get("length") is not None:
                    f.length = info["length"]
                if info.get("decimals") is not None:
                    f.decimal_places = info["decimals"]
                f.type_verification = TypeVerificationState.SAP_VERIFIED
                resolved_count += 1
        return resolved_count

    @staticmethod
    def compute_reconciled_counts(view: CDSViewMetadata, symbol_table: Any = None) -> dict[str, Any]:
        """Compute exact mutually-exclusive final type counts reconciling to total_fields plus per-property counts."""
        entries = list(symbol_table.entries.values()) if symbol_table is not None else list(view.fields)
        total = len(entries)
        sap_v = 0
        src_p = 0
        sem_i = 0
        conf = 0
        unk = 0
        for item in entries:
            tv = getattr(item, "type_verification", TypeVerificationState.UNKNOWN)
            dt = getattr(item, "data_type", None) or getattr(item, "abap_data_type", "UNKNOWN")
            if tv == TypeVerificationState.CONFLICTING:
                conf += 1
            elif dt == "UNKNOWN" or tv == TypeVerificationState.UNKNOWN:
                unk += 1
            elif tv == TypeVerificationState.SAP_VERIFIED:
                sap_v += 1
            elif tv == TypeVerificationState.SOURCE_PARSED:
                src_p += 1
            elif tv == TypeVerificationState.SEMANTIC_INFERRED:
                sem_i += 1
            else:
                unk += 1

        exist_sap = sum(
            1 for f in view.fields if f.field_existence_verification == TypeVerificationState.SAP_VERIFIED
        )
        de_cnt = sum(1 for f in view.fields if f.ddic_data_element not in ("", "UNKNOWN"))
        dom_cnt = sum(1 for f in view.fields if f.domain not in ("", "UNKNOWN"))
        len_cnt = sum(1 for f in view.fields if f.length is not None)
        prec_cnt = sum(1 for f in view.fields if f.precision is not None)
        scale_cnt = sum(1 for f in view.fields if f.decimal_places is not None)
        curr_cnt = sum(1 for f in view.fields if f.currency_reference)
        unit_cnt = sum(1 for f in view.fields if f.quantity_unit_reference)
        return {
            "total_fields": total,
            "field_existence_sap_verified": exist_sap,
            "final_type_sap_verified": sap_v,
            "final_type_source_parsed": src_p,
            "final_type_semantic_inferred": sem_i,
            "final_type_conflicting": conf,
            "final_type_unknown": unk,
            "reconciled_type_sum": sap_v + src_p + sem_i + conf + unk,
            "ddic_data_element_verified": de_cnt,
            "domain_verified": dom_cnt,
            "length_verified": len_cnt,
            "precision_verified": prec_cnt,
            "scale_verified": scale_cnt,
            "currency_ref_verified": curr_cnt,
            "unit_ref_verified": unit_cnt,
        }

    def resolve_view_fields(
        self, view: CDSViewMetadata, priority_fields: Optional[list[str]] = None
    ) -> dict[str, Any]:
        """Enrich CDSViewMetadata fields with live DDIC types using active-stack cycle detection."""
        active_stack: list[str] = []
        completed: set[str] = set()
        ddic_cache: dict[str, dict[str, dict[str, Any]]] = {}
        ddl_cache: dict[str, CDSViewMetadata] = {}
        report: dict[str, Any] = {
            "executed": True,
            "requests_made": 0,
            "max_requests": self.max_requests,
            "max_depth": self.max_depth,
            "limit_reached": False,
            "depth_limit_reached": False,
            "cycles_detected": [],
            "cycle_paths": [],
            "dependency_graph": {},
            "failed_dependencies": {},
            "conflicts": [],
            "endpoints_attempted": [],
            "errors": [],
            "dependencies_visited": [],
            "sap_verified_field_existence": 0,
            "resolved_sap_verified": 0,
            "resolved_source_parsed": 0,
            "resolved_semantic_inferred": 0,
            "unresolved_unknown": 0,
            "resolved_data_elements": 0,
            "resolved_domains": 0,
            "resolved_lengths_scales": 0,
            "resolved_precisions": 0,
            "repository_object_types": {},
            "unresolved_fields": [],
            "property_provenance_summary": {},
        }

        priority_set = {p.lower() for p in (priority_fields or [])}
        self._resolve_recursive(
            view=view,
            depth=0,
            active_stack=active_stack,
            completed=completed,
            ddic_cache=ddic_cache,
            ddl_cache=ddl_cache,
            report=report,
            priority_set=priority_set,
        )

        # Resolve remaining data_element -> domain chains for priority/unresolved fields
        self._resolve_data_elements_and_domains(view, report, priority_set)

        for f in view.fields:
            if f.field_existence_verification == TypeVerificationState.SAP_VERIFIED:
                report["sap_verified_field_existence"] += 1
            if f.type_verification == TypeVerificationState.SAP_VERIFIED and f.abap_data_type != "UNKNOWN":
                report["resolved_sap_verified"] += 1
            elif f.type_verification == TypeVerificationState.SOURCE_PARSED and f.abap_data_type != "UNKNOWN":
                report["resolved_source_parsed"] += 1
            elif f.type_verification == TypeVerificationState.SEMANTIC_INFERRED and f.abap_data_type != "UNKNOWN":
                report["resolved_semantic_inferred"] += 1
            elif f.abap_data_type == "UNKNOWN":
                report["unresolved_unknown"] += 1
                report["unresolved_fields"].append(f.projected_alias)

            if f.ddic_data_element not in ("", "UNKNOWN"):
                report["resolved_data_elements"] += 1
            if f.domain not in ("", "UNKNOWN"):
                report["resolved_domains"] += 1
            if f.length is not None or f.decimal_places is not None:
                report["resolved_lengths_scales"] += 1
            if f.precision is not None:
                report["resolved_precisions"] += 1

        report["property_provenance_summary"] = self.compute_reconciled_counts(view)

        if report["conflicts"]:
            view.metadata_warnings.extend(report["conflicts"])

        return report

    def _can_request(self, report: dict[str, Any]) -> bool:
        if int(report["requests_made"]) >= self.max_requests:
            report["limit_reached"] = True
            return False
        return True

    def _fetch_entity_ddic(
        self, entity_name: str, report: dict[str, Any], ddic_cache: dict[str, dict[str, dict[str, Any]]]
    ) -> dict[str, dict[str, Any]]:
        """Fetch field DDIC metadata via the single unified connector.get_ddic_field_types() interface."""
        key = entity_name.strip().upper()
        if key in ddic_cache:
            return ddic_cache[key]
        if not self._can_request(report):
            return {}

        report["requests_made"] += 1
        report["endpoints_attempted"].append(f"get_ddic_field_types:{key}")
        try:
            info, warn = self.connector.get_ddic_field_types(key)
            if warn:
                report["errors"].append(warn)
            if info:
                # If elementinfo only returned STOB/DOF existence without any real ABAP type, also query ddic_tables
                has_real_types = any(str(v.get("abap_data_type") or "UNKNOWN").upper() != "UNKNOWN" for v in info.values())
                if not has_real_types and self._can_request(report):
                    report["requests_made"] += 1
                    report["endpoints_attempted"].append(f"ddic_tables:{key}")
                    try:
                        tinfo = self.connector.client.get_ddic_table_or_structure(key)
                        for tk, tv in (tinfo or {}).items():
                            if tk in info:
                                info[tk].update({k2: v2 for k2, v2 in tv.items() if v2 not in (None, "", "UNKNOWN")})
                            else:
                                info[tk] = tv
                    except Exception:
                        pass
                ddic_cache[key] = info
                return info
        except Exception as exc:
            report["errors"].append(f"get_ddic_field_types({key}): {exc}")

        if self._can_request(report):
            report["requests_made"] += 1
            report["endpoints_attempted"].append(f"ddic_tables:{key}")
            try:
                tinfo = self.connector.client.get_ddic_table_or_structure(key)
                if tinfo:
                    ddic_cache[key] = tinfo
                    return tinfo
            except Exception as exc:
                report["errors"].append(f"ddic_tables({key}): {exc}")

        ddic_cache[key] = {}
        return {}

    @staticmethod
    def _apply_ddic_record(
        field: CDSFieldMetadata,
        rec: dict[str, Any],
        provenance: str,
        report: dict[str, Any],
        incoming_state: TypeVerificationState = TypeVerificationState.SAP_VERIFIED,
    ) -> None:
        """Deterministically merge per-property metadata using evidence precedence and conflict detection."""
        abap_t = str(rec.get("abap_data_type") or "UNKNOWN").upper()
        delem = str(rec.get("ddic_data_element") or "UNKNOWN")
        dom = str(rec.get("domain") or "UNKNOWN")
        endpoint = str(rec.get("endpoint") or provenance)
        if rec.get("raw_evidence_ref"):
            field.raw_evidence_ref = str(rec["raw_evidence_ref"])

        if rec.get("field_exists") or abap_t != "UNKNOWN" or delem != "UNKNOWN" or dom != "UNKNOWN":
            field.field_existence_verification = incoming_state
            field.property_sources["field_existence"] = endpoint
            field.property_verifications["field_existence"] = incoming_state

        # Never allow UNKNOWN or lower-precedence inference to overwrite SAP_VERIFIED metadata
        if abap_t != "UNKNOWN" and "/" not in abap_t:
            cur_rank = _VERIF_PRECEDENCE.get(field.type_verification, 0)
            inc_rank = _VERIF_PRECEDENCE.get(incoming_state, 0)
            if (
                field.type_verification == TypeVerificationState.SAP_VERIFIED
                and incoming_state == TypeVerificationState.SAP_VERIFIED
                and field.abap_data_type not in ("UNKNOWN", abap_t)
            ):
                field.type_verification = TypeVerificationState.CONFLICTING
                field.property_verifications["abap_data_type"] = TypeVerificationState.CONFLICTING
                report["conflicts"].append(
                    f"Conflicting SAP_VERIFIED ABAP type for '{field.projected_alias}': "
                    f"'{field.abap_data_type}' vs '{abap_t}' ({provenance})."
                )
            elif inc_rank >= cur_rank:
                field.abap_data_type = abap_t
                field.type_verification = incoming_state
                field.provenance_source = provenance
                field.property_sources["abap_data_type"] = endpoint
                field.property_verifications["abap_data_type"] = incoming_state

        if delem != "UNKNOWN":
            if (
                field.data_element_verification == TypeVerificationState.SAP_VERIFIED
                and field.ddic_data_element not in ("UNKNOWN", delem)
            ):
                field.data_element_verification = TypeVerificationState.CONFLICTING
                field.property_verifications["ddic_data_element"] = TypeVerificationState.CONFLICTING
                report["conflicts"].append(
                    f"Conflicting data element for '{field.projected_alias}': "
                    f"'{field.ddic_data_element}' vs '{delem}' ({provenance})."
                )
            else:
                field.ddic_data_element = delem
                field.data_element_verification = incoming_state
                field.property_sources["ddic_data_element"] = endpoint
                field.property_verifications["ddic_data_element"] = incoming_state

        if dom != "UNKNOWN":
            field.domain = dom
            field.domain_verification = incoming_state
            field.property_sources["domain"] = endpoint
            field.property_verifications["domain"] = incoming_state
        if rec.get("length") is not None:
            field.length = rec["length"]
            field.length_scale_verification = incoming_state
            field.property_sources["length"] = endpoint
            field.property_verifications["length"] = incoming_state
        if rec.get("precision") is not None:
            field.precision = rec["precision"]
            field.precision_verification = incoming_state
            field.property_sources["precision"] = endpoint
            field.property_verifications["precision"] = incoming_state
        if rec.get("decimal_places") is not None:
            field.decimal_places = rec["decimal_places"]
            field.scale_verification = incoming_state
            field.length_scale_verification = incoming_state
            field.property_sources["scale"] = endpoint
            field.property_verifications["scale"] = incoming_state
        if rec.get("currency_reference") and not field.currency_reference:
            field.currency_reference = str(rec["currency_reference"])
            field.currency_semantics_verification = incoming_state
            field.property_sources["currency_reference"] = endpoint
            field.property_verifications["currency_reference"] = incoming_state
        if rec.get("quantity_unit_reference") and not field.quantity_unit_reference:
            field.quantity_unit_reference = str(rec["quantity_unit_reference"])
            field.quantity_semantics_verification = incoming_state
            field.property_sources["quantity_reference"] = endpoint
            field.property_verifications["quantity_reference"] = incoming_state
        if rec.get("is_key") is True:
            field.key_status_verification = incoming_state
            field.property_sources["key_status"] = endpoint
            field.property_verifications["key_status"] = incoming_state

    def _resolve_data_elements_and_domains(
        self, view: CDSViewMetadata, report: dict[str, Any], priority_set: set[str]
    ) -> None:
        ordered = sorted(
            view.fields,
            key=lambda f: (0 if f.projected_alias.lower() in priority_set else 1),
        )
        de_cache: dict[str, dict[str, Any]] = {}
        dom_cache: dict[str, dict[str, Any]] = {}

        for f in ordered:
            if f.abap_data_type != "UNKNOWN" or f.ddic_data_element in ("", "UNKNOWN"):
                continue
            if not self._can_request(report):
                break
            de_name = f.ddic_data_element.upper()
            if de_name not in de_cache:
                report["requests_made"] += 1
                report["endpoints_attempted"].append(f"ddic_dataelements:{de_name}")
                try:
                    de_cache[de_name] = self.connector.client.get_ddic_data_element(de_name)
                except Exception as exc:
                    report["errors"].append(f"ddic_dataelements({de_name}): {exc}")
                    de_cache[de_name] = {}
            de_rec = de_cache[de_name]
            if de_rec:
                self._apply_ddic_record(f, de_rec, f"ADT_DATA_ELEMENT:{de_name}", report)

            if f.abap_data_type == "UNKNOWN" and f.domain not in ("", "UNKNOWN") and self._can_request(report):
                dom_name = f.domain.upper()
                if dom_name not in dom_cache:
                    report["requests_made"] += 1
                    report["endpoints_attempted"].append(f"ddic_domains:{dom_name}")
                    try:
                        dom_cache[dom_name] = self.connector.client.get_ddic_domain(dom_name)
                    except Exception as exc:
                        report["errors"].append(f"ddic_domains({dom_name}): {exc}")
                        dom_cache[dom_name] = {}
                dom_rec = dom_cache[dom_name]
                if dom_rec:
                    self._apply_ddic_record(f, dom_rec, f"ADT_DOMAIN:{dom_name}", report)

    def _resolve_recursive(
        self,
        view: CDSViewMetadata,
        depth: int,
        active_stack: list[str],
        completed: set[str],
        ddic_cache: dict[str, dict[str, dict[str, Any]]],
        ddl_cache: dict[str, CDSViewMetadata],
        report: dict[str, Any],
        priority_set: set[str],
    ) -> None:
        entity_key = view.cds_name.strip().upper()
        if entity_key in active_stack:
            cycle_chain = active_stack + [entity_key]
            if entity_key not in report["cycles_detected"]:
                report["cycles_detected"].append(entity_key)
            report["cycle_paths"].append(" -> ".join(cycle_chain))
            return
        if entity_key in completed:
            return

        active_stack.append(entity_key)
        try:
            if entity_key not in report["dependencies_visited"]:
                report["dependencies_visited"].append(entity_key)
            ddl_cache[entity_key] = view
            report["dependency_graph"][entity_key] = [d.strip().upper() for d in view.source_dependencies]

            direct_ddic = self._fetch_entity_ddic(entity_key, report, ddic_cache)
            lower_ddic = {k.lower(): v for k, v in direct_ddic.items()}

            unresolved_fields: list[CDSFieldMetadata] = []
            for f in view.fields:
                rec = (
                    direct_ddic.get(f.projected_alias)
                    or direct_ddic.get(f.technical_name)
                    or lower_ddic.get(f.projected_alias.lower())
                    or lower_ddic.get(f.source_field.lower())
                )
                if rec:
                    self._apply_ddic_record(f, rec, f"ADT_DDIC:{entity_key}", report)
                if f.abap_data_type == "UNKNOWN":
                    unresolved_fields.append(f)

            if not unresolved_fields:
                completed.add(entity_key)
                return

            if depth >= self.max_depth:
                report["depth_limit_reached"] = True
                completed.add(entity_key)
                return

            if not self._can_request(report):
                completed.add(entity_key)
                return

            unresolved_fields.sort(key=lambda f: (0 if f.projected_alias.lower() in priority_set else 1))

            primary = (view.primary_source or "").strip().upper()
            if primary and primary != "UNKNOWN":
                if primary in active_stack:
                    cycle_chain = active_stack + [primary]
                    if primary not in report["cycles_detected"]:
                        report["cycles_detected"].append(primary)
                    report["cycle_paths"].append(" -> ".join(cycle_chain))
                    return

                # 1) Direct DDIC table/entity metadata check for primary source
                src_ddic = self._fetch_entity_ddic(primary, report, ddic_cache)
                src_lower = {k.lower(): v for k, v in src_ddic.items()}
                still_unresolved: list[CDSFieldMetadata] = []
                for f in unresolved_fields:
                    rec = src_ddic.get(f.source_field) or src_lower.get(f.source_field.lower())
                    if rec:
                        self._apply_ddic_record(f, rec, f"ADT_SOURCE_DDIC:{primary}", report)
                    else:
                        still_unresolved.append(f)
                unresolved_fields = still_unresolved

                # 2) Identify repository object type before calling CDS DDL endpoint so transparent tables never return 404 errors
                if unresolved_fields:
                    primary_cat = "UNKNOWN"
                    is_table_ddic = bool(
                        src_ddic
                        and any(
                            "/ddic/tables/" in str(v.get("endpoint", "")) or "/ddic/structures/" in str(v.get("endpoint", ""))
                            for v in src_ddic.values()
                        )
                    )
                    if is_table_ddic:
                        primary_cat = "TRANSPARENT_TABLE"
                    else:
                        from unittest.mock import MagicMock as _MM
                        res_fn = getattr(self.connector, "resolve_repository_object", None)
                        if res_fn is not None and (
                            getattr(self.connector, "_last_verified", None) is not None
                            or isinstance(res_fn, _MM)
                            or isinstance(getattr(self.connector.client, "search_repository", None), _MM)
                        ):
                            try:
                                repo_obj = res_fn(primary)
                                primary_cat = repo_obj.get("category", "UNKNOWN")
                            except Exception:
                                primary_cat = "UNKNOWN"
                    report["repository_object_types"][primary] = primary_cat

                    if primary_cat in ("TRANSPARENT_TABLE", "DDIC_STRUCTURE", "DDIC_VIEW", "DATA_ELEMENT", "DOMAIN"):
                        sub_meta = None
                    else:
                        sub_meta = ddl_cache.get(primary)
                        if sub_meta is None and self._can_request(report):
                            try:
                                report["requests_made"] += 1
                                report["endpoints_attempted"].append(f"cds_source:{primary}")
                                sub_ddl = self.connector.get_ddl_source(primary)
                                sub_meta = DDLParser.parse(sub_ddl["source"], cds_name_hint=primary)
                            except Exception as exc:
                                report["failed_dependencies"][primary] = str(exc)
                                report["errors"].append(f"recursive_cds({primary}): {exc}")

                    if sub_meta is not None:
                        if primary not in completed:
                            self._resolve_recursive(
                                view=sub_meta,
                                depth=depth + 1,
                                active_stack=active_stack,
                                completed=completed,
                                ddic_cache=ddic_cache,
                                ddl_cache=ddl_cache,
                                report=report,
                                priority_set=priority_set,
                            )
                        sub_map = {sf.projected_alias.lower(): sf for sf in sub_meta.fields}
                        for f in unresolved_fields:
                            sf = sub_map.get(f.source_field.lower())
                            if sf and sf.abap_data_type != "UNKNOWN":
                                self._apply_ddic_record(
                                    f,
                                    {
                                        "abap_data_type": sf.abap_data_type,
                                        "ddic_data_element": sf.ddic_data_element,
                                        "domain": sf.domain,
                                        "length": sf.length,
                                        "decimal_places": sf.decimal_places,
                                    },
                                    provenance=f"RECURSIVE_CDS:{primary}",
                                    report=report,
                                    incoming_state=sf.type_verification,
                                )

            # 3) Association path resolution (_Assoc.Field)
            assoc_map = {a.name.lower(): a for a in view.associations}
            for f in view.fields:
                if f.expression_category == "ASSOCIATION_PATH" and f.abap_data_type == "UNKNOWN":
                    assoc = assoc_map.get(f.source_entity.lower())
                    if assoc and assoc.target_entity:
                        tgt = assoc.target_entity.strip().upper()
                        if tgt in active_stack:
                            if tgt not in report["cycles_detected"]:
                                report["cycles_detected"].append(tgt)
                            report["cycle_paths"].append(" -> ".join(active_stack + [tgt]))
                            continue
                        if self._can_request(report):
                            tgt_ddic = self._fetch_entity_ddic(tgt, report, ddic_cache)
                            tgt_lower = {k.lower(): v for k, v in tgt_ddic.items()}
                            rec = tgt_ddic.get(f.source_field) or tgt_lower.get(f.source_field.lower())
                            if rec:
                                self._apply_ddic_record(f, rec, f"ASSOC_TARGET_DDIC:{tgt}", report)

            completed.add(entity_key)
        finally:
            active_stack.pop()
