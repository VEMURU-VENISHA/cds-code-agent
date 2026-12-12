# System Architecture

## Scope
- **Target SAP System:** S3D (`10.56.7.4`, Instance `01`, ADT endpoint configured in `.env`)
- **Current Phase:** Basic CDS View + Natural-Language Business Requirement → Analytical Cube CDS View (`@Analytics.dataCategory: #CUBE`, `@VDM.viewType: #COMPOSITE`)
- **Out of Scope (Current Phase):** Consumption Views (deferred KPIs recorded in plan), SAP Datasphere integration, bulk 80,000+ CDS catalog sync.

## Pipeline Layers
1. **ADT Connector (`backend/app/connectors/`)**: Session/cookie/CSRF/stateful handling (`ADTSessionManager`), low-level REST/XML (`SAPADTClient`), read-only guarded orchestrator (`SAPADTConnector`).
2. **On-Demand Extraction (`backend/app/extraction/`)**: Fetches only the requested Basic View and required dependencies; caches in SQLite strictly keyed by `(sap_system_id, sap_client, cds_name, source_hash)`; parses multiline DDL via `DDLParser`.
3. **Analysis (`backend/app/analysis/`)**: `FieldClassifier` builds a verified `FieldSymbolTable` (never classifying numeric IDs/years as additive measures); `RequirementAnalyzer` uses Gemini structured JSON output (or deterministic fallback when unconfigured) without sending SAP credentials; `GapAnalyzer` maps concepts and blocks unresolved mandatory fields.
4. **Knowledge Base (`backend/app/knowledge/`)**: Typed registries with verification provenance (`SAP_VERIFIED`, `DOCUMENTATION_VERIFIED`, `REFERENCE_VERIFIED`, `PROPOSED`, `UNSUPPORTED`, `UNKNOWN`).
5. **Planning & Validation (`backend/app/planning/`, `backend/app/validators/`)**: `ArchitecturePlanner` constructs `CubeGenerationPlan`; `ValidationEngine` runs 23 deterministic pre-generation validators.
6. **Code Generation & Static Validation (`backend/app/generators/`, `backend/app/templates/`)**: Jinja2 deterministic renderer + `StaticDDLValidator` re-parsing output DDL.
7. **Controlled SAP Activation (`backend/app/activation/`)**: Hash-bound `ApprovalManager` + `SAPSyntaxChecker` + `ErrorCorrectionHandler` (max 3 safe attempts) + `ActivationManager` (create shell → lock → ETag upload → unlock → checkrun → activate → read-back verification).
8. **Frontend (`frontend/src/`)**: 12-step React + TypeScript + Vite workflow using real `PASS` / `FAIL` / `WARNING` / `NOT_RUN` / `BLOCKED` statuses.
