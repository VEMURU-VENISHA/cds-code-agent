"""SAP diagnostic classification and bounded auto-correction engine (Phase 20)."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any, Callable, Optional

from app.config.settings import Settings
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.activation import SAPDiagnostic
from app.models.planning import ErrorCorrectionAttempt, GeneratedObjectArtifact
from app.storage.sqlite_store import SQLiteStore

logger = logging.getLogger("cds_cube_agent.error_handler")


class ErrorCorrectionHandler:
    """Classifies SAP/static diagnostics using KB & performs bounded minimal technical fixes."""

    def __init__(
        self,
        kb: KnowledgeBaseService,
        max_attempts: int = 3,
        settings: Optional[Settings] = None,
        store: Optional[SQLiteStore] = None,
    ) -> None:
        self.kb = kb
        self.max_attempts = max_attempts
        self.settings = settings
        self.store = store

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
                    suggested_fix=(match.verified_corrected_code or match.prevention_rule) if match else None,
                )
            )
        return enriched

    def propose_minimal_fix(
        self, ddl_code: str, diagnostics: list[SAPDiagnostic], attempt: int
    ) -> dict[str, Any]:
        """Attempt a bounded minimal technical fix only for eligible known errors."""
        if attempt > self.max_attempts:
            return {
                "fixed": False,
                "reason": f"Auto-correction limit ({self.max_attempts}) reached. Manual review required.",
                "ddl_code": ddl_code,
            }

        err_msgs = [d.message for d in diagnostics if d.severity == "ERROR"]
        updated, applied = self._deterministic_static_fix(ddl_code, err_msgs, kb=self.kb)
        if applied and self._preserves_business_invariants(ddl_code, updated):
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

    @staticmethod
    def _extract_formula_signatures(ddl: str) -> list[str]:
        sigs = [
            re.sub(r"\s+", "", f.strip()).lower()
            for f in re.findall(r"@AnalyticsDetails\.query\.formula\s*:\s*'([^']*)'", ddl, flags=re.IGNORECASE)
        ]
        # Also extract inline analytical projection expressions following @Aggregation.default: #FORMULA
        for m in re.finditer(
            r"@Aggregation\.default\s*:\s*#FORMULA\b(?:(?!@Aggregation\.default).)*?\b(ratio_of\s*\([^;{}]+\)|[^\n,{}]+?)\s+as\s+[A-Za-z0-9_]+",
            ddl,
            flags=re.IGNORECASE | re.DOTALL,
        ):
            sigs.append(re.sub(r"\s+", "", m.group(1).strip()).lower())
        return sigs

    @staticmethod
    def _preserves_business_invariants(before_ddl: str, after_ddl: str) -> bool:
        """Ensure error correction never downgrades auth, drops KPIs/formulas/params/currency semantics, or alters math."""
        before_u = before_ddl.upper()
        after_u = after_ddl.upper()
        # 1. Never downgrade #CHECK -> #NOT_REQUIRED or strip authorizationCheck
        if "#CHECK" in before_u and "@ACCESSCONTROL.AUTHORIZATIONCHECK: #NOT_REQUIRED" in after_u:
            return False
        # 2. Preserve primary source selection
        m_before = re.search(r"(?i)\bas\s+(?:select\s+from|projection\s+on)\s+([A-Za-z0-9_]+)", before_ddl)
        m_after = re.search(r"(?i)\bas\s+(?:select\s+from|projection\s+on)\s+([A-Za-z0-9_]+)", after_ddl)
        if m_before and m_after and m_before.group(1).upper() != m_after.group(1).upper():
            return False
        # 3. Preserve projected 'as <Alias>' set & grain 'key ' fields
        before_aliases = set(re.findall(r"(?i)\bas\s+([A-Za-z0-9_]+)\b", before_ddl))
        after_aliases = set(re.findall(r"(?i)\bas\s+([A-Za-z0-9_]+)\b", after_ddl))
        skip = {"select", "projection", "source"}
        req_before = {a.lower() for a in before_aliases if a.lower() not in skip and not a.lower().startswith("abap")}
        req_after = {a.lower() for a in after_aliases if a.lower() not in skip and not a.lower().startswith("abap")}
        if req_before and not req_before.issubset(req_after):
            return False
        key_before = len(re.findall(r"(?im)^\s*key\s+", before_ddl))
        key_after = len(re.findall(r"(?im)^\s*key\s+", after_ddl))
        if key_before > key_after:
            return False
        # 4. Never strip formula annotations, exception aggregation, or currency/quantity refs
        for tok in (
            "@AGGREGATION.DEFAULT: #FORMULA",
            "@ANALYTICSDETAILS.QUERY.FORMULA",
            "@ANALYTICSDETAILS.EXCEPTIONAGGREGATIONSTEPS",
            "@SEMANTICS.AMOUNT.CURRENCYCODE",
            "@SEMANTICS.QUANTITY.UNITOFMEASURE",
        ):
            if before_u.count(tok) > after_u.count(tok):
                return False
        # 5. Analytical query formula mathematical equivalence check (never alter math operations/operands)
        f_before = ErrorCorrectionHandler._extract_formula_signatures(before_ddl)
        f_after = ErrorCorrectionHandler._extract_formula_signatures(after_ddl)
        if f_before and f_before != f_after:
            return False
        # 6. Never strip parameters silently
        p_before = re.findall(r"(?im)^\s*(P_[A-Za-z0-9_]+)\s*:", before_ddl)
        for pn in p_before:
            if not re.search(rf"(?i)\b{re.escape(pn)}\b", after_ddl):
                return False
        return True

    @staticmethod
    def build_correction_report(
        *,
        before_ddl: str,
        after_ddl: str,
        original_errors: list[str],
        rules_used: list[str],
    ) -> dict[str, Any]:
        """Generate structured Phase 3 Task 11 correction transparency & invariance report."""
        import difflib

        diff_lines = list(
            difflib.unified_diff(
                before_ddl.splitlines(),
                after_ddl.splitlines(),
                fromfile="before.cds",
                tofile="after.cds",
                lineterm="",
            )
        )
        preserved = ErrorCorrectionHandler._preserves_business_invariants(before_ddl, after_ddl)
        f_before = ErrorCorrectionHandler._extract_formula_signatures(before_ddl)
        f_after = ErrorCorrectionHandler._extract_formula_signatures(after_ddl)
        if f_before == f_after:
            math_eq = "EQUIVALENT"
        else:
            math_eq = "DIVERGED_MANUAL_REVIEW_REQUIRED"
        return {
            "original_source": before_ddl,
            "corrected_source": after_ddl,
            "exact_source_diff": "\n".join(diff_lines),
            "original_error": original_errors,
            "applied_knowledge_rule": rules_used,
            "business_logic_preservation_result": "PRESERVED" if preserved else "VIOLATED_MANUAL_REVIEW_REQUIRED",
            "mathematical_equivalence_status": math_eq,
            "remaining_limitations": "Verified offline only; ABAP compiler syntax check pending SAP S3D connectivity.",
        }

    @staticmethod
    def _deterministic_static_fix(
        ddl_code: str,
        errors: list[str],
        kb: Optional[KnowledgeBaseService] = None,
    ) -> tuple[str, list[str]]:
        """Minimal syntax/technical corrections matched against KnowledgeBaseService without altering KPIs/grain."""
        updated = ddl_code
        rules: list[str] = []
        matched_ids: set[str] = set()
        if kb:
            for e in errors:
                entry = kb.match_error(e)
                if entry and entry.auto_fix_eligible:
                    matched_ids.add(entry.error_id)

        # 1. Trailing comma before closing brace
        if any("trailing comma" in e.lower() for e in errors) or re.search(r",\s*\}", updated):
            fixed = re.sub(r",(\s*\})", r"\1", updated)
            if fixed != updated:
                updated = fixed
                rules.append("ERR_TRAILING_COMMA")

        # 2. Trailing comma on annotation line
        fixed_ann = re.sub(r"^(\s*@[^\n]+),\s*$", r"\1", updated, flags=re.MULTILINE)
        if fixed_ann != updated:
            updated = fixed_ann
            rules.append("ERR_ANNOTATION_TRAILING_COMMA")

        # 3. Untyped zero in CASE THEN/ELSE
        if (
            "ERR_TYPED_LITERAL_ZERO" in matched_ids
            or any("typed literal" in e.lower() or "untyped zero" in e.lower() or "else 0" in e.lower() for e in errors)
        ):
            fixed_zero = re.sub(r"(?is)(\b(?:else|then)\s+)0\b", r"\1cast( 0 as abap.dec(15,2) )", updated)
            if fixed_zero != updated:
                updated = fixed_zero
                rules.append("ERR_TYPED_LITERAL_ZERO")

        # 4. Wrong displaycurrency type -> vdm_v_display_currency
        if "ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY" in matched_ids or any("displaycurrency" in e.lower() for e in errors):
            fixed_dc = re.sub(r"(?i)(P_DisplayCurrency\s*:\s*)displaycurrency\b", r"\1vdm_v_display_currency", updated)
            if fixed_dc != updated:
                updated = fixed_dc
                rules.append("ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY")

        # 5. Unsupported NDIV0( num / den ) in SQL select list or modern projection -> CASE WHEN / ratio_of
        if "ERR_UNKNOWN_FUNCTION_NDIV0" in matched_ids or any("ndiv0" in e.lower() for e in errors):
            is_modern_proj = "provider contract analytical_query" in updated.lower()

            def _ndiv0_to_safe(m: re.Match[str]) -> str:
                start = m.start()
                line_start = updated.rfind("\n", 0, start) + 1
                if "@AnalyticsDetails.query.formula" in updated[line_start:start]:
                    return m.group(0)
                num, den = m.group(1).strip(), m.group(2).strip()
                if is_modern_proj:
                    return f"ratio_of( portion => {num}, total => {den} )"
                return f"case when {den} <> 0 then division( {num}, {den}, 2 ) else cast( 0 as abap.dec(15,2) ) end"

            fixed_ndiv = re.sub(r"(?i)\bndiv0\s*\(\s*([^/()]+?)\s*/\s*([^()]+?)\s*\)", _ndiv0_to_safe, updated)
            if fixed_ndiv != updated:
                updated = fixed_ndiv
                rules.append("ERR_UNKNOWN_FUNCTION_NDIV0")

        # 6. Forbidden @Analytics.query in Cube DDL
        if any("@analytics.query" in e.lower() and "forbidden inside" in e.lower() for e in errors):
            fixed_aq = re.sub(r"(?im)^\s*@Analytics\.query\s*:[^\n]*\n?", "", updated)
            if fixed_aq != updated:
                updated = fixed_aq
                rules.append("ERR_QUERY_ANNOTATION_IN_CUBE")

        # 7. Forbidden #SUM on key/dimension field flagged in error message
        for e in errors:
            if "forbidden" in e.lower() and "#sum" in e.lower():
                m_fld = re.search(r"'([A-Za-z0-9_]+)'", e)
                if m_fld:
                    fname = re.escape(m_fld.group(1))
                    pattern = rf"(@(?:DefaultAggregation|Aggregation\.default)\s*:\s*#SUM[^\n]*\n(?:[^\n]*\n){{0,3}}\s*(?:key\s+)?[^,\n]*\b{fname}\b)"
                    fixed_sum = re.sub(pattern, lambda m: m.group(0).replace("#SUM", "#NONE"), updated, flags=re.IGNORECASE)
                    if fixed_sum != updated:
                        updated = fixed_sum
                        rules.append("ERR_SUM_ON_NON_ADDITIVE")

        return updated, rules

    def _propose_gemini_fix(
        self,
        artifact: GeneratedObjectArtifact,
        errors: list[str],
        release: str,
        kb_matches: list[dict[str, Any]] | None = None,
    ) -> Optional[str]:
        if not self.settings:
            return None
        if (
            self.settings.analysis_mode.strip().upper() == "DETERMINISTIC"
            or not self.settings.allow_gemini_metadata
            or not self.settings.gemini_metadata_authorized
            or not (self.settings.gemini_api_key or "").strip()
        ):
            return None
        try:
            from google import genai
            from google.genai import types

            model_name = (self.settings.gemini_model or "").strip() or "gemini-2.5-flash"
            client = genai.Client(api_key=self.settings.gemini_api_key)
            prompt = (
                f"Fix ONLY the technical CDS DDL/DCL errors listed below for S/4HANA {release}.\n"
                "Do NOT remove required fields, KPIs, parameters, or @AccessControl.authorizationCheck: #CHECK.\n"
                "Return JSON with key 'ddl_source' containing the complete corrected DDL.\n\n"
                f"ERRORS:\n{json.dumps(errors)}\n\n"
                f"KB_CORRECTION_PATTERNS:\n{json.dumps(kb_matches or [])}\n\n"
                f"CURRENT_DDL:\n{artifact.ddl_source}\n"
            )
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0),
            )
            data = json.loads((getattr(resp, "text", None) or "").strip())
            candidate = str(data.get("ddl_source") or "").strip() or None
            if candidate and not self._preserves_business_invariants(artifact.ddl_source, candidate):
                logger.warning("Rejected Gemini fix on '%s': violated business-logic invariant guard.", artifact.object_name)
                return None
            return candidate
        except Exception as exc:
            logger.warning("Gemini error correction proposal failed: %s", exc)
            return None

    def correct_artifact_bounded(
        self,
        *,
        workflow_id: str,
        artifact: GeneratedObjectArtifact,
        errors: list[str],
        validate_fn: Callable[[GeneratedObjectArtifact], list[str]],
        release: str = "2023",
    ) -> tuple[GeneratedObjectArtifact, list[ErrorCorrectionAttempt], bool]:
        """Run bounded correction attempts with loop detection, KB error matching, and invariant preservation."""
        attempts: list[ErrorCorrectionAttempt] = []
        current = artifact.model_copy(deep=True)
        cur_errors = list(errors)
        seen_signatures: set[tuple[str, ...]] = set()

        for idx in range(1, self.max_attempts + 1):
            if not cur_errors:
                return current, attempts, True

            sig = tuple(sorted(cur_errors))
            if sig in seen_signatures:
                logger.warning("Detected repeat error loop on '%s' at attempt %s; stopping bounded correction.", current.object_name, idx)
                break
            seen_signatures.add(sig)

            before_hash = hashlib.sha256(current.ddl_source.encode("utf-8")).hexdigest()
            kb_matches = [
                {
                    "error_id": m.error_id,
                    "root_cause": m.verified_root_cause or (m.possible_causes[0] if m.possible_causes else ""),
                    "prevention_rule": m.prevention_rule,
                    "verified_corrected_code": m.verified_corrected_code,
                }
                for m in (self.kb.match_error(e) for e in cur_errors)
                if m is not None
            ]
            fixed_ddl, rules_used = self._deterministic_static_fix(current.ddl_source, cur_errors, kb=self.kb)
            fix_engine = "DETERMINISTIC"

            if fixed_ddl != current.ddl_source and not self._preserves_business_invariants(current.ddl_source, fixed_ddl):
                fixed_ddl = current.ddl_source
                rules_used = []

            if fixed_ddl == current.ddl_source:
                gem_ddl = self._propose_gemini_fix(current, cur_errors, release, kb_matches=kb_matches)
                if gem_ddl and gem_ddl != current.ddl_source:
                    fixed_ddl = gem_ddl
                    fix_engine = f"GEMINI:{self.settings.gemini_model if self.settings else 'gemini'}"
                    rules_used.append("LLM_MINIMAL_FIX")

            if fixed_ddl == current.ddl_source:
                attempt_rec = ErrorCorrectionAttempt(
                    attempt_number=idx,
                    object_name=current.object_name,
                    error_category="UNFIXABLE_AUTOMATICALLY",
                    errors_before=cur_errors,
                    knowledge_rules_consulted=[m["error_id"] for m in kb_matches] or rules_used,
                    fix_engine=fix_engine,
                    ddl_before_hash=before_hash,
                    ddl_after_hash=before_hash,
                    diff_summary="No safe technical fix available without changing approved business logic.",
                    validation_passed=False,
                    errors_after=cur_errors,
                )
                attempts.append(attempt_rec)
                if self.store:
                    self.store.save_error_correction_attempt(
                        workflow_id, current.object_name, idx, False, attempt_rec.model_dump_json()
                    )
                break

            candidate = current.model_copy(
                update={
                    "ddl_source": fixed_ddl,
                    "source_hash": hashlib.sha256(fixed_ddl.encode("utf-8")).hexdigest(),
                }
            )
            after_errors = validate_fn(candidate)
            passed = len(after_errors) == 0
            attempt_rec = ErrorCorrectionAttempt(
                attempt_number=idx,
                object_name=current.object_name,
                error_category="SYNTAX_OR_SEMANTIC",
                errors_before=cur_errors,
                knowledge_rules_consulted=rules_used,
                fix_engine=fix_engine,
                ddl_before_hash=before_hash,
                ddl_after_hash=candidate.source_hash,
                diff_summary=f"Applied {', '.join(rules_used)} ({len(current.ddl_source)} -> {len(fixed_ddl)} chars)",
                validation_passed=passed,
                errors_after=after_errors,
            )
            attempts.append(attempt_rec)
            if self.store:
                self.store.save_error_correction_attempt(
                    workflow_id, current.object_name, idx, passed, attempt_rec.model_dump_json()
                )
            current = candidate
            cur_errors = after_errors
            if passed:
                return current, attempts, True

        return current, attempts, len(cur_errors) == 0
