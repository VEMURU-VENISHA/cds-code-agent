"""Read-only Phase 3.4 Audit Extractor (writes ONLY to artifact scratch JSON)."""

from __future__ import annotations

import inspect
import json
import os
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "audit"
OUT_DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "backend"))
os.environ["SAP_LIVE_TEST"] = "false"

from app.knowledge.compatibility_engine import CompatibilityEngine
from app.knowledge.registry_service import KnowledgeBaseService
from app.knowledge.template_registry import TemplateRegistry
from app.knowledge.template_verifier import verify_all_templates_individually
from app.knowledge.unified_loader import UnifiedKnowledgeLoader
from app.storage.sqlite_store import SQLiteStore


def main() -> None:
    tr = TemplateRegistry()
    kb = KnowledgeBaseService()
    compat = CompatibilityEngine()
    verifier = verify_all_templates_individually(tr, compat)

    # 1. Line numbers for every template_id in template_registry.py
    tr_path = ROOT / "backend" / "app" / "knowledge" / "template_registry.py"
    tr_lines = tr_path.read_text(encoding="utf-8").splitlines()
    tid_lines: dict[str, int] = {}
    for idx, line in enumerate(tr_lines, 1):
        m = re.search(r'_t\(\s*"([A-Z0-9_]+)"', line)
        if m:
            tid_lines[m.group(1)] = idx

    # Inspect test files for references to each template_id or layer/template keywords
    test_files = sorted((ROOT / "backend" / "tests").glob("test_*.py"))
    test_texts = {tf.name: tf.read_text(encoding="utf-8", errors="ignore") for tf in test_files}

    # Inspect consolidated KB & validation reports
    master_kb = json.loads((ROOT / "sap_cds_knowledge_base" / "master_knowledge.json").read_text(encoding="utf-8"))
    kb_index = json.loads((ROOT / "sap_cds_knowledge_base" / "knowledge_index.json").read_text(encoding="utf-8"))
    kb_manifest = json.loads((ROOT / "sap_cds_knowledge_base" / "knowledge_manifest.json").read_text(encoding="utf-8"))
    cov_report = json.loads((ROOT / "docs" / "KNOWLEDGE_COVERAGE_REPORT.json").read_text(encoding="utf-8"))
    ref_import = json.loads((ROOT / "docs" / "REFERENCE_IMPORT_REPORT.json").read_text(encoding="utf-8"))

    # Inspect reference archives & reference_examples
    archives_info = {}
    for zname in ("Sales Performance-1.zip", "Collections_Spec_Package.zip"):
        zp = ROOT / "reference_archives" / zname
        if zp.exists():
            with zipfile.ZipFile(zp, "r") as zf:
                archives_info[zname] = zf.namelist()
    ref_examples = [
        str(p.relative_to(ROOT))
        for p in sorted((ROOT / "reference_examples").rglob("*"))
        if p.is_file()
    ]

    # Collect runtime usage across all Phase 3.4 DBs and PHASE3_4_INSPECTION_PACKAGE
    runtime_workflows = []
    template_usage_map: dict[str, list[dict]] = {}
    db_files = sorted((ROOT / "data" / "phase3_4").glob("p34_*.db"))
    for dbf in db_files:
        store = SQLiteStore(str(dbf))
        sessions = store.list_workflow_sessions()
        for meta in sessions:
            wf_id = meta.get("workflow_id") or meta.get("session_id")
            raw = store.get_workflow_session(wf_id)
            if not raw:
                continue
            ctx = raw.get("context") or {}
            arts = ctx.get("generated_artifacts") or []
            arch_objs = {o["object_name"]: o for o in (ctx.get("arch_plan") or {}).get("objects", []) if isinstance(o, dict)}
            sel_tmpls = ctx.get("selected_templates") or {}
            val_rep = ctx.get("validation_20_stage") or ctx.get("cross_layer_validation") or {}
            per_obj_val = val_rep.get("object_reports") or val_rep.get("per_object") or {}

            wf_objs = []
            for a in arts:
                oname = a.get("object_name", "")
                po = arch_objs.get(oname, {})
                tmps = a.get("template_ids_used") or sel_tmpls.get(oname) or po.get("template_candidates") or []
                gctx = a.get("generation_context") or {}
                km = gctx.get("knowledge_metrics") or {}
                prompt_txt = a.get("full_prompt") or a.get("prompt_preview") or ""
                vrec = per_obj_val.get(oname, {})
                vpassed = vrec.get("passed", a.get("validation_passed"))
                ann_ids = [x.get("annotation") or x.get("id") for x in (gctx.get("filtered_annotations") or []) if isinstance(x, dict)]
                fn_ids = [x.get("name") or x.get("function") or x.get("id") for x in (gctx.get("filtered_functions") or []) if isinstance(x, dict)]
                form_ids = [x.get("formula_id") or x.get("id") for x in (gctx.get("relevant_formulas") or []) if isinstance(x, dict)]
                err_ids = [x.get("error_id") or x.get("id") for x in (gctx.get("error_prevention_rules") or []) if isinstance(x, dict)]
                ref_ids = [x.get("example_id") or x.get("object_name") or str(x)[:40] for x in (gctx.get("reference_examples") or [])]
                rec_entry = {
                    "db": dbf.name,
                    "workflow_id": wf_id,
                    "sap_release": raw.get("sap_release"),
                    "mode": ctx.get("execution_mode") or ctx.get("pipeline_mode"),
                    "object_name": oname,
                    "cds_layer": a.get("cds_layer"),
                    "object_type": a.get("object_type"),
                    "selected_templates": tmps,
                    "prompt_chars": len(prompt_txt),
                    "ddl_chars": len(a.get("ddl_source") or ""),
                    "knowledge_rule_ids_used": a.get("knowledge_rule_ids_used") or [],
                    "supplied_annotations": ann_ids,
                    "supplied_functions": fn_ids,
                    "supplied_formulas": form_ids,
                    "supplied_error_rules": err_ids,
                    "knowledge_metrics": km,
                    "ref_examples_count": len(ref_ids),
                    "ref_examples_ids": ref_ids,
                    "validation_passed": vpassed,
                    "generation_source": a.get("generation_source"),
                }
                wf_objs.append(rec_entry)
                for tid in tmps:
                    template_usage_map.setdefault(tid, []).append(rec_entry)

            runtime_workflows.append({
                "db": dbf.name,
                "workflow_id": wf_id,
                "sap_release": raw.get("sap_release"),
                "overall_status": raw.get("overall_status"),
                "execution_mode": ctx.get("execution_mode"),
                "artifact_count": len(arts),
                "objects": wf_objs,
                "pending_objects": ctx.get("pending_generation_objects") or [],
                "ledger_count": len(ctx.get("gemini_generation_ledger") or []),
            })

    # Inspect verifier results keyed by template_id
    ver_by_tid = {}
    for item in verifier.get("results", []):
        ver_by_tid.setdefault(item["template_id"], []).append(item)

    # Export all 47 templates with full fields
    templates_out = []
    for t in tr.templates:
        td = t.model_dump()
        tid = t.template_id
        tests_hitting_tid = []
        for tf_name, txt in test_texts.items():
            if tid in txt:
                # Find specific def test_* names near match
                defs = re.findall(r"def (test_[A-Za-z0-9_]+)", txt)
                tests_hitting_tid.append({"file": tf_name, "exact_tid_match": True, "file_test_count": len(defs)})
        td["source_file"] = "backend/app/knowledge/template_registry.py"
        td["definition_line"] = tid_lines.get(tid)
        td["verification_results"] = ver_by_tid.get(tid, [])
        td["direct_test_references"] = tests_hitting_tid
        td["runtime_usage_count_in_p34"] = len(template_usage_map.get(tid, []))
        td["runtime_usages_sample"] = template_usage_map.get(tid, [])[:10]
        templates_out.append(td)

    canonical_recs = master_kb.get("canonical_records", []) if isinstance(master_kb, dict) else master_kb
    payload = {
        "template_count": len(templates_out),
        "templates": templates_out,
        "verifier_summary": {k: v for k, v in verifier.items() if k != "results"},
        "archives_info": archives_info,
        "reference_examples": ref_examples,
        "reference_import_report": ref_import,
        "knowledge_coverage_report": cov_report,
        "master_kb_count": len(canonical_recs),
        "kb_index": kb_index,
        "kb_manifest": kb_manifest,
        "master_kb_conflicts": master_kb.get("conflicts", []) if isinstance(master_kb, dict) else [],
        "master_kb_graph_nodes": master_kb.get("graph_nodes", []) if isinstance(master_kb, dict) else [],
        "master_kb_graph_edges": master_kb.get("graph_edges", []) if isinstance(master_kb, dict) else [],
        "master_kb_sample_keys": sorted(list(canonical_recs[0].keys())) if canonical_recs else [],
        "master_kb_records": canonical_recs,
        "runtime_workflows": runtime_workflows,
        "template_usage_counts": {t["template_id"]: t["runtime_usage_count_in_p34"] for t in templates_out},
    }
    (OUT_DIR / "audit_extract.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print("WROTE:", OUT_DIR / "audit_extract.json", "templates=", len(templates_out), "master_kb=", payload["master_kb_count"], "dbs=", len(db_files))


if __name__ == "__main__":
    main()
