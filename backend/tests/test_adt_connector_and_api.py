"""Offline integration tests for SAPADTConnector safety guards and FastAPI workflow endpoints."""

import os
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.connectors.adt_client import ADTClientError
from app.connectors.adt_connector import SAPADTConnector, SAPWriteBlockedError
from app.main import app


def test_connector_defaults_to_smicm_verified_s3d_https_url() -> None:
    settings = Settings(_env_file=None)
    assert settings.sap_system_id == "S3D"
    assert settings.sap_hostname == "YAWSS4HDEV.sapyash.com"
    assert settings.sap_https_port == 44301
    assert settings.sap_base_url == "https://YAWSS4HDEV.sapyash.com:44301"
    assert settings.sap_verify_ssl is True
    assert settings.sap_live_read_only is True


def test_connector_blocks_writes_when_read_only_enabled() -> None:
    settings = Settings(
        sap_system_id="S3D",
        sap_base_url="https://10.56.7.4:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
        sap_live_read_only=True,
    )
    connector = SAPADTConnector(settings)
    with pytest.raises(SAPWriteBlockedError):
        connector.create_ddls_shell("ZI_TEST_CUBE", "Test", "ZPKG", "S3DK900001", explicit_approval=True)


def test_connector_rejects_html_login_page_despite_http_200() -> None:
    settings = Settings(
        sap_system_id="S3D",
        sap_base_url="https://10.56.7.4:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
    )
    connector = SAPADTConnector(settings)
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.text = "<!DOCTYPE html><html><body>SAP Logon</body></html>"
    fake_resp.headers = {"X-CSRF-Token": "tok"}
    connector.session_manager.request = MagicMock(return_value=fake_resp)

    with pytest.raises(ADTClientError):
        connector.client.get_discovery()


def test_connector_categorizes_ssl_auth_and_config_failures() -> None:
    import requests
    from app.models.common import CheckStatus

    # 1. Incomplete config -> BLOCKED / CONFIG_INCOMPLETE
    s_incomplete = Settings(_env_file=None, sap_client="")
    res_inc = SAPADTConnector(s_incomplete).test_connection()
    assert res_inc["status"] == CheckStatus.BLOCKED.value
    assert res_inc["connection_category"] == "CONFIG_INCOMPLETE"

    # 2. SSL failure -> FAIL / SSL_FAILURE
    s_full = Settings(
        _env_file=None,
        sap_base_url="https://YAWSS4HDEV.sapyash.com:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
    )
    conn_ssl = SAPADTConnector(s_full)
    conn_ssl.session_manager.session.get = MagicMock(side_effect=requests.exceptions.SSLError("cert verify failed"))
    res_ssl = conn_ssl.test_connection()
    assert res_ssl["status"] == CheckStatus.FAIL.value
    assert res_ssl["connection_category"] == "SSL_FAILURE"

    # 3. HTTP 401 -> FAIL / AUTH_FAILURE
    conn_auth = SAPADTConnector(s_full)
    resp_401 = MagicMock(status_code=401, headers={})
    conn_auth.session_manager.session.get = MagicMock(return_value=resp_401)
    res_auth = conn_auth.test_connection()
    assert res_auth["status"] == CheckStatus.FAIL.value
    assert res_auth["connection_category"] == "AUTH_FAILURE"


def test_fastapi_offline_cube_generation_workflow() -> None:
    client = TestClient(app)
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["system_id"] == "S3D"

    ddl = """
    @VDM.viewType: #BASIC
    @AccessControl.authorizationCheck: #CHECK
    define view entity I_BillingItemBasic
      as select from vbrp
    {
      key vbeln as BillingDocument,
      key posnr as BillingDocumentItem,
          kunrg as Customer,
          fkdat as BillingDate,
          @Semantics.currencyCode: true
          waerk as TransactionCurrency,
          @Semantics.amount.currencyCode: 'TransactionCurrency'
          netwr as NetAmount
    }
    """
    parsed = client.post("/api/cds/parse-ddl", json={"cds_name": "I_BillingItemBasic", "ddl_source": ddl})
    assert parsed.status_code == 200
    basic_view = parsed.json()["metadata"]
    assert basic_view["verification_status"] == "UNKNOWN"

    analyzed = client.post(
        "/api/requirements/analyze",
        json={
            "req": {
                "basic_view_name": "I_BillingItemBasic",
                "business_requirement": "Show NetAmount by Customer and BillingDate",
            },
            "basic_view": basic_view,
        },
    )
    assert analyzed.status_code == 200
    req_obj = analyzed.json()["requirement"]

    planned = client.post(
        "/api/cube/plan",
        json={"basic_view": basic_view, "requirement": req_obj},
    )
    assert planned.status_code == 200
    plan_obj = planned.json()["plan"]

    approved = client.post("/api/cube/plan/approve", json={"plan": plan_obj})
    assert approved.status_code == 200
    assert approved.json()["approved"] is True

    generated = client.post(
        "/api/cube/generate",
        json={"basic_view": basic_view, "requirement": req_obj, "plan": approved.json()},
    )
    assert generated.status_code == 200
    body = generated.json()
    assert "define view entity ZI_BILLINGITEMBASIC_CUBE" in body["artifact"]["ddl_code"]
    assert body["sap_syntax_check"]["status"] == "NOT_RUN"


def _live_opt_in_enabled() -> bool:
    """Live read-only S3D pytest runs require explicit SAP_RUN_LIVE_TESTS=true plus complete .env settings."""
    if os.getenv("SAP_RUN_LIVE_TESTS", "").strip().lower() != "true":
        return False
    return len(Settings().missing_sap_connection_fields()) == 0


@pytest.mark.skipif(
    not _live_opt_in_enabled(),
    reason="Opt-in live read-only S3D test skipped (set SAP_RUN_LIVE_TESTS=true in CMD and ensure .env has SAP_CLIENT/credentials).",
)
def test_live_s3d_read_only_connection() -> None:
    from app.connectors.cli_check import run_smoke_test

    settings = Settings()
    assert settings.sap_live_read_only is True
    connector = SAPADTConnector(settings)
    res = connector.test_connection()
    assert res["connected"] is True
    assert res["discovered_services_count"] > 0

    out, code = run_smoke_test("I_SALESDOCUMENT", find_candidates=True)
    assert code == 0
    assert out["stages"]["ddls_metadata_retrieval"] == "PASS"
    assert out["stages"]["ddl_source_retrieval"] == "PASS"
    assert out["cds_summary"]["field_count"] > 0
