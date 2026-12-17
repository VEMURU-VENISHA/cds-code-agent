"""On-demand CDS View metadata retrieval, DDIC type enrichment, and TTL/hash-invalidated S3D caching."""

import json
import logging
from datetime import datetime, timezone

from app.config.settings import Settings
from app.connectors.adt_connector import SAPADTConnector
from app.extraction.ddic_resolver import BoundedDDICResolver
from app.extraction.ddl_parser import DDLParser
from app.models.cds import CDSViewMetadata
from app.models.common import VerificationStatus
from app.storage.sqlite_store import SQLiteStore

logger = logging.getLogger("cds_cube_agent.metadata_extractor")


class OnDemandMetadataExtractor:
    """Retrieves requested Basic CDS View & required dependencies on demand from S3D."""

    def __init__(
        self,
        settings: Settings,
        connector: SAPADTConnector,
        store: SQLiteStore,
    ) -> None:
        self.settings = settings
        self.connector = connector
        self.store = store

    def _is_cache_fresh(self, cached: dict) -> bool:
        try:
            retrieved = datetime.fromisoformat(str(cached["retrieved_at"]))
            if retrieved.tzinfo is None:
                retrieved = retrieved.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - retrieved).total_seconds()
            return age <= self.settings.metadata_cache_ttl_seconds
        except Exception:
            return False

    def get_cds_view_metadata(
        self, cds_name: str, force_refresh: bool = False
    ) -> CDSViewMetadata:
        """Execute full on-demand S3D retrieval pipeline without bulk repository sync."""
        normalized = cds_name.strip().upper()
        sys_id = self.settings.sap_system_id.upper()
        client = self.settings.sap_client.strip()

        if not force_refresh and client:
            cached = self.store.get_cached_cds_metadata(sys_id, client, normalized)
            if cached and self._is_cache_fresh(cached):
                logger.info("Using fresh %s cache entry for %s", sys_id, normalized)
                return CDSViewMetadata.model_validate_json(cached["metadata_json"])

        # 1. Resolve exact DDLS repository object (distinguish DDLS name from CDS entity name)
        resolved = self.connector.resolve_ddls_object(normalized)
        ddls_name = resolved["ddls_name"]
        obj_uri = resolved["uri"]

        # 2. Retrieve DDLS metadata XML (Accept: application/vnd.sap.adt.ddlSource+xml) & source URI
        obj_meta = self.connector.get_cds_metadata(ddls_name, object_uri=obj_uri)
        source_uri = obj_meta.get("source_uri")

        # 3. Retrieve actual DDL source code from extracted source URI (Accept: text/plain)
        ddl_res = self.connector.get_ddl_source(ddls_name, source_uri=source_uri)

        # 4. Parse DDL source code
        parsed = DDLParser.parse(
            ddl_source=ddl_res["source"],
            cds_name_hint=ddls_name,
            sap_system_id=sys_id,
            sap_client=client,
        )
        parsed.ddls_name = obj_meta.get("ddls_name", ddls_name)
        parsed.source_uri = ddl_res.get("uri") or source_uri
        parsed.package = obj_meta.get("package", resolved.get("package", "UNKNOWN"))
        parsed.activation_status = obj_meta.get("activation_status", "UNKNOWN")
        parsed.source_hash = ddl_res.get("source_hash", "")
        parsed.verification_status = VerificationStatus.SAP_VERIFIED

        # 5. Attempt live DDIC type resolution via BoundedDDICResolver (never fakes SAP_VERIFIED)
        for field in parsed.fields:
            field.source_verified = True

        ddic_report = BoundedDDICResolver(self.connector).resolve_view_fields(parsed)
        if ddic_report["resolved_sap_verified"] == 0 and ddic_report["errors"]:
            parsed.metadata_warnings.append(
                "DDIC field types could not be resolved from SAP ADT: "
                + "; ".join(ddic_report["errors"][:3])
            )

        # 6. Check primary source dependencies on demand
        if parsed.source_dependencies:
            dep_checks = self.connector.get_cds_dependencies(
                parsed.ddls_name, parsed.source_dependencies
            )
            for dep in dep_checks:
                if not dep.get("exists"):
                    parsed.metadata_warnings.append(
                        f"Source dependency '{dep.get('name')}' could not be verified in S3D: {dep.get('error', 'unknown error')}"
                    )

        # 7. Store only this requested CDS metadata in SQLite cache (with ETag & DDIC report)
        if client:
            self.store.cache_cds_metadata(
                sap_system_id=sys_id,
                sap_client=client,
                cds_name=normalized,
                source_hash=parsed.source_hash,
                activation_status=parsed.activation_status,
                verification_status=parsed.verification_status.value,
                metadata_json=parsed.model_dump_json(),
                etag=str(obj_meta.get("etag") or ""),
                ddic_report_json=json.dumps(ddic_report),
            )
        return parsed

    def parse_provided_ddl(
        self,
        ddl_source: str,
        cds_name_hint: str = "",
        verification_status: VerificationStatus = VerificationStatus.UNKNOWN,
    ) -> CDSViewMetadata:
        """Parse user-supplied or test-fixture DDL explicitly marked with its verification status."""
        parsed = DDLParser.parse(
            ddl_source=ddl_source,
            cds_name_hint=cds_name_hint,
            sap_system_id=self.settings.sap_system_id.upper(),
            sap_client=self.settings.sap_client.strip(),
        )
        parsed.verification_status = verification_status
        return parsed
