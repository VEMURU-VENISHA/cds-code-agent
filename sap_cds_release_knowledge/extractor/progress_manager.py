"""Persistent progress manager for incremental SAP CDS documentation extraction."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class ProgressManager:
    def __init__(self, progress_path: Path) -> None:
        self.progress_path = progress_path
        self.progress_path.parent.mkdir(parents=True, exist_ok=True)
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if self.progress_path.exists():
            return json.loads(self.progress_path.read_text(encoding="utf-8"))
        return {"last_updated": None, "batches": {}}

    def update_batch(self, batch_name: str, status: str) -> None:
        self.data.setdefault("batches", {})[batch_name] = status
        self.data["last_updated"] = datetime.now(timezone.utc).isoformat()
        self.progress_path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
