"""Batch SAP table metadata extraction, normalization, and XLSX/CSV/TXT parsing (Phase 5)."""

from __future__ import annotations

import csv
import io
import json
import logging
import re
import zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from app.config.settings import Settings
from app.connectors.adt_connector import SAPADTConnector
from app.models.common import TypeVerificationState, VerificationStatus
from app.models.table import (
    BatchTableExtractionResult,
    TableFieldMetadata,
    TableInputParseResult,
    TableMetadataRecord,
)
from app.storage.sqlite_store import SQLiteStore

logger = logging.getLogger("cds_cube_agent.table_extractor")

_SAP_TABLE_RE = re.compile(r"^[A-Z][A-Z0-9_/]{1,29}$")


def normalize_table_inputs(raw_tables: list[str] | str) -> TableInputParseResult:
    """Normalize comma/newline/space/tab/Excel-pasted SAP table names into unique uppercase names."""
    if isinstance(raw_tables, str):
        tokens = re.split(r"[\s,;|\t\r\n]+", raw_tables.strip())
    else:
        tokens = []
        for item in raw_tables:
            tokens.extend(re.split(r"[\s,;|\t\r\n]+", str(item or "").strip()))

    non_empty = [t.strip().upper() for t in tokens if t and t.strip()]
    valid: list[str] = []
    invalid: list[str] = []
    dups: list[str] = []
    seen_valid: set[str] = set()

    for tok in non_empty:
        if not _SAP_TABLE_RE.match(tok):
            if tok not in invalid:
                invalid.append(tok)
            continue
        if tok in seen_valid:
            dups.append(tok)
            continue
        seen_valid.add(tok)
        valid.append(tok)

    return TableInputParseResult(
        raw_count=len(non_empty),
        valid_tables=valid,
        invalid_tables=invalid,
        duplicates_removed=dups,
    )


def parse_uploaded_table_file(filename: str, content_bytes: bytes) -> TableInputParseResult:
    """Parse table names from CSV, TXT, or XLSX without requiring third-party spreadsheet libs."""
    fname = (filename or "").lower()
    extracted_tokens: list[str] = []

    if fname.endswith(".xlsx"):
        with zipfile.ZipFile(io.BytesIO(content_bytes)) as zf:
            shared_strings: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in root.iter():
                    if si.tag.endswith("si"):
                        parts = [t.text or "" for t in si.iter() if t.tag.endswith("t")]
                        shared_strings.append("".join(parts))
            sheet_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            for sname in sheet_names[:3]:
                sroot = ET.fromstring(zf.read(sname))
                for cell in sroot.iter():
                    if not cell.tag.endswith("c"):
                        continue
                    ctype = cell.attrib.get("t", "")
                    val_text = ""
                    for child in cell:
                        if child.tag.endswith("v") and child.text:
                            if ctype == "s":
                                idx = int(child.text)
                                val_text = shared_strings[idx] if 0 <= idx < len(shared_strings) else ""
                            else:
                                val_text = child.text
                        elif child.tag.endswith("is"):
                            val_text = "".join(t.text or "" for t in child.iter() if t.tag.endswith("t"))
                    if val_text and val_text.strip().upper() not in ("TABLE", "TABLENAME", "TABLE_NAME", "SAP_TABLE"):
                        extracted_tokens.append(val_text.strip())
    elif fname.endswith(".csv"):
        text = content_bytes.decode("utf-8", errors="replace")
        reader = csv.reader(io.StringIO(text))
        for row in reader:
            for cell in row:
                c = (cell or "").strip()
                if c and c.upper() not in ("TABLE", "TABLENAME", "TABLE_NAME", "SAP_TABLE"):
                    extracted_tokens.append(c)
    else:
        text = content_bytes.decode("utf-8", errors="replace")
        extracted_tokens.append(text)

    return normalize_table_inputs(extracted_tokens)


