"""SQLite store for on-demand CDS cache, generation plans, validations, and approvals."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


class SQLiteStore:
    """Lightweight SQLite persistence without bulk SAP catalog synchronization."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    SCHEMA_VERSION = 2

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS cds_metadata_cache (
                    sap_system_id TEXT NOT NULL,
                    sap_client TEXT NOT NULL,
                    cds_name TEXT NOT NULL,
                    source_hash TEXT NOT NULL,
                    etag TEXT NOT NULL DEFAULT '',
                    retrieved_at TEXT NOT NULL,
                    activation_status TEXT NOT NULL,
                    verification_status TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    ddic_report_json TEXT NOT NULL DEFAULT '{}',
                    PRIMARY KEY (sap_system_id, sap_client, cds_name)
                );

                CREATE TABLE IF NOT EXISTS workflow_sessions (
                    session_id TEXT PRIMARY KEY,
                    basic_view_name TEXT NOT NULL,
                    business_requirement TEXT NOT NULL,
                    workflow_status TEXT NOT NULL,
                    requirement_json TEXT NOT NULL DEFAULT '{}',
                    gap_json TEXT NOT NULL DEFAULT '{}',
                    plan_id TEXT,
                    generated_hash TEXT,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_trail (
                    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    target_object TEXT NOT NULL,
                    sap_system_id TEXT NOT NULL,
                    detail_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS generation_plans (
                    plan_id TEXT PRIMARY KEY,
                    target_system TEXT NOT NULL,
                    source_view TEXT NOT NULL,
                    cube_name TEXT NOT NULL,
                    approved INTEGER NOT NULL DEFAULT 0,
                    plan_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS validation_reports (
                    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id TEXT NOT NULL,
                    cube_name TEXT NOT NULL,
                    overall_status TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS approval_records (
                    approval_id TEXT PRIMARY KEY,
                    plan_id TEXT NOT NULL,
                    target_system TEXT NOT NULL,
                    target_client TEXT NOT NULL,
                    cube_name TEXT NOT NULL,
                    package TEXT NOT NULL,
                    transport_request TEXT NOT NULL,
                    source_hash TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    approved_by TEXT NOT NULL,
                    approved_at TEXT NOT NULL,
                    consumed INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS activation_logs (
                    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cube_name TEXT NOT NULL,
                    sap_system_id TEXT NOT NULL,
                    sap_client TEXT NOT NULL,
                    activation_status TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            # Safe schema migration for existing v1 databases
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(cds_metadata_cache)").fetchall()
            }
            if "etag" not in cols:
                conn.execute("ALTER TABLE cds_metadata_cache ADD COLUMN etag TEXT NOT NULL DEFAULT ''")
            if "ddic_report_json" not in cols:
                conn.execute(
                    "ALTER TABLE cds_metadata_cache ADD COLUMN ddic_report_json TEXT NOT NULL DEFAULT '{}'"
                )
            conn.execute(f"PRAGMA user_version = {self.SCHEMA_VERSION}")

    # ---- On-demand CDS Cache (strictly keyed by system + client) ----

    def cache_cds_metadata(
        self,
        sap_system_id: str,
        sap_client: str,
        cds_name: str,
        source_hash: str,
        activation_status: str,
        verification_status: str,
        metadata_json: str,
        etag: str = "",
        ddic_report_json: str = "{}",
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO cds_metadata_cache (
                    sap_system_id, sap_client, cds_name, source_hash, etag,
                    retrieved_at, activation_status, verification_status,
                    metadata_json, ddic_report_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(sap_system_id, sap_client, cds_name) DO UPDATE SET
                    source_hash=excluded.source_hash,
                    etag=excluded.etag,
                    retrieved_at=excluded.retrieved_at,
                    activation_status=excluded.activation_status,
                    verification_status=excluded.verification_status,
                    metadata_json=excluded.metadata_json,
                    ddic_report_json=excluded.ddic_report_json
                """,
                (
                    sap_system_id.upper(),
                    sap_client,
                    cds_name.upper(),
                    source_hash,
                    etag or "",
                    now,
                    activation_status,
                    verification_status,
                    metadata_json,
                    ddic_report_json,
                ),
            )

    def record_audit(
        self, event_type: str, target_object: str, sap_system_id: str, detail: dict[str, Any]
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_trail (event_type, target_object, sap_system_id, detail_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (event_type, target_object.upper(), sap_system_id.upper(), json.dumps(detail), now),
            )

    def get_cached_cds_metadata(
        self, sap_system_id: str, sap_client: str, cds_name: str
    ) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM cds_metadata_cache
                WHERE sap_system_id = ? AND sap_client = ? AND cds_name = ?
                """,
                (sap_system_id.upper(), sap_client, cds_name.upper()),
            ).fetchone()
            if not row:
                return None
            return dict(row)

    # ---- Generation Plans ----

    def save_plan(
        self,
        plan_id: str,
        target_system: str,
        source_view: str,
        cube_name: str,
        approved: bool,
        plan_json: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO generation_plans (
                    plan_id, target_system, source_view, cube_name,
                    approved, plan_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(plan_id) DO UPDATE SET
                    approved=excluded.approved,
                    plan_json=excluded.plan_json,
                    updated_at=excluded.updated_at
                """,
                (
                    plan_id,
                    target_system,
                    source_view.upper(),
                    cube_name.upper(),
                    1 if approved else 0,
                    plan_json,
                    now,
                    now,
                ),
            )

    def get_plan(self, plan_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM generation_plans WHERE plan_id = ?", (plan_id,)
            ).fetchone()
            return json.loads(row["plan_json"]) if row else None

    # ---- Validation Reports ----

    def save_validation_report(
        self, plan_id: str, cube_name: str, overall_status: str, report_json: str
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO validation_reports (
                    plan_id, cube_name, overall_status, report_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (plan_id, cube_name.upper(), overall_status, report_json, now),
            )

    # ---- Approval Records ----

    def save_approval(self, record: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO approval_records (
                    approval_id, plan_id, target_system, target_client, cube_name,
                    package, transport_request, source_hash, operation,
                    approved_by, approved_at, consumed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["approval_id"],
                    record["plan_id"],
                    record["target_system"],
                    record["target_client"],
                    record["cube_name"].upper(),
                    record["package"].upper(),
                    record["transport_request"].upper(),
                    record["source_hash"],
                    record["operation"],
                    record["approved_by"],
                    record["approved_at"],
                    1 if record.get("consumed") else 0,
                ),
            )

    def get_valid_approval(
        self,
        approval_id: str,
        target_system: str,
        target_client: str,
        cube_name: str,
        package: str,
        transport_request: str,
        source_hash: str,
        operation: str,
    ) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM approval_records
                WHERE approval_id = ?
                  AND target_system = ?
                  AND target_client = ?
                  AND cube_name = ?
                  AND package = ?
                  AND transport_request = ?
                  AND source_hash = ?
                  AND consumed = 0
                """,
                (
                    approval_id,
                    target_system,
                    target_client,
                    cube_name.upper(),
                    package.upper(),
                    transport_request.upper(),
                    source_hash,
                ),
            ).fetchone()
            if not row:
                return None
            rec = dict(row)
            if rec["operation"] != operation and rec["operation"] != "CREATE_AND_ACTIVATE":
                return None
            return rec

    def mark_approval_consumed(self, approval_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE approval_records SET consumed = 1 WHERE approval_id = ?",
                (approval_id,),
            )

    # ---- Activation Logs ----

    def save_activation_log(
        self,
        cube_name: str,
        sap_system_id: str,
        sap_client: str,
        activation_status: str,
        result_json: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO activation_logs (
                    cube_name, sap_system_id, sap_client,
                    activation_status, result_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    cube_name.upper(),
                    sap_system_id,
                    sap_client,
                    activation_status,
                    result_json,
                    now,
                ),
            )
