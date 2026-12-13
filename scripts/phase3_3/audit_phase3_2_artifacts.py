"""Phase 3.3 Step 1 & 2: Independent Revalidation & Defect Matrix Audit of Phase 3.2 Package (Offline, No Gemini)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.extraction.ddl_parser import DDLParser
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.planning import GeneratedObjectArtifact
from app.validators.multi_stage_validator import MultiStageValidator


def _infer_layer_and_type(name: str, ddl: str) -> tuple[str, str]:
    up = ddl.upper()
    if name.upper().startswith("ZDCL_") or "DEFINE ROLE" in up:
        return "DCL", "DCL_ACCESS_CONTROL"
    if "PROVIDER CONTRACT ANALYTICAL_QUERY" in up or "@ANALYTICS.QUERY: TRUE" in up:
        return "CONSUMPTION", "TRANSIENT_ANALYTICAL_QUERY"
    if "@ANALYTICS.DATACATEGORY: #CUBE" in up:
        return "CUBE", "CUBE_VIEW"
    if "@VDM.VIEWTYPE: #COMPOSITE" in up:
        return "COMPOSITE", "COMPOSITE_VIEW"
    if "@ANALYTICS.DATACATEGORY: #DIMENSION" in up:
        return "DIMENSION", "DIMENSION_VIEW"
    if "@OBJECTMODEL.DATACATEGORY: #TEXT" in up:
        return "TEXT", "TEXT_VIEW"
    return "BASIC", "BASIC_VIEW"


def run_initial_audit() -> dict[str, Any]:
    pkg_dir = PROJECT_ROOT / "PHASE3_2_INSPECTION_PACKAGE"
    gen_dir = pkg_dir / "GENERATED_CDS"
    kb = KnowledgeBaseService()
    validator = MultiStageValidator(kb)

    package_results: dict[str, Any] = {}
    for scn_dir in sorted(gen_dir.iterdir()):
        if not scn_dir.is_dir():
            continue
        rel = "2025" if "_2025_" in scn_dir.name else "2023"
        artifacts: list[GeneratedObjectArtifact] = []
        for fpath in sorted(scn_dir.iterdir()):
            if not fpath.is_file() or fpath.suffix not in (".asddls", ".asdcls"):
                continue
            ddl = fpath.read_text(encoding="utf-8")
            name = fpath.stem
            layer, otype = _infer_layer_and_type(name, ddl)
            parsed = DDLParser.parse(ddl, cds_name_hint=name)
            import hashlib
            artifacts.append(
                GeneratedObjectArtifact(
                    object_name=name,
                    object_type=otype,
                    cds_layer=layer,
                    ddl_source=ddl,
                    source_hash=hashlib.sha256(ddl.encode("utf-8")).hexdigest(),
                    projected_fields=[f.projected_alias for f in parsed.fields],
                    parameters=[p.name for p in parsed.parameters],
                )
            )

        # Sort bottom-up roughly so upstream artifacts exist cleanly when checking Stage 18
        layer_order = {"BASIC": 0, "TEXT": 1, "DIMENSION": 2, "COMPOSITE": 3, "CUBE": 4, "CONSUMPTION": 5, "DCL": 6}
        artifacts.sort(key=lambda a: (layer_order.get(a.cds_layer, 9), a.object_name))
        res = validator.validate_workflow_20_stages(artifacts, arch_plan=None, release=rel)
        package_results[scn_dir.name] = {
            "release": rel,
            "artifact_count": len(artifacts),
            "validator_passed": res["passed"],
            "errors": res["errors"],
            "warnings": res["warnings"],
        }

    # Audit Prompts
    prompt_dir = pkg_dir / "RENDERED_LLM_PROMPTS"
    prompt_audit = []
    for pfile in sorted(prompt_dir.rglob("*.txt")):
        txt = pfile.read_text(encoding="utf-8")
        prompt_audit.append({
            "file": str(pfile.relative_to(pkg_dir)),
            "chars": len(txt),
            "trimmed": "SECTION_TRIMMED_SAFELY" in txt,
            "mentions_csrf_or_etag": bool(re.search(r"\bCSRF\b|\bETag\b", txt, re.IGNORECASE)),
            "contains_dummy_constant_ban_with_count_distinct": (
                "exceptionAggregationBehavior" in txt and "dummy" in txt.lower()
            ),
        })

    out_dir = PROJECT_ROOT / "data" / "phase3_3"
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "phase3_2_package_revalidation": package_results,
        "prompt_audit_count": len(prompt_audit),
        "trimmed_prompt_count": sum(1 for p in prompt_audit if p["trimmed"]),
        "csrf_etag_prompt_count": sum(1 for p in prompt_audit if p["mentions_csrf_or_etag"]),
        "prompt_audit": prompt_audit,
    }
    (out_dir / "phase3_2_initial_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_initial_audit()
    print("=== PHASE 3.2 PACKAGE REVALIDATION (PRE-PHASE-3.3 VALIDATOR) ===")
    for k, v in rep["phase3_2_package_revalidation"].items():
        print(f"  {k}: count={v['artifact_count']} passed={v['validator_passed']} errors={len(v['errors'])} warnings={len(v['warnings'])}")
        for e in v["errors"]:
            print(f"     ERR: {e}")
    print(f"=== PROMPTS: total={rep['prompt_audit_count']} trimmed={rep['trimmed_prompt_count']} csrf_etag={rep['csrf_etag_prompt_count']} ===")
