# Gemini (`gemini-3.8-flash`) vs Deterministic Baseline Comparison (Sales Performance 2023)

## Summary of Real Execution (`task-2026`, prior to daily RPD=20 exhaustion)
- **Model Requested & Returned:** `gemini-3.8-flash`
- **Requirement Analysis (`TABLE_SCOPE_PROBE`, step `2022`):** `prompt_token_count=3,369`, `candidates_token_count=2,866`, `total_token_count=6,235`, `duration_ms=73,314`, `finish_reason=STOP`
- **CDS Generation (`task-2026`, `16` calls including transient `503`/burst `429` retries):**
  - `9/10` CDS objects generated on Attempt `0` and stored cleanly (`ZI_VBRP_B`, `ZI_VBRK_B`, `ZI_KNA1_B`, `ZI_MAKT_T`, `ZI_TVKOT_T`, `ZI_KNA1_D`, `ZI_SALES_AND_DISTRIBUTION_COMP`, `ZI_SALES_AND_DISTRIBU_CUBE`, `ZC_SALES_DISTRI_Q`)
  - `ZDCL_ZI_SALES_AND_DISTRIBU_CUB` hit `HTTP 429 RESOURCE_EXHAUSTED` (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`, limit `20` RPD, `retryDelay: 66805s`)
  - Generation Tokens (`task-2026` ledger): `prompt_token_count=70,517`, `candidates_token_count=8,931`, `total_token_count=79,448`, `total_duration_ms=400,384`
  - **Combined Recorded Gemini Tokens (Req Analysis + Generation):** `85,683` tokens

## Technical Defects Discovered in Unfixed Gemini Output vs Fixed Deterministic + Validation Pipeline
1. **Consumption Exception Aggregation Property Name:** Gemini emitted `exceptionAggregation: #COUNT_DISTINCT` instead of `exceptionAggregationBehavior: #COUNT_DISTINCT`. Fixed in `MultiStageValidator` Stage 15 (`FML_INVALID_EXC_AGG_KEY`) & `prompt_builders.py`.
2. **Unwrapped CURR Operands in `ratio_of()`:** Gemini emitted `ratio_of(portion => $projection.CurrentYearRevenue - $projection.PreviousYearRevenue, ...)` without `curr_to_decfloat_amount(...)`. Fixed in `MultiStageValidator` Stage 15 (`FML_UNWRAPPED_CURR_IN_RATIO_OF`) with balanced-parenthesis extraction & `prompt_builders.py`.
3. **Cross-Layer Upstream Field Mismatch:** `ZI_SALES_AND_DISTRIBUTION_COMP` referenced `J2_TVKOT.VKORG`, `J4_KNA1.KUNNR`, `J4_KNA1.NAME1`, whereas `ZI_TVKOT_T`/`ZI_KNA1_D` exposed `SalesOrganization`, `CustomerID`, `CustomerName`; `ZI_SALES_AND_DISTRIBU_CUBE` referenced `Source.TotalNetRevenue`, whereas `COMP` exposed `NetAmount`. Fixed by `XLYR_UNKNOWN_UPSTREAM_FIELD` (Stage 18), `COV_MISSING_PLANNED_FIELD` (Stage 19), untruncated `EXPOSED_UPSTREAM_FIELDS_STRICT_CONTRACT` in `prompt_builders.py`, and pre-populated `COMPOSITE` planned fields in `multi_layer_planner.py`.
4. **Basic Field Aliasing & FK Retention:** Gemini renamed `VBRP.NETWR` to `CurrentYearRevenue` and `VBRK.FKDAT` to `CalendarYear`, dropping `KUNAG` from `ZI_VBRK_B`. Fixed by excluding `MappingType.DERIVED` when selecting Basic column aliases and retaining relationship-edge FKs in `multi_layer_planner.py`.
5. **Interrupted Generation Checkpointing:** Added `WorkflowStageStatus.PAUSED_GEMINI_QUOTA`, fail-fast daily 429 classification, per-object SQLite persistence, and transitive dependency invalidation on resume (`test_paused_gemini_quota_sqlite_persistence_invalidation_and_recovery`).
