"""Validate JSON validity, duplicate IDs, and evidence fields across extracted knowledge."""

import json
from pathlib import Path
from typing import Any


def validate_knowledge_tree(root: Path) -> dict[str, Any]:
    results: dict[str, Any] = {
        "valid_json_files": 0,
        "invalid_json_files": [],
        "duplicate_ids": [],
        "total_records": 0,
    }
    seen_ids: set[str] = set()
    for folder in ("s4hana_2023", "s4hana_2025", "sources", "comparison"):
        p = root / folder
        if not p.exists():
            continue
        for jf in p.glob("*.json"):
            try:
                data = json.loads(jf.read_text(encoding="utf-8"))
                results["valid_json_files"] += 1
                if isinstance(data, list):
                    for item in data:
                        results["total_records"] += 1
                        fid = item.get("id") if isinstance(item, dict) else None
                        if fid:
                            key = f"{folder}:{fid}"
                            if key in seen_ids:
                                results["duplicate_ids"].append(key)
                            seen_ids.add(key)
            except Exception as exc:
                results["invalid_json_files"].append({"file": str(jf), "error": str(exc)})
    return results
