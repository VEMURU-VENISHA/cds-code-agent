# LLM Prompts & Gemini Integration

- **Client:** `backend/app/connectors/gemini_client.py` (`QuotaAwareGeminiClient`)
  - Model priority: `gemini-3.5-flash` -> `gemini-3.6-flash` -> `gemini-3.8-flash` (`Settings.gemini_model_candidates()`).
  - Handles HTTP 429 (bounded retry with `sleep_fn` + daily quota cooldown), HTTP 503/504/timeout (bounded retry + fallback), HTTP 404 (immediate fallback).
  - Auth/permission errors (`401`/`403`/`API_KEY_INVALID`) raise immediately.
- **Requirement & Table/Field Selection (`backend/app/analysis/requirement_analyzer.py`):**
  - `RequirementAnalyzer.analyze()`
  - `RequirementAnalyzer.select_tables_and_fields_with_gemini()`
- **Code Generation & Correction (`backend/app/generators/prompt_builders.py`, `llm_code_generator.py`):**
  - `build_cds_generation_prompt(gen_ctx, soft_char_budget=48000, hard_char_budget=120000)` (Sections A–O)
  - `build_cds_correction_prompt(gen_ctx, previous_ddl, validation_errors, attempt)` (Sections A, D, E, P, Q)
  - `LLMCodeGenerator._parse_gemini_json_response()` (handles markdown fences, `strict=False` for literal control chars, classifies `EMPTY`/`TRUNCATED`/`INVALID_JSON`/`OBJECT_NAME_MISMATCH`).
