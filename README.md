# SAP S/4HANA Intelligent Analytical CDS Generation Agent (S3D)

Release-aware, metadata-grounded, rule-validated ABAP CDS multi-layer generator for SAP S/4HANA **S3D** (`https://YAWSS4HDEV.sapyash.com:44301`, App Server `10.56.7.4`, Instance `01`), built with FastAPI, Pydantic, Jinja2, SQLite, Gemini, React, TypeScript, and Vite.

## Project Scope & Inputs
1. **SAP S/4HANA Version:** `2023` (`SAP_BASIS 758`) or `2025` (`SAP_BASIS 816`) via centralized `ReleaseContext`.
2. **Natural-Language Business Requirement:** Parsed into structured requirements, `KPIDefinition` formulas, measure categories, parameters, and SAC requirements.
3. **Available SAP Tables:** Arbitrary-size table list (comma/newline/space/Excel paste or CSV/TXT/XLSX upload) batch-extracted against S3D DDIC, intelligently selected/rejected, mapped, relationship-graphed, and planned into Basic, Text, Dimension, Composite, Cube, Consumption Analytical Query, and DCL artifacts.
- **Safety:** `SAP_VERIFY_SSL=true` and `SAP_LIVE_READ_ONLY=true` by default; no hardcoded credentials; no S3X or Datasphere; mandatory editable Plan Approval before code generation and hash-bound Deployment Approval before SAP ADT writes.

## Windows CMD Scripts (`scripts\`)

Run from **Command Prompt (`cmd.exe`)** in the project root directory:

- `scripts\setup.cmd` — Create `.venv`, install Python & Node dependencies.
- `scripts\run_tests.cmd` — Run offline unit, integration & E2E `pytest` suite.
- `scripts\validate_knowledge.cmd` — Validate consolidated knowledge, annotations, technical rules, templates, and 2023/2025 compatibility.
- `scripts\run_live_tests.cmd` — Run `pytest` with `SAP_RUN_LIVE_TESTS=true` (read-only S3D tests).
- `scripts\test_connection.cmd [CDS_NAME]` — Test S3D connection, Atom software components release detection, DDIC resolution, and suitability.
- `scripts\test_ddic_resolution.cmd [CDS_NAME]` — Focused live DDIC resolution check.
- `scripts\test_gemini.cmd` — Test Gemini API connectivity and policy gates.
- `scripts\test_cube_generation.cmd` — Focused Cube planning, validator, and renderer tests.
- `scripts\verify_frontend.cmd` — Run `npm audit` and `npm run build`.
- `scripts\verify_all.cmd` — Consolidated offline + frontend + live read-only verification.
- `scripts\start_backend.cmd` — Start FastAPI on `http://127.0.0.1:8000`.
- `scripts\start_frontend.cmd` — Start React + Vite on `http://127.0.0.1:5173`.

## Documentation
- [Architecture](docs/ARCHITECTURE.md)
- [Implementation Status](docs/IMPLEMENTATION_STATUS.md)
- [Project Audit](docs/PROJECT_AUDIT.md)
- [Test Report](docs/TEST_REPORT.md)
- [ADT Endpoint Verification](docs/ADT_ENDPOINT_VERIFICATION.md)
- [Knowledge Registry Coverage](docs/KNOWLEDGE_REGISTRY_COVERAGE.md)
- [SAP S3D Connection Guide](docs/SAP_CONNECTION_GUIDE.md)
- [Eclipse Verification Guide](docs/ECLIPSE_VERIFICATION_GUIDE.md)
