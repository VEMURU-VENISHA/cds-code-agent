"""SAP diagnostic classification and bounded auto-correction engine."""

import re

from app.knowledge.registry_service import KnowledgeBaseService
from app.models.activation import SAPDiagnostic


class ErrorCorrectionHandler:
    """Classifies SAP ADT diagnostics using the Error Knowledge Base and suggests minimal safe fixes."""

    def __init__(self, kb: KnowledgeBaseService, max_attempts: int = 3) -> None:
        self.kb = kb
        self.max_attempts = max_attempts

    def enrich_diagnostics(self, diagnostics: list[SAPDiagnostic]) -> list[SAPDiagnostic]:
        """Annotate each SAP diagnostic with matched error ID and guidance from KnowledgeBaseService."""
        enriched: list[SAPDiagnostic] = []
        for diag in diagnostics:
            match = self.kb.match_error(diag.message)
            enriched.append(
                SAPDiagnostic(
                    severity=diag.severity,
                    message=diag.message,
                    line=diag.line,
                    column=diag.column,
                    object_name=diag.object_name,
                    matched_error_id=match.error_id if match else None,
                    suggested_fix=match.verified_corrected_code or match.prevention_rule if match else None,
                )
            )
        return enriched

    def propose_minimal_fix(
        self, ddl_code: str, diagnostics: list[SAPDiagnostic], attempt: int
    ) -> dict[str, object]:
        """Attempt a bounded minimal technical fix only for eligible known errors."""
        if attempt > self.max_attempts:
            return {
                "fixed": False,
                "reason": f"Auto-correction limit ({self.max_attempts}) reached. Manual review required.",
                "ddl_code": ddl_code,
            }

        updated = ddl_code
        applied: list[str] = []
        for diag in diagnostics:
            if diag.severity != "ERROR":
                continue
            entry = self.kb.match_error(diag.message)
            if not entry or not entry.auto_fix_eligible:
                continue

            if entry.error_id == "ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY":
                new_code = re.sub(
                    r"(?i)(P_DisplayCurrency\s*:\s*)displaycurrency\b",
                    r"\1vdm_v_display_currency",
                    updated,
                )
                if new_code != updated:
                    updated = new_code
                    applied.append(entry.error_id)

            elif entry.error_id == "ERR_TYPED_LITERAL_ZERO":
                new_code = re.sub(
                    r"(?is)(\belse\s+)0\b",
                    r"\1cast( 0 as abap.dec(15,2) )",
                    updated,
                )
                if new_code != updated:
                    updated = new_code
                    applied.append(entry.error_id)

        if applied:
            return {
                "fixed": True,
                "applied_fixes": applied,
                "ddl_code": updated,
                "attempt": attempt,
            }
        return {
            "fixed": False,
            "reason": "No safe auto-fix eligible for the reported SAP errors; business logic is never altered automatically.",
            "ddl_code": ddl_code,
        }
