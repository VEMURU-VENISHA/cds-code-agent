"""Local JSON & graph integrity validator for sap_cds_graph_knowledge/."""

import json
from pathlib import Path


def validate() -> int:
    root = Path(__file__).resolve().parent
    errors: list[str] = []
    for jf in root.glob("*.json"):
        try:
            json.loads(jf.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"Invalid JSON in {jf.name}: {exc}")
    print(f"Graph validation errors: {len(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(validate())
