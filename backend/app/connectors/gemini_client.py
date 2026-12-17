"""Quota-aware, telemetry-enabled Google GenAI SDK wrapper (P0 & Phase 3.2)."""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from typing import Any, Callable, Optional

from app.config.settings import Settings

logger = logging.getLogger("cds_cube_agent.gemini_client")


class GeminiSDKMissingError(ImportError):
    """Raised when the official google-genai SDK cannot be imported."""


class GeminiQuotaExceededError(RuntimeError):
    """Raised when workflow request/token budget or bounded 429 retry limits are reached."""


def ensure_gemini_sdk() -> tuple[Any, Any]:
    """Import and return (google.genai, google.genai.types) with clear diagnostics on failure."""
    try:
        from google import genai
        from google.genai import types

        if not hasattr(genai, "Client"):
            raise ImportError("Imported 'google.genai' lacks Client class (namespace conflict or legacy package).")
        return genai, types
    except Exception as exc:
        raise GeminiSDKMissingError(
            f"GEMINI_SDK_MISSING ({type(exc).__name__}: {exc}). "
            "Install official SDK in active environment: pip install -r backend\\requirements.txt "
            "(requires google-genai>=1.2.0; remove conflicting non-SDK 'google' stubs if present)."
        ) from exc


def extract_usage_metadata(response: Any) -> dict[str, Any]:
    """Extract exact API usageMetadata, returned model version, and finish reason."""
    usage = getattr(response, "usage_metadata", None)
    prompt_tok = int(getattr(usage, "prompt_token_count", None) or 0) if usage else 0
    cand_tok = int(getattr(usage, "candidates_token_count", None) or 0) if usage else 0
    think_tok = int(getattr(usage, "thoughts_token_count", None) or 0) if usage else 0
    cached_tok = int(getattr(usage, "cached_content_token_count", None) or 0) if usage else 0
    total_tok = int(getattr(usage, "total_token_count", None) or (prompt_tok + cand_tok + think_tok)) if usage else 0

    model_version = str(getattr(response, "model_version", None) or "").strip() or None
    finish_reason: Optional[str] = None
    cands = getattr(response, "candidates", None) or []
    if cands:
        fr = getattr(cands[0], "finish_reason", None)
        finish_reason = str(getattr(fr, "value", fr) or "").strip() or None

    return {
        "usage_metadata_present": usage is not None,
        "returned_model_version": model_version,
        "prompt_token_count": prompt_tok,
        "candidates_token_count": cand_tok,
        "thinking_token_count": think_tok,
        "cached_token_count": cached_tok,
        "total_token_count": total_tok,
        "finish_reason": finish_reason,
    }


def sanitize_text(text: str, *, secret_hints: tuple[str, ...] = ()) -> str:
    """Strip any secret keys, auth headers, or opaque thought signatures from stored text."""
    out = str(text or "")
    for sec in secret_hints:
        s = (sec or "").strip()
        if len(s) >= 6:
            out = out.replace(s, "[REDACTED_SECRET]")
    out = re.sub(r"AIza[0-9A-Za-z\-_]{16,}", "[REDACTED_GEMINI_KEY]", out)
    out = re.sub(r'(?i)"(?:thought_?signature|x-goog-api-key|authorization)"\s*:\s*"[^"]*"', '"[REDACTED_FIELD]"', out)
    return out


def _extract_retry_after_seconds(exc: Exception, attempt: int) -> float:
    msg = str(exc)
    m = re.search(
        r"(?:retry[-_\s]*(?:after|in|delay)|please retry in)\s*['\"]?[:=]?\s*['\"]?\s*([0-9]+(?:\.[0-9]+)?)\s*s?",
        msg,
        re.IGNORECASE,
    )
    if m:
        try:
            return min(65.0, max(1.0, float(m.group(1))))
        except ValueError:
            pass
    if "429" in msg or "resource_exhausted" in msg.lower():
        return float(min(45, 5 * (2 ** attempt)))
    return float(min(30, 2 ** (attempt + 1)))


