"""Local JSON & evidence validator for sap_cds_technical_knowledge/."""

import json
from pathlib import Path


def validate() -> int:
    root = Path(__file__).resolve().parent
    errors: list[str] = []
    ev_path = root / "sources" / "technical_evidence.json"
    ev_ids = {e["evidence_id"] for e in json.loads(ev_path.read_text(encoding="utf-8"))} if ev_path.exists() else set()
    verified = 0
    for jf in root.rglob("*.json"):
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"Invalid JSON in {jf.relative_to(root)}: {exc}")
            continue
        if isinstance(data, list) and jf.parent.name not in ("sources", "comparison"):
            for rec in data:
                if isinstance(rec, dict) and rec.get("documentation_verified"):
                    verified += 1
                    for eid in rec.get("source_evidence_ids", []):
                        if eid not in ev_ids:
                            errors.append(f"{jf.relative_to(root)}: unknown evidence_id '{eid}'")
    print(f"Errors: {len(errors)} | Documentation-verified records: {verified}")
    for e in errors:
        print(" [ERROR]", e)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(validate())
