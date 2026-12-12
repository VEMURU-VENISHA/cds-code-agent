"""Deduplicating knowledge merger for release-specific JSON files."""

import json
from pathlib import Path
from typing import Any


def merge_records(target_file: Path, new_records: list[dict[str, Any]]) -> dict[str, int]:
    target_file.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, Any]] = []
    if target_file.exists():
        existing = json.loads(target_file.read_text(encoding="utf-8"))
    by_id = {r.get("id"): r for r in existing if isinstance(r, dict) and r.get("id")}
    added = 0
    skipped = 0
    for rec in new_records:
        rid = rec.get("id")
        if not rid:
            continue
        if rid in by_id:
            skipped += 1
        else:
            by_id[rid] = rec
            added += 1
    target_file.write_text(json.dumps(list(by_id.values()), indent=2), encoding="utf-8")
    return {"added": added, "skipped_duplicates": skipped, "total": len(by_id)}
