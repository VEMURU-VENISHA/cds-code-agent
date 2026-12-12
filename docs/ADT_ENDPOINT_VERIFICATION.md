# SAP S3D ADT Endpoint Verification Matrix

Last Updated: 2026-12-08  
Target System: `S3D` (`https://YAWSS4HDEV.sapyash.com:44301`, Client `100`)

| Operation | HTTP | Path | Accept / Content-Type | Status | Evidence |
|---|---|---|---|---|---|
| `adt_discovery` | GET | `/sap/bc/adt/discovery` | `application/atomsvc+xml` | `VERIFIED_LIVE` | 676 ADT services discovered on S3D |
| `software_components` | GET | `/sap/bc/adt/system/components` | `application/atom+xml;type=feed` | `VERIFIED_LIVE` | 96 components (`SAP_BASIS=758`, `S4CORE=108`, SP=`0000`, 0 duplicates, 0 conflicts) |
| `repository_search` | GET | `/sap/bc/adt/repository/informationsystem/search` | `application/xml` | `VERIFIED_LIVE` | Exact CDS & repository object-type classification (`DDLS/DF`, `TABL/DT`, etc.) |
| `ddls_metadata` | GET | `/sap/bc/adt/ddic/ddl/sources/{name}` | `application/vnd.sap.adt.ddlSource+xml` | `VERIFIED_LIVE` | Retrieved `I_SALESDOCUMENT`, `P_BILLINGDOCUMENTITEMBASIC`, `I_PURCHASEORDERITEM` |
| `ddls_source_code` | GET | `/sap/bc/adt/ddic/ddl/sources/{name}/source/main` | `text/plain` | `VERIFIED_LIVE` | Retrieved real CDS DDL source (`I_SALESDOCUMENT` 27,498 chars) |
| `ddic_metadata` (`elementinfo`) | GET | `/sap/bc/adt/ddic/elementinfo` | `application/vnd.sap.adt.elementinfo+xml` | `VERIFIED_PARTIAL` | S3D returned HTTP 200 `STOB/DOF` existence nodes (`176` fields for `I_SALESDOCUMENT`) without ABAP types |
| `ddic_tables` / `structures` | GET | `/sap/bc/adt/ddic/tables/{name}` (+ `/source/main`) | `blues.v1+xml` -> `text/plain` | `IMPLEMENTED_NOT_TESTED` | Added `<atom:link rel=".../source">` & `.astabldt` source parser (`NOT_RUN` live) |
| `ddic_dataelements` | GET | `/sap/bc/adt/ddic/dataelements/{name}` | `application/vnd.sap.adt.dataelements.v2+xml` | `IMPLEMENTED_NOT_TESTED` | Data element lookup ready (`NOT_RUN` live on extracted elements) |
| `ddic_domains` | GET | `/sap/bc/adt/ddic/domains/{name}` | `application/vnd.sap.adt.domains.v2+xml` | `IMPLEMENTED_NOT_TESTED` | Domain lookup ready (`NOT_RUN` live) |
| `syntax_checking` | POST | `/sap/bc/adt/checkruns` | `application/vnd.sap.adt.checkobjects+xml` | `BLOCKED` | Read-only guard (`SAP_LIVE_READ_ONLY=true`) |
| `object_creation` / `lock` / `upload` / `activate` | POST/PUT | `/sap/bc/adt/ddic/ddl/sources`, `/sap/bc/adt/activation` | Various | `BLOCKED` | Read-only guard (`SAP_LIVE_READ_ONLY=true`) |
