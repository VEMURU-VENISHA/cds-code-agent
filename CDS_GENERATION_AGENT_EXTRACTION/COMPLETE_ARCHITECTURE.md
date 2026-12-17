# Complete Repository Architecture

## 1. Backend Architecture (`backend/app/`)
- **Orchestration (`backend/app/workflow/orchestrator.py`):**
  - `WorkflowOrchestrator._execute_31_stage()` executes the 18-stage `TABLE_31_STAGE` pipeline:
    1. `input_received`
    2. `release_verification`
    3. `requirement_analysis` (`RequirementAnalyzer.analyze()`)
    4. `table_metadata_extraction` (`BatchTableMetadataExtractor.extract_batch()`)
    5. `table_selection` (`RequirementAnalyzer.select_tables_and_fields_with_gemini()` + `GapAnalyzer.verify_selected_fields_against_index()`)
    6. `field_mapping` / `gap_analysis`
    7. `relationship_discovery` (`RelationshipGraphResult.edges`)
    8. `parameter_planning` (`ParameterDependencyPlanner`)
    9. `architecture_planning` (`ArchitecturePlanner.resolve_cross_table_semantic_dependencies()`, `ArchitecturePlanner.propagate_downstream_field_requirements()`, `ContractBuilder.build_contracts()`)
    10. `waiting_for_requirement_approval`
    11. `template_selection` (`TemplateSelector.select_for_object()`)
    12. `llm_generation` (`LLMCodeGenerator.generate_all()`, `GenerationContextBuilder.build_for_object()`, `build_cds_generation_prompt()`, `build_cds_correction_prompt()`)
    13. `final_code_review`
    14. `cross_layer_validation` (`MultiStageValidator.validate_artifact_20_stages()`)
    15. `waiting_for_deployment_approval`
    16. `sap_activation` (`ActivationManager.create_and_activate()`, `ApprovalManager`)
    17. `functional_validation`
    18. `completed`
- **LLM Client (`backend/app/connectors/gemini_client.py`):**
  - `QuotaAwareGeminiClient` with model priority (`gemini-3.5-flash` -> `gemini-3.6-flash` -> `gemini-3.8-flash`), bounded 429/503 retries, per-model cooldowns, and request/token budget tracking.
- **SAP ADT (`backend/app/connectors/adt_client.py`, `adt_connector.py`):**
  - `SAPADTClient` & `SAPADTConnector` with `SAP_LIVE_READ_ONLY` enforcement, discovery, DDIC table/element metadata, DDLS creation, locking, ETag retrieval (`get_ddls_source_etag`), upload, unlock, syntax check (`run_syntax_check`), activation, and active source verification.
- **Knowledge & Templates (`backend/app/knowledge/`):**
  - `UnifiedKnowledgeLoader`, `TemplateRegistry` (47 templates), `TemplateSelector`, `KnowledgeBaseService`, `CompatibilityEngine`, `FormulaRegistry`, `ParameterDependencyPlanner`.

## 2. Frontend Architecture (`frontend/src/`)
- `StudioShell.tsx` + `config/workflowStages.ts` (8 user-facing stages mapped to 18 backend stages, `Tools ▾` dropdown for Knowledge & Templates, Generation Context Inspector, Offline Test Lab, Connection Details).
- `App.tsx`, `GeneratedArtifactsViewer.tsx`, `PlanReviewScreen.tsx`, `KnowledgeExplorer.tsx`, `GenerationContextInspector.tsx`, `OfflineTestLab.tsx`.
