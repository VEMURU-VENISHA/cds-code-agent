# TEMPLATE RUNTIME USAGE & GEMINI PROMPT SUPPLY REPORT

Generated: 2026-12-13T13:04:35.811185+00:00
Evidence Source: All **14** Phase 3.4 SQLite DBs in `data/phase3_4/` (comprising 15 persisted sessions because `p34_sales_2023_gemini_continued.db` holds both `wf-f325d58f3c` and a secondary blocked probe) plus **79** rendered prompts and **16** live Gemini ledger entries in `PHASE3_4_INSPECTION_PACKAGE/`.

---

## 1. Template Lifecycle States (Critical Distinctions)

| State | Meaning in CDS Generation Agent | Phase 3.4 Count / Status |
|---|---|---:|
| **Registered** | Exists as `TemplateSpec` in `TemplateRegistry.build_default_templates()` | **47** |
| **Planned / Selected Candidate** | Returned in `PlannedObjectSpec.template_candidates` by `TemplateSelector.select_for_object()` | **24** candidate IDs (or subset recorded in `template_ids_used`) |
| **Included in Context** | Full `TemplateSpec` objects passed into `GenerationContextBuilder.build_for_object()["selected_templates"]` | All planned candidates |
| **Included in Gemini Prompt** | Compacted into **Section F** by `build_cds_generation_prompt()` (only 8 fields kept; non-skeleton rules dropped from Section F) | Exercised on all **79** prompts |
| **Used by Deterministic Renderer** | Procedurally checks only `COMPOSITE_PRE_AGGREGATION`, `TEXT_LANGUAGE_INDEPENDENT`, `COMPOSITE_UNION` flags (`code_skeleton` not executed) | **72** deterministic artifacts |
| **Tested Offline** | Validated by `verify_all_templates_individually()` across both releases + `MultiStageValidator` | **94 / 94** release pairs (**47 × 2**) |
| **Verified by SAP Compiler** | Tested via ADT `checkruns` on live S3D | **0** (`sap_syntax_verified_count = 0`) |
| **Activated in SAP** | Created & activated in S3D via `/sap/bc/adt` | **0** (`sap_activated_count = 0`) |

---

## 2. Phase 3.4 Workflow Inventory (14 SQLite DB Files / 15 Sessions)

