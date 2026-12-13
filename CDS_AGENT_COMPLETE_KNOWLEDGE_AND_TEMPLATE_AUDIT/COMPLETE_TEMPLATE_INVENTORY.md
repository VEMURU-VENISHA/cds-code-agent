# COMPLETE CDS TEMPLATE INVENTORY (ALL 47 REGISTERED TEMPLATES)

Generated: 2026-12-13T13:04:35.808297+00:00
Source of Truth: [`template_registry.py`](file:///c:/Users/vsrik/OneDrive/Desktop/venisha/yash/cds-code-agent/cds-code-agent/backend/app/knowledge/template_registry.py) + `sap_cds_technical_knowledge/s4hana_{2023,2025}/templates/*.json` + `backend/app/generators/multi_layer_renderer.py`.

---

## 1. Registered Templates vs Disk-Based JSON Templates Comparison

1. **Duplicate / Two-Source Template Representation Exists**:
   - Runtime holds **47 Python `TemplateSpec` objects** in `TemplateRegistry` (`BASIC`: 9, `TEXT`: 3, `DIMENSION`: 5, `COMPOSITE`/`HELPER`: 8, `CUBE`: 10, `CONSUMPTION`: 8, `DCL`: 4).
   - Disk holds **12 JSON files** (6 for `s4hana_2023` + 6 for `s4hana_2025`), also mirrored into `master_knowledge.json` as 12 `CODE_TEMPLATE` records.
   - All 6 disk pairs (`2023` vs `2025`) have **byte-identical `code_skeleton` and `placeholders`** across both releases, and ALL carry `adt_verified: false`.
   - At runtime, `TemplateRegistry._enrich_from_disk_templates()` loops `2023` then `2025` over **5 mappings**, meaning the **2025 JSON skeleton overwrites 2023** (note: `s4hana_2025/templates/cube_view_entity.json` still emits `@Semantics.currencyCode: true`), while **`consumption_query.json` is never loaded**.
   - Meanwhile, **`MultiLayerDeterministicRenderer`** does **not** execute Jinja/string substitution against `TemplateSpec.code_skeleton`: it constructs CDS DDL procedurally in Python (consulting only `COMPOSITE_PRE_AGGREGATION`, `TEXT_LANGUAGE_INDEPENDENT`, and `COMPOSITE_UNION` flags on `obj.template_candidates`). Gemini receives a stripped subset of selected `TemplateSpec` fields in **Section F** of `prompt_builders.py`.

| Disk File Path | Mapped Runtime Template ID | 2023 vs 2025 Equivalence | Runtime Load Status |
|---|---|---|---|
| `s4hana_{2023,2025}/templates/basic_view_entity.json` | `BASIC_TRANSACTIONAL` | YES (byte-identical 2023 vs 2025 skeletons) | `LOADED (2025 overwrites 2023 skeleton)` |
| `s4hana_{2023,2025}/templates/text_view.json` | `TEXT_LANGUAGE_DEPENDENT` | YES (byte-identical 2023 vs 2025 skeletons) | `LOADED (2025 overwrites 2023 skeleton)` |
| `s4hana_{2023,2025}/templates/dimension_view.json` | `DIMENSION_STANDARD` | YES (byte-identical 2023 vs 2025 skeletons) | `LOADED (2025 overwrites 2023 skeleton)` |
| `s4hana_{2023,2025}/templates/cube_view_entity.json` | `CUBE_STANDARD` | YES (byte-identical 2023 vs 2025 skeletons) | `LOADED (2025 overwrites 2023 skeleton)` |
| `s4hana_{2023,2025}/templates/analytical_projection.json` | `CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY` | YES (byte-identical 2023 vs 2025 skeletons) | `LOADED (2025 overwrites 2023 skeleton)` |
| `s4hana_{2023,2025}/templates/consumption_query.json` | `UNMAPPED (NOT CONSUMPTION_CLASSIC_ANALYTICAL_QUERY)` | YES (byte-identical 2023 vs 2025 skeletons) | `DISCONNECTED ON DISK (never loaded into TemplateRegistry)` |

---

## 2. All 47 Registered Templates (Complete Field-Level Specification)

### 1. `BASIC_TRANSACTIONAL` — Basic Transactional View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 451)
- **CDS Layer & Entity Type**: `BASIC` / `VIEW_ENTITY`
- **Purpose**: Reusable transactional Basic CDS View Entity.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: layer == BASIC
- **Required Input Metadata**: Source Types: SAP_DDIC_TABLE; SAP_DDIC_VIEW | Required Fields: key fields matching source table primary key | Optional Fields: currency_code; unit_of_measure; date_fields
- **Mandatory Annotations**: @VDM.viewType: #BASIC; @AccessControl.authorizationCheck; @EndUserText.label
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT to numeric or direct CURR to DECFLOAT34
- **Functions & Expressions**: CAST; COALESCE; SUBSTRING; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid multi-fact joins in Basic views; keep 1:1 source alignment | Associations: [0..1] to Dimension/Master Data views
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify source table in DDIC; Verify PK keys selected; Verify currency/unit dependency columns included | Post-Gen: No @Analytics.query; No NDIV0 in DDL; All projected fields traced to source table
- **Known Error Conditions**: ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_INVALID_OBJECT_NAME | Correction Patterns: Add @Semantics.amount.currencyCode or @Semantics.quantity.unitOfMeasure and project ref column
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json; reference_examples/imported/sales_performance/.../10_ZI_SPZ_BillingDocumentItem.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract; ev_tech_functions; ev_tech_s4_2025
- **Direct Test References**: test_phase2_knowledge_validators_lab.py; test_phase3_2_reference_and_gemini.py; test_table_pipeline_and_release.py | Functional Cases: Verify key uniqueness matches source table PK; Verify zero row duplication
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`4` (Canonical Det=`4`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_MARD_B; ZI_MBEW_B
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `MULTIPLE_SOURCES (PYTHON_TEMPLATE_REGISTRY + DISK_TECHNICAL_JSON_2023_2025 + LAYER_DEFAULT_REF_ASSOCIATION)`)

**Complete Code Skeleton (`BASIC_TRANSACTIONAL`)**:
```sql
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity <Name> as select from <Table> { key <KeyField>, <Fields> }
```
### 2. `BASIC_HEADER` — Basic Header View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 452)
- **CDS Layer & Entity Type**: `BASIC` / `VIEW_ENTITY`
- **Purpose**: Header-grain Basic CDS View Entity.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: table_classification == HEADER
- **Required Input Metadata**: Source Types: SAP_DDIC_TABLE; SAP_DDIC_VIEW | Required Fields: key fields matching source table primary key | Optional Fields: currency_code; unit_of_measure; date_fields
- **Mandatory Annotations**: @VDM.viewType: #BASIC
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT to numeric or direct CURR to DECFLOAT34
- **Functions & Expressions**: CAST; COALESCE; SUBSTRING; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid multi-fact joins in Basic views; keep 1:1 source alignment | Associations: [0..1] to Dimension/Master Data views
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify source table in DDIC; Verify PK keys selected; Verify currency/unit dependency columns included | Post-Gen: No @Analytics.query; No NDIV0 in DDL; All projected fields traced to source table
- **Known Error Conditions**: ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_INVALID_OBJECT_NAME | Correction Patterns: Add @Semantics.amount.currencyCode or @Semantics.quantity.unitOfMeasure and project ref column
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json; reference_examples/imported/sales_performance/.../10_ZI_SPZ_BillingDocumentItem.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: test_phase3_3_contracts_lineage.py | Functional Cases: Verify key uniqueness matches source table PK; Verify zero row duplication
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`5` (Canonical Det=`4`, Gemini=`1`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_EKKO_B; ZI_VBRK_B
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`BASIC_HEADER`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_TABLE>
{
  <KEYS_AND_FIELDS>
}
```
### 3. `BASIC_ITEM` — Basic Item View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 453)
- **CDS Layer & Entity Type**: `BASIC` / `VIEW_ENTITY`
- **Purpose**: Item-grain Basic CDS View Entity.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: table_classification == ITEM
- **Required Input Metadata**: Source Types: SAP_DDIC_TABLE; SAP_DDIC_VIEW | Required Fields: key fields matching source table primary key | Optional Fields: currency_code; unit_of_measure; date_fields
- **Mandatory Annotations**: @VDM.viewType: #BASIC
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT to numeric or direct CURR to DECFLOAT34
- **Functions & Expressions**: CAST; COALESCE; SUBSTRING; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid multi-fact joins in Basic views; keep 1:1 source alignment | Associations: [0..1] to Dimension/Master Data views
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify source table in DDIC; Verify PK keys selected; Verify currency/unit dependency columns included | Post-Gen: No @Analytics.query; No NDIV0 in DDL; All projected fields traced to source table
- **Known Error Conditions**: ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_INVALID_OBJECT_NAME | Correction Patterns: Add @Semantics.amount.currencyCode or @Semantics.quantity.unitOfMeasure and project ref column
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json; reference_examples/imported/sales_performance/.../10_ZI_SPZ_BillingDocumentItem.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: test_phase3_3_contracts_lineage.py; test_table_pipeline_and_release.py | Functional Cases: Verify key uniqueness matches source table PK; Verify zero row duplication
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`8` (Canonical Det=`6`, Gemini=`1`, Aux=`1`) | Releases: 2023; 2025 | Objects: ZI_BSAD_B; ZI_BSID_B; ZI_EKPO_B; ZI_VBRP_B
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`BASIC_ITEM`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_TABLE>
{
  <KEYS_AND_FIELDS>
}
```
### 4. `BASIC_MASTER_DATA` — Basic Master Data View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 454)
- **CDS Layer & Entity Type**: `BASIC` / `VIEW_ENTITY`
- **Purpose**: Master-data Basic CDS View Entity.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: table_classification == MASTER_DATA
- **Required Input Metadata**: Source Types: SAP_DDIC_TABLE; SAP_DDIC_VIEW | Required Fields: key fields matching source table primary key | Optional Fields: currency_code; unit_of_measure; date_fields
- **Mandatory Annotations**: @VDM.viewType: #BASIC
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT to numeric or direct CURR to DECFLOAT34
- **Functions & Expressions**: CAST; COALESCE; SUBSTRING; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid multi-fact joins in Basic views; keep 1:1 source alignment | Associations: [0..1] to Dimension/Master Data views
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify source table in DDIC; Verify PK keys selected; Verify currency/unit dependency columns included | Post-Gen: No @Analytics.query; No NDIV0 in DDL; All projected fields traced to source table
- **Known Error Conditions**: ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_INVALID_OBJECT_NAME | Correction Patterns: Add @Semantics.amount.currencyCode or @Semantics.quantity.unitOfMeasure and project ref column
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json; reference_examples/imported/sales_performance/.../10_ZI_SPZ_BillingDocumentItem.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify key uniqueness matches source table PK; Verify zero row duplication
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`5` (Canonical Det=`4`, Gemini=`1`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_KNA1_B; ZI_LFA1_B
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`BASIC_MASTER_DATA`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_TABLE>
{
  <KEYS_AND_FIELDS>
}
```
### 5. `BASIC_CONFIGURATION` — Basic Configuration View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 455)
- **CDS Layer & Entity Type**: `BASIC` / `VIEW_ENTITY`
- **Purpose**: Customizing/configuration Basic CDS View Entity.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: table_classification == CONFIGURATION
- **Required Input Metadata**: Source Types: SAP_DDIC_TABLE; SAP_DDIC_VIEW | Required Fields: key fields matching source table primary key | Optional Fields: currency_code; unit_of_measure; date_fields
- **Mandatory Annotations**: @VDM.viewType: #BASIC
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT to numeric or direct CURR to DECFLOAT34
- **Functions & Expressions**: CAST; COALESCE; SUBSTRING; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid multi-fact joins in Basic views; keep 1:1 source alignment | Associations: [0..1] to Dimension/Master Data views
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify source table in DDIC; Verify PK keys selected; Verify currency/unit dependency columns included | Post-Gen: No @Analytics.query; No NDIV0 in DDL; All projected fields traced to source table
- **Known Error Conditions**: ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_INVALID_OBJECT_NAME | Correction Patterns: Add @Semantics.amount.currencyCode or @Semantics.quantity.unitOfMeasure and project ref column
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json; reference_examples/imported/sales_performance/.../10_ZI_SPZ_BillingDocumentItem.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify key uniqueness matches source table PK; Verify zero row duplication
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`2` (Canonical Det=`2`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_T001W_B
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`BASIC_CONFIGURATION`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_TABLE>
{
  <KEYS_AND_FIELDS>
}
```
### 6. `BASIC_CALENDAR` — Basic Calendar View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 456)
- **CDS Layer & Entity Type**: `BASIC` / `VIEW_ENTITY`
- **Purpose**: Calendar/time Basic CDS View Entity.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: table_classification == CALENDAR
- **Required Input Metadata**: Source Types: SAP_DDIC_TABLE; SAP_DDIC_VIEW | Required Fields: key fields matching source table primary key | Optional Fields: currency_code; unit_of_measure; date_fields
- **Mandatory Annotations**: @VDM.viewType: #BASIC
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT to numeric or direct CURR to DECFLOAT34
- **Functions & Expressions**: CAST; COALESCE; SUBSTRING; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid multi-fact joins in Basic views; keep 1:1 source alignment | Associations: [0..1] to Dimension/Master Data views
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify source table in DDIC; Verify PK keys selected; Verify currency/unit dependency columns included | Post-Gen: No @Analytics.query; No NDIV0 in DDL; All projected fields traced to source table
- **Known Error Conditions**: ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_INVALID_OBJECT_NAME | Correction Patterns: Add @Semantics.amount.currencyCode or @Semantics.quantity.unitOfMeasure and project ref column
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json; reference_examples/imported/sales_performance/.../10_ZI_SPZ_BillingDocumentItem.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify key uniqueness matches source table PK; Verify zero row duplication
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`BASIC_CALENDAR`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_TABLE>
{
  <KEYS_AND_FIELDS>
}
```
### 7. `BASIC_TARGET` — Basic Target/Plan View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 457)
- **CDS Layer & Entity Type**: `BASIC` / `VIEW_ENTITY`
- **Purpose**: Target or budget Basic CDS View Entity.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: table_classification == TARGET
- **Required Input Metadata**: Source Types: SAP_DDIC_TABLE; SAP_DDIC_VIEW | Required Fields: key fields matching source table primary key | Optional Fields: currency_code; unit_of_measure; date_fields
- **Mandatory Annotations**: @VDM.viewType: #BASIC
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT to numeric or direct CURR to DECFLOAT34
- **Functions & Expressions**: CAST; COALESCE; SUBSTRING; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid multi-fact joins in Basic views; keep 1:1 source alignment | Associations: [0..1] to Dimension/Master Data views
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify source table in DDIC; Verify PK keys selected; Verify currency/unit dependency columns included | Post-Gen: No @Analytics.query; No NDIV0 in DDL; All projected fields traced to source table
- **Known Error Conditions**: ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_INVALID_OBJECT_NAME | Correction Patterns: Add @Semantics.amount.currencyCode or @Semantics.quantity.unitOfMeasure and project ref column
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json; reference_examples/imported/sales_performance/.../10_ZI_SPZ_BillingDocumentItem.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify key uniqueness matches source table PK; Verify zero row duplication
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`2` (Canonical Det=`2`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_ZACTUAL_TGT_B
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`BASIC_TARGET`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_TABLE>
{
  <KEYS_AND_FIELDS>
}
```
### 8. `BASIC_FLAT_SOURCE` — Basic Flat Source View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 458)
- **CDS Layer & Entity Type**: `BASIC` / `VIEW_ENTITY`
- **Purpose**: Single flat table Basic CDS View Entity.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: single_flat_source
- **Required Input Metadata**: Source Types: SAP_DDIC_TABLE; SAP_DDIC_VIEW | Required Fields: key fields matching source table primary key | Optional Fields: currency_code; unit_of_measure; date_fields
- **Mandatory Annotations**: @VDM.viewType: #BASIC
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT to numeric or direct CURR to DECFLOAT34
- **Functions & Expressions**: CAST; COALESCE; SUBSTRING; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid multi-fact joins in Basic views; keep 1:1 source alignment | Associations: [0..1] to Dimension/Master Data views
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify source table in DDIC; Verify PK keys selected; Verify currency/unit dependency columns included | Post-Gen: No @Analytics.query; No NDIV0 in DDL; All projected fields traced to source table
- **Known Error Conditions**: ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_INVALID_OBJECT_NAME | Correction Patterns: Add @Semantics.amount.currencyCode or @Semantics.quantity.unitOfMeasure and project ref column
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json; reference_examples/imported/sales_performance/.../10_ZI_SPZ_BillingDocumentItem.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify key uniqueness matches source table PK; Verify zero row duplication
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`BASIC_FLAT_SOURCE`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_TABLE>
{
  <KEYS_AND_FIELDS>
}
```
### 9. `BASIC_PARAMETERIZED` — Basic Parameterized View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 459)
- **CDS Layer & Entity Type**: `BASIC` / `VIEW_ENTITY`
- **Purpose**: Parameterized Basic CDS View Entity.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_parameters
- **Required Input Metadata**: Source Types: SAP_DDIC_TABLE; SAP_DDIC_VIEW | Required Fields: key fields matching source table primary key | Optional Fields: currency_code; unit_of_measure; date_fields
- **Mandatory Annotations**: @VDM.viewType: #BASIC
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: Declare P_KeyDate / source date parameter with verified ABAP/DDIC type
- **Parameter Annotations**: DERIVED_VIA_PARAMETER_REGISTRY
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT to numeric or direct CURR to DECFLOAT34
- **Functions & Expressions**: CAST; COALESCE; SUBSTRING; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid multi-fact joins in Basic views; keep 1:1 source alignment | Associations: [0..1] to Dimension/Master Data views
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify source table in DDIC; Verify PK keys selected; Verify currency/unit dependency columns included | Post-Gen: No @Analytics.query; No NDIV0 in DDL; All projected fields traced to source table
- **Known Error Conditions**: ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_INVALID_OBJECT_NAME | Correction Patterns: Add @Semantics.amount.currencyCode or @Semantics.quantity.unitOfMeasure and project ref column
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json; reference_examples/imported/sales_performance/.../10_ZI_SPZ_BillingDocumentItem.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify key uniqueness matches source table PK; Verify zero row duplication
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`BASIC_PARAMETERIZED`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_TABLE>
{
  <KEYS_AND_FIELDS>
}
```
### 10. `TEXT_LANGUAGE_DEPENDENT` — Language-Dependent Text View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 461)
- **CDS Layer & Entity Type**: `TEXT` / `VIEW_ENTITY`
- **Purpose**: Text CDS view with @Semantics.language and @Semantics.text.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_language_field == True
- **Required Input Metadata**: Source Types: SAP_TEXT_TABLE | Required Fields: representative key; @Semantics.text: true field | Optional Fields: @Semantics.language: true field
- **Mandatory Annotations**: @ObjectModel.dataCategory: #TEXT; @Semantics.language: true; @Semantics.text: true
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @Aggregation.default: #SUM
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Preserve LANG / CHAR types without lossy casts
- **Functions & Expressions**: COALESCE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid joins in Text views; single text table source | Associations: Optional [0..1] to Language or parent key
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify language key presence when language-dependent; Verify text field type CHAR/SSTRING | Post-Gen: No #SUM measures in Text view; No missing representativeKey
- **Known Error Conditions**: ERR_DUPLICATE_KEY_GRAIN; ERR_INVALID_OBJECT_NAME | Correction Patterns: Include language key for language-dependent text table to avoid duplicate rows
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/text_view.json; reference_examples/imported/sales_performance/.../20_ZI_SPZ_ProductText.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract; ev_tech_functions; ev_tech_s4_2025
- **Direct Test References**: test_phase2_knowledge_validators_lab.py | Functional Cases: Verify 1 row per key + $session.system_language
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`8` (Canonical Det=`6`, Gemini=`2`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_MAKT_T; ZI_TVKOT_T
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `MULTIPLE_SOURCES (PYTHON_TEMPLATE_REGISTRY + DISK_TECHNICAL_JSON_2023_2025 + LAYER_DEFAULT_REF_ASSOCIATION)`)

**Complete Code Skeleton (`TEXT_LANGUAGE_DEPENDENT`)**:
```sql
@EndUserText.label: '<Label>'
@ObjectModel.dataCategory: #TEXT
@ObjectModel.representativeKey: '<KeyField>'
@AccessControl.authorizationCheck: #NOT_REQUIRED
define view entity <TextViewName>
  as select from <TextTable> as Source
{
  @Semantics.language: true
  key Source.<LanguageField> as Language,
  key Source.<KeyField>,
      @Semantics.text: true
      Source.<TextField>
}
```
### 11. `TEXT_LANGUAGE_INDEPENDENT` — Language-Independent Text View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 462)
- **CDS Layer & Entity Type**: `TEXT` / `VIEW_ENTITY`
- **Purpose**: Text CDS view without language key.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_language_field == False
- **Required Input Metadata**: Source Types: SAP_TEXT_TABLE | Required Fields: representative key; @Semantics.text: true field | Optional Fields: @Semantics.language: true field
- **Mandatory Annotations**: @ObjectModel.dataCategory: #TEXT; @Semantics.text: true
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @Aggregation.default: #SUM
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Preserve LANG / CHAR types without lossy casts
- **Functions & Expressions**: COALESCE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid joins in Text views; single text table source | Associations: Optional [0..1] to Language or parent key
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify language key presence when language-dependent; Verify text field type CHAR/SSTRING | Post-Gen: No #SUM measures in Text view; No missing representativeKey
- **Known Error Conditions**: ERR_DUPLICATE_KEY_GRAIN; ERR_INVALID_OBJECT_NAME | Correction Patterns: Include language key for language-dependent text table to avoid duplicate rows
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/text_view.json; reference_examples/imported/sales_performance/.../20_ZI_SPZ_ProductText.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: test_phase2_knowledge_validators_lab.py | Functional Cases: Verify 1 row per key + $session.system_language
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`TEXT_LANGUAGE_INDEPENDENT`)**:
```sql
@AccessControl.authorizationCheck: #NOT_REQUIRED
@EndUserText.label: '<LABEL>'
@ObjectModel.dataCategory: #TEXT
@ObjectModel.representativeKey: '<REP_KEY>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  as select from <TEXT_TABLE>
{
  key <KEY_FIELD>,
  @Semantics.text: true
  <TEXT_FIELD>
}
```
### 12. `TEXT_COMPOSITE_KEY` — Composite-Key Text View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 463)
- **CDS Layer & Entity Type**: `TEXT` / `VIEW_ENTITY`
- **Purpose**: Text CDS view with multi-field key.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: composite_key == True
- **Required Input Metadata**: Source Types: SAP_TEXT_TABLE | Required Fields: representative key; @Semantics.text: true field | Optional Fields: @Semantics.language: true field
- **Mandatory Annotations**: @ObjectModel.dataCategory: #TEXT; @ObjectModel.representativeKey
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @Aggregation.default: #SUM
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Preserve LANG / CHAR types without lossy casts
- **Functions & Expressions**: COALESCE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Avoid joins in Text views; single text table source | Associations: Optional [0..1] to Language or parent key
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify language key presence when language-dependent; Verify text field type CHAR/SSTRING | Post-Gen: No #SUM measures in Text view; No missing representativeKey
- **Known Error Conditions**: ERR_DUPLICATE_KEY_GRAIN; ERR_INVALID_OBJECT_NAME | Correction Patterns: Include language key for language-dependent text table to avoid duplicate rows
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/text_view.json; reference_examples/imported/sales_performance/.../20_ZI_SPZ_ProductText.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify 1 row per key + $session.system_language
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`TEXT_COMPOSITE_KEY`)**:
```sql
@AccessControl.authorizationCheck: #NOT_REQUIRED
@EndUserText.label: '<LABEL>'
@ObjectModel.dataCategory: #TEXT
@ObjectModel.representativeKey: '<REP_KEY>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  as select from <TEXT_TABLE>
{
  @Semantics.language: true
  key <LANG_FIELD> as Language,
  key <KEY_FIELD>,
  @Semantics.text: true
  <TEXT_FIELD>
}
```
### 13. `DIMENSION_STANDARD` — Standard Dimension View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 465)
- **CDS Layer & Entity Type**: `DIMENSION` / `VIEW_ENTITY`
- **Purpose**: Analytical Dimension CDS View Entity.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: layer == DIMENSION
- **Required Input Metadata**: Source Types: SAP_MASTER_TABLE; BASIC_VIEW | Required Fields: representative_key | Optional Fields: _Text association; business attributes
- **Mandatory Annotations**: @Analytics.dataCategory: #DIMENSION; @ObjectModel.representativeKey
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @Aggregation.default: #SUM
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Preserve master-data key domain lengths
- **Functions & Expressions**: CAST; CONCAT; COALESCE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Optional [0..1] lookup without fan-out | Associations: association [0..*] to <TEXT_VIEW> as _Text
- **Cardinality Rules**: [0..1]; [0..*] for language-dependent text
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify unique key at master-data grain; Verify _Text association target if declared | Post-Gen: Verify no Cube measures inside Dimension; Expose associations used in annotations
- **Known Error Conditions**: ERR_INVALID_ASSOC_EXPOSURE; ERR_DUPLICATE_KEY_GRAIN | Correction Patterns: Expose _Text association in projection list when @ObjectModel.text.association is present
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/dimension_view.json; reference_examples/imported/sales_performance/.../30_ZI_SP_Customer.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract; ev_tech_functions; ev_tech_s4_2025
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify distinct master keys with zero fan-out
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`5` (Canonical Det=`4`, Gemini=`1`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_KNA1_D; ZI_LFA1_D
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `MULTIPLE_SOURCES (PYTHON_TEMPLATE_REGISTRY + DISK_TECHNICAL_JSON_2023_2025 + LAYER_DEFAULT_REF_ASSOCIATION)`)

**Complete Code Skeleton (`DIMENSION_STANDARD`)**:
```sql
@EndUserText.label: '<Label>'
@Analytics.dataCategory: #DIMENSION
@ObjectModel.representativeKey: '<KeyField>'
@ObjectModel.modelingPattern: #ANALYTICAL_DIMENSION
@AccessControl.authorizationCheck: #CHECK
define view entity <DimensionViewName>
  as select from <MasterTable> as Source
  association [0..*] to <TextViewName> as _Text on $projection.<KeyField> = _Text.<KeyField>
{
  @ObjectModel.text.association: '_Text'
  key Source.<KeyField>,
      Source.<AttributeField>,
      _Text
}
```
### 14. `DIMENSION_WITH_TEXT` — Dimension View With Text Association

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 466)
- **CDS Layer & Entity Type**: `DIMENSION` / `VIEW_ENTITY`
- **Purpose**: Dimension CDS exposing _Text association.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_text_view
- **Required Input Metadata**: Source Types: SAP_MASTER_TABLE; BASIC_VIEW | Required Fields: representative_key | Optional Fields: _Text association; business attributes
- **Mandatory Annotations**: @Analytics.dataCategory: #DIMENSION; @ObjectModel.text.association
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @Aggregation.default: #SUM
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Preserve master-data key domain lengths
- **Functions & Expressions**: CAST; CONCAT; COALESCE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Optional [0..1] lookup without fan-out | Associations: association [0..*] to <TEXT_VIEW> as _Text
- **Cardinality Rules**: [0..1]; [0..*] for language-dependent text
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify unique key at master-data grain; Verify _Text association target if declared | Post-Gen: Verify no Cube measures inside Dimension; Expose associations used in annotations
- **Known Error Conditions**: ERR_INVALID_ASSOC_EXPOSURE; ERR_DUPLICATE_KEY_GRAIN | Correction Patterns: Expose _Text association in projection list when @ObjectModel.text.association is present
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/dimension_view.json; reference_examples/imported/sales_performance/.../30_ZI_SP_Customer.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify distinct master keys with zero fan-out
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`DIMENSION_WITH_TEXT`)**:
```sql
@AccessControl.authorizationCheck: #CHECK
@Analytics.dataCategory: #DIMENSION
@EndUserText.label: '<LABEL>'
@ObjectModel.representativeKey: '<REP_KEY>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  as select from <SOURCE>
  <ASSOCIATIONS>
{
  <KEYS_AND_ATTRIBUTES>
}
```
### 15. `DIMENSION_WITH_ASSOCIATIONS` — Dimension View With Associations

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 467)
- **CDS Layer & Entity Type**: `DIMENSION` / `VIEW_ENTITY`
- **Purpose**: Dimension CDS with attribute associations.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_attribute_associations
- **Required Input Metadata**: Source Types: SAP_MASTER_TABLE; BASIC_VIEW | Required Fields: representative_key | Optional Fields: _Text association; business attributes
- **Mandatory Annotations**: @Analytics.dataCategory: #DIMENSION; @ObjectModel.foreignKey.association
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @Aggregation.default: #SUM
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Preserve master-data key domain lengths
- **Functions & Expressions**: CAST; CONCAT; COALESCE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Optional [0..1] lookup without fan-out | Associations: association [0..*] to <TEXT_VIEW> as _Text
- **Cardinality Rules**: [0..1]; [0..*] for language-dependent text
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify unique key at master-data grain; Verify _Text association target if declared | Post-Gen: Verify no Cube measures inside Dimension; Expose associations used in annotations
- **Known Error Conditions**: ERR_INVALID_ASSOC_EXPOSURE; ERR_DUPLICATE_KEY_GRAIN | Correction Patterns: Expose _Text association in projection list when @ObjectModel.text.association is present
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/dimension_view.json; reference_examples/imported/sales_performance/.../30_ZI_SP_Customer.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify distinct master keys with zero fan-out
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`DIMENSION_WITH_ASSOCIATIONS`)**:
```sql
@AccessControl.authorizationCheck: #CHECK
@Analytics.dataCategory: #DIMENSION
@EndUserText.label: '<LABEL>'
@ObjectModel.representativeKey: '<REP_KEY>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  as select from <SOURCE>
  <ASSOCIATIONS>
{
  <KEYS_AND_ATTRIBUTES>
}
```
### 16. `DIMENSION_CALENDAR` — Calendar Dimension View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 468)
- **CDS Layer & Entity Type**: `DIMENSION` / `VIEW_ENTITY`
- **Purpose**: Time/Calendar analytical Dimension CDS.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: calendar_dimension
- **Required Input Metadata**: Source Types: SAP_MASTER_TABLE; BASIC_VIEW | Required Fields: representative_key | Optional Fields: _Text association; business attributes
- **Mandatory Annotations**: @Analytics.dataCategory: #DIMENSION; @Semantics.calendar
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @Aggregation.default: #SUM
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Preserve master-data key domain lengths
- **Functions & Expressions**: CAST; CONCAT; COALESCE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Optional [0..1] lookup without fan-out | Associations: association [0..*] to <TEXT_VIEW> as _Text
- **Cardinality Rules**: [0..1]; [0..*] for language-dependent text
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify unique key at master-data grain; Verify _Text association target if declared | Post-Gen: Verify no Cube measures inside Dimension; Expose associations used in annotations
- **Known Error Conditions**: ERR_INVALID_ASSOC_EXPOSURE; ERR_DUPLICATE_KEY_GRAIN | Correction Patterns: Expose _Text association in projection list when @ObjectModel.text.association is present
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/dimension_view.json; reference_examples/imported/sales_performance/.../30_ZI_SP_Customer.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify distinct master keys with zero fan-out
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`DIMENSION_CALENDAR`)**:
```sql
@AccessControl.authorizationCheck: #CHECK
@Analytics.dataCategory: #DIMENSION
@EndUserText.label: '<LABEL>'
@ObjectModel.representativeKey: '<REP_KEY>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  as select from <SOURCE>
  <ASSOCIATIONS>
{
  <KEYS_AND_ATTRIBUTES>
}
```
### 17. `DIMENSION_HIERARCHICAL` — Hierarchical Dimension View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 469)
- **CDS Layer & Entity Type**: `DIMENSION` / `VIEW_ENTITY`
- **Purpose**: Dimension CDS supporting parent-child/level hierarchy.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: hierarchical_dimension
- **Required Input Metadata**: Source Types: SAP_MASTER_TABLE; BASIC_VIEW | Required Fields: representative_key | Optional Fields: _Text association; business attributes
- **Mandatory Annotations**: @Analytics.dataCategory: #DIMENSION; @Hierarchy.parentChild
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.dataCategory: #CUBE; @Analytics.query: true; @Aggregation.default: #SUM
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Preserve master-data key domain lengths
- **Functions & Expressions**: CAST; CONCAT; COALESCE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Optional [0..1] lookup without fan-out | Associations: association [0..*] to <TEXT_VIEW> as _Text
- **Cardinality Rules**: [0..1]; [0..*] for language-dependent text
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify unique key at master-data grain; Verify _Text association target if declared | Post-Gen: Verify no Cube measures inside Dimension; Expose associations used in annotations
- **Known Error Conditions**: ERR_INVALID_ASSOC_EXPOSURE; ERR_DUPLICATE_KEY_GRAIN | Correction Patterns: Expose _Text association in projection list when @ObjectModel.text.association is present
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/dimension_view.json; reference_examples/imported/sales_performance/.../30_ZI_SP_Customer.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify distinct master keys with zero fan-out
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`DIMENSION_HIERARCHICAL`)**:
```sql
@AccessControl.authorizationCheck: #CHECK
@Analytics.dataCategory: #DIMENSION
@EndUserText.label: '<LABEL>'
@ObjectModel.representativeKey: '<REP_KEY>'
@VDM.viewType: #BASIC
define view entity <OBJECT_NAME>
  as select from <SOURCE>
  <ASSOCIATIONS>
{
  <KEYS_AND_ATTRIBUTES>
}
```
### 18. `COMPOSITE_JOIN` — Composite Multi-Table Join View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 471)
- **CDS Layer & Entity Type**: `COMPOSITE` / `VIEW_ENTITY`
- **Purpose**: Composite view combining header/item/master sources via explicit joins.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_joins == True
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW; DIMENSION_VIEW | Required Fields: target grain keys; projected measures/dimensions | Optional Fields: currency_reference; unit_reference
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Union branches require compatible column order & compatible ABAP types
- **Functions & Expressions**: SUM; MIN; MAX; COUNT; CASE; CURRENCY_CONVERSION; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: INNER JOIN / LEFT OUTER TO ONE JOIN aligned with verified PK/FK cardinality | Associations: [0..1] / [1..1] to Dimensions
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify join cardinality avoids N:M fan-out; Verify UNION branch column alignment | Post-Gen: Forward mandatory source parameters; Preserve CURR/QUAN semantics
- **Known Error Conditions**: ERR_DUPLICATE_KEY_GRAIN; ERR_MISSING_PARAM_FORWARDING_RUNTIME | Correction Patterns: Pre-aggregate child stream by parent key before joining header/item stream
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/cube_view_entity.json; reference_examples/imported/sales_performance/.../60_ZI_SP_BillingItemRecon.asddls; reference_examples/imported/sales_performance/.../70_ZI_SP_SalesActualTargetUnion.asddls; reference_examples/imported/collections/.../02_composite/ZI_COL_ArMonthlySnapshot.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Compare record count & sum totals before and after join
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`4` (Canonical Det=`4`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_PROCUREMENT_COMP; ZI_SALES_COMP
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`COMPOSITE_JOIN`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <PRIMARY_SOURCE> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <PROJECTED_ELEMENTS>
}
```
### 19. `COMPOSITE_UNION` — Composite Union View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 472)
- **CDS Layer & Entity Type**: `COMPOSITE` / `VIEW_ENTITY`
- **Purpose**: Composite view using UNION ALL across compatible sources.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_union == True
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW; DIMENSION_VIEW | Required Fields: target grain keys; projected measures/dimensions | Optional Fields: currency_reference; unit_reference
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Union branches require compatible column order & compatible ABAP types
- **Functions & Expressions**: SUM; MIN; MAX; COUNT; CASE; CURRENCY_CONVERSION; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: INNER JOIN / LEFT OUTER TO ONE JOIN aligned with verified PK/FK cardinality | Associations: [0..1] / [1..1] to Dimensions
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify join cardinality avoids N:M fan-out; Verify UNION branch column alignment | Post-Gen: Forward mandatory source parameters; Preserve CURR/QUAN semantics
- **Known Error Conditions**: ERR_DUPLICATE_KEY_GRAIN; ERR_MISSING_PARAM_FORWARDING_RUNTIME | Correction Patterns: Pre-aggregate child stream by parent key before joining header/item stream
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/cube_view_entity.json; reference_examples/imported/sales_performance/.../60_ZI_SP_BillingItemRecon.asddls; reference_examples/imported/sales_performance/.../70_ZI_SP_SalesActualTargetUnion.asddls; reference_examples/imported/collections/.../02_composite/ZI_COL_ArMonthlySnapshot.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: test_phase2_knowledge_validators_lab.py | Functional Cases: Compare record count & sum totals before and after join
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`4` (Canonical Det=`4`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_ACTUAL_TGT_COMP; ZI_INVENTORY_COMP
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`COMPOSITE_UNION`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <ACTUAL_SOURCE> as Actual
{
  <ACTUAL_COLUMNS>
}
union all
select from <TARGET_SOURCE> as Target
{
  <ALIGNED_TARGET_COLUMNS>
}
```
### 20. `COMPOSITE_PRE_AGGREGATION` — Composite Pre-Aggregation View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 473)
- **CDS Layer & Entity Type**: `COMPOSITE` / `VIEW_ENTITY`
- **Purpose**: Composite view aligning granularity via GROUP BY before Cube consumption.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: pre_aggregation_required
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW; DIMENSION_VIEW | Required Fields: target grain keys; projected measures/dimensions | Optional Fields: currency_reference; unit_reference
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Union branches require compatible column order & compatible ABAP types
- **Functions & Expressions**: SUM; MIN; MAX; COUNT; CASE; CURRENCY_CONVERSION; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: INNER JOIN / LEFT OUTER TO ONE JOIN aligned with verified PK/FK cardinality | Associations: [0..1] / [1..1] to Dimensions
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: GROUP_BY | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify join cardinality avoids N:M fan-out; Verify UNION branch column alignment | Post-Gen: Forward mandatory source parameters; Preserve CURR/QUAN semantics
- **Known Error Conditions**: ERR_DUPLICATE_KEY_GRAIN; ERR_MISSING_PARAM_FORWARDING_RUNTIME | Correction Patterns: Pre-aggregate child stream by parent key before joining header/item stream
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/cube_view_entity.json; reference_examples/imported/sales_performance/.../60_ZI_SP_BillingItemRecon.asddls; reference_examples/imported/sales_performance/.../70_ZI_SP_SalesActualTargetUnion.asddls; reference_examples/imported/collections/.../02_composite/ZI_COL_ArMonthlySnapshot.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: test_phase2_knowledge_validators_lab.py | Functional Cases: Compare record count & sum totals before and after join
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`COMPOSITE_PRE_AGGREGATION`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <PRIMARY_SOURCE> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <PROJECTED_ELEMENTS>
}
```
### 21. `COMPOSITE_SNAPSHOT` — Composite Snapshot View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 474)
- **CDS Layer & Entity Type**: `COMPOSITE` / `VIEW_ENTITY`
- **Purpose**: Composite view computing key-date open/snapshot state.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_snapshot == True
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW; DIMENSION_VIEW | Required Fields: target grain keys; projected measures/dimensions | Optional Fields: currency_reference; unit_reference
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: Declare required parameters matching ParametersRegistry (vdm_v_display_currency, kurst, abap.dats, abap.numc(4))
- **Parameter Annotations**: DERIVED_VIA_PARAMETER_REGISTRY
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Union branches require compatible column order & compatible ABAP types
- **Functions & Expressions**: SUM; MIN; MAX; COUNT; CASE; CURRENCY_CONVERSION; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Snapshot open items using $parameters.P_KeyDate
- **Joins & Associations**: Joins: INNER JOIN / LEFT OUTER TO ONE JOIN aligned with verified PK/FK cardinality | Associations: [0..1] / [1..1] to Dimensions
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify join cardinality avoids N:M fan-out; Verify UNION branch column alignment | Post-Gen: Forward mandatory source parameters; Preserve CURR/QUAN semantics
- **Known Error Conditions**: ERR_DUPLICATE_KEY_GRAIN; ERR_MISSING_PARAM_FORWARDING_RUNTIME | Correction Patterns: Pre-aggregate child stream by parent key before joining header/item stream
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/cube_view_entity.json; reference_examples/imported/sales_performance/.../60_ZI_SP_BillingItemRecon.asddls; reference_examples/imported/sales_performance/.../70_ZI_SP_SalesActualTargetUnion.asddls; reference_examples/imported/collections/.../02_composite/ZI_COL_ArMonthlySnapshot.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Compare record count & sum totals before and after join
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`COMPOSITE_SNAPSHOT`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <PRIMARY_SOURCE> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <PROJECTED_ELEMENTS>
}
```
### 22. `COMPOSITE_HELPER` — Composite Helper View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 475)
- **CDS Layer & Entity Type**: `HELPER` / `VIEW_ENTITY`
- **Purpose**: Intermediate helper view resolving fan-out or complex derivations.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: layer == HELPER
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW | Required Fields: group_by keys | Optional Fields: aggregated helper measure
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @Analytics.dataCategory: #CUBE
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Use typed literals in conditional sums
- **Functions & Expressions**: SUM; MIN; MAX; COUNT; CASE; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Prefer single-stream aggregation or 1:1 join | Associations: Optional [0..1]
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify GROUP BY covers all non-aggregated fields | Post-Gen: Verify unique grain on output keys
- **Known Error Conditions**: ERR_DUPLICATE_KEY_GRAIN; ERR_TYPED_LITERAL_ZERO | Correction Patterns: Align GROUP BY columns with all non-aggregated select items
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/basic_view_entity.json; reference_examples/imported/sales_performance/.../42_ZI_SP_YearHelper.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify helper output has 1 row per target key
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`COMPOSITE_HELPER`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <PRIMARY_SOURCE> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <PROJECTED_ELEMENTS>
}
```
### 23. `COMPOSITE_PARAMETERIZED` — Composite Parameterized View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 476)
- **CDS Layer & Entity Type**: `COMPOSITE` / `VIEW_ENTITY`
- **Purpose**: Composite view forwarding input parameters.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_parameters == True
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW; DIMENSION_VIEW | Required Fields: target grain keys; projected measures/dimensions | Optional Fields: currency_reference; unit_reference
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: Declare required parameters matching ParametersRegistry (vdm_v_display_currency, kurst, abap.dats, abap.numc(4))
- **Parameter Annotations**: DERIVED_VIA_PARAMETER_REGISTRY
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Union branches require compatible column order & compatible ABAP types
- **Functions & Expressions**: SUM; MIN; MAX; COUNT; CASE; CURRENCY_CONVERSION; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: INNER JOIN / LEFT OUTER TO ONE JOIN aligned with verified PK/FK cardinality | Associations: [0..1] / [1..1] to Dimensions
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify join cardinality avoids N:M fan-out; Verify UNION branch column alignment | Post-Gen: Forward mandatory source parameters; Preserve CURR/QUAN semantics
- **Known Error Conditions**: ERR_DUPLICATE_KEY_GRAIN; ERR_MISSING_PARAM_FORWARDING_RUNTIME | Correction Patterns: Pre-aggregate child stream by parent key before joining header/item stream
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/cube_view_entity.json; reference_examples/imported/sales_performance/.../60_ZI_SP_BillingItemRecon.asddls; reference_examples/imported/sales_performance/.../70_ZI_SP_SalesActualTargetUnion.asddls; reference_examples/imported/collections/.../02_composite/ZI_COL_ArMonthlySnapshot.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Compare record count & sum totals before and after join
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`COMPOSITE_PARAMETERIZED`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <PRIMARY_SOURCE> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <PROJECTED_ELEMENTS>
}
```
### 24. `COMPOSITE_RECONCILIATION` — Composite Reconciliation View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 477)
- **CDS Layer & Entity Type**: `COMPOSITE` / `VIEW_ENTITY`
- **Purpose**: Composite view reconciling header/item or actual/cleared amounts.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: reconciliation_required
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW; DIMENSION_VIEW | Required Fields: target grain keys; projected measures/dimensions | Optional Fields: currency_reference; unit_reference
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Union branches require compatible column order & compatible ABAP types
- **Functions & Expressions**: SUM; MIN; MAX; COUNT; CASE; CURRENCY_CONVERSION; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: INNER JOIN / LEFT OUTER TO ONE JOIN aligned with verified PK/FK cardinality | Associations: [0..1] / [1..1] to Dimensions
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify join cardinality avoids N:M fan-out; Verify UNION branch column alignment | Post-Gen: Forward mandatory source parameters; Preserve CURR/QUAN semantics
- **Known Error Conditions**: ERR_DUPLICATE_KEY_GRAIN; ERR_MISSING_PARAM_FORWARDING_RUNTIME | Correction Patterns: Pre-aggregate child stream by parent key before joining header/item stream
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/cube_view_entity.json; reference_examples/imported/sales_performance/.../60_ZI_SP_BillingItemRecon.asddls; reference_examples/imported/sales_performance/.../70_ZI_SP_SalesActualTargetUnion.asddls; reference_examples/imported/collections/.../02_composite/ZI_COL_ArMonthlySnapshot.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Compare record count & sum totals before and after join
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`COMPOSITE_RECONCILIATION`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <PRIMARY_SOURCE> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <PROJECTED_ELEMENTS>
}
```
### 25. `COMPOSITE_MULTI_SOURCE` — Composite Multi-Source Integration View

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 478)
- **CDS Layer & Entity Type**: `COMPOSITE` / `VIEW_ENTITY`
- **Purpose**: Composite view integrating multiple transactional/master sources.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: multi_source
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW; DIMENSION_VIEW | Required Fields: target grain keys; projected measures/dimensions | Optional Fields: currency_reference; unit_reference
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Union branches require compatible column order & compatible ABAP types
- **Functions & Expressions**: SUM; MIN; MAX; COUNT; CASE; CURRENCY_CONVERSION; DATS_DAYS_BETWEEN
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: INNER JOIN / LEFT OUTER TO ONE JOIN aligned with verified PK/FK cardinality | Associations: [0..1] / [1..1] to Dimensions
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Verify join cardinality avoids N:M fan-out; Verify UNION branch column alignment | Post-Gen: Forward mandatory source parameters; Preserve CURR/QUAN semantics
- **Known Error Conditions**: ERR_DUPLICATE_KEY_GRAIN; ERR_MISSING_PARAM_FORWARDING_RUNTIME | Correction Patterns: Pre-aggregate child stream by parent key before joining header/item stream
- **Reference Examples**: sap_cds_technical_knowledge/s4hana_2023/templates/cube_view_entity.json; reference_examples/imported/sales_performance/.../60_ZI_SP_BillingItemRecon.asddls; reference_examples/imported/sales_performance/.../70_ZI_SP_SalesActualTargetUnion.asddls; reference_examples/imported/collections/.../02_composite/ZI_COL_ArMonthlySnapshot.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Compare record count & sum totals before and after join
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`2` (Canonical Det=`2`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_COLLECTIONS_COMP
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`COMPOSITE_MULTI_SOURCE`)**:
```sql
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <PRIMARY_SOURCE> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <PROJECTED_ELEMENTS>
}
```
### 26. `CUBE_STANDARD` — Standard Analytical Cube

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 480)
- **CDS Layer & Entity Type**: `CUBE` / `VIEW_ENTITY`
- **Purpose**: Analytical Cube CDS View Entity (@VDM.viewType:#COMPOSITE, @Analytics.dataCategory:#CUBE).
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: layer == CUBE
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW | Required Fields: grain keys; additive measures with @Aggregation.default; dimensions | Optional Fields: currency_code; unit_of_measure; conversion parameters
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE; @Analytics.dataCategory: #CUBE; @Aggregation.default
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT; never direct-cast CURR->DECFLOAT34; use curr_to_decfloat_amount or two-step DEC cast
- **Functions & Expressions**: CURRENCY_CONVERSION; UNIT_CONVERSION; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; DIVISION; DATS_DAYS_BETWEEN; CASE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Only cardinality-safe 1:1 / N:1 lookups | Associations: association [0..1] to Dimension CDS with @ObjectModel.foreignKey.association
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: ADDITIVE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No #SUM on dimensions/IDs/ratios; Verify currency/unit refs on every CURR/QUAN measure; Forward all source parameters | Post-Gen: No NDIV0 in Cube DDL; No placeholder expressions; All associations exposed if referenced
- **Known Error Conditions**: ERR_NDIV0_UNKNOWN; ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_AGGREGATION_ON_RATIO; ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY | Correction Patterns: Bind CUKY/UNIT refs, use vdm_v_display_currency, replace NDIV0 with CASE/defer to Consumption
- **Reference Examples**: reference_examples/sales_cube_reference_pattern.asddls; reference_examples/imported/sales_performance/.../ZI_SalesPerformanceCube.txt; reference_examples/imported/collections/.../03_cube/ZI_COL_CollectionsCube.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract; ev_tech_functions; ev_tech_types_cast; ev_tech_s4_2025
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify additive sums reconcile to source Basic/Composite totals; Verify zero fan-out across joins
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`11` (Canonical Det=`10`, Gemini=`0`, Aux=`1`) | Releases: 2023; 2025 | Objects: ZI_ACTUAL_TGT_CUBE; ZI_COLLECTIONS_CUBE; ZI_INVENTORY_ANALYTICS_CUBE; ZI_PROCUREMENT_PERF_CUBE; ZI_SALES_PERFORMANCE_CUBE
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `MULTIPLE_SOURCES (PYTHON_TEMPLATE_REGISTRY + DISK_TECHNICAL_JSON_2023_2025 + LAYER_DEFAULT_REF_ASSOCIATION)`)

**Complete Code Skeleton (`CUBE_STANDARD`)**:
```sql
@EndUserText.label: '<Label>'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity <CubeName>
  as select from <BasicView> as Source
{
  key Source.<KeyField>,
      Source.<DimensionField>,
      @Semantics.currencyCode: true
      Source.<CurrencyField>,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: '<CurrencyField>'
      Source.<AmountField>
}
```
### 27. `CUBE_PARAMETERIZED` — Parameterized Analytical Cube

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 481)
- **CDS Layer & Entity Type**: `CUBE` / `VIEW_ENTITY`
- **Purpose**: Cube with input parameters and parameter forwarding.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_parameters
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW | Required Fields: grain keys; additive measures with @Aggregation.default; dimensions | Optional Fields: currency_code; unit_of_measure; conversion parameters
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE; @Analytics.dataCategory: #CUBE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query
- **Parameter Definitions**: Declare required parameters matching ParametersRegistry (vdm_v_display_currency, kurst, abap.dats, abap.numc(4))
- **Parameter Annotations**: DERIVED_VIA_PARAMETER_REGISTRY
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT; never direct-cast CURR->DECFLOAT34; use curr_to_decfloat_amount or two-step DEC cast
- **Functions & Expressions**: CURRENCY_CONVERSION; UNIT_CONVERSION; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; DIVISION; DATS_DAYS_BETWEEN; CASE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Only cardinality-safe 1:1 / N:1 lookups | Associations: association [0..1] to Dimension CDS with @ObjectModel.foreignKey.association
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: ADDITIVE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No #SUM on dimensions/IDs/ratios; Verify currency/unit refs on every CURR/QUAN measure; Forward all source parameters | Post-Gen: No NDIV0 in Cube DDL; No placeholder expressions; All associations exposed if referenced
- **Known Error Conditions**: ERR_NDIV0_UNKNOWN; ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_AGGREGATION_ON_RATIO; ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY | Correction Patterns: Bind CUKY/UNIT refs, use vdm_v_display_currency, replace NDIV0 with CASE/defer to Consumption
- **Reference Examples**: reference_examples/sales_cube_reference_pattern.asddls; reference_examples/imported/sales_performance/.../ZI_SalesPerformanceCube.txt; reference_examples/imported/collections/.../03_cube/ZI_COL_CollectionsCube.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify additive sums reconcile to source Basic/Composite totals; Verify zero fan-out across joins
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`5` (Canonical Det=`4`, Gemini=`0`, Aux=`1`) | Releases: 2023; 2025 | Objects: ZI_COLLECTIONS_CUBE; ZI_SALES_PERFORMANCE_CUBE
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CUBE_PARAMETERIZED`)**:
```sql
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_VIEW> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <KEYS_DIMENSIONS_MEASURES>
}
```
### 28. `CUBE_CURRENCY_CONVERSION` — Currency-Conversion Analytical Cube

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 482)
- **CDS Layer & Entity Type**: `CUBE` / `VIEW_ENTITY`
- **Purpose**: Cube performing currency_conversion() with P_DisplayCurrency and P_ExchangeRateType.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: currency_conversion_required
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW | Required Fields: grain keys; additive measures with @Aggregation.default; dimensions | Optional Fields: currency_code; unit_of_measure; conversion parameters
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE; @Analytics.dataCategory: #CUBE; @Semantics.amount.currencyCode
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query
- **Parameter Definitions**: P_DisplayCurrency : vdm_v_display_currency; P_ExchangeRateType : kurst
- **Parameter Annotations**: DERIVED_VIA_PARAMETER_REGISTRY
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT; never direct-cast CURR->DECFLOAT34; use curr_to_decfloat_amount or two-step DEC cast
- **Functions & Expressions**: CURRENCY_CONVERSION; UNIT_CONVERSION; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; DIVISION; DATS_DAYS_BETWEEN; CASE
- **KPI Formula Patterns**: currency_conversion(amount=>..., source_currency=>..., target_currency=>$parameters.P_DisplayCurrency, exchange_rate_date=>..., exchange_rate_type=>$parameters.P_ExchangeRateType, error_handling=>'SET_TO_NULL')
- **Joins & Associations**: Joins: Only cardinality-safe 1:1 / N:1 lookups | Associations: association [0..1] to Dimension CDS with @ObjectModel.foreignKey.association
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No #SUM on dimensions/IDs/ratios; Verify currency/unit refs on every CURR/QUAN measure; Forward all source parameters | Post-Gen: No NDIV0 in Cube DDL; No placeholder expressions; All associations exposed if referenced
- **Known Error Conditions**: ERR_NDIV0_UNKNOWN; ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_AGGREGATION_ON_RATIO; ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY | Correction Patterns: Bind CUKY/UNIT refs, use vdm_v_display_currency, replace NDIV0 with CASE/defer to Consumption
- **Reference Examples**: reference_examples/sales_cube_reference_pattern.asddls; reference_examples/imported/sales_performance/.../ZI_SalesPerformanceCube.txt; reference_examples/imported/collections/.../03_cube/ZI_COL_CollectionsCube.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify additive sums reconcile to source Basic/Composite totals; Verify zero fan-out across joins
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`2` (Canonical Det=`2`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_SALES_PERFORMANCE_CUBE
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CUBE_CURRENCY_CONVERSION`)**:
```sql
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_VIEW> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <KEYS_DIMENSIONS_MEASURES>
}
```
### 29. `CUBE_QUANTITY_CONVERSION` — Quantity-Conversion Analytical Cube

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 483)
- **CDS Layer & Entity Type**: `CUBE` / `VIEW_ENTITY`
- **Purpose**: Cube performing unit_conversion() across compatible UoMs.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: quantity_conversion_required
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW | Required Fields: grain keys; additive measures with @Aggregation.default; dimensions | Optional Fields: currency_code; unit_of_measure; conversion parameters
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE; @Analytics.dataCategory: #CUBE; @Semantics.quantity.unitOfMeasure
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query
- **Parameter Definitions**: P_TargetUnit : meins
- **Parameter Annotations**: DERIVED_VIA_PARAMETER_REGISTRY
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT; never direct-cast CURR->DECFLOAT34; use curr_to_decfloat_amount or two-step DEC cast
- **Functions & Expressions**: CURRENCY_CONVERSION; UNIT_CONVERSION; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; DIVISION; DATS_DAYS_BETWEEN; CASE
- **KPI Formula Patterns**: unit_conversion(...)
- **Joins & Associations**: Joins: Only cardinality-safe 1:1 / N:1 lookups | Associations: association [0..1] to Dimension CDS with @ObjectModel.foreignKey.association
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No #SUM on dimensions/IDs/ratios; Verify currency/unit refs on every CURR/QUAN measure; Forward all source parameters | Post-Gen: No NDIV0 in Cube DDL; No placeholder expressions; All associations exposed if referenced
- **Known Error Conditions**: ERR_NDIV0_UNKNOWN; ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_AGGREGATION_ON_RATIO; ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY | Correction Patterns: Bind CUKY/UNIT refs, use vdm_v_display_currency, replace NDIV0 with CASE/defer to Consumption
- **Reference Examples**: reference_examples/sales_cube_reference_pattern.asddls; reference_examples/imported/sales_performance/.../ZI_SalesPerformanceCube.txt; reference_examples/imported/collections/.../03_cube/ZI_COL_CollectionsCube.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify additive sums reconcile to source Basic/Composite totals; Verify zero fan-out across joins
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CUBE_QUANTITY_CONVERSION`)**:
```sql
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_VIEW> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <KEYS_DIMENSIONS_MEASURES>
}
```
### 30. `CUBE_ACTUAL_TARGET` — Actual vs Target Analytical Cube

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 484)
- **CDS Layer & Entity Type**: `CUBE` / `VIEW_ENTITY`
- **Purpose**: Cube unifying actual and target streams with common grain and currency.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: actual_vs_target
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW | Required Fields: grain keys; additive measures with @Aggregation.default; dimensions | Optional Fields: currency_code; unit_of_measure; conversion parameters
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE; @Analytics.dataCategory: #CUBE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query; @AnalyticsDetails.query.formula; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT; never direct-cast CURR->DECFLOAT34; use curr_to_decfloat_amount or two-step DEC cast
- **Functions & Expressions**: CURRENCY_CONVERSION; UNIT_CONVERSION; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; DIVISION; DATS_DAYS_BETWEEN; CASE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Only cardinality-safe 1:1 / N:1 lookups | Associations: association [0..1] to Dimension CDS with @ObjectModel.foreignKey.association
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No #SUM on dimensions/IDs/ratios; Verify currency/unit refs on every CURR/QUAN measure; Forward all source parameters | Post-Gen: No NDIV0 in Cube DDL; No placeholder expressions; All associations exposed if referenced
- **Known Error Conditions**: ERR_NDIV0_UNKNOWN; ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_AGGREGATION_ON_RATIO; ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY | Correction Patterns: Bind CUKY/UNIT refs, use vdm_v_display_currency, replace NDIV0 with CASE/defer to Consumption
- **Reference Examples**: reference_examples/sales_cube_reference_pattern.asddls; reference_examples/imported/sales_performance/.../ZI_SalesPerformanceCube.txt; reference_examples/imported/collections/.../03_cube/ZI_COL_CollectionsCube.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify additive sums reconcile to source Basic/Composite totals; Verify zero fan-out across joins
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CUBE_ACTUAL_TARGET`)**:
```sql
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_VIEW> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <KEYS_DIMENSIONS_MEASURES>
}
```
### 31. `CUBE_SNAPSHOT` — Snapshot Analytical Cube

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 485)
- **CDS Layer & Entity Type**: `CUBE` / `VIEW_ENTITY`
- **Purpose**: Cube modeling key-date balances/open amounts.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_snapshot
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW | Required Fields: grain keys; additive measures with @Aggregation.default; dimensions | Optional Fields: currency_code; unit_of_measure; conversion parameters
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE; @Analytics.dataCategory: #CUBE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query; @AnalyticsDetails.query.formula; @OData.publish; @Datasphere.*
- **Parameter Definitions**: P_KeyDate : abap.dats
- **Parameter Annotations**: DERIVED_VIA_PARAMETER_REGISTRY
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT; never direct-cast CURR->DECFLOAT34; use curr_to_decfloat_amount or two-step DEC cast
- **Functions & Expressions**: CURRENCY_CONVERSION; UNIT_CONVERSION; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; DIVISION; DATS_DAYS_BETWEEN; CASE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Only cardinality-safe 1:1 / N:1 lookups | Associations: association [0..1] to Dimension CDS with @ObjectModel.foreignKey.association
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No #SUM on dimensions/IDs/ratios; Verify currency/unit refs on every CURR/QUAN measure; Forward all source parameters | Post-Gen: No NDIV0 in Cube DDL; No placeholder expressions; All associations exposed if referenced
- **Known Error Conditions**: ERR_NDIV0_UNKNOWN; ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_AGGREGATION_ON_RATIO; ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY | Correction Patterns: Bind CUKY/UNIT refs, use vdm_v_display_currency, replace NDIV0 with CASE/defer to Consumption
- **Reference Examples**: reference_examples/sales_cube_reference_pattern.asddls; reference_examples/imported/sales_performance/.../ZI_SalesPerformanceCube.txt; reference_examples/imported/collections/.../03_cube/ZI_COL_CollectionsCube.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify additive sums reconcile to source Basic/Composite totals; Verify zero fan-out across joins
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`2` (Canonical Det=`2`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_COLLECTIONS_CUBE
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CUBE_SNAPSHOT`)**:
```sql
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_VIEW> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <KEYS_DIMENSIONS_MEASURES>
}
```
### 32. `CUBE_RECONCILIATION` — Reconciliation Analytical Cube

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 486)
- **CDS Layer & Entity Type**: `CUBE` / `VIEW_ENTITY`
- **Purpose**: Cube exposing reconciled operational and financial measures.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: reconciliation
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW | Required Fields: grain keys; additive measures with @Aggregation.default; dimensions | Optional Fields: currency_code; unit_of_measure; conversion parameters
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE; @Analytics.dataCategory: #CUBE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query; @AnalyticsDetails.query.formula; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT; never direct-cast CURR->DECFLOAT34; use curr_to_decfloat_amount or two-step DEC cast
- **Functions & Expressions**: CURRENCY_CONVERSION; UNIT_CONVERSION; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; DIVISION; DATS_DAYS_BETWEEN; CASE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Only cardinality-safe 1:1 / N:1 lookups | Associations: association [0..1] to Dimension CDS with @ObjectModel.foreignKey.association
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No #SUM on dimensions/IDs/ratios; Verify currency/unit refs on every CURR/QUAN measure; Forward all source parameters | Post-Gen: No NDIV0 in Cube DDL; No placeholder expressions; All associations exposed if referenced
- **Known Error Conditions**: ERR_NDIV0_UNKNOWN; ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_AGGREGATION_ON_RATIO; ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY | Correction Patterns: Bind CUKY/UNIT refs, use vdm_v_display_currency, replace NDIV0 with CASE/defer to Consumption
- **Reference Examples**: reference_examples/sales_cube_reference_pattern.asddls; reference_examples/imported/sales_performance/.../ZI_SalesPerformanceCube.txt; reference_examples/imported/collections/.../03_cube/ZI_COL_CollectionsCube.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify additive sums reconcile to source Basic/Composite totals; Verify zero fan-out across joins
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CUBE_RECONCILIATION`)**:
```sql
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_VIEW> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <KEYS_DIMENSIONS_MEASURES>
}
```
### 33. `CUBE_AGING` — Aging Analytical Cube

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 487)
- **CDS Layer & Entity Type**: `CUBE` / `VIEW_ENTITY`
- **Purpose**: Cube computing key-date aging buckets via CASE + DATS_DAYS_BETWEEN.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_aging
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW | Required Fields: grain keys; additive measures with @Aggregation.default; dimensions | Optional Fields: currency_code; unit_of_measure; conversion parameters
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE; @Analytics.dataCategory: #CUBE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query; @AnalyticsDetails.query.formula; @OData.publish; @Datasphere.*
- **Parameter Definitions**: P_KeyDate : abap.dats
- **Parameter Annotations**: DERIVED_VIA_PARAMETER_REGISTRY
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT; never direct-cast CURR->DECFLOAT34; use curr_to_decfloat_amount or two-step DEC cast
- **Functions & Expressions**: CURRENCY_CONVERSION; UNIT_CONVERSION; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; DIVISION; DATS_DAYS_BETWEEN; CASE
- **KPI Formula Patterns**: case when dats_days_between(DueDate, $parameters.P_KeyDate) <= 30 ... end
- **Joins & Associations**: Joins: Only cardinality-safe 1:1 / N:1 lookups | Associations: association [0..1] to Dimension CDS with @ObjectModel.foreignKey.association
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No #SUM on dimensions/IDs/ratios; Verify currency/unit refs on every CURR/QUAN measure; Forward all source parameters | Post-Gen: No NDIV0 in Cube DDL; No placeholder expressions; All associations exposed if referenced
- **Known Error Conditions**: ERR_NDIV0_UNKNOWN; ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_AGGREGATION_ON_RATIO; ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY | Correction Patterns: Bind CUKY/UNIT refs, use vdm_v_display_currency, replace NDIV0 with CASE/defer to Consumption
- **Reference Examples**: reference_examples/sales_cube_reference_pattern.asddls; reference_examples/imported/sales_performance/.../ZI_SalesPerformanceCube.txt; reference_examples/imported/collections/.../03_cube/ZI_COL_CollectionsCube.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify additive sums reconcile to source Basic/Composite totals; Verify zero fan-out across joins
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`3` (Canonical Det=`2`, Gemini=`0`, Aux=`1`) | Releases: 2023; 2025 | Objects: ZI_COLLECTIONS_CUBE
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CUBE_AGING`)**:
```sql
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_VIEW> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <KEYS_DIMENSIONS_MEASURES>
}
```
### 34. `CUBE_MULTI_SOURCE` — Multi-Source Analytical Cube

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 488)
- **CDS Layer & Entity Type**: `CUBE` / `VIEW_ENTITY`
- **Purpose**: Cube built over Composite multi-source integration layer.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: multi_source
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW | Required Fields: grain keys; additive measures with @Aggregation.default; dimensions | Optional Fields: currency_code; unit_of_measure; conversion parameters
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE; @Analytics.dataCategory: #CUBE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query; @AnalyticsDetails.query.formula; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT; never direct-cast CURR->DECFLOAT34; use curr_to_decfloat_amount or two-step DEC cast
- **Functions & Expressions**: CURRENCY_CONVERSION; UNIT_CONVERSION; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; DIVISION; DATS_DAYS_BETWEEN; CASE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Only cardinality-safe 1:1 / N:1 lookups | Associations: association [0..1] to Dimension CDS with @ObjectModel.foreignKey.association
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No #SUM on dimensions/IDs/ratios; Verify currency/unit refs on every CURR/QUAN measure; Forward all source parameters | Post-Gen: No NDIV0 in Cube DDL; No placeholder expressions; All associations exposed if referenced
- **Known Error Conditions**: ERR_NDIV0_UNKNOWN; ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_AGGREGATION_ON_RATIO; ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY | Correction Patterns: Bind CUKY/UNIT refs, use vdm_v_display_currency, replace NDIV0 with CASE/defer to Consumption
- **Reference Examples**: reference_examples/sales_cube_reference_pattern.asddls; reference_examples/imported/sales_performance/.../ZI_SalesPerformanceCube.txt; reference_examples/imported/collections/.../03_cube/ZI_COL_CollectionsCube.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify additive sums reconcile to source Basic/Composite totals; Verify zero fan-out across joins
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CUBE_MULTI_SOURCE`)**:
```sql
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_VIEW> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <KEYS_DIMENSIONS_MEASURES>
}
```
### 35. `CUBE_RESTRICTED_MEASURES` — Cube Supporting Restricted Measures

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 489)
- **CDS Layer & Entity Type**: `CUBE` / `VIEW_ENTITY`
- **Purpose**: Cube exposing period/status attributes required for Consumption restricted measures.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_restricted_measures
- **Required Input Metadata**: Source Types: BASIC_VIEW; COMPOSITE_VIEW | Required Fields: grain keys; additive measures with @Aggregation.default; dimensions | Optional Fields: currency_code; unit_of_measure; conversion parameters
- **Mandatory Annotations**: @VDM.viewType: #COMPOSITE; @Analytics.dataCategory: #CUBE
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query; @AnalyticsDetails.query.formula; @OData.publish; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Never cast CUKY/UNIT; never direct-cast CURR->DECFLOAT34; use curr_to_decfloat_amount or two-step DEC cast
- **Functions & Expressions**: CURRENCY_CONVERSION; UNIT_CONVERSION; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; DIVISION; DATS_DAYS_BETWEEN; CASE
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Only cardinality-safe 1:1 / N:1 lookups | Associations: association [0..1] to Dimension CDS with @ObjectModel.foreignKey.association
- **Cardinality Rules**: [0..1]; [1..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No #SUM on dimensions/IDs/ratios; Verify currency/unit refs on every CURR/QUAN measure; Forward all source parameters | Post-Gen: No NDIV0 in Cube DDL; No placeholder expressions; All associations exposed if referenced
- **Known Error Conditions**: ERR_NDIV0_UNKNOWN; ERR_MISSING_CURRENCY_REF; ERR_MISSING_UNIT_REF; ERR_AGGREGATION_ON_RATIO; ERR_WRONG_DATA_TYPE_DISPLAYCURRENCY | Correction Patterns: Bind CUKY/UNIT refs, use vdm_v_display_currency, replace NDIV0 with CASE/defer to Consumption
- **Reference Examples**: reference_examples/sales_cube_reference_pattern.asddls; reference_examples/imported/sales_performance/.../ZI_SalesPerformanceCube.txt; reference_examples/imported/collections/.../03_cube/ZI_COL_CollectionsCube.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify additive sums reconcile to source Basic/Composite totals; Verify zero fan-out across joins
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`8` (Canonical Det=`8`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZI_ACTUAL_TGT_CUBE; ZI_INVENTORY_ANALYTICS_CUBE; ZI_PROCUREMENT_PERF_CUBE; ZI_SALES_PERFORMANCE_CUBE
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CUBE_RESTRICTED_MEASURES`)**:
```sql
@EndUserText.label: '<LABEL>'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity <OBJECT_NAME>
  <PARAMETERS>
  as select from <SOURCE_VIEW> as Source
  <JOINS_AND_ASSOCIATIONS>
{
  <KEYS_DIMENSIONS_MEASURES>
}
```
### 36. `CONSUMPTION_CLASSIC_ANALYTICAL_QUERY` — Classic DDIC Analytical Query

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 491)
- **CDS Layer & Entity Type**: `CONSUMPTION` / `DDIC_BASED_VIEW`
- **Purpose**: Classic DDIC-based analytical query (@Analytics.query: true; deprecated for new dev in 2025, backward compatible).
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: layer == CONSUMPTION
- **Required Input Metadata**: Source Types: CUBE_VIEW | Required Fields: query axes dimensions; cube measures; derived KPI formulas | Optional Fields: DisplayCurrency parameters; KeyDate / Period parameters
- **Mandatory Annotations**: @AbapCatalog.sqlViewName; @VDM.viewType: #CONSUMPTION; @Analytics.query: true
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: provider contract analytical_query; define transient view entity; @Datasphere.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Use virtual <Unit> : dd_cds_calculated_unit for Amount/Quantity ratios, cast( '%' as abap.unit( 3 ) ) for percentages, and cast( 1 as abap.int4 ) ONLY with @AnalyticsDetails.exceptionAggregationSteps #COUNT_DISTINCT
- **Functions & Expressions**: RATIO_OF; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; EXCEPTION_AGGREGATION (COUNT_DISTINCT)
- **KPI Formula Patterns**: Classic @DefaultAggregation: #FORMULA + @AnalyticsDetails.query.formula: 'NDIV0(...)' + exceptionAggregationSteps
- **Joins & Associations**: Joins: Analytical Projection Queries do NOT add SQL joins; project from Cube | Associations: Propagated via Cube or analytical projection
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No dummy `1 as KPI` or `cast(0 as ...)` without verified semantics; Forward all mandatory Cube parameters; Distinguish AverageSellingPrice (Amount/Qty) from AverageInvoiceValue (Amount/DistinctDocs) | Post-Gen: Verify every query field exists in source Cube; Verify @AccessControl.authorizationCheck: #NOT_ALLOWED on transient queries; Intended SAC Live InA data source only (SAC connectivity is OUT_OF_SCOPE)
- **Known Error Conditions**: ERR_CLASSIC_VS_TRANSIENT_QUERY; ERR_MISSING_PARAM_FORWARDING_RUNTIME; ERR_PERCENTAGEUNIT_NOT_FOUND; ERR_UNKNOWN_FUNCTION_NDIV0 | Correction Patterns: Remove sqlViewName/@Analytics.query: true/@AnalyticsDetails.query.formula on transient queries; use @Aggregation.default: #FORMULA + ratio_of / curr_to_decfloat_amount
- **Reference Examples**: https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; sap_cds_technical_knowledge/s4hana_2025/templates/analytical_projection.json; reference_examples/imported/sales_performance/.../ZC_SalesPerformanceQuery.txt; reference_examples/imported/sales_performance/.../ZC_SalesProductMarginQuery.txt; reference_examples/imported/collections/.../04_query/ZC_COL_CollectionsTQ.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify post-aggregation ratio = SUM(Num)/SUM(Den); Verify zero-denominator handling via ratio_of returns 0 without dump
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CONSUMPTION_CLASSIC_ANALYTICAL_QUERY`)**:
```sql
@AbapCatalog.sqlViewName: '<SQL_VIEW_NAME>'
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: '<LABEL>'
@VDM.viewType: #CONSUMPTION
@Analytics.query: true
define view <OBJECT_NAME>
  as select from <CUBE_NAME>
{
  <ROWS_COLUMNS_FORMULAS>
}
```
### 37. `CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY` — Transient Analytical Projection Query

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 492)
- **CDS Layer & Entity Type**: `CONSUMPTION` / `PROJECTION_VIEW`
- **Purpose**: Modern S/4HANA 2023/2025 transient view entity with provider contract analytical_query.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: layer == CONSUMPTION
- **Required Input Metadata**: Source Types: CUBE_VIEW | Required Fields: query axes dimensions; cube measures; derived KPI formulas | Optional Fields: DisplayCurrency parameters; KeyDate / Period parameters
- **Mandatory Annotations**: @AccessControl.authorizationCheck: #NOT_ALLOWED; provider contract analytical_query
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @AbapCatalog.sqlViewName; @Analytics.dataCategory: #CUBE; @AnalyticsDetails.query.formula
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Use virtual <Unit> : dd_cds_calculated_unit for Amount/Quantity ratios, cast( '%' as abap.unit( 3 ) ) for percentages, and cast( 1 as abap.int4 ) ONLY with @AnalyticsDetails.exceptionAggregationSteps #COUNT_DISTINCT
- **Functions & Expressions**: RATIO_OF; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; EXCEPTION_AGGREGATION (COUNT_DISTINCT)
- **KPI Formula Patterns**: Inline @Aggregation.default: #FORMULA (ratio_of / curr_to_decfloat_amount) + @AnalyticsDetails.exceptionAggregationSteps
- **Joins & Associations**: Joins: Analytical Projection Queries do NOT add SQL joins; project from Cube | Associations: Propagated via Cube or analytical projection
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No dummy `1 as KPI` or `cast(0 as ...)` without verified semantics; Forward all mandatory Cube parameters; Distinguish AverageSellingPrice (Amount/Qty) from AverageInvoiceValue (Amount/DistinctDocs) | Post-Gen: Verify every query field exists in source Cube; Verify @AccessControl.authorizationCheck: #NOT_ALLOWED on transient queries; Intended SAC Live InA data source only (SAC connectivity is OUT_OF_SCOPE)
- **Known Error Conditions**: ERR_CLASSIC_VS_TRANSIENT_QUERY; ERR_MISSING_PARAM_FORWARDING_RUNTIME; ERR_PERCENTAGEUNIT_NOT_FOUND; ERR_UNKNOWN_FUNCTION_NDIV0 | Correction Patterns: Remove sqlViewName/@Analytics.query: true/@AnalyticsDetails.query.formula on transient queries; use @Aggregation.default: #FORMULA + ratio_of / curr_to_decfloat_amount
- **Reference Examples**: https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; sap_cds_technical_knowledge/s4hana_2025/templates/analytical_projection.json; reference_examples/imported/sales_performance/.../ZC_SalesPerformanceQuery.txt; reference_examples/imported/sales_performance/.../ZC_SalesProductMarginQuery.txt; reference_examples/imported/collections/.../04_query/ZC_COL_CollectionsTQ.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract; ev_tech_functions; ev_tech_s4_2025
- **Direct Test References**: test_phase2_knowledge_validators_lab.py; test_phase3_4_correctness_and_gemini.py; test_phase3_correctness.py | Functional Cases: Verify post-aggregation ratio = SUM(Num)/SUM(Den); Verify zero-denominator handling via ratio_of returns 0 without dump
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`11` (Canonical Det=`10`, Gemini=`0`, Aux=`1`) | Releases: 2023; 2025 | Objects: ZC_ACTUAL_TGT_Q; ZC_COLLECTIONS_Q; ZC_INVENTORY_ANALYTICS_Q; ZC_PROCUREMENT_PERF_Q; ZC_SALES_PERFORMANCE_Q
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `MULTIPLE_SOURCES (PYTHON_TEMPLATE_REGISTRY + DISK_TECHNICAL_JSON_2023_2025 + LAYER_DEFAULT_REF_ASSOCIATION)`)

**Complete Code Skeleton (`CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY`)**:
```sql
@EndUserText.label: '<Label>'
@AccessControl.authorizationCheck: #NOT_ALLOWED
define transient view entity <QueryName>
  provider contract analytical_query
  as projection on <CubeView>
{
  @AnalyticsDetails.query.axis: #ROWS
  <DimensionField>,
  @AnalyticsDetails.query.axis: #COLUMNS
  @Aggregation.default: #SUM
  <MeasureField>,
  @AnalyticsDetails.query.axis: #COLUMNS
  @Aggregation.default: #FORMULA
  <FormulaExpr> as <CalculatedMeasure>
}
```
### 38. `CONSUMPTION_PARAMETERIZED_QUERY` — Parameterized Analytical Query

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 493)
- **CDS Layer & Entity Type**: `CONSUMPTION` / `PROJECTION_VIEW`
- **Purpose**: Transient analytical query forwarding parameters to underlying Cube.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_parameters
- **Required Input Metadata**: Source Types: CUBE_VIEW | Required Fields: query axes dimensions; cube measures; derived KPI formulas | Optional Fields: DisplayCurrency parameters; KeyDate / Period parameters
- **Mandatory Annotations**: @AccessControl.authorizationCheck: #NOT_ALLOWED; provider contract analytical_query
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @AbapCatalog.sqlViewName; @AnalyticsDetails.query.formula
- **Parameter Definitions**: Declare required parameters matching ParametersRegistry (vdm_v_display_currency, kurst, abap.dats, abap.numc(4))
- **Parameter Annotations**: DERIVED_VIA_PARAMETER_REGISTRY
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Use virtual <Unit> : dd_cds_calculated_unit for Amount/Quantity ratios, cast( '%' as abap.unit( 3 ) ) for percentages, and cast( 1 as abap.int4 ) ONLY with @AnalyticsDetails.exceptionAggregationSteps #COUNT_DISTINCT
- **Functions & Expressions**: RATIO_OF; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; EXCEPTION_AGGREGATION (COUNT_DISTINCT)
- **KPI Formula Patterns**: Inline @Aggregation.default: #FORMULA (ratio_of / curr_to_decfloat_amount) + @AnalyticsDetails.exceptionAggregationSteps
- **Joins & Associations**: Joins: Analytical Projection Queries do NOT add SQL joins; project from Cube | Associations: Propagated via Cube or analytical projection
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No dummy `1 as KPI` or `cast(0 as ...)` without verified semantics; Forward all mandatory Cube parameters; Distinguish AverageSellingPrice (Amount/Qty) from AverageInvoiceValue (Amount/DistinctDocs) | Post-Gen: Verify every query field exists in source Cube; Verify @AccessControl.authorizationCheck: #NOT_ALLOWED on transient queries; Intended SAC Live InA data source only (SAC connectivity is OUT_OF_SCOPE)
- **Known Error Conditions**: ERR_CLASSIC_VS_TRANSIENT_QUERY; ERR_MISSING_PARAM_FORWARDING_RUNTIME; ERR_PERCENTAGEUNIT_NOT_FOUND; ERR_UNKNOWN_FUNCTION_NDIV0 | Correction Patterns: Remove sqlViewName/@Analytics.query: true/@AnalyticsDetails.query.formula on transient queries; use @Aggregation.default: #FORMULA + ratio_of / curr_to_decfloat_amount
- **Reference Examples**: https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; sap_cds_technical_knowledge/s4hana_2025/templates/analytical_projection.json; reference_examples/imported/sales_performance/.../ZC_SalesPerformanceQuery.txt; reference_examples/imported/sales_performance/.../ZC_SalesProductMarginQuery.txt; reference_examples/imported/collections/.../04_query/ZC_COL_CollectionsTQ.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify post-aggregation ratio = SUM(Num)/SUM(Den); Verify zero-denominator handling via ratio_of returns 0 without dump
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`5` (Canonical Det=`4`, Gemini=`0`, Aux=`1`) | Releases: 2023; 2025 | Objects: ZC_COLLECTIONS_Q; ZC_SALES_PERFORMANCE_Q
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CONSUMPTION_PARAMETERIZED_QUERY`)**:
```sql
@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: '<LABEL>'
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity <OBJECT_NAME>
  provider contract analytical_query
  <PARAMETERS>
  as projection on <CUBE_NAME>
{
  <ROWS_COLUMNS_FORMULAS>
}
```
### 39. `CONSUMPTION_RESTRICTED_MEASURES` — Analytical Query With Restricted Measures

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 494)
- **CDS Layer & Entity Type**: `CONSUMPTION` / `PROJECTION_VIEW`
- **Purpose**: Query projecting Cube restricted period/status measures with analytical axes.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_restricted_measures
- **Required Input Metadata**: Source Types: CUBE_VIEW | Required Fields: query axes dimensions; cube measures; derived KPI formulas | Optional Fields: DisplayCurrency parameters; KeyDate / Period parameters
- **Mandatory Annotations**: @AccessControl.authorizationCheck: #NOT_ALLOWED; provider contract analytical_query
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @AnalyticsDetails.query.formula
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Use virtual <Unit> : dd_cds_calculated_unit for Amount/Quantity ratios, cast( '%' as abap.unit( 3 ) ) for percentages, and cast( 1 as abap.int4 ) ONLY with @AnalyticsDetails.exceptionAggregationSteps #COUNT_DISTINCT
- **Functions & Expressions**: RATIO_OF; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; EXCEPTION_AGGREGATION (COUNT_DISTINCT)
- **KPI Formula Patterns**: Inline @Aggregation.default: #FORMULA (ratio_of / curr_to_decfloat_amount) + @AnalyticsDetails.exceptionAggregationSteps
- **Joins & Associations**: Joins: Analytical Projection Queries do NOT add SQL joins; project from Cube | Associations: Propagated via Cube or analytical projection
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No dummy `1 as KPI` or `cast(0 as ...)` without verified semantics; Forward all mandatory Cube parameters; Distinguish AverageSellingPrice (Amount/Qty) from AverageInvoiceValue (Amount/DistinctDocs) | Post-Gen: Verify every query field exists in source Cube; Verify @AccessControl.authorizationCheck: #NOT_ALLOWED on transient queries; Intended SAC Live InA data source only (SAC connectivity is OUT_OF_SCOPE)
- **Known Error Conditions**: ERR_CLASSIC_VS_TRANSIENT_QUERY; ERR_MISSING_PARAM_FORWARDING_RUNTIME; ERR_PERCENTAGEUNIT_NOT_FOUND; ERR_UNKNOWN_FUNCTION_NDIV0 | Correction Patterns: Remove sqlViewName/@Analytics.query: true/@AnalyticsDetails.query.formula on transient queries; use @Aggregation.default: #FORMULA + ratio_of / curr_to_decfloat_amount
- **Reference Examples**: https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; sap_cds_technical_knowledge/s4hana_2025/templates/analytical_projection.json; reference_examples/imported/sales_performance/.../ZC_SalesPerformanceQuery.txt; reference_examples/imported/sales_performance/.../ZC_SalesProductMarginQuery.txt; reference_examples/imported/collections/.../04_query/ZC_COL_CollectionsTQ.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify post-aggregation ratio = SUM(Num)/SUM(Den); Verify zero-denominator handling via ratio_of returns 0 without dump
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CONSUMPTION_RESTRICTED_MEASURES`)**:
```sql
@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: '<LABEL>'
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity <OBJECT_NAME>
  provider contract analytical_query
  <PARAMETERS>
  as projection on <CUBE_NAME>
{
  <ROWS_COLUMNS_FORMULAS>
}
```
### 40. `CONSUMPTION_FORMULA_MEASURES` — Analytical Query With Post-Aggregation Formulas

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 495)
- **CDS Layer & Entity Type**: `CONSUMPTION` / `PROJECTION_VIEW`
- **Purpose**: Transient analytical projection computing ratios, margins, and averages inline via @Aggregation.default: #FORMULA + ratio_of / curr_to_decfloat_amount.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_formulas
- **Required Input Metadata**: Source Types: CUBE_VIEW | Required Fields: query axes dimensions; cube measures; derived KPI formulas | Optional Fields: DisplayCurrency parameters; KeyDate / Period parameters
- **Mandatory Annotations**: @AccessControl.authorizationCheck: #NOT_ALLOWED; @Aggregation.default: #FORMULA; provider contract analytical_query
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @AnalyticsDetails.query.formula; @AbapCatalog.sqlViewName
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Use virtual <Unit> : dd_cds_calculated_unit for Amount/Quantity ratios, cast( '%' as abap.unit( 3 ) ) for percentages, and cast( 1 as abap.int4 ) ONLY with @AnalyticsDetails.exceptionAggregationSteps #COUNT_DISTINCT
- **Functions & Expressions**: RATIO_OF; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; EXCEPTION_AGGREGATION (COUNT_DISTINCT)
- **KPI Formula Patterns**: @Aggregation.default: #FORMULA @Semantics.quantity.unitOfMeasure: 'PercentUnit' ratio_of( portion => <num>, total => <den> ) * 100 as <Alias>
- **Joins & Associations**: Joins: Analytical Projection Queries do NOT add SQL joins; project from Cube | Associations: Propagated via Cube or analytical projection
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No dummy `1 as KPI` or `cast(0 as ...)` without verified semantics; Forward all mandatory Cube parameters; Distinguish AverageSellingPrice (Amount/Qty) from AverageInvoiceValue (Amount/DistinctDocs) | Post-Gen: Verify every query field exists in source Cube; Verify @AccessControl.authorizationCheck: #NOT_ALLOWED on transient queries; Intended SAC Live InA data source only (SAC connectivity is OUT_OF_SCOPE)
- **Known Error Conditions**: ERR_CLASSIC_VS_TRANSIENT_QUERY; ERR_MISSING_PARAM_FORWARDING_RUNTIME; ERR_PERCENTAGEUNIT_NOT_FOUND; ERR_UNKNOWN_FUNCTION_NDIV0 | Correction Patterns: Remove sqlViewName/@Analytics.query: true/@AnalyticsDetails.query.formula on transient queries; use @Aggregation.default: #FORMULA + ratio_of / curr_to_decfloat_amount
- **Reference Examples**: https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; sap_cds_technical_knowledge/s4hana_2025/templates/analytical_projection.json; reference_examples/imported/sales_performance/.../ZC_SalesPerformanceQuery.txt; reference_examples/imported/sales_performance/.../ZC_SalesProductMarginQuery.txt; reference_examples/imported/collections/.../04_query/ZC_COL_CollectionsTQ.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify post-aggregation ratio = SUM(Num)/SUM(Den); Verify zero-denominator handling via ratio_of returns 0 without dump
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`8` (Canonical Det=`8`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZC_ACTUAL_TGT_Q; ZC_INVENTORY_ANALYTICS_Q; ZC_PROCUREMENT_PERF_Q; ZC_SALES_PERFORMANCE_Q
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CONSUMPTION_FORMULA_MEASURES`)**:
```sql
@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: '<LABEL>'
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity <OBJECT_NAME>
  provider contract analytical_query
  <PARAMETERS>
  as projection on <CUBE_NAME>
{
  <ROWS_COLUMNS_FORMULAS>
}
```
### 41. `CONSUMPTION_EXCEPTION_AGGREGATION` — Analytical Query With Exception Aggregation

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 496)
- **CDS Layer & Entity Type**: `CONSUMPTION` / `PROJECTION_VIEW`
- **Purpose**: Query defining @AnalyticsDetails.exceptionAggregationSteps.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: exception_aggregation
- **Required Input Metadata**: Source Types: CUBE_VIEW | Required Fields: query axes dimensions; cube measures; derived KPI formulas | Optional Fields: DisplayCurrency parameters; KeyDate / Period parameters
- **Mandatory Annotations**: @AccessControl.authorizationCheck: #NOT_ALLOWED; @AnalyticsDetails.exceptionAggregationSteps; provider contract analytical_query
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @AnalyticsDetails.query.formula
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Use virtual <Unit> : dd_cds_calculated_unit for Amount/Quantity ratios, cast( '%' as abap.unit( 3 ) ) for percentages, and cast( 1 as abap.int4 ) ONLY with @AnalyticsDetails.exceptionAggregationSteps #COUNT_DISTINCT
- **Functions & Expressions**: RATIO_OF; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; EXCEPTION_AGGREGATION (COUNT_DISTINCT)
- **KPI Formula Patterns**: Inline @Aggregation.default: #FORMULA (ratio_of / curr_to_decfloat_amount) + @AnalyticsDetails.exceptionAggregationSteps
- **Joins & Associations**: Joins: Analytical Projection Queries do NOT add SQL joins; project from Cube | Associations: Propagated via Cube or analytical projection
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: COUNT_DISTINCT / LAST / AVG
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No dummy `1 as KPI` or `cast(0 as ...)` without verified semantics; Forward all mandatory Cube parameters; Distinguish AverageSellingPrice (Amount/Qty) from AverageInvoiceValue (Amount/DistinctDocs) | Post-Gen: Verify every query field exists in source Cube; Verify @AccessControl.authorizationCheck: #NOT_ALLOWED on transient queries; Intended SAC Live InA data source only (SAC connectivity is OUT_OF_SCOPE)
- **Known Error Conditions**: ERR_CLASSIC_VS_TRANSIENT_QUERY; ERR_MISSING_PARAM_FORWARDING_RUNTIME; ERR_PERCENTAGEUNIT_NOT_FOUND; ERR_UNKNOWN_FUNCTION_NDIV0 | Correction Patterns: Remove sqlViewName/@Analytics.query: true/@AnalyticsDetails.query.formula on transient queries; use @Aggregation.default: #FORMULA + ratio_of / curr_to_decfloat_amount
- **Reference Examples**: https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; sap_cds_technical_knowledge/s4hana_2025/templates/analytical_projection.json; reference_examples/imported/sales_performance/.../ZC_SalesPerformanceQuery.txt; reference_examples/imported/sales_performance/.../ZC_SalesProductMarginQuery.txt; reference_examples/imported/collections/.../04_query/ZC_COL_CollectionsTQ.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify post-aggregation ratio = SUM(Num)/SUM(Den); Verify zero-denominator handling via ratio_of returns 0 without dump
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CONSUMPTION_EXCEPTION_AGGREGATION`)**:
```sql
@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: '<LABEL>'
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity <OBJECT_NAME>
  provider contract analytical_query
  <PARAMETERS>
  as projection on <CUBE_NAME>
{
  <ROWS_COLUMNS_FORMULAS>
}
```
### 42. `CONSUMPTION_DISTINCT_COUNT` — Analytical Query With Distinct Count

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 497)
- **CDS Layer & Entity Type**: `CONSUMPTION` / `PROJECTION_VIEW`
- **Purpose**: Query counting distinct keys via @Aggregation.default: #FORMULA + @AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregationBehavior: #COUNT_DISTINCT }].
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_distinct_count
- **Required Input Metadata**: Source Types: CUBE_VIEW | Required Fields: query axes dimensions; cube measures; derived KPI formulas | Optional Fields: DisplayCurrency parameters; KeyDate / Period parameters
- **Mandatory Annotations**: @AccessControl.authorizationCheck: #NOT_ALLOWED; @Aggregation.default: #FORMULA; @AnalyticsDetails.exceptionAggregationSteps
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @AnalyticsDetails.query.formula
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Use virtual <Unit> : dd_cds_calculated_unit for Amount/Quantity ratios, cast( '%' as abap.unit( 3 ) ) for percentages, and cast( 1 as abap.int4 ) ONLY with @AnalyticsDetails.exceptionAggregationSteps #COUNT_DISTINCT
- **Functions & Expressions**: RATIO_OF; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; EXCEPTION_AGGREGATION (COUNT_DISTINCT)
- **KPI Formula Patterns**: Inline @Aggregation.default: #FORMULA (ratio_of / curr_to_decfloat_amount) + @AnalyticsDetails.exceptionAggregationSteps
- **Joins & Associations**: Joins: Analytical Projection Queries do NOT add SQL joins; project from Cube | Associations: Propagated via Cube or analytical projection
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: COUNT_DISTINCT
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No dummy `1 as KPI` or `cast(0 as ...)` without verified semantics; Forward all mandatory Cube parameters; Distinguish AverageSellingPrice (Amount/Qty) from AverageInvoiceValue (Amount/DistinctDocs) | Post-Gen: Verify every query field exists in source Cube; Verify @AccessControl.authorizationCheck: #NOT_ALLOWED on transient queries; Intended SAC Live InA data source only (SAC connectivity is OUT_OF_SCOPE)
- **Known Error Conditions**: ERR_CLASSIC_VS_TRANSIENT_QUERY; ERR_MISSING_PARAM_FORWARDING_RUNTIME; ERR_PERCENTAGEUNIT_NOT_FOUND; ERR_UNKNOWN_FUNCTION_NDIV0 | Correction Patterns: Remove sqlViewName/@Analytics.query: true/@AnalyticsDetails.query.formula on transient queries; use @Aggregation.default: #FORMULA + ratio_of / curr_to_decfloat_amount
- **Reference Examples**: https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; sap_cds_technical_knowledge/s4hana_2025/templates/analytical_projection.json; reference_examples/imported/sales_performance/.../ZC_SalesPerformanceQuery.txt; reference_examples/imported/sales_performance/.../ZC_SalesProductMarginQuery.txt; reference_examples/imported/collections/.../04_query/ZC_COL_CollectionsTQ.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify post-aggregation ratio = SUM(Num)/SUM(Den); Verify zero-denominator handling via ratio_of returns 0 without dump
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`2` (Canonical Det=`2`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZC_SALES_PERFORMANCE_Q
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CONSUMPTION_DISTINCT_COUNT`)**:
```sql
@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: '<LABEL>'
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity <OBJECT_NAME>
  provider contract analytical_query
  <PARAMETERS>
  as projection on <CUBE_NAME>
{
  <ROWS_COLUMNS_FORMULAS>
}
```
### 43. `CONSUMPTION_TIME_COMPARISON` — Analytical Query With YoY/MoM Time Comparison

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 498)
- **CDS Layer & Entity Type**: `CONSUMPTION` / `PROJECTION_VIEW`
- **Purpose**: Query computing YoY/MoM growth inline via @Aggregation.default: #FORMULA + ratio_of over Cube current/previous year measures.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: has_time_comparison
- **Required Input Metadata**: Source Types: CUBE_VIEW | Required Fields: query axes dimensions; cube measures; derived KPI formulas | Optional Fields: DisplayCurrency parameters; KeyDate / Period parameters
- **Mandatory Annotations**: @AccessControl.authorizationCheck: #NOT_ALLOWED; @Aggregation.default: #FORMULA; provider contract analytical_query
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @Analytics.query: true; @AnalyticsDetails.query.formula
- **Parameter Definitions**: P_CurrentYear : abap.numc(4); P_PreviousYear : abap.numc(4)
- **Parameter Annotations**: DERIVED_VIA_PARAMETER_REGISTRY
- **Parameter Forwarding Rules**: Forward every source parameter as ( P_Param : $parameters.P_Param )
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Use virtual <Unit> : dd_cds_calculated_unit for Amount/Quantity ratios, cast( '%' as abap.unit( 3 ) ) for percentages, and cast( 1 as abap.int4 ) ONLY with @AnalyticsDetails.exceptionAggregationSteps #COUNT_DISTINCT
- **Functions & Expressions**: RATIO_OF; CURR_TO_DECFLOAT_AMOUNT; GET_NUMERIC_VALUE; EXCEPTION_AGGREGATION (COUNT_DISTINCT)
- **KPI Formula Patterns**: Inline @Aggregation.default: #FORMULA (ratio_of / curr_to_decfloat_amount) + @AnalyticsDetails.exceptionAggregationSteps
- **Joins & Associations**: Joins: Analytical Projection Queries do NOT add SQL joins; project from Cube | Associations: Propagated via Cube or analytical projection
- **Cardinality Rules**: [0..1]
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: No dummy `1 as KPI` or `cast(0 as ...)` without verified semantics; Forward all mandatory Cube parameters; Distinguish AverageSellingPrice (Amount/Qty) from AverageInvoiceValue (Amount/DistinctDocs) | Post-Gen: Verify every query field exists in source Cube; Verify @AccessControl.authorizationCheck: #NOT_ALLOWED on transient queries; Intended SAC Live InA data source only (SAC connectivity is OUT_OF_SCOPE)
- **Known Error Conditions**: ERR_CLASSIC_VS_TRANSIENT_QUERY; ERR_MISSING_PARAM_FORWARDING_RUNTIME; ERR_PERCENTAGEUNIT_NOT_FOUND; ERR_UNKNOWN_FUNCTION_NDIV0 | Correction Patterns: Remove sqlViewName/@Analytics.query: true/@AnalyticsDetails.query.formula on transient queries; use @Aggregation.default: #FORMULA + ratio_of / curr_to_decfloat_amount
- **Reference Examples**: https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; sap_cds_technical_knowledge/s4hana_2025/templates/analytical_projection.json; reference_examples/imported/sales_performance/.../ZC_SalesPerformanceQuery.txt; reference_examples/imported/sales_performance/.../ZC_SalesProductMarginQuery.txt; reference_examples/imported/collections/.../04_query/ZC_COL_CollectionsTQ.asddls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify post-aggregation ratio = SUM(Num)/SUM(Den); Verify zero-denominator handling via ratio_of returns 0 without dump
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`2` (Canonical Det=`2`, Gemini=`0`, Aux=`0`) | Releases: 2023; 2025 | Objects: ZC_SALES_PERFORMANCE_Q
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`CONSUMPTION_TIME_COMPARISON`)**:
```sql
@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: '<LABEL>'
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity <OBJECT_NAME>
  provider contract analytical_query
  <PARAMETERS>
  as projection on <CUBE_NAME>
{
  <ROWS_COLUMNS_FORMULAS>
}
```
### 44. `DCL_PFCG_AUTHORIZATION` — PFCG Role-Based DCL

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 500)
- **CDS Layer & Entity Type**: `DCL` / `DCL`
- **Purpose**: CDS Access Control role mapping PFCG authorization objects.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: pfcg_authorization
- **Required Input Metadata**: Source Types: BASIC_VIEW; DIMENSION_VIEW; COMPOSITE_VIEW; CUBE_VIEW; CLASSIC_ANALYTICAL_QUERY | Required Fields: target entity authorization field or inheriting conditions | Optional Fields: `NOT_DEFINED`
- **Mandatory Annotations**: @MappingRole: true
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @VDM.*; @Analytics.*; @Aggregation.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Not applicable in DCL
- **Functions & Expressions**: aspect pfcg_auth; inheriting conditions from entity
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Not applicable in DCL | Associations: Not applicable in DCL
- **Cardinality Rules**: `NOT_DEFINED`
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Target entity matches exact CDS view name; No #CHECK -> #NOT_REQUIRED downgrade | Post-Gen: Valid `define role ... { grant select on ... }` syntax
- **Known Error Conditions**: ERR_INVALID_OBJECT_NAME | Correction Patterns: Align DCL target entity name with approved CDS entity
- **Reference Examples**: sap_cds_annotation_knowledge/README.md; reference_examples/imported/collections/.../05_dcl/ZI_COL_CollectionsCube.asdcls; reference_examples/imported/collections/.../05_dcl/ZC_COL_Queries.asdcls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify unauthorized company codes/orgs are filtered at runtime (pending S3D)
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`11` (Canonical Det=`10`, Gemini=`0`, Aux=`1`) | Releases: 2023; 2025 | Objects: ZDCL_ACTUAL_TGT; ZDCL_COLLECTIONS; ZDCL_INVENTORY_ANALYTICS; ZDCL_PROCUREMENT_PERF; ZDCL_SALES_PERFORMANCE
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`DCL_PFCG_AUTHORIZATION`)**:
```sql
@EndUserText.label: 'Access Control for <TARGET_CDS>'
@MappingRole: true
define role <DCL_NAME> {
  grant select on <TARGET_CDS>
    where <AUTH_CONDITION>;
}
```
### 45. `DCL_INHERITED_AUTHORIZATION` — Inherited DCL Role

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 501)
- **CDS Layer & Entity Type**: `DCL` / `DCL`
- **Purpose**: CDS Access Control inheriting conditions from underlying Basic/Composite CDS.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: inherited_authorization
- **Required Input Metadata**: Source Types: BASIC_VIEW; DIMENSION_VIEW; COMPOSITE_VIEW; CUBE_VIEW; CLASSIC_ANALYTICAL_QUERY | Required Fields: target entity authorization field or inheriting conditions | Optional Fields: `NOT_DEFINED`
- **Mandatory Annotations**: @MappingRole: true
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @VDM.*; @Analytics.*; @Aggregation.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Not applicable in DCL
- **Functions & Expressions**: aspect pfcg_auth; inheriting conditions from entity
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Not applicable in DCL | Associations: Not applicable in DCL
- **Cardinality Rules**: `NOT_DEFINED`
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Target entity matches exact CDS view name; No #CHECK -> #NOT_REQUIRED downgrade | Post-Gen: Valid `define role ... { grant select on ... }` syntax
- **Known Error Conditions**: ERR_INVALID_OBJECT_NAME | Correction Patterns: Align DCL target entity name with approved CDS entity
- **Reference Examples**: sap_cds_annotation_knowledge/README.md; reference_examples/imported/collections/.../05_dcl/ZI_COL_CollectionsCube.asdcls; reference_examples/imported/collections/.../05_dcl/ZC_COL_Queries.asdcls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify unauthorized company codes/orgs are filtered at runtime (pending S3D)
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`DCL_INHERITED_AUTHORIZATION`)**:
```sql
@EndUserText.label: 'Access Control for <TARGET_CDS>'
@MappingRole: true
define role <DCL_NAME> {
  grant select on <TARGET_CDS>
    where <AUTH_CONDITION>;
}
```
### 46. `DCL_CUBE_AUTHORIZATION` — Cube Analytical DCL Role

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 502)
- **CDS Layer & Entity Type**: `DCL` / `DCL`
- **Purpose**: CDS Access Control protecting Analytical Cube records.
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: cube_authorization
- **Required Input Metadata**: Source Types: BASIC_VIEW; DIMENSION_VIEW; COMPOSITE_VIEW; CUBE_VIEW; CLASSIC_ANALYTICAL_QUERY | Required Fields: target entity authorization field or inheriting conditions | Optional Fields: `NOT_DEFINED`
- **Mandatory Annotations**: @MappingRole: true
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @VDM.*; @Analytics.*; @Aggregation.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Not applicable in DCL
- **Functions & Expressions**: aspect pfcg_auth; inheriting conditions from entity
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Not applicable in DCL | Associations: Not applicable in DCL
- **Cardinality Rules**: `NOT_DEFINED`
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Target entity matches exact CDS view name; No #CHECK -> #NOT_REQUIRED downgrade | Post-Gen: Valid `define role ... { grant select on ... }` syntax
- **Known Error Conditions**: ERR_INVALID_OBJECT_NAME | Correction Patterns: Align DCL target entity name with approved CDS entity
- **Reference Examples**: sap_cds_annotation_knowledge/README.md; reference_examples/imported/collections/.../05_dcl/ZI_COL_CollectionsCube.asdcls; reference_examples/imported/collections/.../05_dcl/ZC_COL_Queries.asdcls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify unauthorized company codes/orgs are filtered at runtime (pending S3D)
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`DCL_CUBE_AUTHORIZATION`)**:
```sql
@EndUserText.label: 'Access Control for <TARGET_CDS>'
@MappingRole: true
define role <DCL_NAME> {
  grant select on <TARGET_CDS>
    where <AUTH_CONDITION>;
}
```
### 47. `DCL_QUERY_AUTHORIZATION` — Classic Query DCL Role

