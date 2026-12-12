"""Compare S/4HANA 2023 and 2025 extracted knowledge files using explicit compatibility statuses."""

import json
from pathlib import Path
from typing import Any


def compare_releases(root: Path) -> dict[str, Any]:
    p23 = root / "s4hana_2023" / "all_annotations.json"
    p25 = root / "s4hana_2025" / "all_annotations.json"
    a23 = {x["feature_name"]: x for x in json.loads(p23.read_text(encoding="utf-8"))} if p23.exists() else {}
    a25 = {x["feature_name"]: x for x in json.loads(p25.read_text(encoding="utf-8"))} if p25.exists() else {}
    all_names = sorted(set(a23) | set(a25))
    matrix: list[dict[str, str]] = []
    for name in all_names:
        s23 = a23[name].get("release_compatibility", {}).get("2023", {}).get("status", "UNKNOWN") if name in a23 else "NOT_EXTRACTED"
        s25 = a25[name].get("release_compatibility", {}).get("2025", {}).get("status", "UNKNOWN") if name in a25 else "NOT_EXTRACTED"
        matrix.append({"feature_name": name, "2023": s23, "2025": s25})
    return {
        "common_annotations": len(set(a23) & set(a25)),
        "not_extracted_in_2025": [m["feature_name"] for m in matrix if m["2025"] == "NOT_EXTRACTED"],
        "not_extracted_in_2023": [m["feature_name"] for m in matrix if m["2023"] == "NOT_EXTRACTED"],
        "matrix": matrix,
    }