| DB File | Classification | SAP Release | Final Status | Artifacts | Generated Objects & Templates |
|---|---|---:|---|---:|---|
| `p34_actual_vs_target_2023.db` | `CANONICAL_DETERMINISTIC` | `2023` | `WAITING_FOR_DEPLOYMENT_APPROVAL` | 5 | `ZI_ZACTUAL_TGT_B` (BASIC_TARGET), `ZI_ACTUAL_TGT_COMP` (COMPOSITE_UNION), `ZI_ACTUAL_TGT_CUBE` (CUBE_STANDARD/CUBE_RESTRICTED_MEASURES), `ZC_ACTUAL_TGT_Q` (CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY/CONSUMPTION_FORMULA_MEASURES), `ZDCL_ACTUAL_TGT` (DCL_PFCG_AUTHORIZATION) |
| `p34_actual_vs_target_2025.db` | `CANONICAL_DETERMINISTIC` | `2025` | `WAITING_FOR_DEPLOYMENT_APPROVAL` | 5 | `ZI_ZACTUAL_TGT_B` (BASIC_TARGET), `ZI_ACTUAL_TGT_COMP` (COMPOSITE_UNION), `ZI_ACTUAL_TGT_CUBE` (CUBE_STANDARD/CUBE_RESTRICTED_MEASURES), `ZC_ACTUAL_TGT_Q` (CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY/CONSUMPTION_FORMULA_MEASURES), `ZDCL_ACTUAL_TGT` (DCL_PFCG_AUTHORIZATION) |
| `p34_col_bsad_hist_ok.db` | `AUXILIARY_PROOF` | `2025` | `WAITING_FOR_DEPLOYMENT_APPROVAL` | 4 | `ZI_BSAD_B` (BASIC_ITEM), `ZI_COLLECTIONS_CUBE` (CUBE_STANDARD/CUBE_PARAMETERIZED/CUBE_AGING), `ZC_COLLECTIONS_Q` (CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY/CONSUMPTION_PARAMETERIZED_QUERY), `ZDCL_COLLECTIONS` (DCL_PFCG_AUTHORIZATION) |
| `p34_col_bsid_hist_block.db` | `AUXILIARY_PROOF` | `2023` | `BLOCKED` | 0 | BLOCKED BEFORE GENERATION |
| `p34_collections_2023.db` | `CANONICAL_DETERMINISTIC` | `2023` | `WAITING_FOR_DEPLOYMENT_APPROVAL` | 5 | `ZI_BSID_B` (BASIC_ITEM), `ZI_COLLECTIONS_COMP` (COMPOSITE_MULTI_SOURCE), `ZI_COLLECTIONS_CUBE` (CUBE_STANDARD/CUBE_PARAMETERIZED/CUBE_AGING/CUBE_SNAPSHOT), `ZC_COLLECTIONS_Q` (CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY/CONSUMPTION_PARAMETERIZED_QUERY), `ZDCL_COLLECTIONS` (DCL_PFCG_AUTHORIZATION) |
| `p34_collections_2025.db` | `CANONICAL_DETERMINISTIC` | `2025` | `WAITING_FOR_DEPLOYMENT_APPROVAL` | 5 | `ZI_BSID_B` (BASIC_ITEM), `ZI_COLLECTIONS_COMP` (COMPOSITE_MULTI_SOURCE), `ZI_COLLECTIONS_CUBE` (CUBE_STANDARD/CUBE_PARAMETERIZED/CUBE_AGING/CUBE_SNAPSHOT), `ZC_COLLECTIONS_Q` (CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY/CONSUMPTION_PARAMETERIZED_QUERY), `ZDCL_COLLECTIONS` (DCL_PFCG_AUTHORIZATION) |
| `p34_inv_no_t001w_block.db` | `AUXILIARY_PROOF` | `2023` | `BLOCKED` | 0 | BLOCKED BEFORE GENERATION |
| `p34_inventory_2023.db` | `CANONICAL_DETERMINISTIC` | `2023` | `WAITING_FOR_DEPLOYMENT_APPROVAL` | 7 | `ZI_MARD_B` (BASIC_TRANSACTIONAL), `ZI_MBEW_B` (BASIC_TRANSACTIONAL), `ZI_T001W_B` (BASIC_CONFIGURATION), `ZI_INVENTORY_COMP` (COMPOSITE_UNION), `ZI_INVENTORY_ANALYTICS_CUBE` (CUBE_STANDARD/CUBE_RESTRICTED_MEASURES), `ZC_INVENTORY_ANALYTICS_Q` (CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY/CONSUMPTION_FORMULA_MEASURES), `ZDCL_INVENTORY_ANALYTICS` (DCL_PFCG_AUTHORIZATION) |
| `p34_inventory_2025.db` | `CANONICAL_DETERMINISTIC` | `2025` | `WAITING_FOR_DEPLOYMENT_APPROVAL` | 7 | `ZI_MARD_B` (BASIC_TRANSACTIONAL), `ZI_MBEW_B` (BASIC_TRANSACTIONAL), `ZI_T001W_B` (BASIC_CONFIGURATION), `ZI_INVENTORY_COMP` (COMPOSITE_UNION), `ZI_INVENTORY_ANALYTICS_CUBE` (CUBE_STANDARD/CUBE_RESTRICTED_MEASURES), `ZC_INVENTORY_ANALYTICS_Q` (CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY/CONSUMPTION_FORMULA_MEASURES), `ZDCL_INVENTORY_ANALYTICS` (DCL_PFCG_AUTHORIZATION) |
| `p34_procurement_2023.db` | `CANONICAL_DETERMINISTIC` | `2023` | `WAITING_FOR_DEPLOYMENT_APPROVAL` | 9 | `ZI_EKPO_B` (BASIC_ITEM), `ZI_EKKO_B` (BASIC_HEADER), `ZI_LFA1_B` (BASIC_MASTER_DATA), `ZI_MAKT_T` (TEXT_LANGUAGE_DEPENDENT), `ZI_LFA1_D` (DIMENSION_STANDARD), `ZI_PROCUREMENT_COMP` (COMPOSITE_JOIN), `ZI_PROCUREMENT_PERF_CUBE` (CUBE_STANDARD/CUBE_RESTRICTED_MEASURES), `ZC_PROCUREMENT_PERF_Q` (CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY/CONSUMPTION_FORMULA_MEASURES), `ZDCL_PROCUREMENT_PERF` (DCL_PFCG_AUTHORIZATION) |
| `p34_procurement_2025.db` | `CANONICAL_DETERMINISTIC` | `2025` | `WAITING_FOR_DEPLOYMENT_APPROVAL` | 9 | `ZI_EKPO_B` (BASIC_ITEM), `ZI_EKKO_B` (BASIC_HEADER), `ZI_LFA1_B` (BASIC_MASTER_DATA), `ZI_MAKT_T` (TEXT_LANGUAGE_DEPENDENT), `ZI_LFA1_D` (DIMENSION_STANDARD), `ZI_PROCUREMENT_COMP` (COMPOSITE_JOIN), `ZI_PROCUREMENT_PERF_CUBE` (CUBE_STANDARD/CUBE_RESTRICTED_MEASURES), `ZC_PROCUREMENT_PERF_Q` (CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY/CONSUMPTION_FORMULA_MEASURES), `ZDCL_PROCUREMENT_PERF` (DCL_PFCG_AUTHORIZATION) |
| `p34_sales_2023_gemini_continued.db` | `GEMINI_LIVE` | `2023` | `PAUSED_GEMINI_QUOTA` | 7 | `ZI_VBRP_B` (BASIC_ITEM), `ZI_KNA1_B` (BASIC_MASTER_DATA), `ZI_MAKT_T` (TEXT_LANGUAGE_DEPENDENT), `ZI_TVKOT_T` (TEXT_LANGUAGE_DEPENDENT), `ZI_KNA1_D` (DIMENSION_STANDARD), `ZI_VBRK_B` (BASIC_HEADER), `ZI_SALES_AND_DISTRIBUTION_COMP` (COMPOSITE_VIEW_ENTITY) |
| `p34_sales_2023_gemini_continued.db` | `AUXILIARY_PROOF` | `2023` | `BLOCKED` | 0 | BLOCKED BEFORE GENERATION |
| `p34_sales_performance_2023.db` | `CANONICAL_DETERMINISTIC` | `2023` | `WAITING_FOR_DEPLOYMENT_APPROVAL` | 10 | `ZI_VBRP_B` (BASIC_ITEM), `ZI_VBRK_B` (BASIC_HEADER), `ZI_KNA1_B` (BASIC_MASTER_DATA), `ZI_MAKT_T` (TEXT_LANGUAGE_DEPENDENT), `ZI_TVKOT_T` (TEXT_LANGUAGE_DEPENDENT), `ZI_KNA1_D` (DIMENSION_STANDARD), `ZI_SALES_COMP` (COMPOSITE_JOIN), `ZI_SALES_PERFORMANCE_CUBE` (CUBE_STANDARD/CUBE_PARAMETERIZED/CUBE_CURRENCY_CONVERSION/CUBE_RESTRICTED_MEASURES), `ZC_SALES_PERFORMANCE_Q` (CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY/CONSUMPTION_PARAMETERIZED_QUERY/CONSUMPTION_FORMULA_MEASURES/CONSUMPTION_DISTINCT_COUNT/CONSUMPTION_TIME_COMPARISON), `ZDCL_SALES_PERFORMANCE` (DCL_PFCG_AUTHORIZATION) |
| `p34_sales_performance_2025.db` | `CANONICAL_DETERMINISTIC` | `2025` | `WAITING_FOR_DEPLOYMENT_APPROVAL` | 10 | `ZI_VBRP_B` (BASIC_ITEM), `ZI_VBRK_B` (BASIC_HEADER), `ZI_KNA1_B` (BASIC_MASTER_DATA), `ZI_MAKT_T` (TEXT_LANGUAGE_DEPENDENT), `ZI_TVKOT_T` (TEXT_LANGUAGE_DEPENDENT), `ZI_KNA1_D` (DIMENSION_STANDARD), `ZI_SALES_COMP` (COMPOSITE_JOIN), `ZI_SALES_PERFORMANCE_CUBE` (CUBE_STANDARD/CUBE_PARAMETERIZED/CUBE_CURRENCY_CONVERSION/CUBE_RESTRICTED_MEASURES), `ZC_SALES_PERFORMANCE_Q` (CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY/CONSUMPTION_PARAMETERIZED_QUERY/CONSUMPTION_FORMULA_MEASURES/CONSUMPTION_DISTINCT_COUNT/CONSUMPTION_TIME_COMPARISON), `ZDCL_SALES_PERFORMANCE` (DCL_PFCG_AUTHORIZATION) |

