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


def test_gemini_model_priority_and_fallback_candidates() -> None:
    s = Settings(
        gemini_model="gemini-3.5-flash",
        gemini_fallback_models="gemini-3.6-flash, gemini-3.8-flash, gemini-3.5-flash",
    )
    assert s.gemini_model_candidates() == [
        "gemini-3.5-flash",
        "gemini-3.6-flash",
        "gemini-3.8-flash",
    ]


def test_gemini_timeout_switches_to_fallback_model(monkeypatch) -> None:
    from app.connectors.gemini_client import QuotaAwareGeminiClient

    calls: list[str] = []

    class _FakeModels:
        def generate_content(self, *, model, contents, config):
            calls.append(model)
            if model == "gemini-3.5-flash":
                raise TimeoutError("GEMINI_REQUEST_TIMEOUT (ServerError): Gemini API request timed out.")
            return SimpleNamespace(text='{"ok": true}', usage_metadata=None)

    class _FakeGenAI:
        class Client:
            def __init__(self, api_key):
                self.models = _FakeModels()

    class _FakeTypes:
        class HttpOptions:
            def __init__(self, timeout):
                self.timeout = timeout

        class GenerateContentConfig:
            def __init__(self, **kw):
                pass

    monkeypatch.setattr("app.connectors.gemini_client.ensure_gemini_sdk", lambda: (_FakeGenAI, _FakeTypes))
    s = Settings(
        gemini_api_key="test-key",
        gemini_model="gemini-3.5-flash",
        gemini_fallback_models="gemini-3.6-flash,gemini-3.8-flash",
        gemini_retry_max_attempts=0,
    )
    client = QuotaAwareGeminiClient(s)
    resp, rec = client.generate_content(prompt_text="hello", workflow_id="wf-test", sleep_fn=lambda _: None)
    assert calls == ["gemini-3.5-flash", "gemini-3.6-flash"]
    assert rec["requested_model"] == "gemini-3.6-flash"
    assert rec["model_switch_history"][0]["model"] == "gemini-3.5-flash"


def test_validate_and_parse_ddl_rejects_fabricated_empty_string_placeholder() -> None:
    obj = PlannedObjectSpec(
        object_name="ZI_SALES_DISTRIBUTION_CUBE",
        cds_layer="CUBE",
        object_type="DDLS",
        entity_type="VIEW_ENTITY",
        source_objects=["ZI_SALES_COMP"],
    )
    bad_ddl = (
        "@VDM.viewType: #COMPOSITE\n"
        "@Analytics.dataCategory: #CUBE\n"
        "define view entity ZI_SALES_DISTRIBUTION_CUBE as select from ZI_SALES_COMP {\n"
        "  key BillingDocument,\n"
        "  cast('' as abap.char( 80 )) as CustomerName\n"
        "}"
    )
    ok, issues, _ = LLMCodeGenerator._validate_and_parse_ddl(obj, bad_ddl, {"ZI_SALES_COMP"})
    assert ok is False
    assert any("REQUIRED_BUSINESS_FIELD_LINEAGE_MISSING" in iss and "CustomerName" in iss for iss in issues)


