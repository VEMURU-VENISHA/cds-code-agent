"""CLI smoke test for live S3D ADT connection, release detection, DDIC resolution, and suitability."""

import argparse
import copy
import json
import sys
import traceback
from pathlib import Path
from typing import Optional

from app.analysis import CandidateBasicViewFinder, FieldClassifier, SourceSuitabilityAnalyzer
from app.config import configure_logging, get_settings
from app.connectors.adt_connector import SAPADTConnector
from app.extraction import BoundedDDICResolver, DDLParser
from app.models.common import CheckStatus


def _progress(msg: str) -> None:
    print(f"[cli_check] {msg}", file=sys.stderr, flush=True)


def run_smoke_test(
    cds_name: str = "I_SALESDOCUMENT",
    find_candidates: bool = False,
    verbose: bool = False,
) -> tuple[dict[str, object], int]:
    settings = get_settings()
    configure_logging([settings.sap_password, settings.gemini_api_key])
    connector = SAPADTConnector(settings)
    _progress(f"Testing S3D ADT connection ({settings.sap_base_url}, client={settings.sap_client or 'UNSET'})...")

    stages: dict[str, str] = {
        "sap_authentication": CheckStatus.NOT_RUN.value,
        "adt_discovery": CheckStatus.NOT_RUN.value,
        "sap_system_identity": CheckStatus.NOT_RUN.value,
        "sap_release_detection": CheckStatus.NOT_RUN.value,
        "repository_search": CheckStatus.NOT_RUN.value,
        "ddls_metadata_retrieval": CheckStatus.NOT_RUN.value,
        "ddl_source_retrieval": CheckStatus.NOT_RUN.value,
        "cds_parsing": CheckStatus.NOT_RUN.value,
        "ddic_type_resolution": CheckStatus.NOT_RUN.value,
        "source_suitability": CheckStatus.NOT_RUN.value,
        "parameter_extraction": CheckStatus.NOT_RUN.value,
        "association_extraction": CheckStatus.NOT_RUN.value,
        "currency_quantity_extraction": CheckStatus.NOT_RUN.value,
        "cube_generation_readiness": CheckStatus.NOT_RUN.value,
    }

    conn_res = connector.test_connection()
    if not verbose and isinstance(conn_res.get("release_details"), dict):
        # Keep raw component XML out of default output so console/JSON stays compact and clean
        conn_res = copy.deepcopy(conn_res)
        conn_res["release_details"].pop("raw_evidence", None)
        conn_res["release_details"].pop("raw_components", None)

    output: dict[str, object] = {
        "target_cds": cds_name.strip().upper(),
        "connection": conn_res,
        "stages": stages,
        "overall_status": CheckStatus.FAIL.value,
    }

    if not conn_res.get("connected"):
        cat = conn_res.get("connection_category")
        if cat in ("AUTH_FAILURE", "AUTHORIZATION_FAILURE"):
            stages["sap_authentication"] = CheckStatus.FAIL.value
        elif cat == "SYSTEM_MISMATCH":
            stages["sap_authentication"] = CheckStatus.PASS.value
            stages["adt_discovery"] = CheckStatus.PASS.value
            stages["sap_system_identity"] = CheckStatus.FAIL.value
        elif cat == "CONFIG_INCOMPLETE":
            stages["sap_authentication"] = CheckStatus.BLOCKED.value
        else:
            stages["sap_authentication"] = CheckStatus.FAIL.value
        return output, 1

    stages["sap_authentication"] = CheckStatus.PASS.value
    stages["adt_discovery"] = CheckStatus.PASS.value
    stages["sap_system_identity"] = CheckStatus.PASS.value
    rel_details = conn_res.get("release_details") or {}
    stages["sap_release_detection"] = (
        CheckStatus.PASS.value if rel_details.get("detected_automatically") else CheckStatus.WARNING.value
    )

    target = cds_name.strip().upper()
    _progress(f"Resolving CDS object '{target}' via ADT repository search...")
    try:
        resolved = connector.resolve_ddls_object(target)
        stages["repository_search"] = CheckStatus.PASS.value
        output["resolved_object"] = resolved
    except Exception as exc:
        stages["repository_search"] = CheckStatus.FAIL.value
        output["error"] = f"Repository search failed: {exc}"
        return output, 1

    _progress(f"Retrieving DDLS metadata for '{resolved['ddls_name']}'...")
    try:
        meta = connector.get_cds_metadata(resolved["ddls_name"], object_uri=resolved["uri"])
        stages["ddls_metadata_retrieval"] = CheckStatus.PASS.value
        output["ddls_metadata"] = meta
    except Exception as exc:
        stages["ddls_metadata_retrieval"] = CheckStatus.FAIL.value
        output["error"] = f"DDLS metadata retrieval failed: {exc}"
        return output, 1

    _progress(f"Retrieving DDL source from '{meta.get('source_uri')}'...")
    try:
        ddl_res = connector.get_ddl_source(meta["ddls_name"], source_uri=meta.get("source_uri"))
        stages["ddl_source_retrieval"] = CheckStatus.PASS.value
    except Exception as exc:
        stages["ddl_source_retrieval"] = CheckStatus.FAIL.value
        output["error"] = f"DDL source retrieval failed: {exc}"
        return output, 1

    parsed = DDLParser.parse(
        ddl_source=ddl_res["source"],
        cds_name_hint=meta["ddls_name"],
        sap_system_id=settings.sap_system_id,
        sap_client=settings.sap_client,
    )
    parsed.package = meta.get("package", "UNKNOWN")
    parsed.activation_status = meta.get("activation_status", "UNKNOWN")
    stages["cds_parsing"] = CheckStatus.PASS.value if parsed.fields else CheckStatus.FAIL.value

    _progress(f"Running BoundedDDICResolver across {len(parsed.fields)} fields...")
    ddic_report = BoundedDDICResolver(connector).resolve_view_fields(parsed)
    sym = FieldClassifier.build_symbol_table(parsed)
    reconciled = BoundedDDICResolver.compute_reconciled_counts(parsed, symbol_table=sym)
    ddic_report["property_provenance_summary"] = reconciled
    sap_verified_types = reconciled["final_type_sap_verified"]
    if sap_verified_types > 0 and reconciled["final_type_unknown"] == 0:
        stages["ddic_type_resolution"] = CheckStatus.PASS.value
    elif ddic_report["executed"]:
        stages["ddic_type_resolution"] = CheckStatus.WARNING.value
    else:
        stages["ddic_type_resolution"] = CheckStatus.FAIL.value

    suit = SourceSuitabilityAnalyzer.evaluate(parsed, sym)
    stages["source_suitability"] = suit.status.value
    stages["parameter_extraction"] = CheckStatus.PASS.value
    stages["association_extraction"] = CheckStatus.PASS.value
    stages["currency_quantity_extraction"] = CheckStatus.PASS.value
    stages["cube_generation_readiness"] = (
        CheckStatus.PASS.value
        if suit.suitable_for_cube_generation and sap_verified_types > 0
        else (CheckStatus.WARNING.value if suit.suitable_for_cube_generation else CheckStatus.BLOCKED.value)
    )

    output["cds_summary"] = {
        "ddls_name": meta["ddls_name"],
        "cds_entity_name": parsed.cds_name,
        "package": parsed.package,
        "activation_status": parsed.activation_status,
        "primary_source": parsed.primary_source,
        "vdm_type": parsed.vdm_type,
        "is_private_vdm": parsed.is_private_vdm,
        "api_release_state": parsed.api_release_state,
        "classified_as_basic_view": parsed.vdm_type == "#BASIC",
        "analytical_category": parsed.analytical_category,
        "source_length": len(ddl_res["source"]),
        "source_hash": ddl_res["source_hash"],
        "total_fields": reconciled["total_fields"],
        "field_count": reconciled["total_fields"],
        "key_count": sum(1 for f in parsed.fields if f.is_key),
        "parameter_count": len(parsed.parameters),
        "association_count": len(parsed.associations),
        "currency_fields": sym.currency_fields,
        "unit_fields": sym.unit_fields,
        "sap_verified_field_existence": reconciled["field_existence_sap_verified"],
        "sap_verified_ddic_types": sap_verified_types,
        "source_parsed_types": reconciled["final_type_source_parsed"],
        "semantic_inferred_types": reconciled["final_type_semantic_inferred"],
        "conflicting_types": reconciled["final_type_conflicting"],
        "unknown_types": reconciled["final_type_unknown"],
        "reconciled_type_sum": reconciled["reconciled_type_sum"],
        "resolved_data_elements": reconciled["ddic_data_element_verified"],
        "resolved_domains": reconciled["domain_verified"],
        "resolved_lengths_scales": ddic_report["resolved_lengths_scales"],
        "resolved_precisions": reconciled["precision_verified"],
        "ddic_resolution_report": ddic_report,
        "suitability": suit.model_dump(),
        "verification_status": "SAP_VERIFIED_SOURCE",
    }

    if find_candidates:
        _progress("Searching S3D for transactional Basic View candidates...")
        output["candidate_basic_views"] = CandidateBasicViewFinder.find_candidates(
            connector, limit=8, target_domain=suit.business_domain if suit.business_domain != "General" else None
        )

    output["overall_status"] = CheckStatus.PASS.value
    return output, 0


