# CDS Generation Agent Extraction

This folder contains the extracted architecture, contracts, and integration specifications from the existing **SAP S/4HANA Intelligent Analytical CDS Generation Agent** (`CDS Intelligence Studio`), prepared for reuse in the unified **SAP CDS Intelligence and Generation Agent**.

## Status
- Extraction documentation & contracts: `IMPLEMENTED_NOT_TESTED` (terminal execution is blocked in this environment; no live SAP writes performed).
- To copy `reusable_source/`, `knowledge/`, `templates/`, `reference_examples/`, `regression_tests/` and package `CDS_GENERATION_AGENT_EXTRACTION.zip`, run the Windows CMD commands in `MIGRATION_GUIDE.md`.

## Key Files
- `COMPLETE_ARCHITECTURE.md` — Backend, frontend, 18-stage `TABLE_31_STAGE` orchestration, Gemini client, ADT connector, and persistence.
- `SUPPORTED_CDS_LAYERS.md` — Supported vs. planned CDS layers (`BASIC`, `TEXT`, `DIMENSION`, `COMPOSITE`, `HELPER`, `CUBE`, `CONSUMPTION`, `DCL`).
- `ADT_CREATION_AND_ACTIVATION.md` — Live-tested SAP S3D DDLS creation, locking, ETag retrieval, source upload, unlock, syntax check, activation, and read-back.
- `GENERATION_INPUT_CONTRACT.json` & `GENERATION_OUTPUT_CONTRACT.json` — Proposed Search Agent -> Generation Agent integration contracts.
