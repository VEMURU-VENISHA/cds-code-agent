"""Validator for the consolidated sap_cds_knowledge_base/."""

import json
from pathlib import Path


def validate() -> int:
    root = Path(__file__).resolve().parent
    errors: list[str] = []
    for req in ("master_knowledge.json", "knowledge_manifest.json", "knowledge_index.json"):
        p = root / req
        if not p.exists():
            errors.append(f"Missing {req} (run python consolidate.py first)")
            continue
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"Invalid JSON in {req}: {exc}")

    if not errors:
        master = json.loads((root / "master_knowledge.json").read_text(encoding="utf-8"))
        manifest = json.loads((root / "knowledge_manifest.json").read_text(encoding="utf-8"))
        recs = master.get("canonical_records", [])
        seen = set()
        for r in recs:
            cid = r.get("canonical_id")
            if cid in seen:
                errors.append(f"Duplicate canonical_id: {cid}")
            seen.add(cid)
        if manifest.get("canonical_record_count") != len(recs):
            errors.append("Manifest canonical_record_count mismatch")

    print(f"Consolidated validation errors: {len(errors)}")
    for e in errors:
        print(" [ERROR]", e)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(validate())
