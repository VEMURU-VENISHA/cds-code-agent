# SAP S3D Connection Guide

## SMICM-Verified S3D Services
- **System ID:** `S3D`
- **Application Server:** `10.56.7.4`
- **Instance Number:** `01`
- **Hostname:** `YAWSS4HDEV.sapyash.com`
- **HTTP Port:** `8001` (active)
- **HTTPS Port:** `44301` (active — preferred)
- **Preferred ADT Base URL:** `https://YAWSS4HDEV.sapyash.com:44301`

## `.env` Settings
Keep `SAP_VERIFY_SSL=true` and `SAP_LIVE_READ_ONLY=true` by default:
```env
SAP_SYSTEM_ID=S3D
SAP_APPLICATION_SERVER=10.56.7.4
SAP_INSTANCE_NUMBER=01
SAP_HOSTNAME=YAWSS4HDEV.sapyash.com
SAP_HTTP_PORT=8001
SAP_HTTPS_PORT=44301
SAP_BASE_URL=https://YAWSS4HDEV.sapyash.com:44301
SAP_CLIENT=<3-digit-client>
SAP_USERNAME=<sap-user>
SAP_PASSWORD=<sap-password>
SAP_VERIFY_SSL=true
SAP_LIVE_READ_ONLY=true
```
> **Note:** If S3D uses a self-signed or internal enterprise CA certificate that is not in Windows/Python trust stores, install the CA certificate into the trust store rather than disabling SSL verification unless explicitly approved.

## Testing Connectivity (Windows CMD)
```cmd
scripts\test_connection.cmd
```
Or test a specific Basic View read-only and discover transactional candidates:
```cmd
.venv\Scripts\activate.bat
set PYTHONPATH=%CD%\backend
python -m app.connectors.cli_check --cds I_SALESDOCUMENT --find-candidates
```

## Running Opt-In Live Read-Only Pytest Integration Test
By default, `scripts\run_tests.cmd` runs offline unit/integration tests and skips `test_live_s3d_read_only_connection` (because `pytest` does not auto-enable live SAP calls unless opted in). To include the live read-only S3D test in Windows CMD:
```cmd
set SAP_RUN_LIVE_TESTS=true
scripts\run_tests.cmd
```
Write tests remain disabled while `SAP_LIVE_READ_ONLY=true`.