- **Actual Source File & Location**: `backend/app/knowledge/template_registry.py` (Line 503)
- **CDS Layer & Entity Type**: `DCL` / `DCL`
- **Purpose**: CDS Access Control protecting Classic Analytical Queries (transient queries use #NOT_ALLOWED and inherit Cube DCL).
- **Supported SAP Releases**: `2023`, `2025`
- **Selection Conditions**: query_authorization
- **Required Input Metadata**: Source Types: BASIC_VIEW; DIMENSION_VIEW; COMPOSITE_VIEW; CUBE_VIEW; CLASSIC_ANALYTICAL_QUERY | Required Fields: target entity authorization field or inheriting conditions | Optional Fields: `NOT_DEFINED`
- **Mandatory Annotations**: @MappingRole: true
- **Optional Annotations**: `NOT_DEFINED`
- **Conditional Annotations**: `NOT_DEFINED`
- **Forbidden Annotations**: @VDM.*; @Analytics.*; @Aggregation.*
- **Parameter Definitions**: `NOT_DEFINED`
- **Parameter Annotations**: `NOT_DEFINED`
- **Parameter Forwarding Rules**: `NOT_DEFINED`
- **Supported Data Types**: CHAR; NUMC; DATS; CURR; CUKY; QUAN; UNIT; DEC; INT4; DECFLOAT34
- **Supported CAST Operations**: Not applicable in DCL
- **Functions & Expressions**: aspect pfcg_auth; inheriting conditions from entity
- **KPI Formula Patterns**: Row-level safe expressions
- **Joins & Associations**: Joins: Not applicable in DCL | Associations: Not applicable in DCL
- **Cardinality Rules**: `NOT_DEFINED`
- **Currency Handling**: Bind CURR fields to projected CUKY via @Semantics.amount.currencyCode
- **Quantity & Unit Handling**: Bind QUAN fields to projected UNIT via @Semantics.quantity.unitOfMeasure
- **Aggregation Behavior**: Default: NONE | Exception: NONE
- **Authorization Requirements**: @AccessControl.authorizationCheck: #CHECK
- **Validation Rules**: Pre-Gen: Target entity matches exact CDS view name; No #CHECK -> #NOT_REQUIRED downgrade | Post-Gen: Valid `define role ... { grant select on ... }` syntax
- **Known Error Conditions**: ERR_INVALID_OBJECT_NAME | Correction Patterns: Align DCL target entity name with approved CDS entity
- **Reference Examples**: sap_cds_annotation_knowledge/README.md; reference_examples/imported/collections/.../05_dcl/ZI_COL_CollectionsCube.asdcls; reference_examples/imported/collections/.../05_dcl/ZC_COL_Queries.asdcls
- **Documentation Evidence**: sap_cds_technical_knowledge; sap_cds_annotation_knowledge; https://help.sap.com/docs/SUPPORT_CONTENT/abapcdsaq/4090477375.html; https://help.sap.com/docs/abap-cloud/abap-keywords/cds-ddl-provider-contract
- **Direct Test References**: NONE_DIRECT (COVERED_VIA_BULK_VERIFIER) | Functional Cases: Verify unauthorized company codes/orgs are filtered at runtime (pending S3D)
- **Offline Verification Result**: `OFFLINE_VALIDATED (2/2 release checks)`
- **Actual Workflow Usage (Phase 3.4)**: Total uses=`0` (Canonical Det=`0`, Gemini=`0`, Aux=`0`) | Releases: `NOT_DEFINED` | Objects: `NOT_DEFINED`
- **SAP Activation Status**: `NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY` (Provenance: `PYTHON_TEMPLATE_REGISTRY + SHARED_DOC_AND_LAYER_REFS (INDIVIDUAL_AUTHOR_ORIGIN_UNKNOWN)`)

**Complete Code Skeleton (`DCL_QUERY_AUTHORIZATION`)**:
```sql
@EndUserText.label: 'Access Control for <TARGET_CDS>'
@MappingRole: true
define role <DCL_NAME> {
  grant select on <TARGET_CDS>
    where <AUTH_CONDITION>;
}
```

