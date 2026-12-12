"""Read-only end-to-end Basic-to-Cube generation runner against live S3D (never creates/activates SAP objects)."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

from app.analysis import (
    CandidateBasicViewFinder,
    FieldClassifier,
    GapAnalyzer,
    RequirementAnalyzer,
    SourceSuitabilityAnalyzer,
)
from app.config import configure_logging, get_settings
from app.connectors import SAPADTConnector
from app.extraction import BoundedDDICResolver, OnDemandMetadataExtractor
from app.generators import CubeTemplateRenderer
from app.knowledge import KnowledgeBaseService
from app.models.cds import CDSViewMetadata
from app.planning import ArchitecturePlanner
from app.storage import SQLiteStore
from app.validators import ValidationContext, ValidationEngine

SCENARIO_SALES_REQ = (
    "Create an analytical Sales Performance Cube to analyze net sales amount and billing quantity "
    "by sales organization, company code, customer, material and billing date."
)

SCENARIO_PROCUREMENT_REQ = (
    "Create a procurement analytical Cube to analyze purchase order net amount and order quantity "
    "by purchasing organization, supplier, material and plant, wherever supported by actual source metadata."
)


def _write_e2e_report(payload: dict[str, Any], name_hint: str) -> tuple[str, str]:
    try:
        report_path = Path("data") / "reports" / f"cube_e2e_{name_hint}.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        return str(report_path), "PASS"
    except Exception:
        return "", "FAIL"


def run_single_scenario(
    *,
    scenario_label: str,
    cds_hint: str,
    requirement_text: str,
    connector: SAPADTConnector,
    extractor: OnDemandMetadataExtractor,
    kb: KnowledgeBaseService,
    settings: Any,
    allow_override: bool = False,
) -> tuple[dict[str, Any], int]:
    """Execute full 21-step read-only workflow with separated status flags and strict gating."""
    statuses: dict[str, str] = {
        "report_export_status": "NOT_RUN",
        "connection_status": "PASS",
        "sap_connectivity_status": "PASS",
        "source_retrieval_status": "NOT_RUN",
        "metadata_retrieval_status": "NOT_RUN",
        "source_suitability_status": "NOT_RUN",
        "business_domain_suitability_status": "NOT_RUN",
        "requirement_coverage_status": "NOT_RUN",
        "requirement_mapping_status": "NOT_RUN",
        "ddic_verification_status": "NOT_RUN",
        "pre_validation_status": "NOT_RUN",
        "ddl_generation_status": "NOT_RUN",
        "static_validation_status": "NOT_RUN",
        "business_logic_validation_status": "NOT_RUN",
        "production_readiness_status": "BLOCKED",
        "sap_syntax_validation_status": "BLOCKED_READ_ONLY",
        "sap_creation_status": "BLOCKED_READ_ONLY",
        "sap_activation_status": "BLOCKED_READ_ONLY",
        "overall_generation_status": "FAIL",
    }
    clean_req = (requirement_text or "").strip()
    if not clean_req:
        out = {
            "scenario": scenario_label,
            "statuses": statuses,
            "error": "Business requirement text is empty; refusing Cube generation.",
            "sap_live_read_only": settings.sap_live_read_only,
        }
        rpath, exp_st = _write_e2e_report(out, f"{scenario_label}_EMPTY_REQ")
        out["statuses"]["report_export_status"] = exp_st
        out["report_file"] = rpath
        print(f"[FAIL] Scenario={scenario_label}: Business requirement is empty. Report={rpath}", flush=True)
        return out, 1

    # Step 1-2: Interpret requirement domain & ambiguity before selecting any SAP CDS source
    dummy_view = CDSViewMetadata(cds_name="REQUIREMENT_PROBE", ddls_name="REQUIREMENT_PROBE")
    prelim_req = RequirementAnalyzer(settings).analyze(dummy_view, clean_req)
    target_domain, domain_ambiguous, matched_domains = RequirementAnalyzer.infer_business_domain_detailed(clean_req)
    explicit_cds = (cds_hint or "").strip().upper()

    if (target_domain == "General" or domain_ambiguous) and not explicit_cds:
        statuses["business_domain_suitability_status"] = "AMBIGUOUS_DOMAIN_REQUIRES_CLARIFICATION"
        statuses["overall_generation_status"] = "BLOCKED"
        out = {
            "scenario": scenario_label,
            "business_requirement": clean_req,
            "target_domain": target_domain,
            "matched_domains": matched_domains,
            "analysis_engine": prelim_req.analysis_engine,
            "fallback_reason": prelim_req.fallback_reason,
            "ambiguities": prelim_req.ambiguities,
            "reason": (
                f"Business domain could not be unambiguously determined (domain={target_domain}, "
                f"candidates={matched_domains}); clarify domain or specify explicit Basic CDS view."
            ),
            "statuses": statuses,
            "sap_live_read_only": settings.sap_live_read_only,
        }
        rpath, exp_st = _write_e2e_report(out, f"{scenario_label}_AMBIGUOUS_DOMAIN")
        out["statuses"]["report_export_status"] = exp_st
        out["report_file"] = rpath
        print(f"[BLOCKED] Scenario={scenario_label} | Ambiguous domain ({target_domain}) | Report={rpath}", flush=True)
        return out, 2

    selected_cds = explicit_cds
    candidates: list[dict[str, Any]] = []
    if not selected_cds:
        print(
            f"[E2E:{scenario_label}] Searching S3D for {target_domain} Basic CDS candidates (with underlying dependencies)...",
            flush=True,
        )
        candidates = CandidateBasicViewFinder.find_candidates(
            connector,
            limit=8,
            target_domain=target_domain,
            required_terms=prelim_req.required_fields,
            max_dependency_depth=2,
        )
        compatible = [
            c
            for c in candidates
            if c.get("suitable") and c.get("domain_compatibility") in ("COMPATIBLE", "RELATED_SD", "NOT_EVALUATED")
        ]
        if not compatible:
            statuses["source_retrieval_status"] = "PASS"
            statuses["metadata_retrieval_status"] = "PASS"
            statuses["source_suitability_status"] = "FAIL"
            statuses["business_domain_suitability_status"] = "NO_COMPATIBLE_SOURCE"
            statuses["overall_generation_status"] = "BLOCKED"
            out = {
                "scenario": scenario_label,
                "business_requirement": clean_req,
                "target_domain": target_domain,
                "analysis_engine": prelim_req.analysis_engine,
                "fallback_reason": prelim_req.fallback_reason,
                "candidates_inspected": candidates,
                "reason": (
                    f"No technically suitable Basic CDS in compatible domain '{target_domain}' was verified in S3D. "
                    "Domain substitution (e.g. using Procurement for Sales) is prohibited."
                ),
                "statuses": statuses,
                "sap_live_read_only": settings.sap_live_read_only,
            }
            rpath, exp_st = _write_e2e_report(out, f"{scenario_label}_BLOCKED")
            out["statuses"]["report_export_status"] = exp_st
            out["report_file"] = rpath
            print(
                f"[BLOCKED] Scenario={scenario_label} | Domain={target_domain} | CompatibleBasicFound=0 | Report={rpath}",
                flush=True,
            )
            return out, 2
        selected_cds = str(compatible[0]["ddls_name"])

    # Step 4-5: Actual DDL & DDIC extraction
    print(f"[E2E:{scenario_label}] Retrieving verified S3D metadata & DDIC types for {selected_cds}...", flush=True)
    meta = extractor.get_cds_view_metadata(selected_cds, force_refresh=True)
    statuses["source_retrieval_status"] = "PASS"
    statuses["metadata_retrieval_status"] = "PASS"
    sym = FieldClassifier.build_symbol_table(meta, business_context=clean_req)
    ddic_counts = BoundedDDICResolver.compute_reconciled_counts(meta, symbol_table=sym)
    statuses["ddic_verification_status"] = (
        "PASS"
        if ddic_counts["final_type_sap_verified"] > 0 and ddic_counts["final_type_unknown"] == 0
        else "WARNING"
    )

    # Step 6: Requirement-aware suitability + strict domain compatibility gate
    req = RequirementAnalyzer(settings).analyze(meta, clean_req)
    suit = SourceSuitabilityAnalyzer.evaluate(
        meta,
        sym,
        allow_reviewed_override=allow_override,
        override_justification="CLI E2E test" if allow_override else None,
        target_domain=req.business_domain,
        required_terms=req.required_fields,
    )
    statuses["source_suitability_status"] = suit.status.value
    if domain_ambiguous or req.business_domain == "General":
        statuses["business_domain_suitability_status"] = (
            "AMBIGUOUS_DOMAIN_REQUIRES_CLARIFICATION"
            if suit.domain_compatibility == "NOT_EVALUATED"
            else suit.domain_compatibility
        )
    else:
        statuses["business_domain_suitability_status"] = suit.domain_compatibility

    if (
        suit.domain_compatibility == "DOMAIN_MISMATCH"
        or statuses["business_domain_suitability_status"] == "AMBIGUOUS_DOMAIN_REQUIRES_CLARIFICATION"
        or not suit.suitable_for_cube_generation
    ):
        statuses["overall_generation_status"] = "BLOCKED"
        out = {
            "scenario": scenario_label,
            "business_requirement": clean_req,
            "source_cds": meta.ddls_name,
            "entity_name": meta.cds_name,
            "target_domain": req.business_domain,
            "ddic_verification_summary": ddic_counts,
            "suitability": suit.model_dump(),
            "candidates_inspected": candidates,
            "analysis_engine": req.analysis_engine,
            "fallback_reason": req.fallback_reason,
            "ambiguities": req.ambiguities,
            "statuses": statuses,
            "sap_live_read_only": settings.sap_live_read_only,
        }
        rpath, exp_st = _write_e2e_report(out, f"{scenario_label}_{meta.ddls_name}_BLOCKED")
        out["statuses"]["report_export_status"] = exp_st
        out["report_file"] = rpath
        print(
            f"[BLOCKED] Scenario={scenario_label} | Source={meta.ddls_name} | Suitability={suit.classification} "
            f"| DomainCompat={statuses['business_domain_suitability_status']} | PreValidation=NOT_RUN | Report={rpath}",
            flush=True,
        )
        return out, 2

    # Step 7-18: Gap Analysis, Planning (with collision check & association closure), and 23 Validators
    gap = GapAnalyzer.analyze(meta, sym, req)
    if gap.unresolved_mandatory_fields:
        statuses["requirement_coverage_status"] = "FAIL"
        statuses["requirement_mapping_status"] = "FAIL"
    elif any(m.mapping_type.value in ("ASSOCIATION", "ADDITIONAL_SOURCE_REQUIRED") for m in gap.mappings):
        statuses["requirement_coverage_status"] = "PARTIAL"
        statuses["requirement_mapping_status"] = "PARTIAL"
    else:
        statuses["requirement_coverage_status"] = "PASS"
        statuses["requirement_mapping_status"] = "PASS"

    live_conn = connector if getattr(connector, "_last_verified", None) is not None else None
    plan = ArchitecturePlanner(kb).build_plan(meta, sym, req, gap, connector=live_conn)
    biz_logic = GapAnalyzer.evaluate_business_logic_completeness(meta, req, plan.conditions)
    statuses["business_logic_validation_status"] = biz_logic["status"]

    ctx = ValidationContext(settings, kb, meta, sym, req, gap, plan)
    engine = ValidationEngine()
    pre = engine.run_pre_generation(ctx)
    statuses["pre_validation_status"] = pre.overall_status.value

    out: dict[str, Any] = {
        "scenario": scenario_label,
        "business_requirement": clean_req,
        "source_cds": meta.ddls_name,
        "entity_name": meta.cds_name,
        "candidates_inspected": candidates,
        "ddic_verification_summary": ddic_counts,
        "suitability": suit.model_dump(),
        "analysis_engine": req.analysis_engine,
        "fallback_reason": req.fallback_reason,
        "ambiguities": req.ambiguities,
        "gap_analysis": gap.model_dump(),
        "business_logic_validation": biz_logic,
        "plan": plan.model_dump(),
        "pre_validation": pre.model_dump(),
        "statuses": statuses,
        "sap_live_read_only": settings.sap_live_read_only,
    }

    if not pre.can_proceed_to_generation:
        statuses["ddl_generation_status"] = "SKIPPED_BLOCKED"
        statuses["static_validation_status"] = "NOT_RUN"
        statuses["production_readiness_status"] = "BLOCKED"
        statuses["overall_generation_status"] = "FAIL"
        rpath, exp_st = _write_e2e_report(out, plan.cube_name)
        out["statuses"]["report_export_status"] = exp_st
        out["report_file"] = rpath
        blocking_msgs = [
            f"{r.validator}: {'; '.join(r.errors)}"
            for r in pre.results
            if r.blocking and r.status.value == "FAIL"
        ]
        print(
            f"[FAIL] Scenario={scenario_label} | Source={meta.ddls_name} -> Cube={plan.cube_name} "
            f"| PreValidation={pre.overall_status.value} (DDL NOT generated) | Blockers={blocking_msgs} | Report={rpath}",
            flush=True,
        )
        return out, 3

    # Step 19-20: Render DDL & Run Static DDL Validation
    artifact = CubeTemplateRenderer().render(plan)
    full = engine.run_full(ctx, artifact.ddl_code)
    static_res = next((r for r in full.results if r.validator == "StaticSyntaxValidator"), None)
    statuses["static_validation_status"] = static_res.status.value if static_res else "NOT_RUN"

    out["generated_artifact"] = artifact.model_dump()
    out["full_validation"] = full.model_dump()

    if not full.can_proceed_to_generation:
        statuses["ddl_generation_status"] = "FAIL"
        statuses["production_readiness_status"] = "BLOCKED"
        statuses["overall_generation_status"] = "FAIL"
        rpath, exp_st = _write_e2e_report(out, plan.cube_name)
        out["statuses"]["report_export_status"] = exp_st
        out["report_file"] = rpath
        print(
            f"[FAIL] Scenario={scenario_label} | Cube={plan.cube_name} | StaticValidation=FAIL | Report={rpath}",
            flush=True,
        )
        return out, 4

    ddl_path = Path("data") / "reports" / f"{artifact.cube_name}.ddls.asddls"
    ddl_path.parent.mkdir(parents=True, exist_ok=True)
    ddl_path.write_text(artifact.ddl_code, encoding="utf-8")
    out["ddl_output_file"] = str(ddl_path)

    has_any_warnings = (
        pre.overall_status.value == "WARNING"
        or statuses["ddic_verification_status"] != "PASS"
        or statuses["requirement_coverage_status"] != "PASS"
        or statuses["business_logic_validation_status"] != "PASS"
        or suit.reuse_classification == "PRIVATE_INTERNAL_REVIEW"
    )
    statuses["ddl_generation_status"] = "GENERATED_WITH_WARNINGS" if has_any_warnings else "GENERATED"
    # Never claim PRODUCTION_READY while SAP syntax check is unexecuted / DDIC incomplete / private reuse unverified
    statuses["production_readiness_status"] = "NOT_READY_WARNINGS"
    statuses["overall_generation_status"] = "GENERATED_WITH_WARNINGS" if has_any_warnings else "PASS"

    rpath, exp_st = _write_e2e_report(out, plan.cube_name)
    out["statuses"]["report_export_status"] = exp_st
    out["report_file"] = rpath

    tag = "WARN" if has_any_warnings else "PASS"
    print(
        f"[{tag}] Scenario={scenario_label} | Source={meta.ddls_name} -> Cube={plan.cube_name} "
        f"| Engine={req.analysis_engine} | PreValidation={pre.overall_status.value} "
        f"| StaticValidation={statuses['static_validation_status']} | BizLogic={statuses['business_logic_validation_status']} "
        f"| Overall={statuses['overall_generation_status']} "
        f"| Keys={len(plan.keys)}, Dims={len(plan.dimensions)}, Measures={len(plan.measures)} "
        f"| DDL={ddl_path} | Report={rpath}",
        flush=True,
    )
    return out, 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run live read-only Basic-to-Cube generation workflow.")
    parser.add_argument(
        "--scenario",
        choices=["sales", "procurement", "both", "custom"],
        default="custom",
        help="Built-in E2E business scenario or 'both'.",
    )
    parser.add_argument("--cds", default="", help="Explicit Basic CDS View name (auto-discovers if omitted).")
    parser.add_argument("--requirement", default="", help="Business requirement text (required unless using --scenario).")
    parser.add_argument("--allow-override", action="store_true", help="Apply explicit architect override if needed.")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging([settings.sap_password, settings.gemini_api_key])
    connector = SAPADTConnector(settings)
    store = SQLiteStore(settings.resolved_db_path())
    kb = KnowledgeBaseService()
    extractor = OnDemandMetadataExtractor(settings, connector, store)

    conn = connector.test_connection()
    if not conn.get("connected"):
        print(f"[ERROR] S3D connection failed: {conn.get('message')}", file=sys.stderr)
        return 1

    if args.scenario == "both":
        runs: list[tuple[str, str, str]] = [
            ("SCENARIO_A_SALES", "", SCENARIO_SALES_REQ),
            ("SCENARIO_B_PROCUREMENT", "I_PURCHASEORDERITEM", SCENARIO_PROCUREMENT_REQ),
        ]
    elif args.scenario == "sales":
        runs = [("SCENARIO_A_SALES", args.cds, args.requirement or SCENARIO_SALES_REQ)]
    elif args.scenario == "procurement":
        runs = [("SCENARIO_B_PROCUREMENT", args.cds or "I_PURCHASEORDERITEM", args.requirement or SCENARIO_PROCUREMENT_REQ)]
    else:
        req_text = args.requirement.strip() or SCENARIO_SALES_REQ
        runs = [("CUSTOM", args.cds, req_text)]

    worst_rc = 0
    for label, cds_hint, req_text in runs:
        _, rc = run_single_scenario(
            scenario_label=label,
            cds_hint=cds_hint,
            requirement_text=req_text,
            connector=connector,
            extractor=extractor,
            kb=kb,
            settings=settings,
            allow_override=args.allow_override,
        )
        if rc != 0 and worst_rc == 0:
            worst_rc = rc

    return worst_rc


if __name__ == "__main__":
    sys.exit(main())