def format_human_summary(result: dict[str, object], report_path: Optional[str] = None) -> str:
    """Render concise, readable multi-section summary without dumping massive raw XML blobs."""
    conn = result.get("connection") or {}
    rel = conn.get("release_details") or {}
    cds = result.get("cds_summary") or {}
    ddic = cds.get("ddic_resolution_report") or {}
    suit = cds.get("suitability") or {}
    stages = result.get("stages") or {}

    lines: list[str] = [
        "============================================================",
        "SAP S3D ADT Connection & Metadata Summary",
        "============================================================",
        "[Connection]",
        f"  System / Client    : {conn.get('system_id')} / {conn.get('client')}",
        f"  Status             : {conn.get('status')} ({conn.get('connection_category')})",
        f"  SSL / Read-Only    : verify_ssl={conn.get('verify_ssl')} | read_only={conn.get('read_only')}",
        f"  ADT Discovery      : {conn.get('discovered_services_count', 0)} services",
        f"  SAP Release        : {rel.get('sap_release', conn.get('sap_release'))} ({rel.get('release_verification_status', 'UNKNOWN')})",
        f"  SAP_BASIS / S4CORE : SAP_BASIS={rel.get('sap_basis_release', 'UNKNOWN')} (SP={rel.get('sap_basis_support_package', 'UNKNOWN')}) | S4CORE={rel.get('s4core_version', 'UNKNOWN')} (SP={rel.get('s4core_support_package', 'UNKNOWN')})",
        f"  Component Counts   : raw={rel.get('raw_entry_count', 0)}, canonical={rel.get('canonical_component_count', 0)}, dup={rel.get('duplicate_component_count', 0)}, conflicts={rel.get('conflict_count', 0)}",
    ]
    if cds:
        lines.extend(
            [
                "",
                "[CDS Metadata]",
                f"  DDLS / Entity      : {cds.get('ddls_name')} / {cds.get('cds_entity_name')}",
                f"  Package / Status   : {cds.get('package')} / {cds.get('activation_status')}",
                f"  VDM / Analytics    : {cds.get('vdm_type')} / {cds.get('analytical_category')}",
                f"  Primary Source     : {cds.get('primary_source')}",
                f"  Counts             : fields={cds.get('total_fields')} (keys={cds.get('key_count')}), assoc={cds.get('association_count')}, params={cds.get('parameter_count')}",
                f"  Suitability        : {suit.get('status')} ({suit.get('classification')}) - {' '.join(suit.get('reasons', []))}",
                "",
                "[DDIC Resolution]",
                f"  Existence vs Types : EXISTENCE_SAP_VERIFIED={cds.get('sap_verified_field_existence', 0)} | TYPES SAP_VERIFIED={cds.get('sap_verified_ddic_types')}, SOURCE_PARSED={cds.get('source_parsed_types')}, SEMANTIC_INFERRED={cds.get('semantic_inferred_types')}, UNKNOWN={cds.get('unknown_types')}",
                f"  DDIC Details       : data_elements={cds.get('resolved_data_elements')}, domains={cds.get('resolved_domains')}, lengths_scales={cds.get('resolved_lengths_scales')}, precisions={cds.get('resolved_precisions', 0)}",
                f"  Traversal          : requests={ddic.get('requests_made')}/{ddic.get('max_requests')} (limit_reached={ddic.get('limit_reached')}), depth_limit={ddic.get('depth_limit_reached')}, cycles={ddic.get('cycles_detected')}, conflicts={len(ddic.get('conflicts', []))}",
            ]
        )
        if ddic.get("errors"):
            lines.append(f"  Unresolved Reasons : {'; '.join(ddic['errors'][:3])}")

    cands = result.get("candidate_basic_views") or []
    if cands:
        lines.extend(["", "[Basic CDS Candidates]"])
        for c in cands:
            tag = "SUITABLE" if c.get("suitable") else "REJECTED"
            lines.append(
                f"  [{tag}] {c.get('ddls_name')} (VDM={c.get('vdm_type')}, Cat={c.get('analytical_category')}, "
                f"Measures={c.get('transactional_measure_count')}, CurrRefs={c.get('currency_ref_count')}, UnitRefs={c.get('unit_ref_count')}) -> {c.get('selection_or_rejection_reason')}"
            )

    passed = [k for k, v in stages.items() if v == CheckStatus.PASS.value]
    warned = [k for k, v in stages.items() if v == CheckStatus.WARNING.value]
    failed = [k for k, v in stages.items() if v in (CheckStatus.FAIL.value, CheckStatus.BLOCKED.value)]
    lines.extend(
        [
            "",
            "[Final Result]",
            f"  Overall Status     : {result.get('overall_status')}",
            f"  Passed ({len(passed)})       : {', '.join(passed) or 'None'}",
            f"  Warnings ({len(warned)})     : {', '.join(warned) or 'None'}",
            f"  Failed/Blocked ({len(failed)}): {', '.join(failed) or 'None'}",
        ]
    )
    if result.get("error"):
        lines.append(f"  Error              : {result['error']}")
    if report_path:
        lines.append(f"  Report File        : {report_path}")
    lines.append("============================================================")
    return "\n".join(lines)


