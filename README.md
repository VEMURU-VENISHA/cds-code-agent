# SAP S/4HANA Intelligent CDS Cube Code Generation Agent (S3D)

Metadata-grounded, rule-validated ABAP CDS Analytical Cube generator for SAP S/4HANA **S3D** (`https://YAWSS4HDEV.sapyash.com:44301`, App Server `10.56.7.4`, Instance `01`), built with FastAPI, Pydantic, Jinja2, SQLite, Gemini, React, TypeScript, and Vite.

## Project Scope
- **Input:** Basic CDS View Name + Natural-Language Business Requirement.
- **Output:** Rule-validated, statically verified Analytical Cube CDS (`@VDM.viewType: #COMPOSITE`, `@Analytics.dataCategory: #CUBE`), with controlled S3D ADT syntax-check, hash-bound creation approval, activation, and source read-back verification.
- **Safety:** `SAP_VERIFY_SSL=true` and `SAP_LIVE_READ_ONLY=true` by default; no hardcoded credentials; no S3X; no Datasphere or Consumption View generation in this phase.

## Windows CMD Scripts (`scripts\`)

Open **Command Prompt (`cmd.exe`)** in `C:\Users\venisha.vemuru\Desktop\New folder\project\cds-agets-cube-code`:

- `scripts\setup.cmd` — Create `.venv`, install Python & Node dependencies.
- `scripts\run_tests.cmd` — Run offline unit & integration `pytest` suite.
- `scripts\run_live_tests.cmd` — Run `pytest` with `SAP_RUN_LIVE_TESTS=true` (read-only S3D tests).
- `scripts\test_connection.cmd [CDS_NAME]` — Test S3D connection, Atom software components release detection, DDIC resolution, suitability, and transactional Basic View candidate discovery.
- `scripts\test_ddic_resolution.cmd [CDS_NAME]` — Focused live DDIC resolution check.
- `scripts\test_cube_generation.cmd` — Focused Cube planning, validator, and renderer tests.
- `scripts\verify_frontend.cmd` — Run `npm audit` and `npm run build`.
- `scripts\verify_all.cmd` — Consolidated offline + frontend + live read-only verification.
- `scripts\start_backend.cmd` — Start FastAPI on `http://127.0.0.1:8000`.
- `scripts\start_frontend.cmd` — Start React + Vite on `http://127.0.0.1:5173`.

## Documentation
- [Project Audit](docs/PROJECT_AUDIT.md)
- [Implementation Status](docs/IMPLEMENTATION_STATUS.md)
- [Test Report](docs/TEST_REPORT.md)
- [ADT Endpoint Verification](docs/ADT_ENDPOINT_VERIFICATION.md)
- [Knowledge Registry Coverage](docs/KNOWLEDGE_REGISTRY_COVERAGE.md)
- [Architecture](docs/ARCHITECTURE.md)
- [SAP S3D Connection Guide](docs/SAP_CONNECTION_GUIDE.md)
- [Eclipse Verification Guide](docs/ECLIPSE_VERIFICATION_GUIDE.md)
"# cds-code-agent" 
