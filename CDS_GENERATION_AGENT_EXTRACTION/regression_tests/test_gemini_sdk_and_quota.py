"""Offline regression tests for Gemini SDK dependency diagnostics, quota budget, 429 retries, and telemetry."""

from __future__ import annotations

import builtins
import sys
from types import SimpleNamespace

import pytest

from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.config.settings import Settings
from app.connectors.gemini_client import (
    GeminiQuotaExceededError,
    GeminiSDKMissingError,
    QuotaAwareGeminiClient,
    ensure_gemini_sdk,
    extract_usage_metadata,
    sanitize_text,
)
from app.extraction.ddl_parser import DDLParser
from app.generators.llm_code_generator import LLMCodeGenerator


def test_missing_gemini_sdk_gives_explicit_diagnostic(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "google" and "genai" in (fromlist or ()):
            raise ImportError("cannot import name 'genai' from 'google' (unknown location)")
        if name.startswith("google.genai"):
            raise ModuleNotFoundError("No module named 'google.genai'")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setitem(sys.modules, "google.genai", None)
    monkeypatch.setattr(builtins, "__import__", fake_import)

    with pytest.raises(GeminiSDKMissingError) as exc_info:
        ensure_gemini_sdk()
    assert "GEMINI_SDK_MISSING" in str(exc_info.value)
    assert "google-genai" in str(exc_info.value)

    cls_msg = RequirementAnalyzer._classify_gemini_failure(
        ImportError("cannot import name 'genai' from 'google' (unknown location)")
    )
    assert cls_msg.startswith("GEMINI_SDK_MISSING")

    settings = Settings(_env_file=None, analysis_mode="AUTO", gemini_api_key="test-key-123456", gemini_model="gemini-3.8-flash")
    view = DDLParser.parse("@VDM.viewType: #BASIC\ndefine view entity I_T as select from vbak { key SalesDocument }")
    req = RequirementAnalyzer(settings).analyze(view, "Analyze sales documents")
    assert req.analysis_engine == "DETERMINISTIC_FALLBACK"
    assert "GEMINI_SDK_MISSING" in (req.fallback_reason or "")

    gen = LLMCodeGenerator(settings)
    conn = gen.test_connection()
    assert conn["connected"] is False
    assert conn["status"] == "SDK_MISSING"
    assert "GEMINI_SDK_MISSING" in conn["message"]


def test_usage_metadata_extraction_and_secret_sanitization() -> None:
    fake_resp = SimpleNamespace(
        model_version="gemini-3.8-flash",
        text='{"ddl_source": "define view entity ZI_X as select from vbak { key vbeln }", "thought_signature": "opaque123"}',
        usage_metadata=SimpleNamespace(
            prompt_token_count=120,
            candidates_token_count=45,
            thoughts_token_count=15,
            cached_content_token_count=10,
            total_token_count=180,
        ),
        candidates=[SimpleNamespace(finish_reason="STOP")],
    )
    meta = extract_usage_metadata(fake_resp)
    assert meta["usage_metadata_present"] is True
    assert meta["returned_model_version"] == "gemini-3.8-flash"
    assert meta["prompt_token_count"] == 120
    assert meta["candidates_token_count"] == 45
    assert meta["thinking_token_count"] == 15
    assert meta["cached_token_count"] == 10
    assert meta["total_token_count"] == 180
    assert meta["finish_reason"] == "STOP"

    redacted = sanitize_text(
        'API key AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz and "thought_signature":"abcxyz"',
        secret_hints=("my-secret-sap-pwd",),
    )
    assert "AIzaSy" not in redacted
    assert "abcxyz" not in redacted


def test_quota_budget_and_bounded_429_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"count": 0}
    sleeps: list[float] = []

    class FakeModels:
        def generate_content(self, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("429 RESOURCE_EXHAUSTED retry after 2s")
            return SimpleNamespace(
                model_version="gemini-3.8-flash",
                text='{"status": "OK"}',
                usage_metadata=SimpleNamespace(
                    prompt_token_count=50,
                    candidates_token_count=20,
                    thoughts_token_count=5,
                    cached_content_token_count=0,
                    total_token_count=75,
                ),
                candidates=[SimpleNamespace(finish_reason="STOP")],
            )

    class FakeClient:
        def __init__(self, api_key: str = "") -> None:
            self.models = FakeModels()

    fake_genai = SimpleNamespace(Client=FakeClient)
    fake_types = SimpleNamespace(
        HttpOptions=lambda **kw: kw,
        GenerateContentConfig=lambda **kw: kw,
    )
    monkeypatch.setattr("app.connectors.gemini_client.ensure_gemini_sdk", lambda: (fake_genai, fake_types))

    settings = Settings(
        _env_file=None,
        gemini_api_key="AIzaSyDummyKeyForUnitTestOnly123456",
        gemini_model="gemini-3.8-flash",
        gemini_max_requests_per_workflow=3,
        gemini_max_tokens_per_workflow=1000,
        gemini_retry_max_attempts=2,
    )
    client = QuotaAwareGeminiClient(settings)
    resp, rec = client.generate_content(
        prompt_text="Test prompt",
        workflow_id="wf-1",
        scenario="SALES_2023",
        object_name="ZI_VBRP_B",
        object_type="BASIC_VIEW",
        sleep_fn=lambda s: sleeps.append(s),
    )
    assert resp.model_version == "gemini-3.8-flash"
    assert rec["total_token_count"] == 75
    assert sleeps == [2.0]
    summary = client.budget_summary()
    assert summary["executed_api_calls"] == 2
    assert summary["rate_limit_errors"] == 1

    # Third call exceeds max_requests_per_workflow (2 + 1 = 3 -> fourth raises!)
    client.generate_content(prompt_text="P2", sleep_fn=lambda s: None)
    with pytest.raises(GeminiQuotaExceededError):
        client.generate_content(prompt_text="P3", sleep_fn=lambda s: None)
