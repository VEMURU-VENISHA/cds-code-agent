"""Tests for release- and layer-aware CDS annotation selection."""

from app.knowledge.unified_loader import UnifiedKnowledgeLoader


def test_select_annotations_for_cube_vs_consumption_and_syntax_separation() -> None:
    loader = UnifiedKnowledgeLoader()

    cube_sel = loader.select_annotations_for_context(
        release="2023",
        layer="CUBE",
        syntax_type="VIEW_ENTITY",
        has_currency=True,
        has_quantity=True,
    )
    assert "@Analytics.dataCategory: #CUBE" in cube_sel["mandatory"]
    assert "@Semantics.amount.currencyCode" in cube_sel["conditional"]
    assert "@Semantics.quantity.unitOfMeasure" in cube_sel["conditional"]
    assert "@AbapCatalog.sqlViewName" in cube_sel["forbidden"]
    assert "@AnalyticsDetails.query.axis" in cube_sel["forbidden"]

    cons_sel = loader.select_annotations_for_context(
        release="2025",
        layer="CONSUMPTION",
        syntax_type="TRANSIENT_ANALYTICAL_QUERY",
        has_formula=True,
    )
    assert "@VDM.viewType: #CONSUMPTION" in cons_sel["mandatory"]
    assert "@Analytics.query: true" not in cons_sel["mandatory"]
    assert "@AnalyticsDetails.query.axis" in cons_sel["mandatory"]
    assert "@AnalyticsDetails.query.formula" in cons_sel["conditional"]
    assert "@AbapCatalog.sqlViewName" in cons_sel["forbidden"]
    assert isinstance(cons_sel["annotation_records"], list)


def test_annotation_selection_integrates_with_object_contracts_and_prompt() -> None:
    loader = UnifiedKnowledgeLoader()
    cube_sel = loader.select_annotations_for_context(
        release="2023",
        layer="CUBE",
        syntax_type="VIEW_ENTITY",
        has_currency=True,
        has_quantity=True,
        has_text_assoc=True,
    )
    assert "@VDM.viewType: #COMPOSITE" in cube_sel["mandatory"]
    assert "@Analytics.dataCategory: #CUBE" in cube_sel["mandatory"]
    assert "@ObjectModel.text.association" in cube_sel["conditional"]
    assert cube_sel["registry_records_count"] > 0


def test_selected_annotations_reach_gemini_prompt_builder() -> None:
    from app.generators.prompt_builders import build_cds_correction_prompt

    loader = UnifiedKnowledgeLoader()
    for rel in ("2023", "2025"):
        for layer, syn in (
            ("BASIC", "VIEW_ENTITY"),
            ("TEXT", "VIEW_ENTITY"),
            ("DIMENSION", "VIEW_ENTITY"),
            ("COMPOSITE", "VIEW_ENTITY"),
            ("CUBE", "VIEW_ENTITY"),
            ("CONSUMPTION", "TRANSIENT_ANALYTICAL_QUERY"),
        ):
            ann_ctx = loader.select_annotations_for_context(
                release=rel,
                layer=layer,
                syntax_type=syn,
                has_currency=(layer in ("CUBE", "COMPOSITE", "CONSUMPTION")),
                has_quantity=(layer in ("CUBE", "COMPOSITE", "CONSUMPTION")),
            )
            gen_ctx = {
                "object_spec": {"object_name": f"Z_{layer}_{rel}", "cds_layer": layer, "entity_type": syn},
                "selected_release": rel,
                "object_contract": {"selected_annotations": ann_ctx},
                "mandatory_rules": [],
                "known_errors": [],
                "approved_relationships": [],
            }
            prompt = build_cds_correction_prompt(
                gen_ctx=gen_ctx,
                previous_ddl="define view entity Z_TEST as select from vbrp { key vbeln }",
                validation_errors=["Missing mandatory annotation"],
            )
            assert "@EndUserText.label" in prompt
            assert "@AbapCatalog.sqlViewName" in prompt


