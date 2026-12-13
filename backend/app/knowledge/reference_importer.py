"""Reference Project Archive Importer, Safe Extractor & Deep Pattern Analyzer (Phase 3.2)."""

from __future__ import annotations

import difflib
import re
import zipfile
from pathlib import Path
from typing import Any, Optional

from app.extraction.ddl_parser import DDLParser


EXPECTED_ARCHIVES = ("Sales Performance-1.zip", "Collections_Spec_Package.zip")

ARCHIVE_EXTRACT_TARGETS = {
    "Sales Performance-1.zip": "sales_performance",
    "Collections_Spec_Package.zip": "collections",
}


def _infer_layer_and_type(ddl: str, filename: str) -> tuple[str, str]:
    """Classify CDS/DCL layer and exact object type from actual syntax & annotations, not filename."""
    low = ddl.lower()
    fn = filename.upper()
    if fn.endswith((".dcl", ".dcls", ".asdcls")) or re.search(r"(?i)\bdefine\s+role\b", ddl):
        return "DCL", "DCL_ACCESS_CONTROL"
    if re.search(r"(?i)\bdefine\s+(?:table\s+)?function\b", ddl):
        return "COMPOSITE", "TABLE_FUNCTION"
    if "provider contract analytical_query" in low:
        return "CONSUMPTION", "TRANSIENT_ANALYTICAL_QUERY"
    if re.search(r"@Analytics\.query\s*:\s*true", ddl, re.IGNORECASE):
        return "CONSUMPTION", "CLASSIC_ANALYTICAL_QUERY"
    if re.search(r"@VDM\.viewType\s*:\s*#CONSUMPTION", ddl, re.IGNORECASE):
        etype = "PROJECTION_VIEW" if re.search(r"(?i)\bas\s+projection\s+on\b", ddl) else "CONSUMPTION_VIEW"
        return "CONSUMPTION", etype
    if re.search(r"@Analytics\.dataCategory\s*:\s*#CUBE", ddl, re.IGNORECASE):
        etype = "CDS_VIEW_ENTITY" if re.search(r"(?i)\bdefine\s+view\s+entity\b", ddl) else "CLASSIC_CDS_VIEW"
        return "CUBE", etype
    if re.search(r"@Analytics\.dataCategory\s*:\s*#DIMENSION", ddl, re.IGNORECASE):
        etype = "CDS_VIEW_ENTITY" if re.search(r"(?i)\bdefine\s+view\s+entity\b", ddl) else "CLASSIC_CDS_VIEW"
        return "DIMENSION", etype
    if re.search(r"@ObjectModel\.dataCategory\s*:\s*#TEXT", ddl, re.IGNORECASE) or re.search(
        r"@Analytics\.dataCategory\s*:\s*#TEXT", ddl, re.IGNORECASE
    ):
        etype = "CDS_VIEW_ENTITY" if re.search(r"(?i)\bdefine\s+view\s+entity\b", ddl) else "CLASSIC_CDS_VIEW"
        return "TEXT", etype

    has_join = bool(re.search(r"(?i)\b(?:inner|left\s+outer|right\s+outer)\s+join\b", ddl))
    has_union = bool(re.search(r"(?i)\bunion(?:\s+all)?\b", ddl))
    has_agg = bool(re.search(r"(?i)\b(?:sum|count|min|max|avg)\s*\(", ddl))
    is_entity = bool(re.search(r"(?i)\bdefine\s+view\s+entity\b", ddl))
    etype = "CDS_VIEW_ENTITY" if is_entity else "CLASSIC_CDS_VIEW"

    if re.search(r"@VDM\.viewType\s*:\s*#BASIC", ddl, re.IGNORECASE) and not has_join and not has_union:
        return "BASIC", etype
    if has_join or has_union or has_agg or re.search(r"@VDM\.viewType\s*:\s*#COMPOSITE", ddl, re.IGNORECASE):
        return "COMPOSITE", etype
    if re.search(r"@VDM\.viewType\s*:\s*#BASIC", ddl, re.IGNORECASE):
        # Basic-labeled view that performs joins/unions is functionally composite!
        return "COMPOSITE", etype
    return "HELPER", etype


