# Test Modification & Integrity Audit

- **No valid assertions weakened or skipped.**
- `backend/tests/test_gemini_sdk_and_quota.py`: Original assertions preserved (`sleeps == [2.0]`); `_extract_retry_after_seconds` was adjusted so explicit `Retry-After` strings preserve exact numeric seconds without inflating `2.0 -> 3.0`.
- `backend/tests/test_phase3_correctness.py`: Original 47-template and SAC/RSRT removal assertions preserved unchanged; bugs surfaced in `multi_layer_renderer.py` (`COMPOSITE_UNION` currency/unit projection) and `multi_stage_validator.py` (balanced parentheses inside `ratio_of(...)`) were fixed in implementation rather than weakening tests.
- `backend/tests/test_phase3_2_reference_and_gemini.py`: Added 4 Phase 3.2 regression tests (ZipSlip + diff inspection, Gemini multi-word/COMPOSITE/Stage 15-18-19 checks, quota checkpoint skip-completed resume, and SQLite `PAUSED_GEMINI_QUOTA` reload + recovery).
- **Offline Network Guard:** Preserved in `backend/tests/conftest.py`; 1 opt-in live SAP test stays skipped cleanly when `SAP_LIVE_TEST=false`.