class BatchTableMetadataExtractor:
    """Retrieves DDIC & CDS metadata for every supplied SAP table with concurrency and caching."""

    def __init__(
        self,
        settings: Settings,
        connector: SAPADTConnector,
        store: SQLiteStore,
        max_workers: int = 4,
    ) -> None:
        self.settings = settings
        self.connector = connector
        self.store = store
        self.max_workers = max(1, min(8, max_workers))

    def _is_cache_fresh(self, cached: dict[str, Any]) -> bool:
        try:
            ts = datetime.fromisoformat(cached["retrieved_at"])
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - ts).total_seconds()
            return age <= self.settings.metadata_cache_ttl_seconds
        except Exception:
            return False

    @staticmethod
    def _infer_field_flags(field_name: str, abap_type: str, is_key: bool) -> dict[str, bool]:
        fn = field_name.upper()
        dt = abap_type.upper()
        is_lang = dt == "LANG" or fn in ("SPRAS", "LANGU", "LANGUAGE")
        is_date = dt in ("DATS", "TIMS") or any(tok in fn for tok in ("DATE", "DAT", "BUDAT", "BLDAT", "FKDAT", "AEDAT", "ERDAT", "NETDT", "AUGDT", "ZFBDT"))
        is_status = any(tok in fn for tok in ("STAT", "FKSTK", "GBSTK", "LOEKZ", "FKSTO", "XBLNR", "ABGRU"))
        is_id = is_key or fn.endswith(("NR", "ID", "BELN", "KEY", "BUKRS", "VKORG", "WERKS", "KUNNR", "LIFNR", "MATNR"))
        return {
            "is_language": is_lang,
            "is_date": is_date,
            "is_status": is_status,
            "is_business_id": is_id,
        }

    def _extract_single_table(
        self,
        table_name: str,
        sap_release: str,
        force_refresh: bool = False,
    ) -> TableMetadataRecord:
        tname = table_name.strip().upper()
        if not force_refresh:
            cached = self.store.get_cached_table_metadata(
                self.settings.sap_system_id,
                self.settings.sap_client,
                sap_release,
                tname,
            )
            if cached and self._is_cache_fresh(cached):
                rec = TableMetadataRecord.model_validate_json(cached["metadata_json"])
                rec.source_evidence.append("Loaded from SQLite system/client/release cache")
                return rec

        missing_cfg = self.settings.missing_sap_connection_fields()
        if missing_cfg:
            return TableMetadataRecord(
                table_name=tname,
                retrieval_status="FAILED",
                verification_status=VerificationStatus.UNKNOWN,
                error_message=f"SAP S3D connection incomplete ({', '.join(missing_cfg)}); live table retrieval skipped.",
                source_evidence=["SAP S3D connection not configured"],
                sap_system_id=self.settings.sap_system_id,
                sap_client=self.settings.sap_client,
                sap_release=sap_release,
            )

        fields_map: dict[str, TableFieldMetadata] = {}
        primary_keys: list[str] = []
        foreign_keys: list[dict[str, Any]] = []
        check_tables: list[str] = []
        reusable_cds: list[str] = []
        cds_deps: list[str] = []
        evidence: list[str] = []
        description = ""
        table_category = "TRANSPARENT_TABLE"
        client_dependent: Optional[bool] = None

        try:
            # 1. Verify existence via ADT repository search across tables/views/CDS
            repo_hits: list[dict[str, Any]] = []
            if "search_cds" in getattr(self.connector, "__dict__", {}):
                repo_hits = self.connector.search_cds(query=tname, max_results=10)
            elif hasattr(self.connector, "client") and hasattr(self.connector.client, "search_repository"):
                repo_hits = self.connector.client.search_repository(query=tname, object_type="", max_results=15)
            elif hasattr(self.connector, "search_cds"):
                repo_hits = self.connector.search_cds(query=tname, max_results=10)

            exact_table_hit = next(
                (
                    h
                    for h in repo_hits
                    if str(h.get("name", "")).upper() == tname
                    and (str(h.get("type", "")).upper().startswith("TABL") or str(h.get("type", "")).upper().startswith("VIEW"))
                ),
                None,
            )
            if exact_table_hit:
                if exact_table_hit.get("description") and not description:
                    description = str(exact_table_hit.get("description"))
                if str(exact_table_hit.get("type", "")).upper().startswith("VIEW"):
                    table_category = "DATABASE_VIEW"
                evidence.append(f"ADT repository object found: {tname} ({exact_table_hit.get('type', 'TABL')})")

            for h in repo_hits:
                h_type = str(h.get("type", "")).upper()
                h_name = str(h.get("name", "")).upper()
                if h_type.startswith("DDLS") and h_name and h_name not in reusable_cds:
                    reusable_cds.append(h_name)

            # 2. Retrieve DDIC table/structure definition & elementinfo
            raw_table = self.connector.get_ddic_table_or_structure(tname)
            if raw_table:
                evidence.append(f"ADT /ddic/tables/{tname.lower()} retrieved")
            elem_info: dict[str, Any] = {}
            try:
                elem_raw = self.connector.get_ddic_field_types(tname)
                if isinstance(elem_raw, tuple):
                    elem_info = elem_raw[0] or {}
                    if len(elem_raw) > 1 and elem_raw[1]:
                        evidence.append(f"ADT /ddic/elementinfo notice: {elem_raw[1]}")
                elif isinstance(elem_raw, dict):
                    elem_info = elem_raw
                if elem_info:
                    evidence.append(f"ADT /ddic/elementinfo ({tname}) retrieved ({len(elem_info)} fields)")
            except Exception:
                pass

            combined: dict[str, Any] = {}
            include_structs: list[str] = []
            for fname, finfo in (raw_table or {}).items():
                if fname == "source_text" and isinstance(finfo, str) and finfo.strip():
                    try:
                        from app.knowledge.table_knowledge_repository import TableKnowledgeRepository

                        src_path, src_checksum = TableKnowledgeRepository(
                            system_id=self.settings.sap_system_id,
                            client=self.settings.sap_client or "100",
                            sap_release=sap_release,
                        ).save_source(tname, finfo)
                        evidence.append(f"Saved ABAP source {src_path.name} (sha256={src_checksum[:12]})")
                    except Exception:
                        pass
                    continue
                if fname == "fields" and isinstance(finfo, list):
                    for f_item in finfo:
                        if isinstance(f_item, dict) and f_item.get("name"):
                            combined[str(f_item["name"]).upper()] = dict(f_item)
                    continue
                if str(fname).startswith("__include__:"):
                    inc_name = str(fname).split(":", 1)[1].strip().upper()
                    if inc_name and inc_name not in include_structs:
                        include_structs.append(inc_name)
                    continue
                if str(fname).startswith("__") or not isinstance(finfo, dict):
                    continue
                combined[str(fname).upper()] = dict(finfo)

            # Expand 1-level DDIC include structures (e.g. .include SI_VBRK)
            for inc_name in include_structs[:6]:
                try:
                    inc_fields = self.connector.get_ddic_table_or_structure(inc_name)
                    added = 0
                    for inc_fn, inc_info in (inc_fields or {}).items():
                        if str(inc_fn).startswith("__") or not isinstance(inc_info, dict):
                            continue
                        inc_up = str(inc_fn).upper()
                        if inc_up not in combined:
                            combined[inc_up] = dict(inc_info)
                            added += 1
                    if added:
                        evidence.append(f"Expanded DDIC include structure {inc_name} (+{added} fields)")
                except Exception:
                    pass

            has_authoritative_fields = bool(combined)
            for fname, finfo in (elem_info or {}).items():
                if str(fname).startswith("__") or not isinstance(finfo, dict):
                    continue
                fn_up = str(fname).upper()
                if fn_up not in combined:
                    if not has_authoritative_fields:
                        combined[fn_up] = dict(finfo)
                else:
                    merged = dict(combined[fn_up])
                    for k, v in finfo.items():
                        if v and str(v) != "UNKNOWN":
                            merged[k] = v
                    combined[fn_up] = merged

            if not combined and not exact_table_hit:
                rec = TableMetadataRecord(
                    table_name=tname,
                    retrieval_status="NOT_FOUND",
                    verification_status=VerificationStatus.UNKNOWN,
                    error_message=f"Table '{tname}' was not found in SAP S3D DDIC.",
                    source_evidence=evidence or ["ADT DDIC returned empty metadata"],
                    sap_system_id=self.settings.sap_system_id,
                    sap_client=self.settings.sap_client,
                    sap_release=sap_release,
                )
                return rec

            # 3. Build field metadata + bounded data element/domain enrichment (capped per table)
            dtel_lookups = 0
            for fname, info in combined.items():
                fn_up = str(fname).upper()
                if fn_up in ("MANDT", "CLIENT"):
                    client_dependent = True
                abap_type = str(info.get("abap_data_type") or "UNKNOWN").upper()
                dtel = str(info.get("data_element") or info.get("ddic_data_element") or "UNKNOWN").upper()
                domain = str(info.get("domain") or "UNKNOWN").upper()
                length = info.get("length")
                dec = info.get("decimal_places") or info.get("decimals")
                field_desc = str(info.get("description") or info.get("label") or "")
                is_key = bool(info.get("is_key", False))
                if (
                    abap_type == "UNKNOWN"
                    and dtel != "UNKNOWN"
                    and dtel_lookups < 500
                    and hasattr(self.connector, "resolve_data_element")
                ):
                    from app.knowledge.table_knowledge_repository import TableKnowledgeRepository

                    repo = TableKnowledgeRepository(
                        system_id=self.settings.sap_system_id,
                        client=self.settings.sap_client or "100",
                        sap_release=sap_release,
                    )
                    dtel_info = repo.load_data_element(dtel)
                    if dtel_info is None:
                        dtel_lookups += 1
                        dtel_info = self.connector.resolve_data_element(dtel)
                        if dtel_info.get("abap_data_type") and dtel_info["abap_data_type"] != "UNKNOWN":
                            repo.save_data_element(dtel, dtel_info)
                    if dtel_info.get("abap_data_type") and dtel_info["abap_data_type"] != "UNKNOWN":
                        abap_type = str(dtel_info["abap_data_type"]).upper()
                        domain = str(dtel_info.get("domain") or domain).upper()
                        if dtel_info.get("length") is not None:
                            length = dtel_info["length"]
                        if dtel_info.get("decimals") is not None:
                            dec = dtel_info["decimals"]
                        if not field_desc and isinstance(dtel_info.get("labels"), dict):
                            field_desc = str(
                                dtel_info["labels"].get("mediumfieldlabel")
                                or dtel_info["labels"].get("longfieldlabel")
                                or dtel_info["labels"].get("shortfieldlabel")
                                or ""
                            )
                check_tbl = info.get("check_table")
                fk_tbl = info.get("foreign_key_table") or check_tbl
                fk_fld = info.get("foreign_key_field")

                if dtel != "UNKNOWN" and dtel_lookups < 25 and (abap_type == "UNKNOWN" or domain == "UNKNOWN" or not field_desc):
                    dtel_lookups += 1
                    try:
                        dmeta = self.connector.get_ddic_data_element(dtel)
                        abap_type = str(dmeta.get("abap_data_type") or abap_type).upper()
                        domain = str(dmeta.get("domain") or domain).upper()
                        length = dmeta.get("length") or length
                        dec = dmeta.get("decimal_places") or dec
                        if not field_desc and dmeta.get("description"):
                            field_desc = str(dmeta.get("description"))
                    except Exception:
                        pass
                if abap_type == "UNKNOWN" and domain != "UNKNOWN" and hasattr(self.connector, "get_ddic_domain"):
                    try:
                        dom_meta = self.connector.get_ddic_domain(domain)
                        abap_type = str(dom_meta.get("abap_data_type") or abap_type).upper()
                        length = dom_meta.get("length") or length
                        dec = dom_meta.get("decimal_places") or dec
                    except Exception:
                        pass

                flags = self._infer_field_flags(fn_up, abap_type, is_key)
                if is_key and fn_up not in primary_keys and fn_up not in ("MANDT", "CLIENT"):
                    primary_keys.append(fn_up)
                if check_tbl and str(check_tbl).upper() not in check_tables:
                    check_tables.append(str(check_tbl).upper())
                if fk_tbl:
                    foreign_keys.append(
                        {
                            "source_field": fn_up,
                            "target_table": str(fk_tbl).upper(),
                            "target_field": str(fk_fld or fn_up).upper(),
                        }
                    )

                prov = (
                    TypeVerificationState.SAP_VERIFIED
                    if abap_type != "UNKNOWN"
                    else TypeVerificationState.UNKNOWN
                )
                curr_ref_tbl = info.get("currency_ref_table")
                curr_ref_fld = info.get("currency_reference")
                if isinstance(curr_ref_fld, str) and "." in curr_ref_fld:
                    p0, p1 = curr_ref_fld.split(".", 1)
                    curr_ref_tbl = curr_ref_tbl or p0.strip().upper()
                    curr_ref_fld = p1.strip().upper()
                qty_ref_tbl = info.get("quantity_ref_table")
                qty_ref_fld = info.get("quantity_unit_reference") or info.get("quantity_reference")
                if isinstance(qty_ref_fld, str) and "." in qty_ref_fld:
                    p0, p1 = qty_ref_fld.split(".", 1)
                    qty_ref_tbl = qty_ref_tbl or p0.strip().upper()
                    qty_ref_fld = p1.strip().upper()

                fields_map[fn_up] = TableFieldMetadata(
                    field_name=fn_up,
                    description=field_desc,
                    is_key=is_key,
                    is_foreign_key=bool(fk_tbl),
                    check_table=str(check_tbl).upper() if check_tbl else None,
                    foreign_key_table=str(fk_tbl).upper() if fk_tbl else None,
                    foreign_key_field=str(fk_fld).upper() if fk_fld else None,
                    data_element=dtel,
                    domain=domain,
                    abap_data_type=abap_type,
                    length=int(length) if isinstance(length, (int, float)) else None,
                    decimal_precision=int(dec) if isinstance(dec, (int, float)) else None,
                    currency_ref_table=curr_ref_tbl,
                    currency_ref_field=curr_ref_fld,
                    quantity_ref_table=qty_ref_tbl,
                    quantity_ref_field=qty_ref_fld,
                    is_language=flags["is_language"],
                    is_date=flags["is_date"],
                    is_status=flags["is_status"],
                    is_business_id=flags["is_business_id"],
                    provenance=prov,
                    source_evidence=[f"ADT DDIC {tname}.{fn_up}"],
                )

            # 4. Also search for reusable I_* CDS views referencing this table
            try:
                cds_hits = self.connector.search_cds(query=f"I_{tname}*", max_results=5)
                for ch in cds_hits:
                    cname = str(ch.get("name", "")).upper()
                    if cname and cname not in reusable_cds:
                        reusable_cds.append(cname)
            except Exception:
                pass

            fields_list = list(fields_map.values())
            unknown_count = sum(1 for f in fields_list if f.abap_data_type == "UNKNOWN")
            status: Any = "VERIFIED" if fields_list and unknown_count < len(fields_list) else "INCOMPLETE"
            rec = TableMetadataRecord(
                table_name=tname,
                description=description or f"SAP Table {tname}",
                table_category=table_category,
                delivery_class="A",
                client_dependent=client_dependent,
                fields=fields_list,
                primary_keys=primary_keys,
                foreign_keys=foreign_keys,
                check_tables=check_tables,
                existing_cds_dependencies=cds_deps,
                existing_reusable_cds_views=reusable_cds,
                relationship_evidence=[f"FKs={len(foreign_keys)}, CheckTables={len(check_tables)}"],
                release_availability=f"S3D_{sap_release}",
                retrieval_status=status,
                verification_status=VerificationStatus.SAP_VERIFIED if status == "VERIFIED" else VerificationStatus.UNKNOWN,
                source_evidence=evidence,
                sap_system_id=self.settings.sap_system_id,
                sap_client=self.settings.sap_client,
                sap_release=sap_release,
            )
            self.store.cache_table_metadata(
                self.settings.sap_system_id,
                self.settings.sap_client,
                sap_release,
                tname,
                rec.retrieval_status,
                rec.verification_status.value,
                rec.model_dump_json(),
            )
            return rec
        except Exception as exc:
            logger.warning("Table metadata extraction failed for %s: %s", tname, exc)
            return TableMetadataRecord(
                table_name=tname,
                retrieval_status="FAILED",
                verification_status=VerificationStatus.UNKNOWN,
                error_message=f"{type(exc).__name__}: {exc}",
                source_evidence=evidence,
                sap_system_id=self.settings.sap_system_id,
                sap_client=self.settings.sap_client,
                sap_release=sap_release,
            )

    def extract_batch(
        self,
        table_names: list[str],
        *,
        sap_release: str = "2023",
        force_refresh: bool = False,
        offline_snapshots: Optional[list[dict[str, Any]]] = None,
        progress_callback: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> BatchTableExtractionResult:
        """Retrieve metadata for EVERY supplied table (no artificial cap at 22)."""
        norm = normalize_table_inputs(table_names)
        submitted = norm.valid_tables
        offline_by_name = {
            str(s.get("table_name", "")).strip().upper(): s
            for s in (offline_snapshots or [])
            if s.get("table_name")
        }

        records_by_name: dict[str, TableMetadataRecord] = {}
        progress_events: list[dict[str, Any]] = []

        # Use explicit offline metadata snapshots when supplied (e.g. offline test scenarios / user-uploaded DDIC)
        to_fetch: list[str] = []
        for t in submitted:
            if t in offline_by_name:
                rec = TableMetadataRecord.model_validate(offline_by_name[t])
                rec.sap_release = sap_release
                records_by_name[t] = rec
            else:
                to_fetch.append(t)

        if to_fetch:
            with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                future_map = {
                    pool.submit(self._extract_single_table, t, sap_release, force_refresh): t
                    for t in to_fetch
                }
                for fut in as_completed(future_map):
                    tname = future_map[fut]
                    try:
                        rec = fut.result()
                        if rec.fields:
                            from app.knowledge.table_knowledge_repository import TableKnowledgeRepository

                            repo = TableKnowledgeRepository(
                                system_id=self.settings.sap_system_id,
                                client=self.settings.sap_client or "100",
                                sap_release=sap_release,
                            )
                            repo.save_table(rec)
                            repo.update_progress({
                                "submitted_tables": submitted,
                                "completed_count": len(records_by_name) + 1,
                                "total_fields": sum(len(r.fields) for r in records_by_name.values()) + len(rec.fields),
                                "resolved_fields": sum(
                                    sum(1 for f in r.fields if f.abap_data_type != "UNKNOWN")
                                    for r in records_by_name.values()
                                ) + sum(1 for f in rec.fields if f.abap_data_type != "UNKNOWN"),
                            })
                    except Exception as exc:
                        rec = TableMetadataRecord(
                            table_name=tname,
                            retrieval_status="FAILED",
                            error_message=f"{type(exc).__name__}: {exc}",
                            sap_release=sap_release,
                        )
                    records_by_name[tname] = rec
                    ev = {
                        "table_name": tname,
                        "retrieval_status": rec.retrieval_status,
                        "field_count": len(rec.fields),
                    }
                    progress_events.append(ev)
                    if progress_callback:
                        progress_callback(ev)

        ordered = [records_by_name[t] for t in submitted if t in records_by_name]
        verified_count = sum(1 for r in ordered if r.retrieval_status in ("VERIFIED", "CACHED"))
        not_found_count = sum(1 for r in ordered if r.retrieval_status == "NOT_FOUND")
        incomplete_count = sum(1 for r in ordered if r.retrieval_status == "INCOMPLETE")
        failed_count = sum(1 for r in ordered if r.retrieval_status == "FAILED")

        return BatchTableExtractionResult(
            submitted_count=len(submitted),
            verified_count=verified_count,
            not_found_count=not_found_count,
            incomplete_count=incomplete_count,
            failed_count=failed_count,
            tables=ordered,
            progress_events=progress_events,
        )
