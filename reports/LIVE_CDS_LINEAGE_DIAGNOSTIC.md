# Live CDS Lineage Diagnostic (`wf-588839ab4b`)

Status: `IMPLEMENTED_NOT_TESTED` (terminal execution is blocked in this environment).

## 1. Root Cause
1. **Missing Upstream Output Gate (Fixed in `backend/app/generators/llm_code_generator.py`):**
   - `LLMCodeGenerator._validate_with_20_stages()` previously did not compare `actual_schema.fields` against `obj.dimensions + obj.measures` (`target_alias`).
   - Consequently, `ZI_SALES_COMP` passed validation even when it omitted `CustomerName`, allowing `ZI_SALES_COMP_CUBE` generation to start and fail with `XLYR_UNKNOWN_UNQUALIFIED_FIELD`.
   - **Fix:** Added `[CONTRACT_MISSING_OUTPUT]` validation in `_validate_with_20_stages()` so any `BASIC`, `COMPOSITE`, `CUBE`, `DIMENSION`, or `TEXT` object missing a planned `target_alias` fails immediately and triggers `ERROR_CORRECTION` on the upstream object before downstream generation begins.
2. **Stale Persisted Workflow (`wf-588839ab4b`):**
   - Restarting the backend does not automatically rebuild persisted `arch_plan`, `object_contracts`, or `generated_artifacts` in SQLite.

## 2. Windows CMD Commands to Inspect & Recover `wf-588839ab4b`
```cmd
python -m pytest backend\tests\test_gemini_response_parsing.py -vv
python -m pytest backend\tests -vv
```
To recover `wf-588839ab4b`, invalidate/re-run `architecture_planning` so `resolve_cross_table_semantic_dependencies` and `propagate_downstream_field_requirements` rebuild `ZI_SALES_COMP` and `ZI_SALES_COMP_CUBE` contracts, approve the updated plan, and regenerate.
