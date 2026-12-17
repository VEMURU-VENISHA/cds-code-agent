"""Controlled SAP S3D DDLS creation, locking, ETag upload, syntax check, activation, and source verification."""

import hashlib
import logging
from typing import Any

from app.activation.approval_manager import ApprovalError, ApprovalManager
from app.activation.error_handler import ErrorCorrectionHandler
from app.config.settings import Settings
from app.connectors.adt_connector import SAPADTConnector, SAPWriteBlockedError
from app.models.activation import CreationActivationResult
from app.models.common import CheckStatus
from app.storage.sqlite_store import SQLiteStore

logger = logging.getLogger("cds_cube_agent.activation_manager")


class ActivationManager:
    """Executes the guarded end-to-end SAP S3D creation and activation workflow."""

    def __init__(
        self,
        settings: Settings,
        connector: SAPADTConnector,
        approval_manager: ApprovalManager,
        error_handler: ErrorCorrectionHandler,
        store: SQLiteStore,
    ) -> None:
        self.settings = settings
        self.connector = connector
        self.approval_manager = approval_manager
        self.error_handler = error_handler
        self.store = store

    @staticmethod
    def build_eclipse_instructions(cube_name: str, system_id: str, client: str) -> list[str]:
        return [
            "1. Open Eclipse with ABAP Development Tools (ADT).",
            "2. Switch to the ABAP perspective.",
            f"3. Connect to the {system_id} ABAP Project and confirm client matches '{client}'.",
            "4. Refresh the target development package if needed.",
            "5. Press Ctrl+Shift+A to open an ABAP development object.",
            f"6. Search for '{cube_name.upper()}' and open the Data Definition.",
            "7. Inspect the DDL source, verify Active status, and run Data Preview if authorized.",
        ]

    @staticmethod
    def _normalize_for_compare(source: str) -> str:
        return "\n".join(line.rstrip() for line in source.strip().splitlines())

    def create_and_activate(
        self,
        *,
        approval_id: str,
        cube_name: str,
        description: str,
        package: str,
        transport_request: str,
        ddl_code: str,
        activate: bool = True,
    ) -> CreationActivationResult:
        """Create and optionally activate a Cube DDLS in S3D only after verifying hash-bound approval."""
        target_name = cube_name.strip().upper()
        pkg = package.strip().upper()
        tr = transport_request.strip().upper()
        client = self.settings.sap_client.strip()
        expected_hash = hashlib.sha256(ddl_code.encode("utf-8")).hexdigest()

        result = CreationActivationResult(
            cube_name=target_name,
            ddls_name=target_name,
            sap_system_id=self.settings.sap_system_id,
            sap_client=client,
            package=pkg,
            transport_request=tr,
            expected_source_hash=expected_hash,
            eclipse_instructions=self.build_eclipse_instructions(
                target_name, self.settings.sap_system_id, client or "<client>"
            ),
        )

        # Gate: read-only check & S3D config
        if self.settings.sap_live_read_only:
            result.creation_status = CheckStatus.BLOCKED
            result.message = "SAP_LIVE_READ_ONLY=true; write operations in S3D are disabled."
            return result

        missing = self.settings.missing_sap_connection_fields()
        if missing:
            result.creation_status = CheckStatus.BLOCKED
            result.message = f"Incomplete S3D configuration: {', '.join(missing)}."
            return result

        op = "CREATE_AND_ACTIVATE" if activate else "CREATE"
        try:
            self.approval_manager.verify_and_consume(
                approval_id=approval_id,
                target_client=client,
                cube_name=target_name,
                package=pkg,
                transport_request=tr,
                ddl_code=ddl_code,
                operation=op,
            )
        except ApprovalError as exc:
            result.creation_status = CheckStatus.BLOCKED
            result.message = str(exc)
            return result

        lock_handle: str | None = None
        created_shell = False
        try:
            # 1. Validate package & transport existence/ownership
            self.connector.get_package_metadata(pkg)
            transports = self.connector.get_transport_requests()
            if transports and not any(t.get("number", "").upper() == tr for t in transports):
                result.creation_status = CheckStatus.BLOCKED
                result.message = f"Transport '{tr}' was not found among modifiable requests for user in S3D."
                return result

            # 2. Never overwrite an existing object by default
            if self.connector.check_object_exists(target_name):
                result.creation_status = CheckStatus.BLOCKED
                result.message = f"DDLS object '{target_name}' already exists in S3D; overwrite is disabled."
                return result

            # 3. Create DDLS shell
            self.connector.create_ddls_shell(
                ddls_name=target_name,
                description=description,
                package_name=pkg,
                transport_request=tr,
                explicit_approval=True,
            )
            created_shell = True
            result.creation_status = CheckStatus.PASS
            result.adt_uri = f"/sap/bc/adt/ddic/ddl/sources/{target_name.lower()}"

            # 4. Lock DDLS object
            lock_handle = self.connector.lock_ddls_object(target_name, explicit_approval=True)
            result.lock_status = CheckStatus.PASS

            # 5. Retrieve ETag and upload exact approved DDL
            etag = self.connector.get_ddl_source_etag(target_name)
            self.connector.upload_ddl_source(
                ddls_name=target_name,
                ddl_source=ddl_code,
                lock_handle=lock_handle,
                etag=etag,
                transport_request=tr,
                explicit_approval=True,
            )
            result.upload_status = CheckStatus.PASS

            # 6. Unlock before activation (standard ADT pattern avoids self-lock issues)
            self.connector.unlock_ddls_object(target_name, lock_handle)
            lock_handle = None
            result.unlock_status = CheckStatus.PASS

            # 7. Run SAP syntax check
            chk = self.connector.run_syntax_check(target_name)
            chk_diags = self.error_handler.enrich_diagnostics(chk.get("diagnostics", []))
            result.diagnostics.extend(chk_diags)
            if any(d.severity == "ERROR" for d in chk_diags):
                result.syntax_check_status = CheckStatus.FAIL
                result.activation_status = CheckStatus.BLOCKED
                result.inactive_object_left_behind = True
                result.message = f"SAP syntax check reported errors; inactive object '{target_name}' remains in S3D."
                return result
            result.syntax_check_status = CheckStatus.PASS

            # 8. Activate when requested
            if activate:
                act = self.connector.activate_ddls_object(target_name, explicit_approval=True)
                act_diags = self.error_handler.enrich_diagnostics(act.get("diagnostics", []))
                result.diagnostics.extend(act_diags)
                if any(d.severity == "ERROR" for d in act_diags):
                    result.activation_status = CheckStatus.FAIL
                    result.inactive_object_left_behind = True
                    result.message = f"Activation diagnostics reported errors; '{target_name}' may remain inactive."
                    return result

                # 9. Read back DDL and verify active status
                verified = self.connector.verify_active_object(target_name)
                result.readback_source = verified.get("source")
                result.readback_source_hash = verified.get("source_hash")
                act_state = verified.get("activation_status", "UNKNOWN")
                if "ACTIVE" in act_state and "INACTIVE" not in act_state:
                    result.activation_status = CheckStatus.PASS
                else:
                    result.activation_status = CheckStatus.FAIL
                    result.inactive_object_left_behind = True

                if result.readback_source and self._normalize_for_compare(result.readback_source) == self._normalize_for_compare(ddl_code):
                    result.source_verification_status = CheckStatus.PASS
                else:
                    result.source_verification_status = CheckStatus.WARNING
                result.message = f"Created and verified '{target_name}' in S3D (status: {act_state})."
            else:
                result.activation_status = CheckStatus.NOT_RUN
                result.inactive_object_left_behind = True
                result.message = f"Created inactive DDLS '{target_name}' in S3D and passed syntax check."

            return result

        except (SAPWriteBlockedError, Exception) as exc:
            logger.exception("SAP creation/activation failed for %s", target_name)
            if created_shell:
                result.inactive_object_left_behind = True
            if result.creation_status == CheckStatus.NOT_RUN:
                result.creation_status = CheckStatus.FAIL
            else:
                result.activation_status = CheckStatus.FAIL
            result.message = f"SAP creation/activation error: {exc}"
            return result
        finally:
            if lock_handle:
                try:
                    self.connector.unlock_ddls_object(target_name, lock_handle)
                    result.unlock_status = CheckStatus.PASS
                except Exception as unlock_exc:
                    logger.warning("Failed to release lock for %s: %s", target_name, unlock_exc)
                    result.unlock_status = CheckStatus.FAIL
            self.store.save_activation_log(
                cube_name=target_name,
                sap_system_id=self.settings.sap_system_id,
                sap_client=client,
                activation_status=result.activation_status.value,
                result_json=result.model_dump_json(),
            )

    def deploy_multi_object(
        self,
        *,
        workflow_id: str,
        approval_id: str,
        package: str,
        transport_request: str,
        artifacts: list[Any],
        release_compatible: bool = True,
        existing_journal: Any = None,
    ) -> dict[str, Any]:
        """Deploy ordered CDS/DCL artifacts via ADT, blocking dependents on upstream failure."""
        import uuid
        from datetime import datetime, timezone
        from app.models.planning import DeploymentJournal, DeploymentObjectStatus

        journal_id = existing_journal.journal_id if existing_journal else f"dep-{uuid.uuid4().hex[:10]}"
        client = self.settings.sap_client.strip()
        pkg = package.strip().upper()
        tr = transport_request.strip().upper()

        prior_by_name = {
            o.object_name.upper(): o
            for o in (existing_journal.objects if existing_journal else [])
        }
        statuses: list[DeploymentObjectStatus] = []
        failed_objects: set[str] = set()

        if self.settings.sap_live_read_only:
            for a in artifacts:
                statuses.append(
                    DeploymentObjectStatus(
                        object_name=a.object_name,
                        cds_layer=a.cds_layer,
                        creation_status=CheckStatus.BLOCKED.value,
                        activation_status=CheckStatus.BLOCKED.value,
                        error_messages=["SAP_LIVE_READ_ONLY=true; write operations in S3D are disabled."],
                        package=pkg,
                        transport_request=tr,
                        source_hash=a.source_hash,
                        dependencies=list(a.dependencies),
                        dependency_status="BLOCKED_READ_ONLY",
                    )
                )
            journal = DeploymentJournal(
                journal_id=journal_id,
                workflow_id=workflow_id,
                approval_id=approval_id,
                target_system=self.settings.sap_system_id,
                sap_client=client,
                package=pkg,
                transport_request=tr,
                overall_status="BLOCKED",
                objects=statuses,
            )
            self.store.save_deployment_journal(journal_id, workflow_id, approval_id, journal.overall_status, journal.model_dump_json())
            return journal.model_dump()

        if not release_compatible or self.settings.sap_system_id.upper() != "S3D":
            for a in artifacts:
                statuses.append(
                    DeploymentObjectStatus(
                        object_name=a.object_name,
                        cds_layer=a.cds_layer,
                        creation_status=CheckStatus.BLOCKED.value,
                        activation_status=CheckStatus.BLOCKED.value,
                        error_messages=["Target system must be S3D and release compatibility verified before live deployment."],
                        package=pkg,
                        transport_request=tr,
                        source_hash=a.source_hash,
                        dependencies=list(a.dependencies),
                        dependency_status="BLOCKED_COMPATIBILITY",
                    )
                )
            journal = DeploymentJournal(
                journal_id=journal_id,
                workflow_id=workflow_id,
                approval_id=approval_id,
                target_system=self.settings.sap_system_id,
                sap_client=client,
                package=pkg,
                transport_request=tr,
                overall_status="BLOCKED",
                objects=statuses,
            )
            self.store.save_deployment_journal(journal_id, workflow_id, approval_id, journal.overall_status, journal.model_dump_json())
            return journal.model_dump()

        deployed_count = 0
        for a in artifacts:
            name_up = a.object_name.upper()
            prior = prior_by_name.get(name_up)
            if prior and prior.activation_status == CheckStatus.PASS.value:
                statuses.append(prior)
                deployed_count += 1
                continue

            if any(d.upper() in failed_objects for d in a.dependencies):
                failed_objects.add(name_up)
                statuses.append(
                    DeploymentObjectStatus(
                        object_name=a.object_name,
                        cds_layer=a.cds_layer,
                        creation_status=CheckStatus.BLOCKED.value,
                        activation_status=CheckStatus.BLOCKED.value,
                        error_messages=["Blocked because upstream dependency failed creation or activation."],
                        package=pkg,
                        transport_request=tr,
                        source_hash=a.source_hash,
                        dependencies=list(a.dependencies),
                        dependency_status="UPSTREAM_FAILED",
                        timestamp=datetime.now(timezone.utc).isoformat(),
                    )
                )
                continue

            res = self.create_and_activate(
                approval_id=approval_id,
                cube_name=a.object_name,
                description=f"{a.cds_layer} {a.object_name}",
                package=pkg,
                transport_request=tr,
                ddl_code=a.ddl_source,
                activate=True,
            )
            ok = res.activation_status == CheckStatus.PASS
            if ok:
                deployed_count += 1
            else:
                failed_objects.add(name_up)
            statuses.append(
                DeploymentObjectStatus(
                    object_name=a.object_name,
                    cds_layer=a.cds_layer,
                    creation_status=res.creation_status.value,
                    activation_status=res.activation_status.value,
                    source_verification_status=res.source_verification_status.value,
                    error_messages=[res.message] if res.message and not ok else [],
                    package=pkg,
                    transport_request=tr,
                    source_hash=a.source_hash,
                    dependencies=list(a.dependencies),
                    dependency_status="SATISFIED" if ok else "FAILED",
                    timestamp=datetime.now(timezone.utc).isoformat(),
                )
            )

        if deployed_count == len(artifacts) and artifacts:
            overall = "DEPLOYED"
        elif deployed_count > 0:
            overall = "PARTIALLY_DEPLOYED"
        else:
            overall = "FAILED"

        journal = DeploymentJournal(
            journal_id=journal_id,
            workflow_id=workflow_id,
            approval_id=approval_id,
            target_system=self.settings.sap_system_id,
            sap_client=client,
            package=pkg,
            transport_request=tr,
            overall_status=overall,
            objects=statuses,
        )
        self.store.save_deployment_journal(journal_id, workflow_id, approval_id, overall, journal.model_dump_json())
        return journal.model_dump()