---

## 3. Exercised Registered Templates (23 / 47) vs Unused (24 / 47) + 1 LLM Hallucinated ID

- **Registered templates exercised in Phase 3.4**: **23 / 47**
- **Registered templates NEVER exercised in Phase 3.4**: **24 / 47**
- **Unregistered ID emitted by live Gemini**: **1** (`COMPOSITE_VIEW_ENTITY` self-reported by Gemini on `ZI_SALES_AND_DISTRIBUTION_COMP` in `wf-f325d58f3c` despite planner selecting `COMPOSITE_JOIN`).

### A. Exercised Templates (23)
| Template ID | Layer | Canonical Det Uses | Gemini Live Uses | Aux Proof Uses | Scenarios Used | Releases | Direct Test Files |
|---|---|---:|---:|---:|---|---|---|
| `BASIC_TRANSACTIONAL` | `BASIC` | 4 | 0 | 0 | INVENTORY | 2023|2025 | `test_phase2_knowledge_validators_lab.py|test_phase3_2_reference_and_gemini.py|test_table_pipeline_and_release.py` |
| `BASIC_HEADER` | `BASIC` | 4 | 1 | 0 | PROCUREMENT|SALES_PERFORMANCE | 2023|2025 | `test_phase3_3_contracts_lineage.py` |
| `BASIC_ITEM` | `BASIC` | 6 | 1 | 1 | COLLECTIONS|PROCUREMENT|SALES_PERFORMANCE | 2023|2025 | `test_phase3_3_contracts_lineage.py|test_table_pipeline_and_release.py` |
| `BASIC_MASTER_DATA` | `BASIC` | 4 | 1 | 0 | PROCUREMENT|SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |
| `BASIC_CONFIGURATION` | `BASIC` | 2 | 0 | 0 | INVENTORY | 2023|2025 | `NONE_DIRECT` |
| `BASIC_TARGET` | `BASIC` | 2 | 0 | 0 | ACTUAL_VS_TARGET | 2023|2025 | `NONE_DIRECT` |
| `TEXT_LANGUAGE_DEPENDENT` | `TEXT` | 6 | 2 | 0 | PROCUREMENT|SALES_PERFORMANCE | 2023|2025 | `test_phase2_knowledge_validators_lab.py` |
| `DIMENSION_STANDARD` | `DIMENSION` | 4 | 1 | 0 | PROCUREMENT|SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |
| `COMPOSITE_JOIN` | `COMPOSITE` | 4 | 0 | 0 | PROCUREMENT|SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |
| `COMPOSITE_UNION` | `COMPOSITE` | 4 | 0 | 0 | ACTUAL_VS_TARGET|INVENTORY | 2023|2025 | `test_phase2_knowledge_validators_lab.py` |
| `COMPOSITE_MULTI_SOURCE` | `COMPOSITE` | 2 | 0 | 0 | COLLECTIONS | 2023|2025 | `NONE_DIRECT` |
| `CUBE_STANDARD` | `CUBE` | 10 | 0 | 1 | ACTUAL_VS_TARGET|COLLECTIONS|INVENTORY|PROCUREMENT|SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |
| `CUBE_PARAMETERIZED` | `CUBE` | 4 | 0 | 1 | COLLECTIONS|SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |
| `CUBE_CURRENCY_CONVERSION` | `CUBE` | 2 | 0 | 0 | SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |
| `CUBE_SNAPSHOT` | `CUBE` | 2 | 0 | 0 | COLLECTIONS | 2023|2025 | `NONE_DIRECT` |
| `CUBE_AGING` | `CUBE` | 2 | 0 | 1 | COLLECTIONS | 2023|2025 | `NONE_DIRECT` |
| `CUBE_RESTRICTED_MEASURES` | `CUBE` | 8 | 0 | 0 | ACTUAL_VS_TARGET|INVENTORY|PROCUREMENT|SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |
| `CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY` | `CONSUMPTION` | 10 | 0 | 1 | ACTUAL_VS_TARGET|COLLECTIONS|INVENTORY|PROCUREMENT|SALES_PERFORMANCE | 2023|2025 | `test_phase2_knowledge_validators_lab.py|test_phase3_4_correctness_and_gemini.py|test_phase3_correctness.py` |
| `CONSUMPTION_PARAMETERIZED_QUERY` | `CONSUMPTION` | 4 | 0 | 1 | COLLECTIONS|SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |
| `CONSUMPTION_FORMULA_MEASURES` | `CONSUMPTION` | 8 | 0 | 0 | ACTUAL_VS_TARGET|INVENTORY|PROCUREMENT|SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |
| `CONSUMPTION_DISTINCT_COUNT` | `CONSUMPTION` | 2 | 0 | 0 | SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |
| `CONSUMPTION_TIME_COMPARISON` | `CONSUMPTION` | 2 | 0 | 0 | SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |
| `DCL_PFCG_AUTHORIZATION` | `DCL` | 10 | 0 | 1 | ACTUAL_VS_TARGET|COLLECTIONS|INVENTORY|PROCUREMENT|SALES_PERFORMANCE | 2023|2025 | `NONE_DIRECT` |

