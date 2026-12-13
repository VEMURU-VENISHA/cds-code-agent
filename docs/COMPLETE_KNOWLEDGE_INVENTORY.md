# COMPLETE KNOWLEDGE INVENTORY AUDIT

Generated: 2026-12-13T13:04:35.802160+00:00
Scope: Read-only audit of all consolidated knowledge bases (`sap_cds_*`) and runtime Python registries (`backend/app/knowledge/`).

---

## 1. Two-Tier Knowledge Architecture (Consolidated JSON vs Runtime Python Registries)

The CDS Generation Agent stores knowledge in **two distinct layers**:
1. **Consolidated External/Documentation JSON Corpus (`sap_cds_knowledge_base/master_knowledge.json`)**:
   - **Total canonical records**: **390** across **27** categories (`knowledge_manifest.json` v`1.0.0`), consolidated from `sap_cds_annotation_knowledge` (**102** records) and `sap_cds_technical_knowledge` (**288** records).
   - **Runtime loader**: [`UnifiedKnowledgeLoader`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/unified_loader.py) loads `master_knowledge.json` in `CONSOLIDATED` mode (or falls back to `ARCHIVE_FALLBACK`).
2. **Runtime Python Knowledge Registries (`backend/app/knowledge/*.py`)**:
   - Unified via [`KnowledgeBaseService`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/registry_service.py), providing **50** structured `KnowledgeRule` objects across 18 sub-registries, **39** `FormulaDefinition` records (`FormulaRegistry` / `FormulaCompiler`), **22** `KnownErrorEntry` items (`errors_registry.py`), **16** `PARAMETER_CATALOG` entries (`parameters_registry.py`), **28** `CDS_FUNCTION_SIGNATURES` (`functions_expressions_registry.py`), **21** `ABAP_DATA_TYPES` (plus **20** `CAST_MATRIX` source rules, **22** types total in `datatypes_casts_registry.py`), and **12** `CDS_OBJECT_TYPE_MATRIX` + **13** `EXPRESSION_CONTEXT_MATRIX` entries (`compatibility_engine.py`), plus `semantic_decision_engine.py` and `release_context.py`.
   - Note: `backend/app/knowledge/semantic_decisions_registry.py`, `error_knowledge.py`, and `object_types_registry.py` do **not** exist under those names; actual implementations are [`semantic_decision_engine.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/semantic_decision_engine.py), [`errors_registry.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/errors_registry.py), and [`compatibility_engine.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/compatibility_engine.py).

---

## 2. Consolidated `master_knowledge.json` Schema & Exact Breakdown (390 Records)

Verified keys on all 390 `canonical_records`:
`canonical_id`, `original_record_ids`, `name`, `category`, `source_library`, `applicable_releases`, `verification_status`, `evidence_ids`, `payload` (plus `applicable_cds_layers` & `applicable_entity_types` present on the **102** `ANNOTATION` records).

### Global Aggregates
- **Total Records**: **390** (`duplicates_removed`: `0`, remaining `(category, name, release)` duplicates: `0`).
- **Source Libraries**: `sap_cds_annotation_knowledge` (**102**), `sap_cds_technical_knowledge` (**288**).
- **Releases**: `2023` (**196** records), `2025` (**194** records).
  - **2023-only (2 annotations)**: `@Analytics.query` and `@ObjectModel.representativeKey` (marked `"NOT_EXTRACTED"` in `sap_cds_annotation_knowledge/comparison/annotation_compatibility_matrix.json` for 2025; disk `CODE_TEMPLATE` IDs `tech_*_2023` vs `tech_*_2025` exist 6 per release with identical `code_skeleton` strings).
- **Verification & ADT Status**:
  - `verification_status`: `DOCUMENTATION_VERIFIED` = **390 / 390**
  - `payload.documentation_verified`: `True` = **390 / 390**
  - `payload.adt_verified`: `False` = **390 / 390** (**0 live SAP ADT-verified records**)
  - Missing `evidence_ids`: **0 / 390**
- **Graph Knowledge Companion (`graph_nodes` & `graph_edges`)**:
  - **25** `graph_nodes` and **10** `graph_edges` stored separately in `master_knowledge.json`. All 25 nodes are tagged **`EXTERNAL_UNVERIFIED`** because `sap_cds_graph_knowledge/README.md` reports `BLOCKED_MISSING_SOURCE` (`abap_cds_knowledge_graph.yaml` missing).
- **Known Conflicts (`conflicts` in `master_knowledge.json`)**:
  - **1 recorded conflict**: `view_entity_delta.remove.@Semantics.currencyCode` vs `semantics_currencyCode` — external YAML claims `@Semantics.currencyCode` is removed in View Entities, whereas S/4HANA View Entities retain `@Semantics.currencyCode: true`. Marked `CONFLICTING_KNOWLEDGE` in `node_mapping.json` and `RESOLVED_BY_OBJECT_TYPE` (`DOCUMENTATION_VERIFIED`) in `reports/conflicting_knowledge.json` citing `https://help.sap.com/doc/abapdocu_latest_index_htm/latest/en-US/abencds_entity_annotations_semantics.htm`, yet `consolidate.py` still flags `conflict_count: 1` and `s4hana_2025/templates/cube_view_entity.json` retains `@Semantics.currencyCode: true`.

### Consolidated Records by Category & Release
| Category | Applicable Release | Record Count |
|---|---|---:|
| `ACTIVATION_ERROR` | 2023 | 6 |
| `ACTIVATION_ERROR` | 2025 | 6 |
| `ANALYTICAL_AGGREGATION` | 2023 | 2 |
| `ANALYTICAL_AGGREGATION` | 2025 | 2 |
| `ANNOTATION` | 2023 | 52 |
| `ANNOTATION` | 2025 | 50 |
| `ARITHMETIC_RULE` | 2023 | 2 |
| `ARITHMETIC_RULE` | 2025 | 2 |
| `ASSOCIATION_RULE` | 2023 | 2 |
| `ASSOCIATION_RULE` | 2025 | 2 |
| `CALCULATED_MEASURE` | 2023 | 3 |
| `CALCULATED_MEASURE` | 2025 | 3 |
| `CALCULATED_UNIT_RULE` | 2023 | 2 |
| `CALCULATED_UNIT_RULE` | 2025 | 2 |
| `CARDINALITY_RULE` | 2023 | 2 |
| `CARDINALITY_RULE` | 2025 | 2 |
| `CASE_RULE` | 2023 | 2 |
| `CASE_RULE` | 2025 | 2 |
| `CASTING_RULE` | 2023 | 8 |
| `CASTING_RULE` | 2025 | 8 |
| `CLASSIC_QUERY_FORMULA` | 2023 | 2 |
| `CLASSIC_QUERY_FORMULA` | 2025 | 2 |
| `CODE_TEMPLATE` | 2023 | 6 |
| `CODE_TEMPLATE` | 2025 | 6 |
| `CURRENCY_RULE` | 2023 | 2 |
| `CURRENCY_RULE` | 2025 | 2 |
| `DATA_TYPE` | 2023 | 19 |
| `DATA_TYPE` | 2025 | 19 |
| `EXCEPTION_AGGREGATION` | 2023 | 1 |
| `EXCEPTION_AGGREGATION` | 2025 | 1 |
| `FORMULA_FUNCTION` | 2023 | 3 |
| `FORMULA_FUNCTION` | 2025 | 3 |
| `FUNCTION` | 2023 | 23 |
| `FUNCTION` | 2025 | 23 |
| `JOIN_RULE` | 2023 | 2 |
| `JOIN_RULE` | 2025 | 2 |
| `KPI` | 2023 | 30 |
| `KPI` | 2025 | 30 |
| `PARAMETER` | 2023 | 3 |
| `PARAMETER` | 2025 | 3 |
| `PROJECTION_FORMULA` | 2023 | 1 |
| `PROJECTION_FORMULA` | 2025 | 1 |
| `QUANTITY_RULE` | 2023 | 2 |
| `QUANTITY_RULE` | 2025 | 2 |
| `RESTRICTED_MEASURE` | 2023 | 2 |
| `RESTRICTED_MEASURE` | 2025 | 2 |
| `SEMANTIC_RULE` | 2023 | 12 |
| `SEMANTIC_RULE` | 2025 | 12 |
| `SESSION_FIELD` | 2023 | 2 |
| `SESSION_FIELD` | 2025 | 2 |
| `SQL_AGGREGATION` | 2023 | 2 |
| `SQL_AGGREGATION` | 2025 | 2 |
| `TYPED_LITERAL` | 2023 | 3 |
| `TYPED_LITERAL` | 2025 | 3 |

---

## 3. Knowledge Repositories Inspected
1. **`sap_cds_annotation_knowledge/`**: 102 documentation-verified annotations (52 for 2023, 50 for 2025), 0 structural errors, 0 ADT-verified; sources: `https://help.sap.com/doc/abapdocu_758_index_htm/7.58/en-US/index.htm` (`src_abap_758`), `https://help.sap.com/s4hana_op_2025` (`src_s4_2025`).
2. **`sap_cds_technical_knowledge/`**: 288 records across `s4hana_2023` (144) and `s4hana_2025` (144), including 12 `CODE_TEMPLATE` JSON files (`6` per release, byte-identical skeletons between 2023 and 2025), 23 functions × 2 releases, 19 data types × 2 releases, 8 casting rules × 2 releases, 30 KPIs × 2 releases, 12 semantic rules × 2 releases, 6 activation errors × 2 releases, `adt_verified=false` everywhere.
3. **`sap_cds_graph_knowledge/`**: `BLOCKED_MISSING_SOURCE` (`abap_cds_knowledge_graph.yaml` absent); 25 `EXTERNAL_UNVERIFIED` nodes, 10 edges, 1 mapped conflict.
4. **`sap_cds_release_knowledge/`**: `release_mapping.json` (2023 = ABAP 7.58 / SAP_BASIS 758; 2025 = ABAP 8.16 / SAP_BASIS 816, kernel `UNKNOWN`), `inaccessible_sources.json` (`https://me.sap.com/` gated behind SAP S-user login, untouched per policy), `validation_results.json` (8 valid files, 16 records, 0 duplicate IDs), extractor scripts.
5. **`sap_cds_knowledge_base/`**: Consolidator (`consolidate.py`), validator (`validate_knowledge.py`), `master_knowledge.json` (`390` canonical records), `knowledge_index.json` (`27` categories), `knowledge_manifest.json`, `deduplication_report.json` (`0` removed), `conflicting_knowledge.json`.

---

## 4. Runtime Python Registries (`backend/app/knowledge/`)

### 50 Structured Rules by Registry
| Registry Key | Rule Count | Sample Rule IDs |
|---|---:|---|
| `aggregation` | 1 | `AGG_NO_SUM_ON_RATIOS_OR_IDS` |
| `annotations` | 26 | `ANN_HEADER_ENDUSERTEXT_LABEL`, `ANN_HEADER_VDM_VIEWTYPE`, `ANN_HEADER_ANALYTICS_CUBE`, `ANN_HEADER_ANALYTICS_INTERNAL_NAME`, `ANN_HEADER_OBJECTMODEL_MODELING_PATTERN_CUBE`... |
| `architecture` | 1 | `ARCH_CUBE_ENTITY_PREFERENCE` |
| `associations` | 1 | `ASSOC_VERIFY_TARGET_AND_KEYS` |
| `authorization` | 1 | `AUTH_NO_SILENT_DISABLE` |
| `calculated_units` | 1 | `CALC_UNIT_NO_UNVERIFIED_SYNTHETIC` |
| `cast_compatibility` | 2 | `CAST_NO_CUKY_ARBITRARY`, `CAST_NO_DIRECT_CURR_TO_DECFLOAT34` |
| `currency` | 2 | `CURR_CONVERTED_TARGET_REF`, `CURR_NO_MIXED_SUM_WITHOUT_KEY` |
| `data_types` | 2 | `DT_CURR_REQUIRES_CUKY_REF`, `DT_QUAN_REQUIRES_UNIT_REF` |
| `expressions` | 1 | `EXPR_CASE_MEASURE_BRANCHES` |
| `functions` | 2 | `FUNC_NO_NDIV0_IN_DDL`, `FUNC_CURRENCY_CONVERSION` |
| `grain` | 1 | `GRAIN_EXPLICIT_DECLARATION` |
| `joins` | 1 | `JOIN_PREVENT_ROW_MULTIPLICATION` |
| `naming` | 1 | `NAMING_CUSTOMER_CUBE_CONVENTION` |
| `parameters` | 4 | `PARAM_DISPLAY_CURRENCY`, `PARAM_EXCHANGE_RATE_TYPE`, `PARAM_REPORTING_PERIOD_DEFERRAL`, `PARAM_SOURCE_FORWARDING` |
| `quantity` | 1 | `QUAN_UNIT_COMPATIBILITY` |
| `sap_release_compatibility` | 1 | `COMPAT_NO_DATASPHERE_OR_S3X` |
| `typed_literals` | 1 | `EXPR_TYPED_LITERALS_REQUIRED` |

### Domain Catalogs & Compatibility Storage
- **Annotations**: [`annotations_registry.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/annotations_registry.py) holds **26** governance rules (`annotations` key in `KnowledgeBaseService`, plus 21 internal `KnowledgeRule` defs & `resolve_aggregation_annotation_name()`), while compatibility filtering merges 2023 (`51`) / 2025 (`49`) consolidated annotations (`CompatibilityEngine.check_annotation_compatibility()`).
- **Parameters**: [`parameters_registry.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/parameters_registry.py) defines **16** `PARAMETER_CATALOG` specs (`P_DisplayCurrency`, `P_ExchangeRateType`, `P_ExchangeRateDate`, `P_KeyDate`, `P_Date`, `P_StartDate`, `P_EndDate`, `P_CurrentYear`, `P_PreviousYear`, `P_PriorYear`, `P_YTDDate`, `P_CompanyCode`, `P_ControllingArea`, `P_Language`, `P_UnitOfMeasure`, `P_FiscalYear`), `ParameterDependencyPlanner`, and **4** parameter forwarding rules.
- **Formulas**: [`formulas_registry.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/formulas_registry.py) defines **39** `FormulaDefinition` records, `FormulaCompiler` (lowering to SAP 2023/2025 expressions), and `get_formula_documentation_audit()` (**7** audited formula patterns — all marked `requires_sap_syntax_verification=True`).
- **Functions & Expressions**: [`functions_expressions_registry.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/functions_expressions_registry.py) defines **28** `CDS_FUNCTION_SIGNATURES` (`NDIV0` explicitly marked SQL-unsupported in CDS DDL view entities; allowed only in analytical formula contexts or replaced by `ratio_of`/`CASE`) plus `EXPRESSION_CONTEXT_MATRIX` (**13** contexts in `CompatibilityEngine`).
- **Data Types & Casts**: [`datatypes_casts_registry.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/datatypes_casts_registry.py) stores **21** `ABAP_DATA_TYPES` (and 20 `CAST_MATRIX` sources, explicitly blocking direct `CURR -> DECFLOAT34` cast without `curr_to_decfloat_amount()` or `DECIMAL` intermediate).
- **Currency, Quantity & Aggregation Semantics**: [`currency_quantity_aggregation_registry.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/currency_quantity_aggregation_registry.py) + [`semantic_decision_engine.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/semantic_decision_engine.py) enforce `CURR->CUKY`, `QUAN->UNIT`, `CalcPriceUnit` (`dd_cds_calculated_unit` via `@Semantics.quantity.unitOfMeasure`), `#SUM` vs `#NONE` non-additivity, and `#COUNT_DISTINCT` exception aggregation.
- **Authorization & Governance**: [`architecture_governance_rules.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/architecture_governance_rules.py) (`7` rules) + `MultiLayerArchitecturePlanner` + `validate_contract_and_lineage()` prohibit silent `#CHECK -> #NOT_REQUIRED` downgrades, invented PFCG objects, or unresolved DCL inheritance.

### Formula Documentation Audit Status (All 7 Entries Require Live S3D Syntax Verification)
| Feature | Releases | Supported Context | Verification Status | Requires SAP Verification | Official Reference |
|---|---|---|---|---:|---|
| `ratio_of( portion => ..., total => ... )` | 2023, 2025 | `TRANSIENT_ANALYTICAL_QUERY (define transient view entity ... provider contract analytical_query)` | `DOCUMENTATION_VERIFIED` | `True` | ABAP CDS Analytical Projection Views — ratio_of Built-In Analytical Scalar Function |
| `NDIV0( expr )` | 2023 | `Classic @AnalyticsDetails.query.formula annotation string on DDIC-based @Analytics.query: true view` | `DOCUMENTATION_VERIFIED` | `True` | SAP BW / Classic CDS Analytical Query @AnalyticsDetails.query.formula Operators |
| `CURR_TO_DECFLOAT_AMOUNT( curr )` | 2023, 2025 | `['ABAP_CDS_SELECT_LIST', 'TRANSIENT_ANALYTICAL_QUERY']` | `DOCUMENTATION_VERIFIED` | `True` | ABAP CDS Amount Conversion Function curr_to_decfloat_amount |
| `GET_NUMERIC_VALUE( curr_or_quan )` | 2023, 2025 | `['ABAP_CDS_SELECT_LIST', 'TRANSIENT_ANALYTICAL_QUERY']` | `REQUIRES_SAP_SYNTAX_VERIFICATION` | `True` | ABAP CDS Numeric Conversion Function get_numeric_value (Reference & DDIC check advised) |
| `@AnalyticsDetails.exceptionAggregationSteps (#COUNT_DISTINCT)` | 2023, 2025 | `['TRANSIENT_ANALYTICAL_QUERY', 'CLASSIC_ANALYTICAL_QUERY']` | `DOCUMENTATION_VERIFIED` | `True` | SAP AnalyticsDetails Exception Aggregation Annotation Contract |
| `virtual <Unit> : dd_cds_calculated_unit & % unit` | 2023, 2025 | `['TRANSIENT_ANALYTICAL_QUERY']` | `REQUIRES_SAP_SYNTAX_VERIFICATION` | `True` | SAP CDS Analytical Query Calculated Unit Element (dd_cds_calculated_unit) |
| `$projection.<Element> & Parameterized Projection` | 2023, 2025 | `['VIEW_ENTITY', 'TRANSIENT_ANALYTICAL_QUERY']` | `DOCUMENTATION_VERIFIED` | `True` | ABAP CDS Projection View $projection Path & Parameters |