def test_composite_missing_planned_output_triggers_upstream_correction_before_cube(monkeypatch) -> None:
    from app.models.planning import MultiLayerArchitecturePlan, PlannedDimension

    comp = PlannedObjectSpec(
        object_name="ZI_SALES_COMP",
        cds_layer="COMPOSITE",
        object_type="DDLS",
        entity_type="VIEW_ENTITY",
        source_objects=["VBRP"],
        keys=[PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
        dimensions=[PlannedDimension(source_field="NAME1", target_alias="CustomerName", data_type="CHAR")],
    )
    cube = PlannedObjectSpec(
        object_name="ZI_SALES_COMP_CUBE",
        cds_layer="CUBE",
        object_type="DDLS",
        entity_type="VIEW_ENTITY",
        source_objects=["ZI_SALES_COMP"],
        keys=[PlannedDimension(source_field="BillingDocument", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
        dimensions=[PlannedDimension(source_field="CustomerName", target_alias="CustomerName", data_type="CHAR")],
        dependencies=["ZI_SALES_COMP"],
    )
    plan = MultiLayerArchitecturePlan(
        plan_id="plan-upstream-gate",
        approved=True,
        selected_release="2023",
        topological_order=["ZI_SALES_COMP", "ZI_SALES_COMP_CUBE"],
        objects=[comp, cube],
    )
    calls: list[tuple[str, str]] = []

    class _FakeClient:
        def update_last_validation_status(self, req_id: str, status: str) -> None:
            return None

    gen = LLMCodeGenerator(
        settings=Settings(
            analysis_mode="LLM",
            allow_gemini_metadata=True,
            gemini_metadata_authorized=True,
            gemini_api_key="test-key",
            auto_correction_max_attempts=1,
        ),
        gemini_client=_FakeClient(),
    )
    monkeypatch.setattr(gen, "_can_use_gemini", lambda: (True, "OK"))

    def _fake_call(obj, gen_ctx, prompt_text, **kwargs):
        stage = kwargs.get("stage_label", "CODE_GENERATION")
        calls.append((obj.object_name, stage))
        if obj.object_name == "ZI_SALES_COMP" and stage == "CODE_GENERATION":
            ddl = "@VDM.viewType: #COMPOSITE\n@AccessControl.authorizationCheck: #CHECK\n@EndUserText.label: 'Comp'\ndefine view entity ZI_SALES_COMP as select from VBRP { key vbeln as BillingDocument }"
        elif obj.object_name == "ZI_SALES_COMP":
            ddl = "@VDM.viewType: #COMPOSITE\n@AccessControl.authorizationCheck: #CHECK\n@EndUserText.label: 'Comp'\ndefine view entity ZI_SALES_COMP as select from VBRP { key vbeln as BillingDocument, 'Cust' as CustomerName }"
        else:
            ddl = "@VDM.viewType: #COMPOSITE\n@Analytics.dataCategory: #CUBE\n@AccessControl.authorizationCheck: #CHECK\n@EndUserText.label: 'Cube'\ndefine view entity ZI_SALES_COMP_CUBE as select from ZI_SALES_COMP { key BillingDocument, CustomerName }"
        return SimpleNamespace(
            object_name=obj.object_name,
            object_type=obj.object_type,
            cds_layer=obj.cds_layer,
            ddl_source=ddl,
            source_hash="h",
            source_objects=obj.source_objects,
            projected_fields=[],
            parameters=[],
            formulas=[],
            annotations_used=[],
            template_ids_used=[],
            knowledge_rule_ids_used=[],
            dependencies=obj.dependencies,
            generation_decisions=[],
            warnings=[],
            unresolved_issues=[],
            generation_engine="GEMINI:test",
            parsed_metadata={},
            generation_context={},
            prompt_preview="",
            full_prompt="",
            sanitized_response="",
            returned_model_version="test",
            token_usage={"request_id": "r1"},
            sap_verified=False,
        )

    monkeypatch.setattr(gen, "_call_gemini_for_object", _fake_call)
    from app.models.planning import GeneratedObjectArtifact
    monkeypatch.setattr(gen, "_call_gemini_for_object", lambda *a, **kw: GeneratedObjectArtifact.model_validate(_fake_call(*a, **kw).__dict__))

    arts = gen.generate_all(
        arch_plan=plan,
        approved_requirement={"business_requirement": "Sales", "domain": "Sales"},
        verified_tables=[{"table_name": "VBRP", "fields": [{"field_name": "VBELN", "abap_data_type": "CHAR", "is_key": True}]}],
        approved_mappings=[],
        relationships=[],
        release_context={"selected_release": "2023"},
        require_llm=True,
    )
    assert calls == [
        ("ZI_SALES_COMP", "CODE_GENERATION"),
        ("ZI_SALES_COMP", "ERROR_CORRECTION"),
        ("ZI_SALES_COMP_CUBE", "CODE_GENERATION"),
    ]
    assert len(arts) == 2