### B. Unused Registered Templates (24)
Note: `TemplateSelector.select_for_object()` never selects `CONSUMPTION_EXCEPTION_AGGREGATION` anywhere in code, and none of the 10 Phase 3.4 scenarios triggered `COMPOSITE_HELPER`, `BASIC_CALENDAR`, `DIMENSION_HIERARCHICAL`, `CUBE_QUANTITY_CONVERSION`, `CONSUMPTION_CLASSIC_ANALYTICAL_QUERY`, etc.

| Template ID | Layer | Planned Cand (Det) | Planned Cand (Gem) | Direct Test Files | Offline Pairs | Reason Unexercised in Phase 3.4 |
|---|---|---:|---:|---|---:|---|
| `BASIC_CALENDAR` | `BASIC` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `BASIC_FLAT_SOURCE` | `BASIC` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `BASIC_PARAMETERIZED` | `BASIC` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `TEXT_LANGUAGE_INDEPENDENT` | `TEXT` | 0 | 0 | `test_phase2_knowledge_validators_lab.py` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `TEXT_COMPOSITE_KEY` | `TEXT` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `DIMENSION_WITH_TEXT` | `DIMENSION` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `DIMENSION_WITH_ASSOCIATIONS` | `DIMENSION` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `DIMENSION_CALENDAR` | `DIMENSION` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `DIMENSION_HIERARCHICAL` | `DIMENSION` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `COMPOSITE_PRE_AGGREGATION` | `COMPOSITE` | 0 | 0 | `test_phase2_knowledge_validators_lab.py` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `COMPOSITE_SNAPSHOT` | `COMPOSITE` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `COMPOSITE_HELPER` | `HELPER` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `COMPOSITE_PARAMETERIZED` | `COMPOSITE` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `COMPOSITE_RECONCILIATION` | `COMPOSITE` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `CUBE_QUANTITY_CONVERSION` | `CUBE` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `CUBE_ACTUAL_TARGET` | `CUBE` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `CUBE_RECONCILIATION` | `CUBE` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `CUBE_MULTI_SOURCE` | `CUBE` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `CONSUMPTION_CLASSIC_ANALYTICAL_QUERY` | `CONSUMPTION` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `CONSUMPTION_RESTRICTED_MEASURES` | `CONSUMPTION` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `CONSUMPTION_EXCEPTION_AGGREGATION` | `CONSUMPTION` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `DCL_INHERITED_AUTHORIZATION` | `DCL` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `DCL_CUBE_AUTHORIZATION` | `DCL` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |
| `DCL_QUERY_AUTHORIZATION` | `DCL` | 0 | 0 | `NONE_DIRECT` | 2 | Not triggered by P3.4 scenarios/planner rules |

