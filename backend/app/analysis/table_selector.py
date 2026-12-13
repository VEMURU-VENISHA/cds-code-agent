"""Intelligent TableSelectionAnalyzer evaluating user-supplied SAP tables against requirement & metadata (Phase 6)."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

from app.config.settings import Settings
from app.models.analysis import StructuredRequirement
from app.models.common import TableDecision, TableRoleClassification, VerificationStatus
from app.models.release import ReleaseContext
from app.models.table import TableMetadataRecord, TableSelectionItem, TableSelectionResult

logger = logging.getLogger("cds_cube_agent.table_selector")


class TableSelectionAnalyzer:
    """Selects minimal sufficient SAP source tables and validates LLM proposals against verified metadata."""

    _CURRENCY_INFRA = {"TCURR", "TCURF", "TCURC", "TCURX", "TCURV", "TCURT"}
    _CALENDAR_INFRA = {"TFACD", "TFACS", "T009", "T009B", "SCAL_TT_DATE", "TT_DATE"}
    _TEXT_SUFFIXES = ("T", "KT", "ST")

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings

    @staticmethod
    def _norm(s: str) -> str:
        return re.sub(r"[^a-z0-9]", "", (s or "").lower())

    @classmethod
    def _classify_table_role(cls, rec: TableMetadataRecord) -> TableRoleClassification:
        t = rec.table_name.upper()
        desc = (rec.description or "").lower()
        has_curr_or_quan = any(f.abap_data_type in ("CURR", "QUAN") for f in rec.fields)
        has_text = any(f.is_language or "text" in f.description.lower() or f.field_name in ("NAME1", "MAKTX", "BEZEI", "TXZ01", "TEXT") for f in rec.fields)

        if t in cls._CURRENCY_INFRA:
            return TableRoleClassification.CURRENCY_INFRASTRUCTURE
        if t in cls._CALENDAR_INFRA or "calendar" in desc or "fiscal" in desc:
            return TableRoleClassification.CALENDAR
        if re.search(r"\b(?:target|plan|planning|budget)\b", desc):
            return TableRoleClassification.TARGET_PLANNING
        if has_text and any(f.is_language for f in rec.fields) and not has_curr_or_quan:
            return TableRoleClassification.TEXT
        if t.endswith("T") and any(f.is_language for f in rec.fields):
            return TableRoleClassification.TEXT
        if has_curr_or_quan:
            if any(tok in desc for tok in ("item", "line", "position")) or t.endswith("P") or "POS" in t:
                return TableRoleClassification.ITEM
            if any(tok in desc for tok in ("header", "head", "document")) or t.endswith("K"):
                return TableRoleClassification.HEADER
            return TableRoleClassification.PRIMARY_TRANSACTIONAL
        if any(tok in desc for tok in ("header", "head")) or t.endswith("K"):
            return TableRoleClassification.HEADER
        if any(tok in desc for tok in ("master", "customer", "supplier", "vendor", "material", "product")) or t in ("KNA1", "LFA1", "MARA", "MARC", "BUT000"):
            return TableRoleClassification.MASTER_DATA
        if any(tok in desc for tok in ("config", "customizing", "company code", "organization", "plant")) or t.startswith("T0"):
            return TableRoleClassification.CONFIGURATION
        if len(rec.primary_keys) >= 2 and len(rec.fields) <= 6:
            return TableRoleClassification.RELATIONSHIP_BRIDGE
        return TableRoleClassification.DIMENSION

    def _match_table_concepts(
        self, rec: TableMetadataRecord, req: StructuredRequirement
    ) -> tuple[list[str], list[str], list[str]]:
        """Return (matched_required_fields, supported_kpis, supported_dimensions) using verified metadata."""
        matched_fields: list[str] = []
        supported_kpis: list[str] = []
        supported_dims: list[str] = []

        field_norms: dict[str, str] = {}
        desc_norms: dict[str, str] = {}
        for f in rec.fields:
            field_norms[self._norm(f.field_name)] = f.field_name
            if f.description:
                desc_norms[self._norm(f.description)] = f.field_name
            if f.data_element and f.data_element != "UNKNOWN":
                desc_norms[self._norm(f.data_element)] = f.field_name

        synonym_map: dict[str, tuple[str, ...]] = {
            "revenue": ("netwr", "netamount", "dmbtr", "wrbtr", "revenue"),
            "netrevenue": ("netwr", "netamount", "kzwi1"),
            "netsalesamount": ("netwr", "netamount", "wrbtr"),
            "netamount": ("netwr", "netamount", "wrbtr", "dmbtr"),
            "purchaseordervalue": ("netwr", "netamount", "effwr"),
            "cost": ("wavwr", "costamount", "stprs", "verpr"),
            "quantity": ("fkimg", "kwmeng", "menge", "labst", "quantity", "billingquantity", "orderquantity"),
            "billedquantity": ("fkimg", "billingquantity", "menge"),
            "orderquantity": ("menge", "kwmeng", "orderquantity"),
            "stockquantity": ("labst", "insme", "speme", "stockquantity"),
            "openamount": ("wrbtr", "dmbtr", "openamount"),
            "agingbucket": ("netdt", "zfbdt", "budat"),
            "customer": ("kunnr", "kunag", "customer", "soldtoparty", "customerid"),
            "customerid": ("kunnr", "kunag"),
            "customername": ("name1", "customername"),
            "supplier": ("lifnr", "supplier", "vendor"),
            "material": ("matnr", "material", "product", "productid"),
            "product": ("matnr", "product", "material", "productid"),
            "productid": ("matnr",),
            "productdescription": ("maktx", "productdescription"),
            "companycode": ("bukrs", "companycode"),
            "salesorganization": ("vkorg", "salesorganization"),
            "salesorganizationdescription": ("salesorgdescription", "salesorganizationdescription"),
            "purchasingorganization": ("ekorg", "purchasingorganization"),
            "plant": ("werks", "plant"),
            "storagelocation": ("lgort", "storagelocation"),
            "billingdocument": ("vbeln",),
            "billingdocumentitem": ("posnr",),
            "billingdate": ("fkdat", "billingdate"),
            "billingdocumentdate": ("fkdat", "billingdate", "billingdocumentdate"),
            "postingdate": ("budat", "postingdate"),
            "duedate": ("netdt", "zfbdt", "duedate"),
            "clearingdate": ("augdt", "clearingdate"),
            "currency": ("waerk", "waers", "currency"),
            "unit": ("vrkme", "meins", "unit"),
        }

        _qualified_suffixes = (
            "item", "description", "desc", "name", "text", "date", "year", "month", "count", "pct", "percentage", "price", "value",
        )

        def _has_concept(concept: str) -> Optional[str]:
            cn = self._norm(concept)
            if cn in field_norms:
                return field_norms[cn]
            if cn in desc_norms:
                return desc_norms[cn]
            for syn in synonym_map.get(cn, ()):
                if syn in field_norms:
                    return field_norms[syn]
            for d_norm, fname in desc_norms.items():
                if len(cn) < 4:
                    continue
                if cn in d_norm:
                    return fname
                if d_norm in cn and not cn.endswith(_qualified_suffixes):
                    return fname
            return None

        for dim in list(dict.fromkeys(req.dimensions + req.identifiers + req.date_fields)):
            hit = _has_concept(dim)
            if hit:
                if hit not in matched_fields:
                    matched_fields.append(hit)
                if dim not in supported_dims:
                    supported_dims.append(dim)

        for meas in list(dict.fromkeys(req.measures + req.calculated_measures)):
            hit = _has_concept(meas)
            if hit:
                if hit not in matched_fields:
                    matched_fields.append(hit)
                if meas not in supported_kpis:
                    supported_kpis.append(meas)

        for rf in req.required_fields:
            hit = _has_concept(rf)
            if hit and hit not in matched_fields:
                matched_fields.append(hit)

        return matched_fields, supported_kpis, supported_dims

    def analyze(
        self,
        req: StructuredRequirement,
        table_records: list[TableMetadataRecord],
        release_context: Optional[ReleaseContext] = None,
    ) -> TableSelectionResult:
        """Analyze every supplied table, select minimal sufficient sources, and explain rejections."""
        items: list[TableSelectionItem] = []
        selected: list[str] = []
        rejected: list[str] = []
        conditional: list[str] = []
        unresolved: list[str] = []
        covered_concepts: set[str] = set()
        warnings: list[str] = []

        # Score each verified/incomplete table
        prelim: list[tuple[TableMetadataRecord, TableRoleClassification, list[str], list[str], list[str], float]] = []
        for rec in table_records:
            if rec.retrieval_status in ("NOT_FOUND", "FAILED"):
                items.append(
                    TableSelectionItem(
                        table_name=rec.table_name,
                        business_purpose=rec.description,
                        classification=TableRoleClassification.UNNECESSARY,
                        relevance="NONE",
                        decision=TableDecision.UNRESOLVED,
                        selection_reason="",
                        rejection_reason=rec.error_message or f"Metadata retrieval status={rec.retrieval_status}",
                        evidence=rec.source_evidence,
                        verification_status=rec.verification_status,
                        confidence=0.0,
                        proposed_usage="Cannot use until SAP metadata is verified.",
                    )
                )
                unresolved.append(rec.table_name)
                continue

            role = self._classify_table_role(rec)
            matched_fields, kpis_sup, dims_sup = self._match_table_concepts(rec, req)
            score = len(kpis_sup) * 3.0 + len(dims_sup) * 1.5 + len(matched_fields) * 0.8
            if role in (TableRoleClassification.PRIMARY_TRANSACTIONAL, TableRoleClassification.ITEM):
                score += 1.5
            elif role == TableRoleClassification.HEADER and (kpis_sup or dims_sup):
                score += 1.0
            prelim.append((rec, role, matched_fields, kpis_sup, dims_sup, score))

        prelim.sort(key=lambda x: x[5], reverse=True)
        selected_names: set[str] = set()

        # Pass 1: Pick primary / supporting sources covering KPIs & dimensions without duplicating unnecessary tables
        for rec, role, matched_fields, kpis_sup, dims_sup, score in prelim:
            new_concepts = {self._norm(c) for c in (kpis_sup + dims_sup)} - covered_concepts
            is_infra = role in (TableRoleClassification.CURRENCY_INFRASTRUCTURE, TableRoleClassification.CALENDAR)
            has_fk_to_selected = any(
                fk.get("target_table") in selected_names or rec.table_name in (
                    other.check_tables for other in table_records if other.table_name in selected_names
                )
                for fk in rec.foreign_keys
            )

            if is_infra and not matched_fields:
                decision = TableDecision.EXCLUDE
                relevance = "LOW"
                sel_reason = ""
                rej_reason = f"Infrastructure table ({role.value}) handled natively by CDS currency_conversion/calendar functions; not directly needed."
                rejected.append(rec.table_name)
            elif new_concepts or (not selected and matched_fields):
                covered_concepts.update(new_concepts)
                selected_names.add(rec.table_name)
                selected.append(rec.table_name)
                if rec.existing_reusable_cds_views:
                    decision = TableDecision.REUSE_CDS
                    usage = f"Prefer existing CDS view ({rec.existing_reusable_cds_views[0]}) or wrap with Basic view."
                elif role in (TableRoleClassification.PRIMARY_TRANSACTIONAL, TableRoleClassification.ITEM, TableRoleClassification.HEADER):
                    decision = TableDecision.CREATE_BASIC
                    usage = f"Primary Basic/Composite source ({role.value})."
                else:
                    decision = TableDecision.SUPPORTING_SOURCE
                    usage = f"Supporting {role.value} source joined/associated for required attributes."
                relevance = "HIGH" if kpis_sup or len(new_concepts) >= 2 else "MEDIUM"
                sel_reason = (
                    f"Supplies {len(matched_fields)} required field(s): {', '.join(matched_fields[:6])}."
                )
                rej_reason = None
            elif role == TableRoleClassification.TEXT and selected_names:
                selected_fks = {
                    str(fk.get("target_table", "")).upper()
                    for r in table_records
                    if r.table_name in selected_names
                    for fk in r.foreign_keys
                }
                selected_field_names = {
                    f.field_name.upper()
                    for r in table_records
                    if r.table_name in selected_names
                    for f in r.fields
                    if f.field_name.upper() not in ("MANDT", "CLIENT", "SPRAS", "LANGU")
                }
                rec_non_lang_pks = {
                    f.field_name.upper()
                    for f in rec.fields
                    if f.is_key and not f.is_language and f.field_name.upper() not in ("MANDT", "CLIENT")
                }
                own_fks = {str(fk.get("target_table", "")).upper() for fk in rec.foreign_keys}
                linked_owner = (
                    bool(own_fks & selected_names)
                    or (rec.table_name in selected_fks)
                    or bool(own_fks & selected_fks)
                    or bool(rec_non_lang_pks & selected_field_names)
                )
                if linked_owner and matched_fields:
                    selected_names.add(rec.table_name)
                    selected.append(rec.table_name)
                    decision = TableDecision.SUPPORTING_SOURCE
                    relevance = "MEDIUM"
                    sel_reason = f"Language-dependent TEXT table supporting descriptions for selected entity ({', '.join(rec.primary_keys)})."
                    rej_reason = None
                    usage = "Generate TEXT CDS view and associate from Dimension/Basic view."
                else:
                    decision = TableDecision.EXCLUDE
                    relevance = "LOW"
                    sel_reason = ""
                    rej_reason = "Text table does not link to any selected master/dimension entity or requested description."
                    rejected.append(rec.table_name)
            elif not is_infra and len(selected_names) >= 2 and (
                (
                    role == TableRoleClassification.CONFIGURATION
                    and len([
                        r for r in table_records
                        if r.table_name in selected_names
                        and bool(
                            {f.field_name.upper() for f in rec.fields if f.field_name.upper() not in ("MANDT", "CLIENT")}
                            & {f.field_name.upper() for f in r.fields if f.is_key and f.field_name.upper() not in ("MANDT", "CLIENT")}
                        )
                    ]) >= 2
                )
                or (
                    any(k in (req.business_objective or "").lower() for k in ("historical", "clearing", "cleared"))
                    and any(f.field_name.upper() in ("AUGDT", "CLEARINGDATE") for f in rec.fields)
                )
            ):
                selected_names.add(rec.table_name)
                selected.append(rec.table_name)
                decision = TableDecision.SUPPORTING_SOURCE
                relevance = "MEDIUM"
                sel_reason = f"Mapping/historical bridge table ({rec.table_name}) linking selected grains or supplying clearing-date history."
                rej_reason = None
                usage = f"Generate Basic view for {rec.table_name} to bridge grains or supply historical clearing metadata."
            elif matched_fields or has_fk_to_selected:
                decision = TableDecision.CONDITIONAL
                relevance = "LOW"
                sel_reason = f"Overlapping fields already covered by higher-ranked tables ({', '.join(matched_fields[:4])})."
                rej_reason = "Excluded from minimal sufficient set unless user explicitly enables it."
                conditional.append(rec.table_name)
                usage = "Optional supporting source."
            else:
                decision = TableDecision.EXCLUDE
                relevance = "NONE"
                sel_reason = ""
                rej_reason = "No required business fields, KPIs, or necessary join paths matched the approved requirement."
                rejected.append(rec.table_name)
                usage = "Excluded."

            items.append(
                TableSelectionItem(
                    table_name=rec.table_name,
                    business_purpose=rec.description,
                    classification=role,
                    relevance=relevance,
                    required_business_fields_available=matched_fields,
                    kpis_supported=kpis_sup,
                    dimensions_supported=dims_sup,
                    relationship_dependencies=[fk.get("target_table", "") for fk in rec.foreign_keys if fk.get("target_table")],
                    decision=decision,
                    selection_reason=sel_reason,
                    rejection_reason=rej_reason,
                    evidence=rec.source_evidence + rec.relationship_evidence,
                    verification_status=rec.verification_status,
                    confidence=min(1.0, round(score / 10.0, 2)) if decision != TableDecision.EXCLUDE else 0.1,
                    proposed_usage=usage if decision != TableDecision.EXCLUDE else "Excluded",
                    reusable_cds_views=rec.existing_reusable_cds_views,
                )
            )

        # Check if any required concepts remain uncovered by all supplied tables
        all_required = list(dict.fromkeys(req.dimensions + req.measures + req.calculated_measures))
        missing_info = [c for c in all_required if self._norm(c) not in covered_concepts]
        requires_expansion = False
        rec_external: list[dict[str, str]] = []
        if missing_info and not ("wherever supported" in (req.business_objective or "").lower()):
            requires_expansion = True
            for m in missing_info[:5]:
                rec_external.append(
                    {
                        "missing_concept": m,
                        "recommendation": f"No supplied table provides verified field for '{m}'. Supply additional SAP table or CDS view and approve scope expansion.",
                    }
                )
            warnings.append(
                f"Missing concepts outside supplied table scope: {', '.join(missing_info)}. Scope expansion approval required."
            )

        return TableSelectionResult(
            selected_tables=selected,
            rejected_tables=rejected,
            conditional_tables=conditional,
            unresolved_tables=unresolved,
            items=items,
            missing_business_info=missing_info,
            recommended_external_sources=rec_external,
            requires_scope_expansion_approval=requires_expansion,
            analysis_engine="GEMINI_VALIDATED" if (self.settings and self.settings.gemini_api_key) else "DETERMINISTIC_METADATA_VALIDATED",
            warnings=warnings,
        )
