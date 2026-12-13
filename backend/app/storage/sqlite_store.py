"""SQLite store for on-demand CDS & table caches, workflow persistence, plans, approvals, and journals."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


class SQLiteStore:
    """Persistent SQLite storage with safe incremental schema migrations (v1 -> v3)."""

    SCHEMA_VERSION = 3

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS cds_metadata_cache (
                    sap_system_id TEXT NOT NULL,
                    sap_client TEXT NOT NULL,
                    cds_name TEXT NOT NULL,
                    sap_release TEXT NOT NULL DEFAULT '2023',
                    source_hash TEXT NOT NULL,
                    etag TEXT NOT NULL DEFAULT '',
                    retrieved_at TEXT NOT NULL,
                    activation_status TEXT NOT NULL,
                    verification_status TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    ddic_report_json TEXT NOT NULL DEFAULT '{}',
                    PRIMARY KEY (sap_system_id, sap_client, cds_name)
                );

                CREATE TABLE IF NOT EXISTS table_metadata_cache (
                    sap_system_id TEXT NOT NULL,
                    sap_client TEXT NOT NULL,
                    sap_release TEXT NOT NULL,
                    table_name TEXT NOT NULL,
                    retrieval_status TEXT NOT NULL,
                    verification_status TEXT NOT NULL,
                    retrieved_at TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    PRIMARY KEY (sap_system_id, sap_client, sap_release, table_name)
                );

                CREATE TABLE IF NOT EXISTS workflow_sessions (
                    session_id TEXT PRIMARY KEY,
                    sap_release TEXT NOT NULL DEFAULT '2023',
                    basic_view_name TEXT NOT NULL DEFAULT '',
                    business_requirement TEXT NOT NULL,
                    workflow_status TEXT NOT NULL,
                    requirement_json TEXT NOT NULL DEFAULT '{}',
                    gap_json TEXT NOT NULL DEFAULT '{}',
                    plan_id TEXT,
                    generated_hash TEXT,
                    session_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS release_contexts (
                    workflow_id TEXT PRIMARY KEY,
                    selected_release TEXT NOT NULL,
                    detected_release TEXT NOT NULL,
                    compatibility_status TEXT NOT NULL,
                    context_json TEXT NOT NULL,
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

                CREATE TABLE IF NOT EXISTS approved_plan_snapshots (
                    snapshot_id TEXT PRIMARY KEY,
                    workflow_id TEXT NOT NULL,
                    plan_id TEXT NOT NULL,
                    plan_version INTEGER NOT NULL,
                    approval_hash TEXT NOT NULL,
                    approved_by TEXT NOT NULL,
                    approved_at TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS validation_reports (
                    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id TEXT NOT NULL,
                    cube_name TEXT NOT NULL,
                    overall_status TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS error_correction_logs (
                    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workflow_id TEXT NOT NULL,
                    object_name TEXT NOT NULL,
                    attempt_number INTEGER NOT NULL,
                    validation_passed INTEGER NOT NULL DEFAULT 0,
                    attempt_json TEXT NOT NULL,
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

                CREATE TABLE IF NOT EXISTS deployment_journals (
                    journal_id TEXT PRIMARY KEY,
                    workflow_id TEXT NOT NULL,
                    approval_id TEXT NOT NULL,
                    overall_status TEXT NOT NULL,
                    journal_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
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

                CREATE TABLE IF NOT EXISTS functional_test_reports (
                    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workflow_id TEXT NOT NULL,
                    object_name TEXT NOT NULL,
                    overall_status TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sac_verification_reports (
                    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workflow_id TEXT NOT NULL,
                    query_name TEXT NOT NULL,
                    overall_status TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            # Safe migrations for existing v1/v2 databases
            cds_cols = {row["name"] for row in conn.execute("PRAGMA table_info(cds_metadata_cache)").fetchall()}
            if "etag" not in cds_cols:
                conn.execute("ALTER TABLE cds_metadata_cache ADD COLUMN etag TEXT NOT NULL DEFAULT ''")
            if "ddic_report_json" not in cds_cols:
                conn.execute("ALTER TABLE cds_metadata_cache ADD COLUMN ddic_report_json TEXT NOT NULL DEFAULT '{}'")
            if "sap_release" not in cds_cols:
                conn.execute("ALTER TABLE cds_metadata_cache ADD COLUMN sap_release TEXT NOT NULL DEFAULT '2023'")

            wf_cols = {row["name"] for row in conn.execute("PRAGMA table_info(workflow_sessions)").fetchall()}
            if "sap_release" not in wf_cols:
                conn.execute("ALTER TABLE workflow_sessions ADD COLUMN sap_release TEXT NOT NULL DEFAULT '2023'")
            if "session_json" not in wf_cols:
                conn.execute("ALTER TABLE workflow_sessions ADD COLUMN session_json TEXT NOT NULL DEFAULT '{}'")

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
        sap_release: str = "2023",
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO cds_metadata_cache (
                    sap_system_id, sap_client, cds_name, sap_release, source_hash, etag,
                    retrieved_at, activation_status, verification_status,
                    metadata_json, ddic_report_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(sap_system_id, sap_client, cds_name) DO UPDATE SET
                    sap_release=excluded.sap_release,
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
                    sap_release,
                    source_hash,
                    etag or "",
                    now,
                    activation_status,
                    verification_status,
                    metadata_json,
                    ddic_report_json,
                ),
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
            return dict(row) if row else None

    # ---- Table Metadata Cache (system + client + release + table_name) ----

    def cache_table_metadata(
        self,
        sap_system_id: str,
        sap_client: str,
        sap_release: str,
        table_name: str,
        retrieval_status: str,
        verification_status: str,
        metadata_json: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO table_metadata_cache (
                    sap_system_id, sap_client, sap_release, table_name,
                    retrieval_status, verification_status, retrieved_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(sap_system_id, sap_client, sap_release, table_name) DO UPDATE SET
                    retrieval_status=excluded.retrieval_status,
                    verification_status=excluded.verification_status,
                    retrieved_at=excluded.retrieved_at,
                    metadata_json=excluded.metadata_json
                """,
                (
                    sap_system_id.upper(),
                    sap_client,
                    sap_release,
                    table_name.upper(),
                    retrieval_status,
                    verification_status,
                    now,
                    metadata_json,
                ),
            )

    def get_cached_table_metadata(
        self, sap_system_id: str, sap_client: str, sap_release: str, table_name: str
    ) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM table_metadata_cache
                WHERE sap_system_id = ? AND sap_client = ? AND sap_release = ? AND table_name = ?
                """,
                (sap_system_id.upper(), sap_client, sap_release, table_name.upper()),
            ).fetchone()
            return dict(row) if row else None

    # ---- Workflow Sessions (Full Persistence Across Restarts) ----

    def save_workflow_session(
        self,
        session_id: str,
        sap_release: str,
        basic_view_name: str,
        business_requirement: str,
        workflow_status: str,
        session_json: str,
        requirement_json: str = "{}",
        gap_json: str = "{}",
        plan_id: Optional[str] = None,
        generated_hash: Optional[str] = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO workflow_sessions (
                    session_id, sap_release, basic_view_name, business_requirement,
                    workflow_status, requirement_json, gap_json, plan_id,
                    generated_hash, session_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    sap_release=excluded.sap_release,
                    basic_view_name=excluded.basic_view_name,
                    business_requirement=excluded.business_requirement,
                    workflow_status=excluded.workflow_status,
                    requirement_json=excluded.requirement_json,
                    gap_json=excluded.gap_json,
                    plan_id=excluded.plan_id,
                    generated_hash=excluded.generated_hash,
                    session_json=excluded.session_json,
                    updated_at=excluded.updated_at
                """,
                (
                    session_id,
                    sap_release,
                    basic_view_name,
                    business_requirement,
                    workflow_status,
                    requirement_json,
                    gap_json,
                    plan_id,
                    generated_hash,
                    session_json,
                    now,
                ),
            )

    def get_workflow_session(self, session_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if not row:
                return None
            rec = dict(row)
            if rec.get("session_json") and rec["session_json"] != "{}":
                return json.loads(rec["session_json"])
            return rec

    def list_workflow_sessions(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT session_id, sap_release, basic_view_name, business_requirement,
                       workflow_status, plan_id, updated_at
                FROM workflow_sessions
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- Release Contexts ----

    def save_release_context(
        self,
        workflow_id: str,
        selected_release: str,
        detected_release: str,
        compatibility_status: str,
        context_json: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO release_contexts (
                    workflow_id, selected_release, detected_release,
                    compatibility_status, context_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(workflow_id) DO UPDATE SET
                    selected_release=excluded.selected_release,
                    detected_release=excluded.detected_release,
                    compatibility_status=excluded.compatibility_status,
                    context_json=excluded.context_json,
                    updated_at=excluded.updated_at
                """,
                (workflow_id, selected_release, detected_release, compatibility_status, context_json, now),
            )

    # ---- Audit Trail ----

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
                (event_type, target_object.upper(), sap_system_id.upper(), json.dumps(detail, default=str), now),
            )

    # ---- Generation Plans & Approved Snapshots ----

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

    def save_approved_plan_snapshot(
        self,
        snapshot_id: str,
        workflow_id: str,
        plan_id: str,
        plan_version: int,
        approval_hash: str,
        approved_by: str,
        approved_at: str,
        snapshot_json: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO approved_plan_snapshots (
                    snapshot_id, workflow_id, plan_id, plan_version,
                    approval_hash, approved_by, approved_at, snapshot_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (snapshot_id, workflow_id, plan_id, plan_version, approval_hash, approved_by, approved_at, snapshot_json),
            )

    def get_approved_plan_snapshot(self, workflow_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT snapshot_json FROM approved_plan_snapshots
                WHERE workflow_id = ?
                ORDER BY plan_version DESC, approved_at DESC
                LIMIT 1
                """,
                (workflow_id,),
            ).fetchone()
            return json.loads(row["snapshot_json"]) if row else None

    # ---- Validation & Error Correction Reports ----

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

    def save_error_correction_attempt(
        self,
        workflow_id: str,
        object_name: str,
        attempt_number: int,
        validation_passed: bool,
        attempt_json: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO error_correction_logs (
                    workflow_id, object_name, attempt_number, validation_passed, attempt_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (workflow_id, object_name.upper(), attempt_number, 1 if validation_passed else 0, attempt_json, now),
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

    # ---- Deployment Journals, Activation Logs, Functional & SAC Reports ----

    def save_deployment_journal(
        self,
        journal_id: str,
        workflow_id: str,
        approval_id: str,
        overall_status: str,
        journal_json: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO deployment_journals (
                    journal_id, workflow_id, approval_id, overall_status, journal_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(journal_id) DO UPDATE SET
                    overall_status=excluded.overall_status,
                    journal_json=excluded.journal_json,
                    updated_at=excluded.updated_at
                """,
                (journal_id, workflow_id, approval_id, overall_status, journal_json, now),
            )

    def get_deployment_journal(self, workflow_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT journal_json FROM deployment_journals WHERE workflow_id = ? ORDER BY updated_at DESC LIMIT 1",
                (workflow_id,),
            ).fetchone()
            return json.loads(row["journal_json"]) if row else None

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

    def save_functional_test_report(
        self, workflow_id: str, object_name: str, overall_status: str, report_json: str
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO functional_test_reports (
                    workflow_id, object_name, overall_status, report_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (workflow_id, object_name.upper(), overall_status, report_json, now),
            )

    def save_sac_verification_report(
        self, workflow_id: str, query_name: str, overall_status: str, report_json: str
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sac_verification_reports (
                    workflow_id, query_name, overall_status, report_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (workflow_id, query_name.upper(), overall_status, report_json, now),
            )