---

## 4. What Gemini Actually Receives vs Registry (Section 9 Audit)

### Registry vs Context vs Rendered Prompt Comparison (Inspected Sample: `SALES_PERFORMANCE_2023/ZI_SALES_PERFORMANCE_CUBE.context.json`)
- **Available in Registries**: **390** consolidated KB records, **50** runtime Python rules, **39** formulas, **28** functions, **22** known errors, **21** ABAP types (`20` cast sources).
- **Selected into `generation_context`**: `knowledge_metrics.relevant_supplied_count = 59` IDs (`filtered_annotations`: **20**, `mandatory_rules`: **22**, `known_errors`: **13** — **2** deployment/CSRF/ETag errors filtered out, `casting_rules`: **4**, `formula_irs`: **3**, `reference_example_snippet`: **1,749 chars**, `filtered_functions`: **0**).
- **Delivered in Rendered Prompt (`build_cds_generation_prompt`)**:
  1. **`SECTION L` Reference Snippet Omitted on 78 / 79 Initial Prompts**: In `backend/app/generators/prompt_builders.py:L438-L442`, `_render(include_ref=True, compact_json=False)` is checked against `soft_char_budget = 24000` *before* JSON compaction (`compact_json=True`). Pretty-printed JSON exceeds 24,000 chars, so line 439 sets `include_ref=False` (`"Omitted optional snippet to preserve mandatory contract budget."`), and line 441 never restores `include_ref=True` even after `compact_json=True` shrinks Basic/Text prompts to ~15,805 chars.
  2. **Zero Unsafe Character Truncations**: `SECTION_TRIMMED_SAFELY` count = **0 / 79** prompts (`0` deterministic, `0` Gemini). Mandatory Sections A–E, G, I, M, N, O remained intact in every inspected prompt.
  3. **`SECTION F` Template Field Stripping**: Only 8 template keys (`template_id`, `layer`, `cds_definition_type`, `mandatory_annotations`, `forbidden_annotations`, `parameter_pattern`, `formula_pattern`, `code_skeleton`, `example_cds`) are passed inside Section F; fields like `conditional_annotations`, `optional_annotations`, `activation_evidence`, and `documentation_evidence` are omitted from Section F.
  4. **`SECTION K` Bug Observed in Prompts**: Inspecting actual ledger JSON reveals `eff_sem` in `prompt_builders.py:L351` renders `{"rule_id": "SDM_NUM_DIV_NUM", "rule": None}` because `SemanticRule` schema fields did not match `rule_summary`/`description`/`syntax_template`.
  5. **Initial vs Targeted Delta Correction Prompts (`L14` vs `L08`)**:
     - Phase 3.3 full correction prompt (`L08`, `ZI_SALES_AND_DISTRIBUTION_COMP`): **32,180 chars**, **8,787 input / 9,838 total tokens**.
     - Phase 3.4 targeted delta prompt (`L14`, `ZI_SALES_AND_DISTRIBUTION_COMP`): **13,274 chars** (**-58.7%**), **3,860 input / 4,897 total tokens** (**-50.2%**), supplying strictly immutable contract, upstream schema, failed DDL, validation errors, and minimal rules.

