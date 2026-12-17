# Validation Engine

- **Pre-Generation / DDL Parse (`LLMCodeGenerator._validate_and_parse_ddl` in `backend/app/generators/llm_code_generator.py`):**
  - Rejects `{{ }}` placeholders, `1 as <Alias>` unannotated stubs, `@Datasphere`, and fabricated empty-string casts (`REQUIRED_BUSINESS_FIELD_LINEAGE_MISSING`).
- **20-Stage Deterministic Validator (`MultiStageValidator.validate_artifact_20_stages` in `backend/app/validators/multi_stage_validator.py`):**
  - Stages 1–20 covering context, syntax, object type, release compatibility, annotations, source/fields, keys/grain, joins/associations, parameters, functions, expressions, CAST, currency/quantity, aggregation, formulas, authorization, dependencies, cross-layer, requirement coverage, and analytical query design.
- **Upstream Output Gate (`LLMCodeGenerator._validate_with_20_stages`):**
  - Enforces `[CONTRACT_MISSING_OUTPUT]` when any planned `target_alias` is omitted from `actual_schema.fields` before downstream generation begins.
- **Static & Contract Lineage (`backend/app/validators/`):**
  - `StaticDDLValidator`, `validate_contract_and_lineage`.
