"""LLMCodeGenerator: Template-grounded, dependency-ordered CDS/DCL generation with Gemini & DDL verification (Phase 18)."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any, Optional

from app.config.settings import Settings
from app.connectors.gemini_client import (
    GeminiQuotaExceededError,
    GeminiSDKMissingError,
    QuotaAwareGeminiClient,
    ensure_gemini_sdk,
)
from app.extraction.ddl_parser import DDLParser
from app.generators.context_builder import GenerationContextBuilder
from app.generators.multi_layer_renderer import MultiLayerDeterministicRenderer
from app.models.planning import (
    GeneratedObjectArtifact,
    MultiLayerArchitecturePlan,
    PlannedObjectSpec,
)

logger = logging.getLogger("cds_cube_agent.llm_code_generator")


class LLMCodeGenerator:
    """Generates multi-layer ABAP CDS & DCL artifacts in topological dependency order."""

    def __init__(
        self,
        settings: Settings,
        context_builder: Optional[GenerationContextBuilder] = None,
        gemini_client: Optional[QuotaAwareGeminiClient] = None,
    ) -> None:
        self.settings = settings
        self.context_builder = context_builder or GenerationContextBuilder()
        self.gemini_client = gemini_client or QuotaAwareGeminiClient(settings)

    def _can_use_gemini(self) -> tuple[bool, str]:
        if self.settings.analysis_mode.strip().upper() == "DETERMINISTIC":
            return False, "ANALYSIS_MODE=DETERMINISTIC"
        if not self.settings.allow_gemini_metadata:
            return False, "ALLOW_GEMINI_METADATA=false"
        if not self.settings.gemini_metadata_authorized:
            return False, "GEMINI_METADATA_AUTHORIZED=false"
        if not (self.settings.gemini_api_key or "").strip():
            return False, "GEMINI_API_KEY not configured"
        try:
            ensure_gemini_sdk()
        except GeminiSDKMissingError as exc:
            return False, str(exc)
        return True, "OK"

    @staticmethod
    def _validate_and_parse_ddl(
        obj: PlannedObjectSpec,
        ddl_source: str,
        approved_sources: set[str],
    ) -> tuple[bool, list[str], dict[str, Any]]:
        """Parse generated DDL and reject placeholders, invented sources, or invalid syntax."""
        issues: list[str] = []
        if not ddl_source or not ddl_source.strip():
            return False, ["Generated DDL source is empty."], {}
        if re.search(r"\{\{|\}\}|<[A-Za-z0-9_ ]+>", ddl_source):
            issues.append("Generated DDL contains unresolved template placeholders.")

        # Distinguish genuine formula/exception-backed anchors from illegal placeholder KPIs
        stripped_casts = re.sub(r"cast\s*\([^)]*\)", "", ddl_source, flags=re.IGNORECASE)
        is_modern_proj = "provider contract analytical_query" in ddl_source.lower()
        for m in re.finditer(r"\b1\s+as\s+([A-Za-z0-9_]+)\b", stripped_casts, re.IGNORECASE):
            prefix_window = ddl_source[max(0, m.start() - 260) : m.start()]
            if is_modern_proj:
                has_exc = (
                    "@AnalyticsDetails.exceptionAggregationSteps" in prefix_window
                    and ("@Aggregation.default: #FORMULA" in prefix_window or "@DefaultAggregation: #FORMULA" in prefix_window)
                )
                if not has_exc:
                    issues.append(f"Placeholder KPI expression '1 as {m.group(1)}' detected in transient query without exception aggregation formula; forbidden.")
            else:
                if "@AnalyticsDetails.query.formula" not in prefix_window and "@AnalyticsDetails.exceptionAggregationSteps" not in prefix_window:
                    issues.append(f"Placeholder KPI expression '1 as {m.group(1)}' detected without formula/exception annotation; forbidden.")

        if "@Datasphere" in ddl_source:
            issues.append("Forbidden @Datasphere annotation detected.")

        for m in re.finditer(r"(?:cast\s*\(\s*''\s+as\s+[^)]+(?:\([^)]*\))?[^)]*\)|'')\s+as\s+([A-Za-z0-9_]+)\b", ddl_source, re.IGNORECASE):
            issues.append(
                f"REQUIRED_BUSINESS_FIELD_LINEAGE_MISSING: Fabricated empty-string placeholder for '{m.group(1)}' in {obj.object_name}; "
                "expose the verified source field from upstream instead of casting ''."
            )

        if obj.cds_layer.upper() == "DCL":
            if "define role" not in ddl_source.lower():
                issues.append("DCL source missing 'define role'.")
            if "grant select on" not in ddl_source.lower():
                issues.append("DCL source missing 'grant select on'.")
            return len(issues) == 0, issues, {"cds_name": obj.object_name, "layer": "DCL"}

        parsed = DDLParser.parse(ddl_source, cds_name_hint=obj.object_name)
        if parsed.primary_source and parsed.primary_source.upper() not in approved_sources:
            issues.append(
                f"Generated object '{obj.object_name}' references unapproved source '{parsed.primary_source}'."
            )
        if not parsed.fields:
            issues.append(f"Generated DDL for '{obj.object_name}' parsed with zero projected fields.")

        parsed_summary = {
            "cds_name": parsed.cds_name,
            "entity_type": parsed.entity_type.value,
            "primary_source": parsed.primary_source,
            "fields": [f.projected_alias for f in parsed.fields],
            "parameters": [p.name for p in parsed.parameters],
            "associations": [a.name for a in parsed.associations],
            "annotations": [a.name for a in parsed.header_annotations],
            "sap_verified": False,
        }
        return len(issues) == 0, issues, parsed_summary

    @staticmethod
    def _normalize_str_list(val: Any) -> list[str]:
        if val is None:
            return []
        if isinstance(val, str):
            return [val] if val.strip() else []
        if isinstance(val, list):
            out: list[str] = []
            for item in val:
                if isinstance(item, str) and item.strip():
                    out.append(item.strip())
                elif isinstance(item, dict):
                    txt = item.get("name") or item.get("alias") or item.get("formula_id") or json.dumps(item)
                    out.append(str(txt))
            return out
        return []

    @staticmethod
    def _parse_gemini_json_response(
        raw_text: str,
        *,
        expected_object_name: str,
        finish_reason: str = "",
    ) -> dict[str, Any]:
        """Parse Gemini JSON response safely, handling markdown fences and literal control chars in strings."""
        cleaned = (raw_text or "").strip()
        if not cleaned:
            raise ValueError(f"GEMINI_RESPONSE_EMPTY for {expected_object_name}: Empty Gemini response")
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()

        try:
            payload = json.loads(cleaned)
        except json.JSONDecodeError:
            try:
                # Allow literal control characters (\n, \r, \t) inside JSON string values
                payload = json.loads(cleaned, strict=False)
            except json.JSONDecodeError as exc:
                is_trunc = finish_reason.upper() == "MAX_TOKENS" or "unterminated" in exc.msg.lower()
                code = "GEMINI_RESPONSE_TRUNCATED" if is_trunc else "GEMINI_RESPONSE_INVALID_JSON"
                raise ValueError(
                    f"{code} for {expected_object_name}: {exc.msg} at line {exc.lineno} column {exc.colno} (char {exc.pos})"
                ) from exc

        if not isinstance(payload, dict):
            raise ValueError(
                f"GEMINI_RESPONSE_SCHEMA_INVALID for {expected_object_name}: Expected JSON object, got {type(payload).__name__}"
            )
        if str(payload.get("status") or "").upper() == "BLOCKED":
            return payload

        ddl = str(payload.get("ddl_source") or "")
        if not ddl.strip():
            raise ValueError(f"GEMINI_RESPONSE_EMPTY for {expected_object_name}: Missing or empty ddl_source")

        ret_name = str(payload.get("object_name") or expected_object_name).strip()
        if ret_name.upper() != expected_object_name.strip().upper():
            raise ValueError(
                f"GEMINI_OBJECT_NAME_MISMATCH for {expected_object_name}: got '{ret_name}'"
            )
        return payload

    def _call_gemini_for_object(
        self,
        obj: PlannedObjectSpec,
        gen_ctx: dict[str, Any],
        prompt_text: str,
        *,
        workflow_id: str = "",
        scenario: str = "",
        correction_attempt: int = 0,
        stage_label: str = "CODE_GENERATION",
    ) -> GeneratedObjectArtifact:
        model_name = (self.settings.gemini_model or "").strip() or "gemini-3.8-flash"
        resp, rec = self.gemini_client.generate_content(
            prompt_text=prompt_text,
            workflow_id=workflow_id,
            scenario=scenario,
            sap_release=str(gen_ctx.get("selected_release") or "2023"),
            object_name=obj.object_name,
            object_type=obj.object_type,
            generation_stage=stage_label,
            correction_attempt=correction_attempt,
            temperature=0.0,
            response_mime_type="application/json",
        )
        raw_text = (getattr(resp, "text", None) or "").strip()
        if not raw_text:
            self.gemini_client.update_last_validation_status(rec["request_id"], "EMPTY_RESPONSE")
            raise ValueError(f"GEMINI_RESPONSE_EMPTY for {obj.object_name}: Empty Gemini response for code generation")
        try:
            payload = self._parse_gemini_json_response(
                raw_text,
                expected_object_name=obj.object_name,
                finish_reason=str(rec.get("finish_reason") or ""),
            )
        except ValueError as exc:
            self.gemini_client.update_last_validation_status(rec["request_id"], "INVALID_JSON")
            logger.warning(
                "Gemini response parse failed: workflow_id=%s object=%s model=%s len=%d finish_reason=%s error=%s",
                workflow_id,
                obj.object_name,
                model_name,
                len(raw_text),
                rec.get("finish_reason"),
                exc,
            )
            raise
        if str(payload.get("status") or "").upper() == "BLOCKED":
            self.gemini_client.update_last_validation_status(rec["request_id"], "GEMINI_BLOCKED")
            raise RuntimeError(f"Gemini reported BLOCKED for {obj.object_name}: {payload.get('unresolved_issues')}")

        ddl = str(payload.get("ddl_source") or "")
        ret_model = rec.get("returned_model_version") or model_name
        clean_payload: dict[str, Any] = {
            "object_name": str(payload.get("object_name") or obj.object_name),
            "object_type": str(payload.get("object_type") or obj.object_type),
            "cds_layer": str(payload.get("cds_layer") or obj.cds_layer),
            "ddl_source": ddl,
            "source_hash": hashlib.sha256(ddl.encode("utf-8")).hexdigest(),
            "source_objects": self._normalize_str_list(payload.get("source_objects")) or list(obj.source_objects),
            "projected_fields": self._normalize_str_list(payload.get("projected_fields")),
            "parameters": self._normalize_str_list(payload.get("parameters")),
            "formulas": self._normalize_str_list(payload.get("formulas")),
            "annotations_used": self._normalize_str_list(payload.get("annotations_used")),
            "template_ids_used": self._normalize_str_list(payload.get("template_ids_used")) or list(gen_ctx.get("selected_templates", [])),
            "knowledge_rule_ids_used": self._normalize_str_list(payload.get("knowledge_rule_ids_used")) or list(gen_ctx.get("knowledge_ids_supplied", [])),
            "dependencies": self._normalize_str_list(payload.get("dependencies")) or list(obj.dependencies),
            "generation_decisions": self._normalize_str_list(payload.get("generation_decisions")),
            "warnings": self._normalize_str_list(payload.get("warnings")),
            "unresolved_issues": self._normalize_str_list(payload.get("unresolved_issues")),
            "generation_engine": f"GEMINI:{ret_model}",
            "returned_model_version": ret_model,
            "sanitized_response": str(rec.get("sanitized_response") or ""),
            "full_prompt": str(rec.get("sanitized_prompt") or prompt_text),
            "token_usage": {
                k: rec.get(k)
                for k in (
                    "request_id", "requested_model", "returned_model_version", "usage_metadata_present",
                    "prompt_token_count", "candidates_token_count", "thinking_token_count",
                    "cached_token_count", "total_token_count", "duration_ms", "finish_reason", "retry_count",
                )
            },
        }
        return GeneratedObjectArtifact.model_validate(clean_payload)

    def test_connection(self) -> dict[str, Any]:
        """Verify Gemini SDK/API connectivity without printing secrets or running generation."""
        can_use, reason = self._can_use_gemini()
        if not can_use:
            is_sdk_missing = "GEMINI_SDK_MISSING" in reason
            return {
                "connected": False,
                "status": "SDK_MISSING" if is_sdk_missing else self.settings.gemini_status(),
                "model": self.settings.gemini_model,
                "missing_variables": self.settings.missing_gemini_fields(),
                "message": f"Gemini unavailable: {reason}",
            }
        try:
            resp, rec = self.gemini_client.generate_content(
                prompt_text="Reply with OK",
                object_name="CONNECTIVITY_PROBE",
                object_type="PROBE",
                generation_stage="CONNECTIVITY_PROBE",
                temperature=0.0,
                max_output_tokens=16,
                response_mime_type=None,
            )
            txt = (getattr(resp, "text", None) or "").strip()
            ret_model = rec.get("returned_model_version") or self.settings.gemini_model
            return {
                "connected": bool(txt),
                "status": "READY" if txt else "EMPTY_RESPONSE",
                "model": ret_model,
                "missing_variables": [],
                "usage_metadata": rec,
                "message": f"Gemini model {ret_model} responded successfully." if txt else f"Gemini model {ret_model} returned empty response.",
            }
        except Exception as exc:
            return {
                "connected": False,
                "status": "SDK_MISSING" if isinstance(exc, GeminiSDKMissingError) else "CONNECTION_FAILED",
                "model": self.settings.gemini_model,
                "missing_variables": self.settings.missing_gemini_fields(),
                "message": f"Gemini connection check failed: {type(exc).__name__}: {exc}",
            }

    def _validate_with_20_stages(
        self,
        artifact: GeneratedObjectArtifact,
        *,
        obj: PlannedObjectSpec,
        arch_plan: MultiLayerArchitecturePlan,
        approved_sources: set[str],
        artifacts_by_name: dict[str, GeneratedObjectArtifact],
        table_catalog: Optional[dict[str, set[str]]] = None,
        tbl_type_map: Optional[dict[str, dict[str, str]]] = None,
        contract: Optional[Any] = None,
        upstream_schemas: Optional[dict[str, Any]] = None,
        available_dcl_targets: Optional[set[str]] = None,
    ) -> tuple[bool, list[str], dict[str, Any]]:
        from app.validators.multi_stage_validator import MultiStageValidator

        ok, issues, parsed_summary = self._validate_and_parse_ddl(obj, artifact.ddl_source, approved_sources)
        msv = MultiStageValidator(self.context_builder.kb)
        msv_rep = msv.validate_artifact_20_stages(
            artifact,
            planned_obj=obj,
            arch_plan=arch_plan,
            release=arch_plan.selected_release,
            available_artifacts={k.upper(): v for k, v in artifacts_by_name.items()},
            table_catalog=table_catalog,
            contract=contract,
            upstream_schemas=upstream_schemas,
            available_dcl_targets=available_dcl_targets,
        )
        err_msgs = list(issues)
        for iss in msv_rep.issues:
            if iss.severity == "ERROR":
                msg = f"[Stage {iss.stage_number}:{iss.rule_id}] {iss.description} | Fix: {iss.suggested_correction}"
                if msg not in err_msgs:
                    err_msgs.append(msg)
        actual_schema = DDLParser.extract_output_schema(
            artifact.ddl_source,
            cds_name_hint=obj.object_name,
            cds_layer=obj.cds_layer,
            upstream_schemas=upstream_schemas,
            table_catalog=tbl_type_map,
        )
        parsed_summary["actual_schema"] = actual_schema.model_dump()
        if obj.cds_layer.upper() in ("BASIC", "COMPOSITE", "CUBE", "DIMENSION", "TEXT") and actual_schema.fields:
            actual_aliases = {f.alias.lower() for f in actual_schema.fields if f.alias}
            for item in (obj.dimensions + obj.measures):
                alias = (item.target_alias or "").strip()
                if alias and alias.lower() not in actual_aliases:
                    msg = (
                        f"[CONTRACT_MISSING_OUTPUT] {obj.object_name} ({obj.cds_layer}) omits mandatory planned output "
                        f"'{alias}' required by downstream consumers."
                    )
                    if msg not in err_msgs:
                        err_msgs.append(msg)
        has_contract_gap = any("CONTRACT_MISSING_OUTPUT" in e for e in err_msgs)
        return (ok and msv_rep.passed and not has_contract_gap), err_msgs, parsed_summary

    def generate_all(
        self,
        *,
        arch_plan: MultiLayerArchitecturePlan,
        approved_requirement: dict[str, Any],
        verified_tables: list[dict[str, Any]],
        approved_mappings: list[dict[str, Any]],
        relationships: list[dict[str, Any]],
        release_context: dict[str, Any],
        require_llm: bool = False,
        workflow_id: str = "",
        approved_plan_hash: str = "",
        scenario: str = "",
        existing_artifacts: Optional[list[GeneratedObjectArtifact]] = None,
        invalidated_objects: Optional[set[str]] = None,
        on_artifact_validated: Optional[Any] = None,
        object_contracts: Optional[dict[str, Any]] = None,
    ) -> list[GeneratedObjectArtifact]:
        """Generate all planned objects in topological order; requires plan.approved == True."""
        from app.activation.error_handler import ErrorCorrectionHandler
        from app.generators.prompt_builders import build_cds_correction_prompt, build_cds_generation_prompt
        from app.models.contracts import ContractBuilder

        if not arch_plan.approved:
            raise ValueError("Refusing CDS code generation before plan approval.")

        by_name = {o.object_name: o for o in arch_plan.objects}
        order = arch_plan.topological_order or [o.object_name for o in arch_plan.objects]
        approved_sources = {str(t.get("table_name", "")).upper() for t in verified_tables}
        approved_sources.update(o.object_name.upper() for o in arch_plan.objects)
        for o in arch_plan.objects:
            approved_sources.update(s.upper() for s in o.source_objects)

        table_catalog: dict[str, set[str]] = {}
        tbl_type_map: dict[str, dict[str, str]] = {}
        for t in verified_tables:
            tname = str(t.get("table_name", "")).upper()
            if not tname:
                continue
            cols_set: set[str] = set()
            cols_types: dict[str, str] = {}
            for col in (t.get("fields") or t.get("columns") or []):
                cname = str(col.get("field_name") or col.get("name") or "").upper()
                if cname:
                    cols_set.add(cname)
                    cols_types[cname] = str(
                        col.get("abap_data_type") or col.get("abap_type") or col.get("datatype") or "UNKNOWN"
                    ).upper()
            if cols_set:
                table_catalog[tname] = cols_set
                tbl_type_map[tname] = cols_types

        contracts_map: dict[str, Any] = {str(k).upper(): v for k, v in (object_contracts or {}).items()}
        if not contracts_map:
            from types import SimpleNamespace
            from app.analysis.business_rules import BusinessRuleExtractor

            req_ns = SimpleNamespace(
                business_objective=str(
                    approved_requirement.get("business_requirement")
                    or approved_requirement.get("business_objective")
                    or arch_plan.business_requirement
                    or ""
                ),
                exclusion_conditions=list(approved_requirement.get("exclusion_conditions") or []),
            )
            tbl_ns = [SimpleNamespace(table_name=str(t.get("table_name") or "")) for t in verified_tables]
            b_rules = BusinessRuleExtractor.extract_rules(req=req_ns, arch_plan=arch_plan, table_records=tbl_ns)
            contracts_map = {
                k.upper(): v
                for k, v in ContractBuilder.build_contracts(
                    arch_plan,
                    business_domain=str(approved_requirement.get("domain") or approved_requirement.get("business_domain") or "Sales"),
                    business_rules=b_rules,
                ).items()
            }

        use_gemini, reason = self._can_use_gemini()
        if require_llm and not use_gemini:
            raise RuntimeError(f"Live Gemini code generation required, but unavailable: {reason}")

        # Propagate invalidation transitively along topological dependency edges
        inv_set: set[str] = {str(x) for x in (invalidated_objects or set()) if str(x)}
        for o_name in order:
            po = by_name.get(o_name)
            if po and any(d in inv_set for d in po.dependencies):
                inv_set.add(o_name)

        artifacts_by_name: dict[str, GeneratedObjectArtifact] = {}
        dependency_metadata: dict[str, dict[str, Any]] = {}
        upstream_schemas: dict[str, Any] = {}
        results: list[GeneratedObjectArtifact] = []
        for ex in (existing_artifacts or []):
            if ex.object_name in by_name and ex.object_name not in inv_set and ex.ddl_source.strip():
                artifacts_by_name[ex.object_name] = ex
                act_s = DDLParser.extract_output_schema(
                    ex.ddl_source,
                    cds_name_hint=ex.object_name,
                    cds_layer=ex.cds_layer,
                    upstream_schemas=upstream_schemas,
                    table_catalog=tbl_type_map,
                )
                upstream_schemas[ex.object_name.upper()] = act_s
                meta = dict(ex.parsed_metadata or {})
                meta["actual_schema"] = act_s.model_dump()
                meta["fields"] = [f.alias for f in act_s.fields]
                ex.parsed_metadata = meta
                dependency_metadata[ex.object_name] = meta
                results.append(ex)
        max_corr = min(3, int(getattr(self.settings, "auto_correction_max_attempts", 3) or 3))

        for obj_name in order:
            if obj_name in artifacts_by_name:
                continue
            obj = by_name.get(obj_name)
            if not obj:
                continue

            # Fail closed if an upstream planned dependency failed validation or is missing
            missing_deps = [d for d in obj.dependencies if d.upper() in {k.upper() for k in by_name} and d not in artifacts_by_name]
            if missing_deps:
                raise RuntimeError(f"Blocked '{obj.object_name}': upstream dependency {missing_deps} was not generated/validated.")

            obj_contract = contracts_map.get(obj.object_name.upper())
            gen_ctx = self.context_builder.build_for_object(
                obj=obj,
                arch_plan=arch_plan,
                approved_requirement=approved_requirement,
                verified_tables=verified_tables,
                approved_mappings=approved_mappings,
                relationships=relationships,
                dependency_metadata=dependency_metadata,
                release_context=release_context,
                workflow_id=workflow_id,
                approved_plan_hash=approved_plan_hash,
                object_contract=obj_contract,
            )
            prompt_text = build_cds_generation_prompt(gen_ctx)

            artifact: Optional[GeneratedObjectArtifact] = None
            last_llm_error: Optional[str] = None
            if use_gemini:
                cur_prompt = prompt_text
                cur_stage = "CODE_GENERATION"
                prev_ddl: Optional[str] = None
                for attempt in range(max_corr + 1):
                    try:
                        cand = self._call_gemini_for_object(
                            obj,
                            gen_ctx,
                            cur_prompt,
                            workflow_id=workflow_id,
                            scenario=scenario,
                            correction_attempt=attempt,
                            stage_label=cur_stage,
                        )
                        if prev_ddl and not ErrorCorrectionHandler._preserves_business_invariants(prev_ddl, cand.ddl_source):
                            req_id = str(cand.token_usage.get("request_id") or "")
                            if req_id:
                                self.gemini_client.update_last_validation_status(req_id, "INVARIANT_VIOLATION")
                            last_llm_error = f"Gemini correction altered approved business semantics for {obj.object_name}; rejected."
                            break

                        ok, issues, parsed_summary = self._validate_with_20_stages(
                            cand,
                            obj=obj,
                            arch_plan=arch_plan,
                            approved_sources=approved_sources,
                            artifacts_by_name=artifacts_by_name,
                            table_catalog=table_catalog,
                            tbl_type_map=tbl_type_map,
                            contract=obj_contract,
                            upstream_schemas=upstream_schemas,
                        )
                        req_id = str(cand.token_usage.get("request_id") or "")
                        if ok:
                            if req_id:
                                self.gemini_client.update_last_validation_status(req_id, "PASSED")
                            cand.parsed_metadata = parsed_summary
                            cand.sap_verified = False
                            artifact = cand
                            break
                        if req_id:
                            self.gemini_client.update_last_validation_status(req_id, f"FAILED({len(issues)})")
                        last_llm_error = f"Gemini DDL validation rejected for {obj.object_name}: {issues}"
                        logger.warning("Gemini DDL validation issue for %s (attempt %s/%s): %s", obj.object_name, attempt + 1, max_corr + 1, issues)
                        if attempt < max_corr:
                            prev_ddl = cand.ddl_source
                            cur_stage = "ERROR_CORRECTION"
                            cur_prompt = build_cds_correction_prompt(
                                gen_ctx,
                                previous_ddl=cand.ddl_source,
                                validation_errors=issues,
                                attempt=attempt + 1,
                            )
                    except GeminiQuotaExceededError:
                        raise
                    except Exception as exc:
                        last_llm_error = f"Gemini generation call failed for {obj.object_name}: {exc}"
                        logger.warning("Gemini code generation failed for %s (%s).", obj.object_name, exc)
                        break

            if artifact is None and require_llm:
                raise RuntimeError(last_llm_error or f"Gemini code generation failed for {obj.object_name}.")

            if artifact is None:
                artifact = MultiLayerDeterministicRenderer.render_object(
                    obj,
                    release=arch_plan.selected_release,
                    dependency_artifacts=artifacts_by_name,
                )
                if not use_gemini:
                    artifact.generation_decisions.append(f"Deterministic template-grounded generation ({reason}).")
                else:
                    artifact.generation_decisions.append("Deterministic fallback after Gemini validation guard.")
                _, _, parsed_summary = self._validate_and_parse_ddl(obj, artifact.ddl_source, approved_sources)
                act_schema = DDLParser.extract_output_schema(
                    artifact.ddl_source,
                    cds_name_hint=obj.object_name,
                    cds_layer=obj.cds_layer,
                    upstream_schemas=upstream_schemas,
                    table_catalog=tbl_type_map,
                )
                parsed_summary["actual_schema"] = act_schema.model_dump()
                artifact.parsed_metadata = parsed_summary
                artifact.knowledge_rule_ids_used = list(gen_ctx.get("knowledge_ids_supplied", []))
                artifact.sap_verified = False
                artifact.full_prompt = prompt_text

            artifact.generation_context = {
                "workflow_id": gen_ctx.get("workflow_id"),
                "approved_plan_hash": gen_ctx.get("approved_plan_hash"),
                "selected_release": gen_ctx.get("selected_release"),
                "object_type_spec": gen_ctx.get("object_type_spec"),
                "object_spec": gen_ctx.get("object_spec"),
                "object_contract": gen_ctx.get("object_contract"),
                "selected_templates": gen_ctx.get("selected_templates"),
                "verified_source_tables": gen_ctx.get("verified_source_tables"),
                "approved_field_mappings": gen_ctx.get("approved_field_mappings"),
                "approved_relationships": gen_ctx.get("approved_relationships"),
                "dependency_generated_metadata": gen_ctx.get("dependency_generated_metadata"),
                "filtered_annotations": gen_ctx.get("filtered_annotations"),
                "filtered_functions": gen_ctx.get("filtered_functions"),
                "unsupported_functions": gen_ctx.get("unsupported_functions"),
                "casting_rules": gen_ctx.get("casting_rules"),
                "blocked_casting_rules": gen_ctx.get("blocked_casting_rules"),
                "semantic_rules": gen_ctx.get("semantic_rules"),
                "formula_irs": gen_ctx.get("formula_irs"),
                "parameter_dependency_graph": gen_ctx.get("parameter_dependency_graph"),
                "mandatory_rules": gen_ctx.get("mandatory_rules"),
                "known_errors": gen_ctx.get("known_errors"),
                "reference_example_snippet": gen_ctx.get("reference_example_snippet"),
                "knowledge_ids_supplied": gen_ctx.get("knowledge_ids_supplied"),
                "knowledge_metrics": gen_ctx.get("knowledge_metrics"),
                "selection_reasons": gen_ctx.get("selection_reasons"),
                "authorization_policy": gen_ctx.get("authorization_policy"),
                "sac_requirements": gen_ctx.get("sac_requirements"),
            }
            if not artifact.full_prompt:
                artifact.full_prompt = prompt_text
            artifact.prompt_preview = (artifact.full_prompt or prompt_text)[:8000]

            artifacts_by_name[obj.object_name] = artifact
            if isinstance(artifact.parsed_metadata, dict) and artifact.parsed_metadata.get("actual_schema"):
                from app.models.contracts import ActualCDSOutputSchema
                upstream_schemas[obj.object_name.upper()] = ActualCDSOutputSchema.model_validate(
                    artifact.parsed_metadata["actual_schema"]
                )
            else:
                upstream_schemas[obj.object_name.upper()] = DDLParser.extract_output_schema(
                    artifact.ddl_source,
                    cds_name_hint=obj.object_name,
                    cds_layer=obj.cds_layer,
                    upstream_schemas=upstream_schemas,
                    table_catalog=tbl_type_map,
                )
            dependency_metadata[obj.object_name] = artifact.parsed_metadata
            results.append(artifact)
            if on_artifact_validated is not None:
                on_artifact_validated(artifact)

        return results
