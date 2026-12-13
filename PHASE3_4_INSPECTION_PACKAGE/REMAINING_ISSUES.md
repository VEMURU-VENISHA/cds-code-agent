# Remaining Issues (Post Phase 3.4 Offline Verification)

1. **Live SAP S3D Verification Pending (Phase 4)**: All generated DDL/DCL sources are offline-validated against synthetic DDIC fixtures and official documentation rules; actual S3D DDIC readback, ADT syntax check, dependency-order activation, and SAC live consumption remain pending until office S3D execution (`docs/PHASE4_LIVE_SAP_TESTING_CHECKLIST.md`).
2. **SAP Analytical Engine Syntax Verification**: `get_formula_documentation_audit()` flags `ratio_of`, `NDIV0`, `CURR_TO_DECFLOAT_AMOUNT`, `GET_NUMERIC_VALUE`, exception aggregation, and transient analytical projection syntax as `requires_sap_syntax_verification=True` until tested against live S3D ADT compiler.
3. **Gemini Sales 2023 Workflow (`wf-f325d58f3c`) Status**: `PAUSED_GEMINI_QUOTA` (7/10 objects; pending=['ZI_SALES_AND_DISTRIBU_CUBE', 'ZC_SALES_AND_DISTRIBU_Q', 'ZDCL_SALES_AND_DISTRIBU']).
