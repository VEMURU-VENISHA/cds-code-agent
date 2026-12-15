"""Regression tests for Gemini JSON response parsing in LLMCodeGenerator._call_gemini_for_object."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config.settings import Settings
from app.generators.llm_code_generator import LLMCodeGenerator
from app.models.planning import PlannedObjectSpec


def _make_gen(response_text: str, finish_reason: str = "STOP") -> LLMCodeGenerator:
    class _FakeClient:
        def generate_content(self, **kwargs):
            return SimpleNamespace(text=response_text), {
                "request_id": "req-test",
                "requested_model": "gemini-3.5-flash",
                "returned_model_version": "gemini-3.5-flash",
                "finish_reason": finish_reason,
            }

        def update_last_validation_status(self, req_id: str, status: str) -> None:
            return None

    return LLMCodeGenerator(settings=Settings(gemini_api_key="test-key"), gemini_client=_FakeClient())


def _make_obj() -> PlannedObjectSpec:
    return PlannedObjectSpec(
        object_name="ZI_VBRP_B",
        cds_layer="BASIC",
        object_type="DDLS",
        entity_type="VIEW_ENTITY",
        source_objects=["VBRP"],
    )


def test_call_gemini_handles_literal_newlines_and_tabs_in_json() -> None:
    raw = (
        '{\n'
        '  "object_name": "ZI_VBRP_B",\n'
        '  "ddl_source": "@VDM.viewType: #BASIC\n\tdefine view entity ZI_VBRP_B as select from VBRP { key vbeln }"\n'
        '}'
    )
    art = _make_gen(raw)._call_gemini_for_object(_make_obj(), {"selected_release": "2023"}, "prompt")
    assert art.object_name == "ZI_VBRP_B"
    assert "define view entity ZI_VBRP_B" in art.ddl_source


def test_call_gemini_handles_markdown_fences_and_quotes() -> None:
    raw = (
        '```json\n'
        '{"object_name": "ZI_VBRP_B", "ddl_source": "@EndUserText.label: \'Item\'\\ndefine view entity ZI_VBRP_B as select from VBRP { key vbeln }"}\n'
        '```'
    )
    art = _make_gen(raw)._call_gemini_for_object(_make_obj(), {"selected_release": "2023"}, "prompt")
    assert "@EndUserText.label: 'Item'" in art.ddl_source


def test_call_gemini_classifies_truncated_empty_and_mismatch() -> None:
    with pytest.raises(ValueError, match="GEMINI_RESPONSE_TRUNCATED"):
        _make_gen('{"object_name": "ZI_VBRP_B", "ddl_source": "define', finish_reason="MAX_TOKENS")._call_gemini_for_object(
            _make_obj(), {"selected_release": "2023"}, "prompt"
        )
    with pytest.raises(ValueError, match="GEMINI_RESPONSE_EMPTY"):
        _make_gen('{"object_name": "ZI_VBRP_B", "ddl_source": "   "}')._call_gemini_for_object(
            _make_obj(), {"selected_release": "2023"}, "prompt"
        )
    with pytest.raises(ValueError, match="GEMINI_OBJECT_NAME_MISMATCH"):
        _make_gen('{"object_name": "WRONG_NAME", "ddl_source": "define view entity WRONG_NAME as select from VBRP { key vbeln }"}')._call_gemini_for_object(
            _make_obj(), {"selected_release": "2023"}, "prompt"
        )