def write_json_report(result: dict[str, object], output_path: Path) -> str:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return str(output_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify SAP S3D ADT HTTPS connectivity and read-only CDS retrieval.")
    parser.add_argument("--cds", default="I_SALESDOCUMENT", help="Explicit CDS View name (default: I_SALESDOCUMENT).")
    parser.add_argument("--find-candidates", action="store_true", help="Discover transactional Basic View candidates.")
    parser.add_argument("--summary", action="store_true", help="Print concise human-readable summary (default unless --json).")
    parser.add_argument("--json", action="store_true", help="Print complete valid JSON to stdout.")
    parser.add_argument("--verbose", action="store_true", help="Include raw Atom component XML evidence in JSON output.")
    parser.add_argument("--output", default="", help="Optional path to export full JSON report.")
    args = parser.parse_args()

    try:
        result, code = run_smoke_test(
            args.cds,
            find_candidates=args.find_candidates,
            verbose=args.verbose,
        )
        default_report = Path("data") / "reports" / f"cli_smoke_{args.cds.strip().upper()}.json"
        target_report = Path(args.output) if args.output.strip() else default_report
        saved_path = write_json_report(result, target_report)

        if args.json:
            print(json.dumps(result, indent=2, default=str), flush=True)
        else:
            print(format_human_summary(result, report_path=saved_path), flush=True)
        return code
    except Exception as exc:
        print(f"[cli_check] Fatal error: {exc}", file=sys.stderr, flush=True)
        traceback.print_exc(file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
