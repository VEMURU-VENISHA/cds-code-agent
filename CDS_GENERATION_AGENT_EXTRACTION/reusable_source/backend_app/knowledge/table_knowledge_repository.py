"""Atomic, release-isolated JSON knowledge repository for SAP table and DDIC metadata (Module 1)."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.models.table import TableMetadataRecord


class TableKnowledgeRepository:
    """Manages persistent JSON table, data element, and extraction progress records."""

    SCHEMA_VERSION = "1.0"

    def __init__(
        self,
        base_dir: str | Path = "data/sap_table_knowledge",
        system_id: str = "S3D",
        client: str = "100",
        sap_release: str = "2023",
    ) -> None:
        self.system_id = system_id.strip().upper() or "S3D"
        self.client = client.strip() or "100"
        self.sap_release = sap_release.strip() or "2023"
        base_path = Path(base_dir)
        if not base_path.is_absolute():
            project_root = Path(__file__).resolve().parents[3]
            base_path = project_root / base_path
        self.root = base_path / self.system_id / self.client / self.sap_release
        self.tables_dir = self.root / "tables"
        self.dtels_dir = self.root / "data_elements"
        self.tables_dir.mkdir(parents=True, exist_ok=True)
        self.dtels_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        os.replace(tmp, path)

    def save_table(self, record: TableMetadataRecord) -> Path:
        tname = record.table_name.strip().upper()
        payload = {
            "schema_version": self.SCHEMA_VERSION,
            "system_id": self.system_id,
            "client": self.client,
            "sap_release": self.sap_release,
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "record": record.model_dump(mode="json"),
        }
        out = self.tables_dir / f"{tname}.json"
        self._atomic_write_json(out, payload)
        self._update_index(tname, record)
        return out

    def load_table(self, table_name: str) -> Optional[TableMetadataRecord]:
        tname = table_name.strip().upper()
        path = self.tables_dir / f"{tname}.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if (
            data.get("system_id") != self.system_id
            or data.get("client") != self.client
            or data.get("sap_release") != self.sap_release
        ):
            return None
        return TableMetadataRecord.model_validate(data["record"])

    def save_data_element(self, dtel_name: str, info: dict[str, Any]) -> Path:
        dtel = dtel_name.strip().upper()
        out = self.dtels_dir / f"{dtel}.json"
        self._atomic_write_json(
            out,
            {
                "schema_version": self.SCHEMA_VERSION,
                "system_id": self.system_id,
                "client": self.client,
                "sap_release": self.sap_release,
                "saved_at": datetime.now(timezone.utc).isoformat(),
                "data_element": dtel,
                "info": info,
            },
        )
        return out

    def load_data_element(self, dtel_name: str) -> Optional[dict[str, Any]]:
        dtel = dtel_name.strip().upper()
        path = self.dtels_dir / f"{dtel}.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("info")

    def _update_index(self, tname: str, record: TableMetadataRecord) -> None:
        idx_path = self.root / "table_index.json"
        idx: dict[str, Any] = {}
        if idx_path.exists():
            try:
                idx = json.loads(idx_path.read_text(encoding="utf-8"))
            except Exception:
                idx = {}
        tables = idx.setdefault("tables", {})
        tables[tname] = {
            "retrieval_status": record.retrieval_status,
            "field_count": len(record.fields),
            "primary_keys": record.primary_keys,
            "unknown_types": sum(1 for f in record.fields if f.abap_data_type == "UNKNOWN"),
        }
        idx["schema_version"] = self.SCHEMA_VERSION
        idx["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._atomic_write_json(idx_path, idx)

    def save_source(self, table_name: str, source_text: str) -> tuple[Path, str]:
        import hashlib

        tname = table_name.strip().upper()
        src_dir = self.root / "sources"
        src_dir.mkdir(parents=True, exist_ok=True)
        out = src_dir / f"{tname}.abap"
        tmp = out.with_suffix(".abap.tmp")
        tmp.write_text(source_text, encoding="utf-8")
        os.replace(tmp, out)
        checksum = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
        return out, checksum

    def update_progress(self, progress: dict[str, Any]) -> Path:
        out = self.root / "extraction_progress.json"
        payload = {
            "schema_version": self.SCHEMA_VERSION,
            "system_id": self.system_id,
            "client": self.client,
            "sap_release": self.sap_release,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            **progress,
        }
        self._atomic_write_json(out, payload)
        return out
