# TEMPLATE PROVENANCE MATRIX

Generated: 2026-12-13T13:04:35.803662+00:00
Methodology: Strictly verified against [`template_registry.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/template_registry.py), [`reference_importer.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/reference_importer.py), [`REFERENCE_IMPORT_REPORT.json`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/docs/REFERENCE_IMPORT_REPORT.json), `reference_archives/*.zip`, and `sap_cds_technical_knowledge/`. Zero fabricated origins; unattributed individual templates are explicitly flagged as `UNKNOWN`.

---

## 1. Provenance Summary & Key Findings

1. **All 47 Runtime Templates Are Defined in Python** inside [`build_default_templates()`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/template_registry.py#L447-L504) via helper `_t(...)`.
2. **Exact Disk JSON Enrichment (5 / 47 Templates)**: [`TemplateRegistry._enrich_from_disk_templates()`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/template_registry.py#L516-L545) merges `sap_cds_technical_knowledge/s4hana_{2023,2025}/templates/*.json` onto **5** registered IDs:
   - `BASIC_TRANSACTIONAL` <- `basic_view_entity.json` (`ev_tech_functions`, `ev_tech_s4_2025`)
   - `TEXT_LANGUAGE_DEPENDENT` <- `text_view.json` (`ev_tech_functions`, `ev_tech_s4_2025`)
   - `DIMENSION_STANDARD` <- `dimension_view.json` (`ev_tech_functions`, `ev_tech_s4_2025`)
   - `CUBE_STANDARD` <- `cube_view_entity.json` (`ev_tech_functions`, `ev_tech_types_cast`, `ev_tech_s4_2025`)
   - `CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY` <- `analytical_projection.json` (`ev_tech_functions`, `ev_tech_s4_2025`)
   - **Important Gap**: The 6th disk JSON (`consumption_query.json` in both 2023 and 2025) is **NOT mapped** into `CONSUMPTION_CLASSIC_ANALYTICAL_QUERY` or any other runtime `TemplateSpec`.
3. **Structural Reference Association (`_LAYER_DEFAULTS`) vs Direct Code Extraction**:
   - `_LAYER_DEFAULTS[layer]["refs"]` in `template_registry.py` attaches **layer-wide** reference file pointers (some using `...` path shorthand) and `_t(...)` attaches **global** `documentation_evidence` strings across all 47 templates (`https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html`, `https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract`, `sap_cds_technical_knowledge`, `sap_cds_annotation_knowledge`).
   - Direct extraction from `Sales Performance-1.zip` or `Collections_Spec_Package.zip` into the remaining 42 individual Python `TemplateSpec` definitions is **NOT recorded** in code/metadata; therefore, their per-template original authorship beyond Python authoring + layer-wide pattern association is recorded as `UNKNOWN`.

---

## 2. Reference Archive Inventory (`Sales Performance-1.zip` & `Collections_Spec_Package.zip`)

### A. `reference_archives/Sales Performance-1.zip` -> `reference_examples/imported/sales_performance/`
- **Extracted files**: **85** | **CDS/DCL Objects**: **85** (`ddic_fixture_count`: 0, `spec_documents`: 0)
- **Layer breakdown**: `BASIC`: 23 (22 `1basic/` + `42_ZI_SP_YearHelper`), `TEXT`: 16 (`2text/`), `DIMENSION`: 16 (`3dimensions/`), `COMPOSITE`: 4 (`4compositecube/`), `CUBE`: 5 (`4compositecube/`, `Analyticsqueriesnew(up)/`), `CONSUMPTION`: 15 (`5analyticqueries/` + `Analyticsqueriesnew(up)/`), `DCL`: 6.
- **Object types**: `CDS_VIEW_ENTITY`: 64, `TRANSIENT_ANALYTICAL_QUERY`: 10, `CLASSIC_ANALYTICAL_QUERY`: 5, `DCL_ACCESS_CONTROL`: 6.
- **`original_vs_corrected` Variant Pairs (5 pairs in `Sales Performance/Analyticsqueriesnew(up)/`)**:
  (Note: `_compare_original_vs_corrected()` in `reference_importer.py` sorts filenames by `(len(name), name)`, so shorter filenames like `ZC_SalesPerformanceQuery.txt` (`TRANSIENT_ANALYTICAL_QUERY`) vs `ZC_SalesPerformanceQuery1.txt` (`CLASSIC_ANALYTICAL_QUERY`) reflect Classic-vs-Transient migration rather than git blame.)

| File A | File B | Diff Lines | Key Structural Pattern |
|---|---|---:|---|
| `Sales Performance/Analyticsqueriesnew(up)/ZC_SalesBillingDetailQuery1.txt` (`CONSUMPTION/CLASSIC_ANALYTICAL_QUERY`) | `Sales Performance/Analyticsqueriesnew(up)/ZC_SalesBillingDetailQuery(Transient).txt` (`CONSUMPTION/TRANSIENT_ANALYTICAL_QUERY`) | 28 | Classic (`define view entity ... @Analytics.query: true`) vs Transient (`define transient view entity ... provider contract analytical_query`) |
| `Sales Performance/Analyticsqueriesnew(up)/ZC_SalesCustRetentionQuery.txt` (`CONSUMPTION/TRANSIENT_ANALYTICAL_QUERY`) | `Sales Performance/Analyticsqueriesnew(up)/ZC_SalesCustRetentionQuery1.txt` (`CONSUMPTION/CLASSIC_ANALYTICAL_QUERY`) | 271 | Classic (`define view entity ... @Analytics.query: true`) vs Transient (`define transient view entity ... provider contract analytical_query`) |
| `Sales Performance/Analyticsqueriesnew(up)/ZC_SalesPerformanceQuery.txt` (`CONSUMPTION/TRANSIENT_ANALYTICAL_QUERY`) | `Sales Performance/Analyticsqueriesnew(up)/ZC_SalesPerformanceQuery1.txt` (`CONSUMPTION/CLASSIC_ANALYTICAL_QUERY`) | 29 | Classic (`define view entity ... @Analytics.query: true`) vs Transient (`define transient view entity ... provider contract analytical_query`) |
| `Sales Performance/Analyticsqueriesnew(up)/ZC_SalesProductMarginQuery.txt` (`CONSUMPTION/TRANSIENT_ANALYTICAL_QUERY`) | `Sales Performance/Analyticsqueriesnew(up)/ZC_SalesProductMarginQuery1.txt` (`CONSUMPTION/CLASSIC_ANALYTICAL_QUERY`) | 26 | Classic (`define view entity ... @Analytics.query: true`) vs Transient (`define transient view entity ... provider contract analytical_query`) |
| `Sales Performance/Analyticsqueriesnew(up)/ZC_SalesTargetQuery.txt` (`CONSUMPTION/TRANSIENT_ANALYTICAL_QUERY`) | `Sales Performance/Analyticsqueriesnew(up)/ZC_SalesTargetQuery1.txt` (`CONSUMPTION/CLASSIC_ANALYTICAL_QUERY`) | 189 | Classic (`define view entity ... @Analytics.query: true`) vs Transient (`define transient view entity ... provider contract analytical_query`) |

### B. `reference_archives/Collections_Spec_Package.zip` -> `reference_examples/imported/collections/`
- **Extracted files**: **117** | **CDS/DCL Objects**: **30** | **DDIC Fixtures**: **33** | **Spec Docs**: **21**
- **Layer breakdown**: `BASIC`: 6, `TEXT`: 4, `DIMENSION`: 7, `COMPOSITE`: 4 (`ZI_COL_ArItemAnalysis`, `ZI_COL_ArMonthlySnapshot`, `ZI_COL_CollectionsFact`, `ZI_COL_CustInvoiceItem`), `CUBE`: 2 (`ZI_COL_ArItemCube`, `ZI_COL_CollectionsCube`), `CONSUMPTION`: 3 (`ZC_COL_ArItemQry`, `ZC_COL_CollectionsQry`, `ZC_COL_CollectionsTQ`), `DCL`: 4 (`ZC_COL_Queries`, `ZI_COL_ArItemCube`, `ZI_COL_CollectionsCube`, `ZI_COL_InternalViews`).
- **Misclassification Defect in `reference_importer.py`**: `ZC_COL_CollectionsQry.asddls` uses classic `define view ZC_COL_CollectionsQry` + `@Analytics.query: true` (`@AbapCatalog.sqlViewName: 'ZCCOLCOLLQRY'`), yet `_infer_layer_and_type()` classified it as `TRANSIENT_ANALYTICAL_QUERY` due to a comment on line 8 mentioning `transient view entity, provider contract analytical_query`.

### C. Standalone Local Pattern
- `reference_examples/sales_cube_reference_pattern.asddls` (`ZI_SalesCubePattern` — annotated Cube reference pattern referenced in `_LAYER_DEFAULTS["CUBE"]`).

---

## 3. Complete 47-Template Provenance Matrix

| Template ID | Layer | Provenance Classification | 2023 Disk JSON | Python Definition Location |
|---|---|---|---|---|
| `BASIC_TRANSACTIONAL` | `BASIC` | `MULTIPLE_SOURCES (PYTHON_TEMPLATE_REGISTRY + DISK_TECHNICAL_JSON_2023_2025 + LAYER_DEFAULT_REF_ASSOCIATION)` | `sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json` | `backend/app/knowledge/template_registry.py:L451` |
| `BASIC_HEADER` | `BASIC` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L452` |
| `BASIC_ITEM` | `BASIC` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L453` |
| `BASIC_MASTER_DATA` | `BASIC` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L454` |
| `BASIC_CONFIGURATION` | `BASIC` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L455` |
| `BASIC_CALENDAR` | `BASIC` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L456` |
| `BASIC_TARGET` | `BASIC` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L457` |
| `BASIC_FLAT_SOURCE` | `BASIC` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L458` |
| `BASIC_PARAMETERIZED` | `BASIC` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L459` |
| `TEXT_LANGUAGE_DEPENDENT` | `TEXT` | `MULTIPLE_SOURCES (PYTHON_TEMPLATE_REGISTRY + DISK_TECHNICAL_JSON_2023_2025 + LAYER_DEFAULT_REF_ASSOCIATION)` | `sap_cds_technical_knowledge/s4hana_2023/templates/text_view.json` | `backend/app/knowledge/template_registry.py:L461` |
| `TEXT_LANGUAGE_INDEPENDENT` | `TEXT` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L462` |
| `TEXT_COMPOSITE_KEY` | `TEXT` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L463` |
| `DIMENSION_STANDARD` | `DIMENSION` | `MULTIPLE_SOURCES (PYTHON_TEMPLATE_REGISTRY + DISK_TECHNICAL_JSON_2023_2025 + LAYER_DEFAULT_REF_ASSOCIATION)` | `sap_cds_technical_knowledge/s4hana_2023/templates/dimension_view.json` | `backend/app/knowledge/template_registry.py:L465` |
| `DIMENSION_WITH_TEXT` | `DIMENSION` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L466` |
| `DIMENSION_WITH_ASSOCIATIONS` | `DIMENSION` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L467` |
| `DIMENSION_CALENDAR` | `DIMENSION` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L468` |
| `DIMENSION_HIERARCHICAL` | `DIMENSION` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L469` |
| `COMPOSITE_JOIN` | `COMPOSITE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L471` |
| `COMPOSITE_UNION` | `COMPOSITE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L472` |
| `COMPOSITE_PRE_AGGREGATION` | `COMPOSITE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L473` |
| `COMPOSITE_SNAPSHOT` | `COMPOSITE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L474` |
| `COMPOSITE_HELPER` | `HELPER` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L475` |
| `COMPOSITE_PARAMETERIZED` | `COMPOSITE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L476` |
| `COMPOSITE_RECONCILIATION` | `COMPOSITE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L477` |
| `COMPOSITE_MULTI_SOURCE` | `COMPOSITE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L478` |
| `CUBE_STANDARD` | `CUBE` | `MULTIPLE_SOURCES (PYTHON_TEMPLATE_REGISTRY + DISK_TECHNICAL_JSON_2023_2025 + LAYER_DEFAULT_REF_ASSOCIATION)` | `sap_cds_technical_knowledge/s4hana_2023/templates/cube_view_entity.json` | `backend/app/knowledge/template_registry.py:L480` |
| `CUBE_PARAMETERIZED` | `CUBE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L481` |
| `CUBE_CURRENCY_CONVERSION` | `CUBE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L482` |
| `CUBE_QUANTITY_CONVERSION` | `CUBE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L483` |
| `CUBE_ACTUAL_TARGET` | `CUBE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L484` |
| `CUBE_SNAPSHOT` | `CUBE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L485` |
| `CUBE_RECONCILIATION` | `CUBE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L486` |
| `CUBE_AGING` | `CUBE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L487` |
| `CUBE_MULTI_SOURCE` | `CUBE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L488` |
| `CUBE_RESTRICTED_MEASURES` | `CUBE` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L489` |
| `CONSUMPTION_CLASSIC_ANALYTICAL_QUERY` | `CONSUMPTION` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L491` |
| `CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY` | `CONSUMPTION` | `MULTIPLE_SOURCES (PYTHON_TEMPLATE_REGISTRY + DISK_TECHNICAL_JSON_2023_2025 + LAYER_DEFAULT_REF_ASSOCIATION)` | `sap_cds_technical_knowledge/s4hana_2023/templates/analytical_projection.json` | `backend/app/knowledge/template_registry.py:L492` |
| `CONSUMPTION_PARAMETERIZED_QUERY` | `CONSUMPTION` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L493` |
| `CONSUMPTION_RESTRICTED_MEASURES` | `CONSUMPTION` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L494` |
| `CONSUMPTION_FORMULA_MEASURES` | `CONSUMPTION` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L495` |
| `CONSUMPTION_EXCEPTION_AGGREGATION` | `CONSUMPTION` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L496` |
| `CONSUMPTION_DISTINCT_COUNT` | `CONSUMPTION` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L497` |
| `CONSUMPTION_TIME_COMPARISON` | `CONSUMPTION` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L498` |
| `DCL_PFCG_AUTHORIZATION` | `DCL` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L500` |
| `DCL_INHERITED_AUTHORIZATION` | `DCL` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L501` |
| `DCL_CUBE_AUTHORIZATION` | `DCL` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L502` |
| `DCL_QUERY_AUTHORIZATION` | `DCL` | `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)` | `NONE` | `backend/app/knowledge/template_registry.py:L503` |

*All 47 templates share global `documentation_evidence` references to:*
- `https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html`
- `https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract`
- `https://help.sap.com/doc/abapdocu_758_index_htm/7.58/en-US/index.htm` (`src_abap_758`, Release `2023`)
- `https://help.sap.com/s4hana_op_2025` (`src_s4_2025`, Release `2025`)