def _is_retryable_rate_or_transient(exc: Exception) -> tuple[bool, str]:
    msg = str(exc).lower()
    if "offline_network_guard" in msg:
        return False, "OFFLINE_NETWORK_GUARD"
    if any(k in msg for k in ("429", "resource_exhausted", "rate limit", "quota")):
        if any(k in msg for k in ("per day", "perday", "requestsperday")):
            return False, "HTTP_429_DAILY_QUOTA_EXHAUSTED"
        m_del = re.search(r"retryDelay['\"]?\s*:\s*['\"]?(\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
        if m_del and float(m_del.group(1)) >= 120.0:
            return False, "HTTP_429_DAILY_QUOTA_EXHAUSTED"
        return True, "HTTP_429_RATE_LIMIT_TEMPORARY"
    if any(k in msg for k in ("connection", "dns", "socket", "name or service not known", "ssl", "eof", "reset by peer", "network")):
        return True, "NETWORK_FAILURE"
    if any(k in msg for k in ("500", "502", "503", "504", "deadline_exceeded", "unavailable", "overloaded", "timeout", "timed out", "internal")):
        return True, "TRANSIENT_SERVICE_ERROR"
    return False, f"PROVIDER_ERROR:{type(exc).__name__}"


class QuotaAwareGeminiClient:
    """Sequential/bounded Gemini SDK wrapper recording actual usageMetadata & workflow budgets."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._sem = threading.Semaphore(max(1, int(getattr(settings, "gemini_max_concurrency", 1) or 1)))
        self.ledger: list[dict[str, Any]] = []
        self._total_requests = 0
        self._total_tokens = 0
        self._rate_limit_errors = 0
        self._prior_requests = 0
        self._prior_tokens = 0
        self._additional_requests_granted = 0

    def reset_budget(self) -> None:
        self.ledger.clear()
        self._total_requests = 0
        self._total_tokens = 0
        self._rate_limit_errors = 0
        self._prior_requests = 0
        self._prior_tokens = 0
        self._additional_requests_granted = 0

    def seed_continuation_budget(
        self,
        *,
        prior_requests: int = 0,
        prior_tokens: int = 0,
        additional_requests: int = 0,
    ) -> None:
        """Preserve prior workflow usage while authorizing an explicit capped continuation request budget."""
        self._prior_requests = max(0, int(prior_requests or 0))
        self._prior_tokens = max(0, int(prior_tokens or 0))
        self._additional_requests_granted = max(0, int(additional_requests or 0))

    def budget_summary(self) -> dict[str, Any]:
        max_reqs = int(getattr(self.settings, "gemini_max_requests_per_workflow", 30) or 30)
        eff_max = (
            self._prior_requests + self._additional_requests_granted
            if self._additional_requests_granted > 0
            else max_reqs
        )
        session_prompt = sum(int(e.get("prompt_token_count", 0) or 0) for e in self.ledger)
        session_cand = sum(int(e.get("candidates_token_count", 0) or 0) for e in self.ledger)
        session_think = sum(int(e.get("thinking_token_count", 0) or 0) for e in self.ledger)
        session_cached = sum(int(e.get("cached_token_count", 0) or 0) for e in self.ledger)
        session_total = sum(int(e.get("total_token_count", 0) or 0) for e in self.ledger)
        return {
            "total_requests": len(self.ledger),
            "executed_api_calls": self._total_requests,
            "cumulative_requests": self._prior_requests + self._total_requests,
            "prior_requests_preserved": self._prior_requests,
            "additional_requests_granted": self._additional_requests_granted,
            "effective_max_requests": eff_max,
            "prompt_token_count": session_prompt,
            "candidates_token_count": session_cand,
            "thinking_token_count": session_think,
            "cached_token_count": session_cached,
            "total_token_count": session_total,
            "cumulative_token_count": self._prior_tokens + session_total,
            "total_duration_ms": sum(int(e.get("duration_ms", 0) or 0) for e in self.ledger),
            "rate_limit_errors": self._rate_limit_errors,
            "max_requests_per_workflow": eff_max,
            "max_tokens_per_workflow": self.settings.gemini_max_tokens_per_workflow,
            "returned_model_versions": sorted(
                {str(e["returned_model_version"]) for e in self.ledger if e.get("returned_model_version")}
            ),
        }

    def update_last_validation_status(self, request_id: str, validation_result: str) -> None:
        for entry in reversed(self.ledger):
            if entry.get("request_id") == request_id:
                entry["validation_result"] = validation_result
                break

    def generate_content(
        self,
        *,
        prompt_text: str,
        workflow_id: str = "",
        scenario: str = "",
        sap_release: str = "2023",
        object_name: str = "",
        object_type: str = "",
        generation_stage: str = "CODE_GENERATION",
        correction_attempt: int = 0,
        temperature: float = 0.0,
        max_output_tokens: Optional[int] = None,
        response_mime_type: Optional[str] = "application/json",
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> tuple[Any, dict[str, Any]]:
        """Execute a quota-checked, bounded-retry Gemini generate_content call and log telemetry."""
        max_reqs = int(getattr(self.settings, "gemini_max_requests_per_workflow", 30) or 30)
        eff_max_calls = self._additional_requests_granted if self._additional_requests_granted > 0 else max_reqs
        max_toks = int(getattr(self.settings, "gemini_max_tokens_per_workflow", 250000) or 250000)
        if self._total_requests >= eff_max_calls:
            raise GeminiQuotaExceededError(
                f"WORKFLOW_REQUEST_BUDGET_EXHAUSTED: Internal workflow request budget reached "
                f"({self._prior_requests + self._total_requests}/{self._prior_requests + eff_max_calls if self._additional_requests_granted else eff_max_calls}). "
                f"Provider quota was NOT necessarily exhausted. Checkpoint saved."
            )
        if (self._prior_tokens + self._total_tokens) >= max_toks:
            raise GeminiQuotaExceededError(
                f"WORKFLOW_TOKEN_BUDGET_EXHAUSTED: Workflow Gemini token budget reached ({self._prior_tokens + self._total_tokens}/{max_toks}). Checkpoint saved."
            )

        genai, types = ensure_gemini_sdk()
        model_name = (self.settings.gemini_model or "").strip() or "gemini-3.8-flash"
        timeout_sec = int(
            getattr(self.settings, "gemini_request_timeout_seconds", None)
            or getattr(self.settings, "gemini_timeout_seconds", 120)
            or 120
        )
        timeout_ms = max(5000, timeout_sec * 1000)
        cap_out = int(getattr(self.settings, "gemini_max_output_tokens", 8192) or 8192)
        effective_out = min(max_output_tokens or cap_out, cap_out)
        max_retries = int(getattr(self.settings, "gemini_retry_max_attempts", 3) or 0)

        req_id = f"gem-{uuid.uuid4().hex[:12]}"
        client = genai.Client(api_key=self.settings.gemini_api_key)
        cfg_kwargs: dict[str, Any] = {
            "temperature": temperature,
            "max_output_tokens": effective_out,
            "http_options": types.HttpOptions(timeout=timeout_ms),
        }
        thinking_budget = getattr(self.settings, "gemini_thinking_budget", 2048)
        if thinking_budget is not None and hasattr(types, "ThinkingConfig"):
            try:
                cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=int(thinking_budget))
            except Exception:
                pass
        if response_mime_type:
            cfg_kwargs["response_mime_type"] = response_mime_type
        cfg = types.GenerateContentConfig(**cfg_kwargs)

        last_exc: Optional[Exception] = None
        secret_hints = (self.settings.gemini_api_key, self.settings.sap_password)
        candidates = (
            self.settings.gemini_model_candidates()
            if hasattr(self.settings, "gemini_model_candidates")
            else [model_name]
        )
        if not hasattr(self, "_model_cooldowns"):
            self._model_cooldowns: dict[str, float] = {}
        model_switch_history: list[dict[str, str]] = []

        with self._sem:
            for cand_model in candidates:
                if self._model_cooldowns.get(cand_model, 0.0) > time.monotonic():
                    model_switch_history.append({"model": cand_model, "reason": "COOLDOWN_ACTIVE"})
                    continue
                for retry_idx in range(max_retries + 1):
                    t0 = time.monotonic()
                    try:
                        self._total_requests += 1
                        resp = client.models.generate_content(
                            model=cand_model,
                            contents=prompt_text,
                            config=cfg,
                        )
                        dur_ms = int((time.monotonic() - t0) * 1000)
                        usage = extract_usage_metadata(resp)
                        self._total_tokens += int(usage["total_token_count"] or 0)
                        raw_text = sanitize_text((getattr(resp, "text", None) or "").strip(), secret_hints=secret_hints)
                        rec = {
                            "request_id": req_id,
                            "workflow_id": workflow_id,
                            "scenario": scenario,
                            "sap_release": sap_release,
                            "object_name": object_name,
                            "object_type": object_type,
                            "generation_stage": generation_stage,
                            "requested_model": cand_model,
                            "model_switch_history": model_switch_history,
                            **usage,
                            "duration_ms": dur_ms,
                            "validation_result": "PENDING",
                            "correction_attempt": correction_attempt,
                            "retry_count": retry_idx,
                            "api_error_status": None,
                            "sanitized_prompt": sanitize_text(prompt_text, secret_hints=secret_hints),
                            "sanitized_response": raw_text,
                        }
                        self.ledger.append(rec)
                        return resp, rec
                    except Exception as exc:
                        dur_ms = int((time.monotonic() - t0) * 1000)
                        last_exc = exc
                        msg_low = str(exc).lower()
                        is_auth_err = any(k in msg_low for k in ("401", "403", "api_key_invalid", "permission_denied", "invalid_argument"))
                        if is_auth_err:
                            raise
                        retryable, reason = _is_retryable_rate_or_transient(exc)
                        if "429" in msg_low or "resource_exhausted" in msg_low or "rate limit" in msg_low:
                            self._rate_limit_errors += 1
                        if retryable and retry_idx < max_retries:
                            sleep_fn(_extract_retry_after_seconds(exc, retry_idx))
                            continue
                        is_fallback = retryable or any(
                            k in msg_low for k in ("429", "resource_exhausted", "quota", "rate limit", "503", "unavailable", "overloaded", "404", "not_found", "not found")
                        )
                        if is_fallback:
                            self._model_cooldowns[cand_model] = time.monotonic() + 60.0
                            model_switch_history.append({"model": cand_model, "reason": reason})
                            logger.warning(
                                "Gemini fallback: workflow_id=%s stage=%s model=%s attempt=%d duration_ms=%d timeout_ms=%d reason=%s",
                                workflow_id,
                                generation_stage,
                                cand_model,
                                retry_idx + 1,
                                dur_ms,
                                timeout_ms,
                                reason,
                            )
                            break
                        break
        raise last_exc or RuntimeError("Gemini call failed without exception details.")