def test_generate_all_captures_initial_and_correction_gemini_requests(monkeypatch) -> None:
    """Offline integration test mocking Gemini to capture both initial and correction prompts."""
    from types import SimpleNamespace

    from app.config.settings import Settings
    from app.generators.llm_code_generator import LLMCodeGenerator
    from app.models.planning import (
        GeneratedObjectArtifact,
        MultiLayerArchitecturePlan,
        PlannedDimension,
        PlannedObjectSpec,
    )

    loader = UnifiedKnowledgeLoader()
    ann_ctx = loader.select_annotations_for_context(
        release="2023",
        layer="BASIC",
        syntax_type="VIEW_ENTITY",
        has_currency=True,
        has_quantity=True,
        has_text_assoc=False,
    )

    captured_prompts: list[tuple[str, str]] = []

    class _FakeGeminiClient:
        def update_last_validation_status(self, req_id: str, status: str) -> None:
            return None

    settings = Settings(
        analysis_mode="LLM",
        allow_gemini_metadata=True,
        gemini_metadata_authorized=True,
        gemini_api_key="offline-test-key",
        auto_correction_max_attempts=1,
    )
    gen = LLMCodeGenerator(settings=settings, gemini_client=_FakeGeminiClient())
    monkeypatch.setattr(gen, "_can_use_gemini", lambda: (True, "OK"))

    def _fake_call_gemini(obj, gen_ctx, prompt_text, **kwargs):
        stage_label = kwargs.get("stage_label", "CODE_GENERATION")
        captured_prompts.append((stage_label, prompt_text))
        if stage_label == "CODE_GENERATION":
            ddl = "define view entity Z_I_BILLING as select from VBRK { }"
        else:
            ddl = (
                "@AccessControl.authorizationCheck: #CHECK\n"
                "@VDM.viewType: #BASIC\n"
                "@EndUserText.label: 'Billing'\n"
                "define view entity Z_I_BILLING as select from VBRK {\n"
                "  key vbeln as BillingDocument\n"
                "}"
            )
        return GeneratedObjectArtifact(
            object_name=obj.object_name,
            object_type=obj.object_type,
            cds_layer=obj.cds_layer,
            ddl_source=ddl,
            source_hash="offline-test-hash",
            generation_engine="GEMINI_LLM",
            parsed_metadata={},
            sap_verified=False,
            token_usage={"request_id": "req-1"},
        )

    monkeypatch.setattr(gen, "_call_gemini_for_object", _fake_call_gemini)
    monkeypatch.setattr(
        gen,
        "_validate_with_20_stages",
        lambda cand, **kw: (len(captured_prompts) > 1, ["Missing fields"] if len(captured_prompts) == 1 else [], {"fields": ["BillingDocument"]}),
    )

    plan = MultiLayerArchitecturePlan(
        plan_id="plan-test-annotation-capture",
        approved=True,
        selected_release="2023",
        business_requirement="Billing report",
        topological_order=["Z_I_BILLING"],
        objects=[
            PlannedObjectSpec(
                object_name="Z_I_BILLING",
                cds_layer="BASIC",
                object_type="DDLS",
                entity_type="VIEW_ENTITY",
                source_objects=["VBRK"],
                keys=[PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
                dimensions=[PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
                measures=[],
                dependencies=[],
            )
        ],
    )

    artifacts = gen.generate_all(
        arch_plan=plan,
        approved_requirement={"business_requirement": "Billing report", "domain": "Sales"},
        verified_tables=[{"table_name": "VBRK", "fields": [{"field_name": "VBELN", "abap_data_type": "CHAR", "is_key": True}]}],
        approved_mappings=[],
        relationships=[],
        release_context={"selected_release": "2023"},
        require_llm=True,
        object_contracts={"Z_I_BILLING": {"selected_annotations": ann_ctx}},
    )

    assert len(artifacts) == 1
    assert artifacts[0].object_name == "Z_I_BILLING"
    assert len(captured_prompts) == 2
    assert captured_prompts[0][0] == "CODE_GENERATION"
    assert captured_prompts[1][0] == "ERROR_CORRECTION"
    for _, prompt_txt in captured_prompts:
        assert "selected_annotations" in prompt_txt
        assert "annotation_records" in prompt_txt
        assert "@VDM.viewType" in prompt_txt
    assert "SECTION F — SELECTED RELEASE-SPECIFIC TEMPLATES" in captured_prompts[0][1]
    assert "SECTION F — SELECTED RELEASE-SPECIFIC TEMPLATES\n[]" not in captured_prompts[0][1]
    assert '"syntax": null' not in captured_prompts[0][1]


def test_annotation_records_have_non_null_syntax_and_release() -> None:
    loader = UnifiedKnowledgeLoader()
    failures: list[str] = []
    for rel in ("2023", "2025"):
        for layer in ("BASIC", "TEXT", "DIMENSION", "COMPOSITE", "CUBE", "CONSUMPTION"):
            ann_ctx = loader.select_annotations_for_context(
                release=rel,
                layer=layer,
                syntax_type="TRANSIENT_ANALYTICAL_QUERY" if layer == "CONSUMPTION" else "VIEW_ENTITY",
                has_currency=True,
                has_quantity=False,
            )
            if not ann_ctx["annotation_records"]:
                failures.append(f"Empty annotation_records for {layer} {rel}")
                continue
            for rec in ann_ctx["annotation_records"]:
                if not rec.get("syntax"):
                    failures.append(f"Null syntax in {layer} {rel}: {rec.get('annotation_name')}")
                if rec.get("release") != rel:
                    failures.append(f"Wrong release in {layer} {rel}: {rec.get('release')}")
    assert not failures, "Annotation coverage failures:\n" + "\n".join(failures)


def test_cube_annotation_syntax_does_not_emit_vdm_basic() -> None:
    loader = UnifiedKnowledgeLoader()
    cube_ctx = loader.select_annotations_for_context(
        release="2023",
        layer="CUBE",
        syntax_type="VIEW_ENTITY",
        has_currency=True,
        has_quantity=True,
    )
    syntaxes = {r["annotation_name"]: r["syntax"] for r in cube_ctx["annotation_records"]}
    assert syntaxes.get("@VDM.viewType") == "@VDM.viewType: #COMPOSITE"
    assert syntaxes.get("@Analytics.dataCategory") == "@Analytics.dataCategory: #CUBE"


def test_final_serialized_cube_prompt_sections_are_valid_json() -> None:
    import json
    import re
    from app.generators.context_builder import GenerationContextBuilder
    from app.generators.prompt_builders import build_cds_generation_prompt
    from app.models.planning import (
        MultiLayerArchitecturePlan,
        PlannedDimension,
        PlannedMeasure,
        PlannedObjectSpec,
    )

    loader = UnifiedKnowledgeLoader()
    ann_ctx = loader.select_annotations_for_context(
        release="2023",
        layer="CUBE",
        syntax_type="VIEW_ENTITY",
        has_currency=True,
        has_quantity=True,
    )
    obj = PlannedObjectSpec(
        object_name="Z_I_BillingCube",
        cds_layer="CUBE",
        object_type="DDLS",
        entity_type="VIEW_ENTITY",
        source_objects=["VBRP"],
        keys=[PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
        dimensions=[PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
        measures=[PlannedMeasure(source_field="NETWR", target_alias="NetAmount", data_type="CURR", currency_reference="WAERK")],
        dependencies=[],
    )
    plan = MultiLayerArchitecturePlan(
        plan_id="plan-json-verify",
        approved=True,
        selected_release="2023",
        business_requirement="Billing performance",
        topological_order=["Z_I_BillingCube"],
        objects=[obj],
    )
    gen_ctx = GenerationContextBuilder().build_for_object(
        obj=obj,
        arch_plan=plan,
        approved_requirement={"business_requirement": "Billing performance", "domain": "Sales"},
        verified_tables=[],
        approved_mappings=[],
        relationships=[],
        dependency_metadata={},
        release_context={"selected_release": "2023"},
        object_contract={"selected_annotations": ann_ctx},
    )
    def _extract_section_json(text: str, letter: str) -> object:
        m = re.search(
            rf"=== SECTION {letter} — [^\r\n]+===\r?\n(.*?)(?:\r?\n\r?\n=== SECTION |\Z)",
            text,
            re.S,
        )
        assert m is not None, f"Section {letter} not found in prompt"
        return json.loads(m.group(1))

    for budget in (24000, 100):
        prompt = build_cds_generation_prompt(gen_ctx, soft_char_budget=budget)

        templates_json = _extract_section_json(prompt, "F")
        assert len(templates_json) >= 1
        assert templates_json[0].get("template_id")

        sec_j_json = _extract_section_json(prompt, "J")
        assert len(sec_j_json.get("filtered_functions") or []) >= 1
        fn0 = sec_j_json["filtered_functions"][0]
        assert fn0.get("function") is not None
        assert fn0.get("syntax") is not None
        assert fn0.get("return_type") is not None
        sup_names = {str(f.get("function") or "").upper() for f in (sec_j_json.get("filtered_functions") or [])}
        unsup_names = {str(f.get("function") or "").upper() for f in (sec_j_json.get("unsupported_functions") or [])}
        assert "NDIV0" not in sup_names
        assert not (sup_names & unsup_names), f"Overlapping functions: {sup_names & unsup_names}"
        if sec_j_json.get("casting_rules"):
            c0 = sec_j_json["casting_rules"][0]
            assert c0.get("src") is not None
            assert c0.get("tgt") is not None

        sec_k_json = _extract_section_json(prompt, "K")
        for sr in sec_k_json.get("semantic_rules") or []:
            assert isinstance(sr, dict)
            assert len(sr.keys()) > 2, f"Semantic rule stripped to only IDs: {sr}"


def test_template_spec_inputs_and_exception_aggregation_selection() -> None:
    from app.knowledge.template_registry import TemplateRegistry, TemplateSelector

    reg = TemplateRegistry()
    basic = reg.get("BASIC_TRANSACTIONAL")
    assert basic is not None
    assert basic.required_inputs, "TemplateSpec.required_inputs must not be silently discarded"

    sel = TemplateSelector(reg)
    chosen = sel.select_for_object(cds_layer="CONSUMPTION", release="2023", has_distinct_count=True)
    chosen_ids = {t.template_id for t in chosen}
    assert "CONSUMPTION_EXCEPTION_AGGREGATION" in chosen_ids


def test_cross_table_currency_reference_ekpo_ekko_deferred_to_composite() -> None:
    from app.generators.context_builder import GenerationContextBuilder
    from app.models.planning import (
        MultiLayerArchitecturePlan,
        PlannedDimension,
        PlannedMeasure,
        PlannedObjectSpec,
    )

    obj = PlannedObjectSpec(
        object_name="ZI_EKPO_B",
        cds_layer="BASIC",
        object_type="DDLS",
        entity_type="VIEW_ENTITY",
        source_objects=["EKPO"],
        keys=[PlannedDimension(source_field="EBELN", target_alias="PurchaseOrder", data_type="CHAR", is_key=True)],
        dimensions=[PlannedDimension(source_field="EBELN", target_alias="PurchaseOrder", data_type="CHAR", is_key=True)],
        measures=[PlannedMeasure(source_field="NETWR", target_alias="NetOrderValue", data_type="CURR", currency_reference="WAERS")],
    )
    plan = MultiLayerArchitecturePlan(
        plan_id="plan-ekpo-cross",
        approved=True,
        selected_release="2023",
        business_requirement="Procurement overview",
        topological_order=["ZI_EKPO_B"],
        objects=[obj],
    )
    verified_tables = [
        {"table_name": "EKKO", "fields": [{"field_name": "EBELN", "abap_data_type": "CHAR", "is_key": True}, {"field_name": "WAERS", "abap_data_type": "CUKY"}]},
        {"table_name": "EKPO", "fields": [{"field_name": "EBELN", "abap_data_type": "CHAR", "is_key": True}, {"field_name": "NETWR", "abap_data_type": "CURR", "currency_ref_table": "EKKO", "currency_ref_field": "WAERS"}]},
    ]
    ctx = GenerationContextBuilder().build_for_object(
        obj=obj,
        arch_plan=plan,
        approved_requirement={"business_requirement": "Procurement overview", "domain": "Procurement"},
        verified_tables=verified_tables,
        approved_mappings=[],
        relationships=[],
        dependency_metadata={},
        release_context={"selected_release": "2023"},
    )
    assert len(ctx["currency_references"]) == 1
    cb = ctx["currency_references"][0]
    assert cb["cross_table_reference"] is True
    assert cb["reference_source_table"] == "EKKO"
    assert cb["resolution_layer"] == "COMPOSITE"


def test_architecture_planner_resolves_ekpo_ekko_and_rseg_rbkp_cross_table_currency() -> None:
    from app.models.planning import (
        MultiLayerArchitecturePlan,
        PlannedDimension,
        PlannedMeasure,
        PlannedObjectSpec,
    )
    from app.planning.architecture_planner import ArchitecturePlanner

    tables = [
        {"table_name": "EKKO", "fields": [{"field_name": "EBELN", "abap_data_type": "CHAR", "is_key": True}, {"field_name": "WAERS", "abap_data_type": "CUKY"}]},
        {"table_name": "EKPO", "fields": [{"field_name": "EBELN", "abap_data_type": "CHAR", "is_key": True}, {"field_name": "NETWR", "abap_data_type": "CURR"}]},
        {"table_name": "RBKP", "fields": [{"field_name": "BELNR", "abap_data_type": "CHAR", "is_key": True}, {"field_name": "GJAHR", "abap_data_type": "NUMC", "is_key": True}, {"field_name": "WAERS", "abap_data_type": "CUKY"}]},
        {"table_name": "RSEG", "fields": [{"field_name": "BELNR", "abap_data_type": "CHAR", "is_key": True}, {"field_name": "GJAHR", "abap_data_type": "NUMC", "is_key": True}, {"field_name": "WRBTR", "abap_data_type": "CURR"}]},
    ]
    relationships = [
        {"source_table": "EKPO", "target_table": "EKKO", "source_fields": ["EBELN"], "target_fields": ["EBELN"]},
        {"source_table": "RSEG", "target_table": "RBKP", "source_fields": ["BELNR", "GJAHR"], "target_fields": ["BELNR", "GJAHR"]},
    ]
    plan = MultiLayerArchitecturePlan(
        plan_id="plan-proc-cross",
        selected_release="2023",
        objects=[
            PlannedObjectSpec(
                object_name="ZI_EKPO_B",
                cds_layer="BASIC",
                object_type="DDLS",
                entity_type="VIEW_ENTITY",
                source_objects=["EKPO"],
                keys=[PlannedDimension(source_field="EBELN", target_alias="PurchaseOrder", data_type="CHAR", is_key=True)],
                measures=[PlannedMeasure(source_field="NETWR", target_alias="NetOrderValue", data_type="CURR", currency_reference="WAERS")],
            ),
            PlannedObjectSpec(
                object_name="ZI_RSEG_B",
                cds_layer="BASIC",
                object_type="DDLS",
                entity_type="VIEW_ENTITY",
                source_objects=["RSEG"],
                keys=[PlannedDimension(source_field="BELNR", target_alias="InvoiceDocument", data_type="CHAR", is_key=True)],
                measures=[PlannedMeasure(source_field="WRBTR", target_alias="TotalSpendAmount", data_type="CURR", currency_reference="WAERS")],
            ),
        ],
    )
    resolved = ArchitecturePlanner.resolve_cross_table_semantic_dependencies(plan, tables, relationships)
    assert not resolved.blocking_reasons
    ekpo_obj = resolved.objects[0]
    rseg_obj = resolved.objects[1]
    assert "EKKO" in ekpo_obj.source_objects
    assert any(j.target_entity == "EKKO" for j in ekpo_obj.joins)
    assert any(d.target_alias == "WAERS" for d in ekpo_obj.currency_references)
    assert "RBKP" in rseg_obj.source_objects
    assert any(j.target_entity == "RBKP" for j in rseg_obj.joins)
    assert any(d.target_alias == "WAERS" for d in rseg_obj.currency_references)


def test_backward_dependency_propagation_ensures_upstream_composite_exposes_cube_dimension() -> None:
    from app.models.planning import MultiLayerArchitecturePlan, PlannedDimension, PlannedObjectSpec
    from app.planning.architecture_planner import ArchitecturePlanner

    comp = PlannedObjectSpec(
        object_name="ZI_SALES_COMP",
        cds_layer="COMPOSITE",
        object_type="DDLS",
        entity_type="VIEW_ENTITY",
        source_objects=["ZI_VBRP_B"],
        keys=[PlannedDimension(source_field="BillingDocument", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
        dimensions=[],
    )
    cube = PlannedObjectSpec(
        object_name="ZI_SALES_COMP_CUBE",
        cds_layer="CUBE",
        object_type="DDLS",
        entity_type="VIEW_ENTITY",
        source_objects=["ZI_SALES_COMP"],
        keys=[PlannedDimension(source_field="BillingDocument", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
        dimensions=[PlannedDimension(source_field="CustomerName", target_alias="CustomerName", data_type="CHAR")],
    )
    plan = MultiLayerArchitecturePlan(
        plan_id="plan-prop",
        selected_release="2023",
        topological_order=["ZI_SALES_COMP", "ZI_SALES_COMP_CUBE"],
        objects=[comp, cube],
    )
    ArchitecturePlanner.propagate_downstream_field_requirements(plan)
    assert any(d.target_alias == "CustomerName" for d in comp.dimensions)


def test_context_builder_raises_when_template_missing() -> None:
    import pytest
    from app.generators.context_builder import GenerationContextBuilder
    from app.models.planning import MultiLayerArchitecturePlan, PlannedDimension, PlannedObjectSpec

    builder = GenerationContextBuilder()
    obj = PlannedObjectSpec(
        object_name="Z_I_MISSING",
        cds_layer="BASIC",
        object_type="DDLS",
        entity_type="VIEW_ENTITY",
        source_objects=["VBRK"],
        keys=[PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
        dimensions=[PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True)],
        measures=[],
        dependencies=[],
        template_candidates=["NON_EXISTENT_TEMPLATE_ID"],
    )
    plan = MultiLayerArchitecturePlan(
        plan_id="plan-missing-tmpl",
        approved=True,
        selected_release="2023",
        business_requirement="Test",
        topological_order=["Z_I_MISSING"],
        objects=[obj],
    )
    with pytest.raises(ValueError, match="No template resolved"):
        builder.build_for_object(
            obj=obj,
            arch_plan=plan,
            approved_requirement={"business_requirement": "Test", "domain": "Sales"},
            verified_tables=[],
            approved_mappings=[],
            relationships=[],
            dependency_metadata={},
            release_context={"selected_release": "2023"},
        )
