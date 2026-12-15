# Complete Template Knowledge Audit (47 Templates)

Status: `IMPLEMENTED_NOT_TESTED` (terminal execution is blocked in this environment).

## Summary of Production Serialization Fix
- Updated `GenerationContextBuilder.build_for_object()` in `backend/app/generators/context_builder.py` so `t.model_dump(include={...})` preserves `conditional_annotations`, `optional_annotations`, `supported_joins`, `supported_associations`, `cardinality_rules`, `formula_patterns`, `supported_functions`, `currency_handling`, `quantity_handling`, `aggregation_behavior`, `exception_aggregation_behavior`, `verified_correction_patterns`, and `documentation_evidence`.

## Template Coverage by Layer (47 Registered Templates)

| Layer | Templates | Supported Releases | Key Populated Properties |
|---|---|---|---|
| **BASIC** | `BASIC_TRANSACTIONAL`, `BASIC_HEADER`, `BASIC_ITEM`, `BASIC_MASTER_DATA`, `BASIC_CONFIGURATION`, `BASIC_CALENDAR`, `BASIC_TARGET`, `BASIC_FLAT_SOURCE`, `BASIC_PARAMETERIZED` | 2023, 2025 | `@VDM.viewType: #BASIC`, CURR/CUKY & QUAN/UNIT semantics, PKs, `code_skeleton`, `cast_rules` |
| **TEXT** | `TEXT_LANGUAGE_DEPENDENT`, `TEXT_LANGUAGE_INDEPENDENT`, `TEXT_COMPOSITE_KEY` | 2023, 2025 | `@ObjectModel.dataCategory: #TEXT`, `@Semantics.text`, `@Semantics.language` (when lang-dependent) |
| **DIMENSION** | `DIMENSION_STANDARD`, `DIMENSION_WITH_TEXT`, `DIMENSION_WITH_ASSOCIATIONS`, `DIMENSION_HIERARCHICAL`, `DIMENSION_CALENDAR` | 2023, 2025 | `@Analytics.dataCategory: #DIMENSION`, `@ObjectModel.representativeKey`, `_Text` association |
| **COMPOSITE / HELPER** | `COMPOSITE_JOIN`, `COMPOSITE_MULTI_SOURCE`, `COMPOSITE_HELPER`, `COMPOSITE_PRE_AGGREGATION`, `COMPOSITE_UNION`, `COMPOSITE_SNAPSHOT`, `COMPOSITE_RECONCILIATION`, `COMPOSITE_PARAMETERIZED` | 2023, 2025 | `@VDM.viewType: #COMPOSITE`, join/union alignment, parameter forwarding, fan-out prevention |
| **CUBE** | `CUBE_STANDARD`, `CUBE_MULTI_SOURCE`, `CUBE_PARAMETERIZED`, `CUBE_CURRENCY_CONVERSION`, `CUBE_QUANTITY_CONVERSION`, `CUBE_AGING`, `CUBE_SNAPSHOT`, `CUBE_RESTRICTED_MEASURES`, `CUBE_ACTUAL_TARGET`, `CUBE_RECONCILIATION` | 2023, 2025 | `@Analytics.dataCategory: #CUBE`, `@Aggregation.default: #SUM`, `CURRENCY_CONVERSION`, no `NDIV0` |
| **CONSUMPTION** | `CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY`, `CONSUMPTION_CLASSIC_ANALYTICAL_QUERY` (2023), `CONSUMPTION_PARAMETERIZED_QUERY`, `CONSUMPTION_FORMULA_MEASURES`, `CONSUMPTION_DISTINCT_COUNT`, `CONSUMPTION_TIME_COMPARISON`, `CONSUMPTION_RESTRICTED_MEASURES` | 2023, 2025 (Classic 2023 only) | `provider contract analytical_query`, `ratio_of`, `exceptionAggregationSteps` (`#COUNT_DISTINCT`) |
| **DCL** | `DCL_CUBE_AUTHORIZATION`, `DCL_QUERY_AUTHORIZATION`, `DCL_INHERITED_AUTHORIZATION`, `DCL_PFCG_AUTHORIZATION` | 2023, 2025 | `@MappingRole: true`, `define role`, `grant select on`, PFCG/inherited conditions |

## Verification Commands (Run in Windows CMD)
```cmd
python -m pytest backend\tests\test_annotation_selection.py -vv
python scripts\export_generation_prompts.py
```