def _is_cds_or_dcl_source(member: str, raw: str) -> bool:
    ml = member.lower()
    if member.endswith("/"):
        return False
    if ml.endswith("_se11_fieldlist.txt") or ml.endswith(".tabl.asddls") or ml.endswith("all_zcol_tables.asddls"):
        return False
    if ml.endswith((".asddls", ".ddls", ".dcls", ".asdcls", ".dcl", ".cds")):
        return True
    if ml.endswith(".txt"):
        low = raw.lower()
        return any(tok in low for tok in ("define view", "define transient view entity", "define role"))
    return False


def _extract_functions(ddl: str) -> list[str]:
    known_fns = (
        "NDIV0", "ratio_of", "curr_to_decfloat_amount", "get_numeric_value",
        "currency_conversion", "unit_conversion", "dats_days_between",
        "dats_add_days", "dats_add_months", "dats_is_valid", "division",
        "coalesce", "concat", "concat_with_space", "substring", "left", "right",
        "upper", "lower", "ltrim", "rtrim", "round", "abs", "ceil", "floor",
        "fltp_to_dec", "bintohex", "tstmp_to_dats",
    )
    found: list[str] = []
    for fn in known_fns:
        if re.search(rf"(?i)\b{re.escape(fn)}\s*\(", ddl):
            found.append(fn)
    return found


def _extract_casts(ddl: str) -> list[str]:
    return [
        re.sub(r"\s+", " ", m.group(0).strip())
        for m in re.finditer(r"(?i)cast\s*\([^)]+\)", ddl)
    ][:20]


def _extract_joins(ddl: str) -> list[str]:
    joins = re.findall(
        r"(?i)(?:inner|left\s+outer|right\s+outer|cross)\s+join\s+([A-Za-z0-9_/]+)",
        ddl,
    )
    return sorted({j.upper() for j in joins})


def _extract_filters(ddl: str) -> list[str]:
    m = re.search(r"(?is)\bwhere\b\s+(.*?)(?=\bgroup\s+by\b|\bunion\b|\}|$)", ddl)
    if not m:
        return []
    clause = re.sub(r"\s+", " ", m.group(1).strip())
    return [clause[:280]] if clause else []


def _extract_dcl_details(ddl: str) -> dict[str, Any]:
    roles = re.findall(r"(?i)define\s+role\s+([A-Za-z0-9_]+)", ddl)
    targets = re.findall(r"(?i)grant\s+select\s+on\s+([A-Za-z0-9_]+)", ddl)
    pfcg = re.findall(r"(?i)aspect\s+pfcg_auth\s*\(\s*([A-Za-z0-9_]+)", ddl)
    inherited = re.findall(r"(?i)inheriting\s+conditions\s+from\s+entity\s+([A-Za-z0-9_]+)", ddl)
    return {
        "roles": roles,
        "target_entities": targets,
        "pfcg_objects": sorted(set(pfcg)),
        "inherited_entities": sorted(set(inherited)),
    }


