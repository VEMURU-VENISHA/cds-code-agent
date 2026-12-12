# Project Audit Report

Last Updated: 2026-12-08

## Audit Scope
Audited all modules across `backend/app/*`, `backend/tests/*`, `frontend/src/*`, `scripts/*`, and `docs/*`.

## Discovered Issues & Resolutions

| Severity | Component | Problem Discovered | Root Cause | Resolution Applied | Status |
|---|---|---|---|---|---|
| **CRITICAL** | `adt_session.py` | External URLs or HTTP 3xx redirects could forward Basic Auth credentials to unrelated hosts | `_full_url` allowed arbitrary `http(s)://` URLs and `requests` followed redirects by default | Pinned `_full_url` strictly to `SAP_BASE_URL` scheme+netloc; set `allow_redirects=False` and block 3xx | `IMPLEMENTED_NOT_TESTED` (new regression test written) |
| **CRITICAL** | `adt_client.py` | XML parser accepted DTD / `<!ENTITY` declarations (XXE surface) | Direct `ET.fromstring()` without entity/DTD guard | Added explicit DTD/`<!ENTITY` rejection in `_validate_xml_payload()` | `IMPLEMENTED_NOT_TESTED` (new regression test written) |
| **CRITICAL** | `adt_session.py` | `Accept: */*` leaked from `requests.Session` defaults | `requests.Session()` injects `Accept: */*` automatically | Explicitly deleted `Accept` from `session.headers` in `_build_session()` | `IMPLEMENTED_NOT_TESTED` (regression test fixed) |
| **HIGH** | `adt_client.py` | DDLS metadata failed live with HTTP 406; software components failed with HTTP 406 | Incorrect `Accept` media types (`ddl.sources.v2+xml`, `system.components.v1+xml`) | Updated `ddls_metadata` to `application/vnd.sap.adt.ddlSource+xml` (live verified) and `software_components` to `application/atom+xml;type=feed` + Atom feed parser | `VERIFIED_LIVE` (DDLS metadata/source) / `IMPLEMENTED_NOT_TESTED` (Atom components) |
| **HIGH** | `ddic_resolver.py` | `ddic_type_resolution` returned `NOT_RUN` (`sap_verified_ddic_types: 0`) and lacked domain chaining | Elementinfo XML tags `<elementInfo>` missed; no data-element -> domain chain or request-limit flag | Added `<elementInfo>`/`<children>` XML parser, `ddic_dataelements` + `ddic_domains` chaining, configurable limits, priority fields | `IMPLEMENTED_NOT_TESTED` |
| **HIGH** | `metadata_extractor.py` / `sqlite_store.py` | SQLite cache lacked TTL invalidation, `etag`, workflow tables, and migrations | Single-version schema without TTL check | Added v2 schema migration, `workflow_sessions`, `audit_trail`, `etag`, and TTL freshness check | `IMPLEMENTED_NOT_TESTED` |
| **HIGH** | `requirement_analyzer.py` | Gemini fallback masked policy/timeout details and lacked untrusted-data boundary | No `allow_gemini_metadata` gate, no retry, no explicit `fallback_reason` | Added policy gate, untrusted-data framing, `PROMPT_VERSION`, retry on rate limit, and `fallback_reason` | `IMPLEMENTED_NOT_TESTED` |
| **HIGH** | `template_renderer.py` | `ASSOCIATION_PATH` fields rendered as `Source.Field` instead of `Source._Assoc.Field` | Renderer ignored `_`-prefixed association `source_alias` | Preserved `Source._Assoc.Field` path in `CubeTemplateRenderer` | `IMPLEMENTED_NOT_TESTED` |
| **MEDIUM** | `frontend/src/App.tsx` | Stepper had 12 steps (missing dedicated Source Suitability & SAP Syntax Check steps), no `localStorage` persistence, and no downstream invalidation | Initial UI grouped suitability & SAP check into adjacent steps | Upgraded to full 14-step workflow with `localStorage` persistence, downstream invalidation, candidate search, and read-only button guards | `IMPLEMENTED_NOT_TESTED` |
| **MEDIUM** | `scripts/*.cmd` | Missing `run_live_tests.cmd`, `test_ddic_resolution.cmd`, `test_cube_generation.cmd`, `verify_frontend.cmd`, `verify_all.cmd`; path quoting needed for spaces | Initial setup scripts only | Created all 10 CMD scripts using `pushd "%~dp0.."` | `IMPLEMENTED_NOT_TESTED` |
