# SAP ADT Creation and Activation

## Verified Live S3D Lifecycle (`ZI_ADT_CONNECTOR_TEST_V2` in `ZR_TEST` / `S3DK900268`)
1. `SAPADTConnector.test_connection()` — `IMPLEMENTED_AND_TESTED`
2. `SAPADTConnector.search_cds()` / `check_object_exists()` — `IMPLEMENTED_AND_TESTED`
3. `SAPADTConnector.create_ddls_shell()` (`POST /sap/bc/adt/ddic/ddlsources`) — `IMPLEMENTED_AND_TESTED`
4. `SAPADTConnector.lock_ddls_object()` (`POST ...?_action=LOCK`) — `IMPLEMENTED_AND_TESTED`
5. `SAPADTConnector.get_ddl_source_etag()` → `SAPADTClient.get_ddls_source_etag()` (`GET .../source/main`, allows empty inactive shell) — `IMPLEMENTED_AND_TESTED`
6. `SAPADTConnector.upload_ddl_source()` (`PUT .../source/main` with `lockHandle`, `corrNr`, `If-Match`) — `IMPLEMENTED_AND_TESTED`
7. `SAPADTClient.unlock_ddls()` (`POST ...?_action=UNLOCK`, executed before syntax check & activation) — `IMPLEMENTED_AND_TESTED`
8. `SAPADTConnector.run_syntax_check()` (`POST /sap/bc/adt/checkruns`, namespace-aware `checkMessage` parser) — `IMPLEMENTED_AND_TESTED`
9. `SAPADTConnector.activate_ddls_object()` (`POST /sap/bc/adt/activation`) — `IMPLEMENTED_AND_TESTED`
10. `SAPADTConnector.verify_active_object()` (active source read-back) — `IMPLEMENTED_NOT_LIVE_TESTED`