def _extract_inline_formulas(ddl: str) -> list[dict[str, str]]:
    formulas: list[dict[str, str]] = []
    for m in re.finditer(r"@AnalyticsDetails\.query\.formula\s*:\s*'([^']*)'", ddl, re.IGNORECASE):
        formulas.append({"kind": "CLASSIC_QUERY_FORMULA", "expression": m.group(1).strip()})
    for m in re.finditer(
        r"@Aggregation\.default\s*:\s*#FORMULA\b(?:(?!@Aggregation\.default).)*?\b(ratio_of\s*\([^;{}]+\)|curr_to_decfloat_amount\s*\([^;{}]+\)|case\b[^;{}]+?\bend\b|[A-Za-z0-9_.\s+\-*/()]+\s+as\s+[A-Za-z0-9_]+)",
        ddl,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        expr = re.sub(r"\s+", " ", m.group(1).strip())
        if len(expr) <= 260:
            formulas.append({"kind": "MODERN_INLINE_FORMULA", "expression": expr})
    return formulas


class ReferenceProjectImporter:
    """Safely extracts & analyzes CDS/DCL/DDIC/KPI patterns from reference SAP archives."""

    def __init__(self, project_root: Optional[Path] = None) -> None:
        self.project_root = project_root or Path(__file__).resolve().parents[3]
        self.search_dirs = [
            self.project_root / "reference_archives",
            self.project_root,
            self.project_root / "reference_examples",
        ]

    def discover_archives(self) -> dict[str, Any]:
        found: dict[str, str] = {}
        missing: list[str] = []
        for name in EXPECTED_ARCHIVES:
            hit: Optional[Path] = None
            for d in self.search_dirs:
                cand = d / name
                if cand.exists() and cand.is_file():
                    hit = cand
                    break
            if hit:
                found[name] = str(hit)
            else:
                missing.append(name)
        return {
            "found": found,
            "missing": missing,
            "extraction_complete": len(missing) == 0,
            "note": (
                "All expected reference archives present and extractable."
                if not missing
                else f"Awaiting archive files in reference_archives/: {missing}. No reference fabrication performed."
            ),
        }

    def safe_extract_archive(self, zip_path: Path, target_subdir: str) -> dict[str, Any]:
        """Safely extract zip_path under reference_examples/imported/<target_subdir> preventing ZipSlip."""
        if not zip_path.exists():
            return {"status": "MISSING", "archive": str(zip_path), "extracted_files": 0}

        dest_root = (self.project_root / "reference_examples" / "imported" / target_subdir).resolve()
        dest_root.mkdir(parents=True, exist_ok=True)
        extracted = 0
        skipped_unsafe: list[str] = []

        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in zf.infolist():
                member = info.filename
                if not member or member.startswith("/") or member.startswith("\\") or ".." in Path(member).parts:
                    skipped_unsafe.append(member)
                    continue
                target_path = (dest_root / member).resolve()
                if not target_path.is_relative_to(dest_root):
                    skipped_unsafe.append(member)
                    continue
                if info.is_dir():
                    target_path.mkdir(parents=True, exist_ok=True)
                    continue
                target_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, open(target_path, "wb") as dst:
                    dst.write(src.read())
                extracted += 1

        return {
            "status": "EXTRACTED",
            "archive": zip_path.name,
            "target_dir": str(dest_root),
            "extracted_files": extracted,
            "skipped_unsafe_paths": skipped_unsafe,
        }

    def inspect_zip(self, zip_path: Path) -> dict[str, Any]:
        """Extract structured CDS/DCL objects, annotations, joins, parameters, formulas, and specs from an archive."""
        if not zip_path.exists():
            return {"status": "MISSING", "archive": str(zip_path), "objects": []}

        extracted_objects: list[dict[str, Any]] = []
        ddic_sources: list[str] = []
        doc_specs: list[str] = []
        raw_texts_by_stem: dict[str, tuple[str, str]] = {}

        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in sorted(zf.namelist()):
                if member.endswith("/"):
                    continue
                ml = member.lower()
                if ml.endswith(".tabl.asddls") or ml.endswith("_se11_fieldlist.txt") or ml.endswith("all_zcol_tables.asddls"):
                    ddic_sources.append(member)
                    continue
                if ml.endswith((".asddls", ".ddls", ".dcls", ".asdcls", ".dcl", ".cds", ".txt")):
                    raw = zf.read(member).decode("utf-8", errors="ignore")
                    if not _is_cds_or_dcl_source(member, raw):
                        continue
                    layer, obj_type = _infer_layer_and_type(raw, member)
                    raw_texts_by_stem[member] = (member, raw)
                    if layer == "DCL":
                        dcl_info = _extract_dcl_details(raw)
                        extracted_objects.append(
                            {
                                "file": member,
                                "object_name": (dcl_info["roles"][0] if dcl_info["roles"] else Path(member).stem),
                                "layer": "DCL",
                                "object_type": "DCL_ACCESS_CONTROL",
                                "entity_type": "DCL",
                                "target_entities": dcl_info["target_entities"],
                                "pfcg_objects": dcl_info["pfcg_objects"],
                                "inherited_entities": dcl_info["inherited_entities"],
                                "sap_activated": False,
                            }
                        )
                        continue

                    parsed = DDLParser.parse(raw, cds_name_hint=Path(member).stem)
                    formulas_inline = _extract_inline_formulas(raw)
                    exc_aggs = re.findall(r"exceptionAggregationBehavior\s*:\s*(#[A-Z0-9_]+)", raw, re.IGNORECASE)
                    auth_checks = re.findall(r"@AccessControl\.authorizationCheck\s*:\s*(#[A-Z0-9_]+)", raw, re.IGNORECASE)
                    header_anns = [f"@{a.name}: {a.raw or a.value}" for a in parsed.header_annotations]
                    param_anns = [
                        f"{p.name}: {[f'@{pa.name}:{pa.raw or pa.value}' for pa in p.annotations]}"
                        for p in parsed.parameters if p.annotations
                    ]
                    param_usage = [
                        p.name for p in parsed.parameters
                        if re.search(rf"\$parameters\.{re.escape(p.name)}\b|:\s*{re.escape(p.name)}\b", raw, re.IGNORECASE)
                    ]
                    param_forwarding = [
                        p.name for p in parsed.parameters
                        if re.search(rf"\b{re.escape(p.name)}\s*:\s*\$parameters\.", raw, re.IGNORECASE)
                    ]
                    extracted_objects.append(
                        {
                            "file": member,
                            "object_name": parsed.cds_name or Path(member).stem,
                            "layer": layer,
                            "object_type": obj_type,
                            "entity_type": parsed.entity_type.value,
                            "primary_source": parsed.primary_source,
                            "source_tables_and_views": parsed.source_dependencies,
                            "joins": _extract_joins(raw),
                            "filters": _extract_filters(raw),
                            "keys": [f.projected_alias for f in parsed.fields if f.is_key],
                            "fields": [f.projected_alias for f in parsed.fields],
                            "field_count": len(parsed.fields),
                            "parameters": [p.name for p in parsed.parameters],
                            "parameter_usage": param_usage,
                            "parameter_forwarding": param_forwarding,
                            "parameter_annotations": param_anns,
                            "associations": [
                                {"name": a.name, "target": a.target_entity, "cardinality": a.cardinality}
                                for a in parsed.associations
                            ],
                            "header_annotations": header_anns,
                            "authorization_check": auth_checks[0] if auth_checks else None,
                            "formulas": formulas_inline,
                            "functions": _extract_functions(raw),
                            "casts": _extract_casts(raw),
                            "exception_aggregations": sorted(set(exc_aggs)),
                            "currency_references": sorted({f.currency_reference for f in parsed.fields if f.currency_reference}),
                            "quantity_references": sorted({f.quantity_unit_reference for f in parsed.fields if f.quantity_unit_reference}),
                            "aggregations": sorted({
                                f"{f.projected_alias}:{getattr(f.aggregation_behavior, 'value', f.aggregation_behavior)}"
                                for f in parsed.fields
                                if getattr(f.aggregation_behavior, "value", str(f.aggregation_behavior)) != "NONE"
                            }),
                            "dependencies": sorted(set(parsed.source_dependencies + [a.target_entity for a in parsed.associations if a.target_entity])),
                            "sap_activated": False,
                        }
                    )
                elif ml.endswith((".md", ".json", ".docx", ".pdf", ".xlsx", ".py", ".abap")):
                    doc_specs.append(member)

        version_comparisons = self._compare_original_vs_corrected(raw_texts_by_stem)
        reusable_patterns = self._summarize_patterns(extracted_objects, zip_path.name)

        return {
            "status": "EXTRACTED",
            "archive": zip_path.name,
            "object_count": len(extracted_objects),
            "ddic_fixture_count": len(ddic_sources),
            "layer_counts": self._count_by_key(extracted_objects, "layer"),
            "object_type_counts": self._count_by_key(extracted_objects, "object_type"),
            "objects": extracted_objects,
            "ddic_sources": ddic_sources,
            "spec_documents": doc_specs,
            "original_vs_corrected": version_comparisons,
            "reusable_patterns": reusable_patterns,
        }

    @staticmethod
    def _count_by_key(items: list[dict[str, Any]], key: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in items:
            val = str(item.get(key) or "UNKNOWN")
            counts[val] = counts.get(val, 0) + 1
        return counts

    @staticmethod
    def _compare_original_vs_corrected(raw_map: dict[str, tuple[str, str]]) -> list[dict[str, Any]]:
        """Pair original vs corrected files (e.g. XQuery.txt vs XQuery1.txt or XQuery(Transient).txt)."""
        comparisons: list[dict[str, Any]] = []
        by_dir_stem: dict[str, dict[str, tuple[str, str]]] = {}
        for path_str, (_, text) in raw_map.items():
            p = Path(path_str)
            parent = str(p.parent)
            base_clean = re.sub(r"(?:\(Transient\)|1|_v2|_fixed|_corrected)$", "", p.stem, flags=re.IGNORECASE)
            key = f"{parent}/{base_clean}"
            by_dir_stem.setdefault(key, {})[p.stem] = (path_str, text)

        for group_key, variants in sorted(by_dir_stem.items()):
            if len(variants) < 2:
                continue
            names = sorted(variants.keys(), key=lambda s: (len(s), s))
            orig_name = names[0]
            for alt_name in names[1:]:
                p1, txt1 = variants[orig_name]
                p2, txt2 = variants[alt_name]
                diff = list(
                    difflib.unified_diff(
                        txt1.splitlines(),
                        txt2.splitlines(),
                        fromfile=p1,
                        tofile=p2,
                        lineterm="",
                        n=2,
                    )
                )
                l1, t1 = _infer_layer_and_type(txt1, p1)
                l2, t2 = _infer_layer_and_type(txt2, p2)
                comparisons.append(
                    {
                        "group": group_key,
                        "original_file": p1,
                        "variant_file": p2,
                        "original_type": f"{l1}/{t1}",
                        "variant_type": f"{l2}/{t2}",
                        "diff_line_count": len(diff),
                        "diff_excerpt": diff[:40],
                    }
                )
        return comparisons

    @staticmethod
    def _summarize_patterns(objects: list[dict[str, Any]], archive_name: str) -> dict[str, list[dict[str, Any]]]:
        by_layer: dict[str, list[dict[str, Any]]] = {}
        for obj in objects:
            layer = str(obj.get("layer") or "OTHER")
            entry = {
                "source_archive": archive_name,
                "file": obj["file"],
                "object_name": obj["object_name"],
                "object_type": obj["object_type"],
                "header_annotations": obj.get("header_annotations", []),
                "parameters": obj.get("parameters", []),
                "formulas": obj.get("formulas", []),
                "functions": obj.get("functions", []),
                "exception_aggregations": obj.get("exception_aggregations", []),
                "authorization_check": obj.get("authorization_check"),
                "joins": obj.get("joins", []),
                "pfcg_objects": obj.get("pfcg_objects", []),
            }
            by_layer.setdefault(layer, []).append(entry)
        return by_layer

    def run_discovery_and_import(self, *, extract_to_disk: bool = True) -> dict[str, Any]:
        disc = self.discover_archives()
        imported: list[dict[str, Any]] = []
        extractions: list[dict[str, Any]] = []
        for fname, pstr in disc["found"].items():
            p = Path(pstr)
            if extract_to_disk:
                subdir = ARCHIVE_EXTRACT_TARGETS.get(fname, p.stem.lower().replace(" ", "_"))
                extractions.append(self.safe_extract_archive(p, subdir))
            imported.append(self.inspect_zip(p))
        return {
            **disc,
            "extractions": extractions,
            "imported_archives": imported,
        }
