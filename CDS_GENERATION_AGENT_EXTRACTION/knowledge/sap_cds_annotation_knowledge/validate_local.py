"""Comprehensive local JSON, schema, evidence, and matrix validator for sap_cds_annotation_knowledge/."""

import json
from pathlib import Path


def validate(root: Path | None = None) -> int:
    root = root or Path(__file__).resolve().parent
    structural_errors: list[str] = []
    evidence_errors: list[str] = []
    coverage_warnings: list[str] = []

    for jf in root.rglob("*.json"):
        if ".venv" in jf.parts:
            continue
        try:
            json.loads(jf.read_text(encoding="utf-8"))
        except Exception as exc:
            structural_errors.append(f"Invalid JSON in {jf.relative_to(root)}: {exc}")

    ev_path = root / "sources" / "annotation_evidence.json"
    ev_ids = {e["evidence_id"] for e in json.loads(ev_path.read_text(encoding="utf-8"))} if ev_path.exists() else set()

    canon_by_rel: dict[str, dict[str, dict]] = {}
    doc_verified_count = 0
    unverified_count = 0
    adt_verified_count = 0

    for rel in ("s4hana_2023", "s4hana_2025"):
        canon_path = root / rel / "all_annotations.json"
        canon = json.loads(canon_path.read_text(encoding="utf-8"))
        seen_ids: set[str] = set()
        seen_names: dict[str, dict] = {}
        for item in canon:
            aid = item.get("annotation_id")
            aname = item.get("annotation_name")
            if not aid:
                structural_errors.append(f"{rel}/all_annotations.json: missing annotation_id")
            elif aid in seen_ids:
                structural_errors.append(f"{rel}/all_annotations.json: duplicate annotation_id '{aid}'")
            else:
                seen_ids.add(aid)

            if not aname:
                structural_errors.append(f"{rel}/all_annotations.json: missing annotation_name for '{aid}'")
            elif aname in seen_names:
                structural_errors.append(f"{rel}/all_annotations.json: duplicate annotation_name '{aname}'")
            else:
                seen_names[aname] = item

            if item.get("adt_verified"):
                adt_verified_count += 1
            if item.get("documentation_verified"):
                doc_verified_count += 1
                s_evs = item.get("source_evidence_ids") or []
                if not s_evs:
                    evidence_errors.append(f"{rel}/all_annotations.json: '{aid}' has documentation_verified=true without source_evidence_ids")
                for eid in s_evs:
                    if eid not in ev_ids:
                        evidence_errors.append(f"{rel}/all_annotations.json: '{aid}' references unknown evidence_id '{eid}'")
            else:
                unverified_count += 1
                coverage_warnings.append(f"{rel}/all_annotations.json: '{aid}' is NOT_VERIFIED")

        canon_by_rel[rel] = seen_names

        for layer_file in ("basic_annotations.json", "cube_annotations.json", "consumption_annotations.json", "analytical_projection_annotations.json"):
            lp = root / rel / layer_file
            if not lp.exists():
                structural_errors.append(f"Missing required layer file: {rel}/{layer_file}")
                continue
            data = json.loads(lp.read_text(encoding="utf-8"))
            for cid in data.get("canonical_ids", []):
                if cid not in seen_ids:
                    structural_errors.append(f"{rel}/{layer_file}: canonical_id '{cid}' not in all_annotations.json")

    mat_path = root / "comparison" / "annotation_compatibility_matrix.json"
    if mat_path.exists():
        mat = json.loads(mat_path.read_text(encoding="utf-8"))
        n23 = canon_by_rel.get("s4hana_2023", {})
        n25 = canon_by_rel.get("s4hana_2025", {})
        common_names = set(n23) & set(n25)
        if mat.get("common_annotation_names_count") != len(common_names):
            structural_errors.append(
                f"annotation_compatibility_matrix.json: common_annotation_names_count={mat.get('common_annotation_names_count')} != {len(common_names)}"
            )

    readiness = "READY_FOR_INTEGRATION" if (not structural_errors and not evidence_errors) else "PARTIALLY_READY"
    print(f"Structural errors: {len(structural_errors)}")
    print(f"Evidence integrity errors: {len(evidence_errors)}")
    print(f"Documentation-verified records: {doc_verified_count}")
    print(f"Unverified records: {unverified_count}")
    print(f"ADT-verified records: {adt_verified_count}")
    print(f"Coverage warnings: {len(coverage_warnings)}")
    print(f"Integration readiness: {readiness}")
    return 1 if (structural_errors or evidence_errors) else 0


if __name__ == "__main__":
    raise SystemExit(validate())
