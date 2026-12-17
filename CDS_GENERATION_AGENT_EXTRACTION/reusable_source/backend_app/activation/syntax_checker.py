"""Controlled SAP ADT syntax checking without hidden writes."""

from app.activation.error_handler import ErrorCorrectionHandler
from app.config.settings import Settings
from app.connectors.adt_client import ADTClientError
from app.connectors.adt_connector import SAPADTConnector
from app.connectors.adt_session import ADTSessionError
from app.models.activation import SAPSyntaxCheckResult
from app.models.common import CheckStatus


class SAPSyntaxChecker:
    """Runs ADT syntax check only on explicitly approved/existing objects in S3D."""

    def __init__(
        self,
        settings: Settings,
        connector: SAPADTConnector,
        error_handler: ErrorCorrectionHandler,
    ) -> None:
        self.settings = settings
        self.connector = connector
        self.error_handler = error_handler

    def check_existing_object(self, ddls_name: str) -> SAPSyntaxCheckResult:
        """Execute ADT checkruns against an existing DDLS object in S3D.

        Never creates an inactive object silently during code generation.
        """
        missing = self.settings.missing_sap_connection_fields()
        if missing:
            return SAPSyntaxCheckResult(
                status=CheckStatus.BLOCKED,
                object_name=ddls_name.upper(),
                requires_inactive_object=True,
                message=f"S3D connection incomplete ({', '.join(missing)}). SAP syntax check blocked.",
            )

        try:
            exists = self.connector.check_object_exists(ddls_name)
            if not exists:
                return SAPSyntaxCheckResult(
                    status=CheckStatus.NOT_RUN,
                    object_name=ddls_name.upper(),
                    requires_inactive_object=True,
                    message=(
                        f"Object '{ddls_name.upper()}' does not exist in S3D yet. "
                        "ADT checkruns requires an inactive DDLS object; explicit write approval is required before creating it."
                    ),
                )

            raw = self.connector.run_syntax_check(ddls_name)
            diags = self.error_handler.enrich_diagnostics(raw.get("diagnostics", []))
            has_errors = any(d.severity == "ERROR" for d in diags)
            has_warnings = any(d.severity == "WARNING" for d in diags)
            status = (
                CheckStatus.FAIL
                if has_errors
                else (CheckStatus.WARNING if has_warnings else CheckStatus.PASS)
            )
            return SAPSyntaxCheckResult(
                status=status,
                http_status=raw.get("status_code"),
                object_name=ddls_name.upper(),
                diagnostics=diags,
                requires_inactive_object=False,
                message="SAP ADT checkrun completed.",
                raw_response=raw.get("raw"),
            )
        except (ADTSessionError, ADTClientError, Exception) as exc:
            return SAPSyntaxCheckResult(
                status=CheckStatus.FAIL,
                object_name=ddls_name.upper(),
                message=f"SAP syntax check failed: {exc}",
            )