### Complete Live Gemini Sales 2023 Ledger (`wf-f325d58f3c` — All 16 Entries, 113,111 Cumulative Tokens)
| Entry | Object | Stage | Validation | API Status | Tokens (In / Out / Total) | Prompt Chars | Prompt Framing Note |
|---|---|---|---|---|---:|---:|---|
| `L00` | `ZI_VBRP_B` | `CODE_GENERATION` | `PASSED` | `OK` | 6017 / 804 / **6821** | 23536 | REF_OMITTED_BY_SOFT_BUDGET |
| `L01` | `ZI_VBRK_B` | `CODE_GENERATION` | `PASSED` | `OK` | 5189 / 552 / **5741** | 20587 | REF_OMITTED_BY_SOFT_BUDGET |
| `L02` | `ZI_KNA1_B` | `CODE_GENERATION` | `PASSED` | `OK` | 4710 / 570 / **5280** | 19100 | REF_OMITTED_BY_SOFT_BUDGET |
| `L03` | `ZI_MAKT_T` | `CODE_GENERATION` | `PASSED` | `OK` | 3945 / 481 / **4426** | 15805 | REF_OMITTED_BY_SOFT_BUDGET |
| `L04` | `ZI_TVKOT_T` | `CODE_GENERATION` | `API_ERROR` | `TRANSIENT_SERVICE_ERROR: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later.', 'status': 'UNAVAILABLE'}}` | 0 / 0 / **0** | 15854 | REF_OMITTED_BY_SOFT_BUDGET |
| `L05` | `ZI_TVKOT_T` | `CODE_GENERATION` | `PASSED` | `OK` | 3954 / 497 / **4451** | 15854 | REF_OMITTED_BY_SOFT_BUDGET |
| `L06` | `ZI_KNA1_D` | `CODE_GENERATION` | `PASSED` | `OK` | 4170 / 559 / **4729** | 16667 | REF_OMITTED_BY_SOFT_BUDGET |
| `L07` | `ZI_SALES_AND_DISTRIBUTION_COMP` | `CODE_GENERATION` | `FAILED(1)` | `OK` | 8127 / 1130 / **9257** | 30273 | REF_OMITTED_BY_SOFT_BUDGET |
| `L08` | `ZI_SALES_AND_DISTRIBUTION_COMP` | `ERROR_CORRECTION` | `PASSED` | `OK` | 8787 / 1051 / **9838** | 32180 | REF_OMITTED_BY_SOFT_BUDGET |
| `L09` | `ZI_SALES_AND_DISTRIBU_CUBE` | `CODE_GENERATION` | `FAILED(2)` | `OK` | 11539 / 2002 / **13541** | 43247 | REF_OMITTED_BY_SOFT_BUDGET |
| `L10` | `ZI_SALES_AND_DISTRIBU_CUBE` | `ERROR_CORRECTION` | `PASSED` | `OK` | 12567 / 1593 / **14160** | 46859 | REF_OMITTED_BY_SOFT_BUDGET |
| `L11` | `ZC_SALES_AND_DISTRIBU_Q` | `CODE_GENERATION` | `FAILED(2)` | `OK` | 12451 / 2303 / **14754** | 48543 | REF_OMITTED_BY_SOFT_BUDGET |
| `L12` | `ZI_VBRK_B` | `CODE_GENERATION` | `PASSED` | `OK` | 5239 / 652 / **5891** | 20739 | REF_OMITTED_BY_SOFT_BUDGET |
| `L13` | `ZI_SALES_AND_DISTRIBUTION_COMP` | `CODE_GENERATION` | `FAILED(1)` | `OK` | 8222 / 1103 / **9325** | 30606 | REF_OMITTED_BY_SOFT_BUDGET |
| `L14` | `ZI_SALES_AND_DISTRIBUTION_COMP` | `ERROR_CORRECTION` | `PASSED` | `OK` | 3860 / 1037 / **4897** | 13274 | TARGETED_DELTA |
| `L15` | `ZI_SALES_AND_DISTRIBU_CUBE` | `CODE_GENERATION` | `API_ERROR` | `HTTP_429_DAILY_QUOTA_EXHAUSTED: 429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.google.com/docs/rate-` | 0 / 0 / **0** | 45501 | REF_OMITTED_BY_SOFT_BUDGET |
