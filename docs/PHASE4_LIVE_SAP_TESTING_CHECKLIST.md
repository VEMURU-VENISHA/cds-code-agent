# PHASE 4 — OFFICE LIVE SAP S3D TESTING CHECKLIST

- **Scope Boundary:** Execute ONLY when connected to authorized SAP S/4HANA S3D system from corporate network. Keep `SAP_LIVE_READ_ONLY=true` for Steps 1–7; switch `SAP_LIVE_READ_ONLY=false` ONLY for controlled Steps 8–13 in an approved development package/transport. Do NOT connect to S3X, SAC, or Datasphere. SAC model creation and RSRT execution remain out of scope (workflow completes after SAP activation and activated-source readback verification).

## 1. S3D Connectivity Verification (`SAP_LIVE_READ_ONLY=true`)
- [ ] Verify network access / corporate VPN reachability to S3D SMICM HTTPS host (`SAP_BASE_URL`, `SAP_CLIENT`).
- [ ] Run read-only connectivity test (`python backend/app/main.py` or `pytest backend/tests/test_adt_connector_and_api.py -k test_live_s3d_read_only_connection` with `SAP_LIVE_TEST=true`).
- [ ] Confirm HTTP `200 OK` without HTML login redirect, SSL/TLS failure, or CSRF write probe execution (`SAP_LIVE_READ_ONLY=true` blocks all `POST`/`PUT`/`DELETE`).

## 2. SAP Release Detection
- [ ] Fetch `/sap/bc/adt/system/softwarecomponents` Atom feed with exact ADT `Accept` header and single `sap-client` query parameter.
- [ ] Confirm installed `S4CORE` / `SAP_BASIS` release (`2023` vs `2025` FPS/SP level) matches the workflow `selected_release` (`ReleaseContextMismatch` blocks deployment on mismatch).
- [ ] Record exact S/4HANA release + SP level before syntax validation of `ratio_of()`, `curr_to_decfloat_amount()`, `get_numeric_value()`, and `dd_cds_calculated_unit`.

## 3. Actual DDIC Metadata Comparison
- [ ] Extract live DDIC table metadata via ADT ElementInfo (`TABL` batch extractor) with `$include` structure expansion for each domain's tables:
  - Sales Performance: `VBRK`, `VBRP`, `KNA1`, `MAKT`, `TVKOT`
  - Collections: `BSID`, `BSAD` (for historical cleared items + `AUGDT`), `KNA1`, `T001`
  - Procurement: `EKPO`, `EKKO`, `LFA1`, `MAKT`
  - Inventory: `MARD`, `MBEW`, `T001W` (Plant-to-ValuationArea check)
  - Actual vs Target: Actual sales tables + approved Plan/Target table
- [ ] Compare offline synthetic table definitions against live S3D DDIC data elements, lengths, and decimals (e.g. `NETWR`, `FKIMG`, `SALK3`, `LBKUM`, `DMBTR`, `NETDT`, `AUGDT`).

## 4. Actual Field & Key Verification
- [ ] Confirm full live primary keys (excluding `MANDT`):
  - `MBEW`: verify `MATNR`, `BWKEY`, and `BWTAR` (split valuation) key usage in client.
  - `BSID` / `BSAD`: verify `BUKRS`, `KUNNR`/`GJAHR`, `BELNR`, `BUZEI` grain keys and whether `NETDT` is exposed directly in DDIC or derived via `ZFBDT` + `ZBD1T`.
- [ ] Confirm currency (`CUKY`) and quantity (`UNIT`) reference field bindings (`WAERK`, `VRKME`, `MEINS`) in S3D DDIC.

## 5. Relationship & Grain Verification
- [ ] Verify foreign-key / check-table definitions in live S3D DDIC (`VBRP -> VBRK`, `EKPO -> EKKO`, text table `SPRAS` keys).
- [ ] Verify SAP client Valuation Level (`T001W`: is `BWKEY` = `WERKS` 1:1 in S3D `OX14`?) before activating Inventory `UNION ALL` lookup joins.
- [ ] Verify cancellation / returns indicators (`VBRK.FKSTO`, `VBRK.VBTYP`, `EKPO.LOEKZ`, `VBRP.SHKZG`) against actual S3D test rows if read-only inspection is permitted.

