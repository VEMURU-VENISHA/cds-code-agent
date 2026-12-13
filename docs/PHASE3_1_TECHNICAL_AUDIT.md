# Phase 3.1 — Final Scope Correction & Analytical CDS Technical Audit

## 1. Scope Correction Summary (P0)

| Area | Phase 3 Behavior (Before) | Phase 3.1 Corrected Scope (After) |
|---|---|---|
| Workflow Completion Gate | Required `sac_st == "VERIFIED"` (`WORKFLOW_STAGE_ORDER` ended with `sac_verification` -> `completed`), keeping workflow in `VERIFICATION_PENDING` even after SAP activation. | `sac_verification` removed from mandatory `WORKFLOW_STAGE_ORDER` ([models.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/workflow/models.py#L31-L63)). Workflow completes in `COMPLETED` immediately after SAP deployment, syntax check, activation, and active source read-back verification (`DEPLOYED`). |
| RSRT / SAC Verification | Functional test messages directed users to execute `RSRT` (`SAP_ANALYTICAL_ENGINE_RSRT`); Screen 18 rendered mandatory SAC verification matrix. | Mandatory `RSRT` / SAC execution removed ([functional_tests.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/testing/functional_tests.py#L121-L195), [orchestrator.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/workflow/orchestrator.py#L1236-L1325)). Legacy persisted sessions at `sac_verification` auto-skip cleanly to `completed`. Screen 18 ([App.tsx](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/frontend/src/App.tsx#L893-L925)) shows Activated CDS Status, `Intended SAC Data Source (Live InA)`, and explicit `SAC Connectivity: OUT_OF_SCOPE (Not tested by agent)`. |
| Template Readiness Levels | Included `SAC_VERIFIED` as a tracked readiness milestone ([template_verifier.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/template_verifier.py)). | Tracked readiness milestones are now `TEMPLATE_DEFINED`, `DOCUMENTATION_VERIFIED`, `OFFLINE_RENDERED`, `OFFLINE_VALIDATED`, `SAP_SYNTAX_VERIFIED`, `SAP_ACTIVATED`, and `ACTIVATED_SOURCE_VERIFIED`, with `sac_status = OUT_OF_SCOPE`. |
| Target Systems | SAP S/4HANA S3D (2023 & 2025) only; no S3X or Datasphere; read-only safe default preserved. | Preserved strictly: S3D only (`SAP_LIVE_READ_ONLY=true` offline; no live SAP connection attempted). |

---

## 2. Analytical Query Technical Audit & Fixes

### Defect 1: Classic vs Modern Analytical Query Formula Mixing
- **Files Affected:** [compatibility_engine.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/compatibility_engine.py), [formulas_registry.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/formulas_registry.py), [template_registry.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/template_registry.py), [multi_layer_renderer.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/generators/multi_layer_renderer.py), [prompt_builders.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/generators/prompt_builders.py), [multi_stage_validator.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/validators/multi_stage_validator.py), [cross_layer.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/validators/cross_layer.py).
- **Phase 3 Incorrect Pattern:** Inside modern `define transient view entity ... provider contract analytical_query`, Phase 3 generated classic `@AnalyticsDetails.query.formula: 'NDIV0(...)'` combined with constant carrier `cast( 0 as abap.decfloat34 ) as GrossMarginPct` and instructed Gemini to emit `@AnalyticsDetails.query.formula`.
- **Root Cause & SAP Evidence:** Official SAP Help Portal / ABAP Keyword Documentation for Analytical Projection Views (`https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html`, `https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract`) models analytical projection formulas directly as inline SELECT projection expressions annotated with `@Aggregation.default: #FORMULA` using `ratio_of( portion => ..., total => ... )`, `curr_to_decfloat_amount(...)`, `get_numeric_value(...)`, `$projection.<Field>`, `virtual <Unit> : dd_cds_calculated_unit`, and `cast( '%' as abap.unit( 3 ) )` — rather than classic `@Analytics.query: true` / `@AnalyticsDetails.query.formula` / `NDIV0` + `cast( 0 as ... )` constant carriers. Meanwhile, `sap_cds_annotation_knowledge/s4hana_2023/analytical_projection_annotations.json` explicitly omitted `@AnalyticsDetails.query.formula` for `analytical_query` projection views.
- **Phase 3.1 Fix:** `FormulaCompiler` now cleanly separates 4 compilation strategies:
  1. `BASIC_COMPOSITE_SQL` — standard SQL expressions (`CASE WHEN denom <> 0 THEN division(...)`, `dats_days_between`, `currency_conversion`), forbidding `NDIV0` & `ratio_of`.
  2. `CUBE_EXPRESSION` — additive `@Aggregation.default: #SUM`, parameter-bound restricted `CASE` measures (`P_CurrentYear` / `P_PreviousYear`), `currency_conversion`, and `dats_days_between`, forbidding post-aggregation ratios & `NDIV0` & `ratio_of`.
  3. `CLASSIC_ANALYTICAL_QUERY` — `define view` + `@Analytics.query: true` + `@DefaultAggregation: #FORMULA` + `@AnalyticsDetails.query.formula: 'NDIV0(...)'` + `cast( 0 as abap.decfloat34 )` (supported in 2023, `DEPRECATED` with warning in 2025 rather than arbitrarily hard-blocked).
  4. `MODERN_ANALYTICAL_PROJECTION` — `define transient view entity ... provider contract analytical_query` + `@Aggregation.default: #FORMULA` + inline `ratio_of(...)` / `curr_to_decfloat_amount(...)` + `virtual CalcPriceUnit : dd_cds_calculated_unit` / `cast( '%' as abap.unit( 3 ) ) as PercentUnit`; forbids `@Analytics.query: true`, `@AnalyticsDetails.query.formula`, `NDIV0`, and dummy `cast( 0 as ... )` placeholders.

### Defect 2: Mandatory vs Recommended Header Annotations & Classic 2025 Status
- `@AccessControl.authorizationCheck: #NOT_ALLOWED` is **MANDATORY** on `provider contract analytical_query` (direct DCL is disallowed; authorization inherits from underlying `#CUBE`).
- `@VDM.viewType: #CONSUMPTION`, `@ObjectModel.modelingPattern: #ANALYTICAL_QUERY`, `@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]`, and `@EndUserText.label` are classified as **RECOMMENDED** (generated by default in S/4HANA VDM templates, not treated as a hard blocker when omitted in pure ABAP Cloud examples).
- `CLASSIC_ANALYTICAL_QUERY` on `2025` changed from hard `UNSUPPORTED` error to `DEPRECATED` (`compatible=True` with explicit warning recommending `TRANSIENT_ANALYTICAL_QUERY`).

### Defect 3: `GrossProfitAmount` Shadowing `NetAmount` in Revenue Measure Resolution + Calculated Quantity Unit Parsing
- Fixed bug caught in `ConsumptionCDSRenderer._compile_kpi_element` where `calcs` preceded `measures` and `"amount" in "grossprofitamount"` caused `rev_field` to resolve to `GrossProfitAmount` instead of `NetAmount`. Base non-profit/non-cost measures are now prioritized first.
- Enhanced `DDLParser._parse_projection_fields` ([ddl_parser.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/extraction/ddl_parser.py#L485-L505)) to parse `virtual <UnitName> : dd_cds_calculated_unit` so Stage 13 currency/unit reference checks validate real calculated unit declarations accurately.
- Differentiated `AverageSellingPrice` (`NetRevenue / BilledQuantity` with `virtual CalcPriceUnit : dd_cds_calculated_unit`) from `AverageInvoiceValue` (`NetRevenue / $projection.DistinctBillingDocumentCount` with `@Semantics.amount.currencyCode`), and ensured `DISTINCT_COUNT` specs render before dependent ratios.

### Defect 4: Documented Test Assertion Updates (Non-Silent Adjustments)
Previously passing Phase 2/3 tests that explicitly asserted deprecated Phase 3 behavior were updated to enforce Phase 3.1 contracts (never weakened; strictly strengthened for modern inline projection semantics & SAC out-of-scope rules):
1. [test_phase2_knowledge_validators_lab.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/tests/test_phase2_knowledge_validators_lab.py#L71-L135): `test_12_object_types_and_release_2023_vs_2025_compatibility` (2025 classic query returns `DEPRECATED` with warning instead of hard `False`); `test_formula_compiler_and_parameter_dependency_graph` (modern consumption compiles `MODERN_ANALYTICAL_PROJECTION` with `ratio_of`).
2. [test_table_pipeline_and_release.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/tests/test_table_pipeline_and_release.py#L131-L345): `test_consumption_renderer_never_emits_placeholder_1_as_kpi` (asserts `ratio_of` + `@Aggregation.default: #FORMULA` and forbids `@AnalyticsDetails.query.formula`/`NDIV0`); `test_sac_verification_reports_out_of_scope_and_warns_classic_2025`.
3. [test_e2e_scenarios_and_negative.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/tests/test_e2e_scenarios_and_negative.py#L113-L130): Scenario 1 asserts `ratio_of`, `sac_status == "OUT_OF_SCOPE"`, `sap_activation_status == "SAP_ACTIVATION_PENDING"`, and `intended_sac_data_source`.
4. [test_phase3_correctness.py](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/tests/test_phase3_correctness.py): Updated modern query assertions to `ratio_of` / `dd_cds_calculated_unit` / `10` P3.1 mutations, plus added `test_phase3_1_workflow_completes_on_sap_activation_without_sac_or_rsrt` and `test_phase3_1_all_4_formula_strategies_and_mandatory_vs_recommended_annotations`.

---

## 3. Official SAP Documentation Sources Referenced

- ABAP Platform 2023 — Analytical Queries: `https://help.sap.com/docs/PRODUCT_ID/b5670aaaa2364a29935f40b16499972d/d3f8dc9bdcf1405a84f33e2a92228e61.html?version=202310.000`
- Analytical CDS Query defined as Analytical Projection View: `https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html`
- CDS DDL — Provider Contract: `https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract`
- SAP Analytics Cloud — Live Data Connections to SAP S/4HANA: `https://help.sap.com/docs/SAP_ANALYTICS_CLOUD/00f68c2e08b941f081002fd3691d86a7/d2a1edf7cda74315a2c5052de8a3a4eb.html`

---

## 4. Remaining Pending Verification (Requires Office SAP S3D / User Inputs)
1. **SAP S3D Syntax Check, Creation & Activation:** All offline generated DDL passes static 20-stage + cross-layer checks only; ABAP compiler verification in S3D remains `SAP_SYNTAX_PENDING` / `SAP_ACTIVATION_PENDING`.
2. **Gemini API Key & Authorized LLM Verification:** `GEMINI_API_KEY` is currently unset in `.env` (`status: PENDING_GEMINI_KEY_OR_AUTH`).
3. **Reference Project Archives:** `Sales Performance-1.zip` and `Collections_Spec_Package.zip` are not present locally (`status: PENDING_OFFICIAL_ARCHIVES`).