## 6. Existing CDS Object & Naming Collision Checks
- [ ] Query ADT repository search for custom object names (`ZI_*`, `ZC_*`, `ZDCL_*`) to confirm zero collisions in customer namespace (`<= 30` chars, `[A-Z0-9_]`).
- [ ] Check whether released SAP standard `I_*` VDM CDS views (`API.releaseState = RELEASED_*`) exist in S3D for optional reuse instead of duplicate custom Basic views.

## 7. Authorization Metadata Verification
- [ ] Verify live PFCG authorization objects, fields, and activities in SU24 / DCL standards before replacing offline synthetic policies:
  - Sales: `V_VBRK_VKO` (`VKORG`, `actvt = '03'`)
  - Collections: `F_BKPF_BUK` (`BUKRS`, `actvt = '03'`)
  - Procurement: `M_BEST_EKO` (`EKORG`, `actvt = '03'`)
  - Inventory: `M_MSEG_WWA` (`WERKS`, `actvt = '03'`) — confirm Plant (`WERKS`) vs ValuationArea (`BWKEY`) alignment across both `MARD` and `MBEW` UNION branches
  - Actual vs Target: `V_VBAK_VKO` (`VKORG`, `actvt = '03'`)
- [ ] Confirm `@AccessControl.authorizationCheck: #CHECK` on Basic/Composite/Cube and `#NOT_ALLOWED` on `transient view entity ... provider contract analytical_query` DCL behavior in S3D.

## 8. Transport & Package Selection (`SAP_LIVE_READ_ONLY=false` Gate)
- [ ] Confirm explicit user Deployment Approval (`approval_id` bound to latest `source_hash` of all artifacts).
- [ ] Select authorized non-production customer development package (e.g., `$TMP` or `Z_CDS_ANALYTICS`) and open Workbench Transport Request (if non-`$TMP`).

## 9. SAP Syntax Check (Per Object in Dependency Order)
- [ ] Run ADT DDL syntax validation on Basic, Text, Dimension, Lookup (`T001W`), Composite, Cube, Consumption, and DCL objects before activation.
- [ ] Confirm zero syntax errors on:
  - `currency_conversion(..., error_handling => 'SET_TO_NULL')`
  - `ratio_of( portion => curr_to_decfloat_amount(...), total => ... )`
  - `virtual CalcPriceUnit : dd_cds_calculated_unit` with `@Semantics.quantity.unitOfMeasure: 'CalcPriceUnit'`
  - `cast( '%' as abap.unit( 3 ) ) as PercentUnit`
  - `@AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregationBehavior: #COUNT_DISTINCT, ... }]`
  - `grant select on <Cube> where ...` DCL syntax.

## 10. Dependency-Order Activation
- [ ] Activate leaf views first (`BASIC`, `TEXT`), then `DIMENSION`, then `COMPOSITE` / `COMPOSITE_UNION`, then `CUBE`, then `CONSUMPTION` (`transient view entity ... provider contract analytical_query`), then `DCL`.
- [ ] Verify activation HTTP status and ADT activation log per object (fail closed on upstream activation error).

## 11. Active Source Readback
- [ ] Read back active `/source/main` from S3D ADT for every activated DDLS and DCLS object.
- [ ] Verify readback hash matches approved generated artifact hash with zero silent mutations.

## 12. Error Capture & Controlled Correction
- [ ] On any ADT syntax or activation error, capture exact S3D XML message, line, and column.
- [ ] Feed error into targeted `build_cds_correction_prompt()` (`max_attempts <= 3`, invariant preservation enabled) without rewriting unrelated objects.

## 13. Final Analytical Query Metadata Verification
- [ ] Inspect activated Consumption Query runtime annotations/InA design metadata in S3D ADT (`@VDM.viewType: #CONSUMPTION`, `@ObjectModel.modelingPattern: #ANALYTICAL_QUERY`, `@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]`, `#ROWS`/`#COLUMNS` axes, parameters, currency/quantity semantics, DCL binding).
- [ ] Confirm live SAC / RSRT runtime consumption remains external to agent workflow boundary (`workflow_status = COMPLETED` upon active source verification).
