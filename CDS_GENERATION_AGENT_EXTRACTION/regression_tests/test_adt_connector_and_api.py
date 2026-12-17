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


def test_connector_get_ddic_table_or_structure_parses_xml(monkeypatch) -> None:
    settings = Settings(
        sap_system_id="S3D",
        sap_base_url="https://10.56.7.4:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
        sap_live_read_only=True,
    )
    connector = SAPADTConnector(settings)
    sample_xml = """<?xml version="1.0" encoding="utf-8"?>
    <ddic:table xmlns:ddic="http://www.sap.com/adt/ddic/tables" description="Billing Header" version="active">
      <ddic:packageRef name="VF"/>
      <ddic:field name="VBELN" key="true" dataType="CHAR" rollName="VBELN_VF" domain="VBELN" length="10"/>
      <ddic:field name="NETWR" key="false" dataType="CURR" rollName="NETWR_AK" domain="WERTV7" length="15" decimals="2" currencyField="WAERK"/>
    </ddic:table>"""
    from types import SimpleNamespace
    monkeypatch.setattr(
        connector.session_manager,
        "request",
        lambda *a, **kw: SimpleNamespace(status_code=200, text=sample_xml),
    )
    res = connector.get_ddic_table_or_structure("VBRK")
    assert res["table_name"] == "VBRK"
    assert res["package"] == "VF"
    assert res["provenance"] == "SAP_VERIFIED"
    assert len(res["fields"]) == 2
    assert res["fields"][0]["is_key"] is True
    assert res["fields"][1]["currency_reference"] == "WAERK"


def test_connector_get_ddic_table_parses_bluesource_and_abap_source(monkeypatch) -> None:
    from types import SimpleNamespace

    settings = Settings(
        sap_system_id="S3D",
        sap_base_url="https://10.56.7.4:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
        sap_live_read_only=True,
    )
    connector = SAPADTConnector(settings)
    blue_xml = """<?xml version="1.0" encoding="utf-8"?>
    <blue:blueSource xmlns:blue="http://www.sap.com/wbobj/blue" xmlns:atom="http://www.w3.org/2005/Atom" version="active">
      <atom:link rel="http://www.sap.com/adt/relations/source" href="./vbrk/source/main" type="text/plain"/>
      <blue:packageRef name="VF"/>
    </blue:blueSource>"""
    abap_src = """
    @EndUserText.label : 'Billing Document: Header Data'
    define table vbrk {
      @AbapCatalog.foreignKey.keyType : #KEY
      key mandt : mandt not null
        with foreign key [0..*,1] t000
          where mandt = vbrk.mandt;
      key vbeln : vbeln_vf not null
        with value help f4_vbrk
          where vbeln = vbrk.vbeln;
      waerk : waerk;
    }
    """

    def fake_req(method, uri, headers=None):
        if uri == "/sap/bc/adt/ddic/tables/vbrk":
            return SimpleNamespace(status_code=200, text=blue_xml)
        if uri == "/sap/bc/adt/ddic/tables/vbrk/source/main":
            return SimpleNamespace(status_code=200, text=abap_src)
        return SimpleNamespace(status_code=404, text="")

    monkeypatch.setattr(connector.session_manager, "request", fake_req)
    res = connector.get_ddic_table_or_structure("VBRK")
    assert res["table_name"] == "VBRK"
    assert res["package"] == "VF"
    assert res["description"] == "Billing Document: Header Data"
    assert res["provenance"] == "SOURCE_PARSED"
    assert len(res["fields"]) == 3
    assert res["fields"][0]["name"] == "MANDT"
    assert res["fields"][0]["foreign_key"]["target_table"] == "T000"
    assert res["fields"][1]["name"] == "VBELN"
    assert res["fields"][1]["data_element"] == "VBELN_VF"
    assert res["fields"][1]["abap_data_type"] == "UNKNOWN"


def test_connector_expands_included_structures(monkeypatch) -> None:
    from types import SimpleNamespace

    settings = Settings(
        sap_system_id="S3D",
        sap_base_url="https://10.56.7.4:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
        sap_live_read_only=True,
    )
    connector = SAPADTConnector(settings)
    mara_xml = """<blue:blueSource xmlns:blue="http://www.sap.com/wbobj/blue" xmlns:atom="http://www.sap.com/wbobj/atom" version="active">
      <atom:link rel="http://www.sap.com/adt/relations/source" href="./mara/source/main" type="text/plain"/>
    </blue:blueSource>"""
    mara_src = """define table mara {
      key matnr : matnr not null;
      include emara;
    }"""
    emara_xml = """<blue:blueSource xmlns:blue="http://www.sap.com/wbobj/blue" xmlns:atom="http://www.sap.com/wbobj/atom" version="active">
      <atom:link rel="http://www.sap.com/adt/relations/source" href="./emara/source/main" type="text/plain"/>
    </blue:blueSource>"""
    emara_src = """define structure emara {
      mtart : mtart;
      meins : meins;
    }"""

    def fake_req(method, uri, headers=None):
        mapping = {
            "/sap/bc/adt/ddic/tables/mara": (200, mara_xml),
            "/sap/bc/adt/ddic/tables/mara/source/main": (200, mara_src),
            "/sap/bc/adt/ddic/structures/emara": (200, emara_xml),
            "/sap/bc/adt/ddic/structures/emara/source/main": (200, emara_src),
        }
        code, txt = mapping.get(uri, (404, ""))
        return SimpleNamespace(status_code=code, text=txt)

    monkeypatch.setattr(connector.session_manager, "request", fake_req)
    res = connector.get_ddic_table_or_structure("MARA")
    assert res["direct_field_count"] == 1
    assert res["includes"] == ["EMARA"]
    assert len(res["fields"]) == 3
    assert res["fields"][1]["name"] == "MTART"
    assert res["fields"][1]["included_from"] == "EMARA"


def test_connector_resolve_data_element_caches_requests(monkeypatch) -> None:
    from types import SimpleNamespace

    settings = Settings(
        sap_system_id="S3D",
        sap_base_url="https://10.56.7.4:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
        sap_live_read_only=True,
    )
    connector = SAPADTConnector(settings)
    calls = {"count": 0}
    dtel_xml = """<dtel:dataElement xmlns:dtel="http://www.sap.com/adt/ddic/dataelements">
      <dtel:dataType>CHAR</dtel:dataType>
      <dtel:domain>VBELN</dtel:domain>
      <dtel:length>10</dtel:length>
    </dtel:dataElement>"""

    def fake_req(method, uri, headers=None):
        calls["count"] += 1
        return SimpleNamespace(status_code=200, text=dtel_xml)

    monkeypatch.setattr(connector.session_manager, "request", fake_req)
    r1 = connector.resolve_data_element("VBELN_VF")
    r2 = connector.resolve_data_element("VBELN_VF")
    assert r1["abap_data_type"] == "CHAR"
    assert r1["domain"] == "VBELN"
    assert r1["provenance"] == "SAP_VERIFIED"
    assert r2 == r1
    assert calls["count"] == 1


def test_connector_resolve_data_element_parses_wbobj_dtel_xml(monkeypatch) -> None:
    from types import SimpleNamespace

    settings = Settings(
        sap_system_id="S3D",
        sap_base_url="https://10.56.7.4:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
        sap_live_read_only=True,
    )
    connector = SAPADTConnector(settings)
    wbobj_xml = """<?xml version="1.0" encoding="utf-8"?>
    <dtel:wbobj xmlns:dtel="http://www.sap.com/wbobj/dictionary/dtel">
      <dtel:dataElement>
        <dtel:dataType>CHAR</dtel:dataType>
        <dtel:dataTypeLength>10</dtel:dataTypeLength>
        <dtel:dataTypeDecimals>0</dtel:dataTypeDecimals>
        <dtel:typeKind>domain</dtel:typeKind>
        <dtel:typeName>VBELN</dtel:typeName>
        <dtel:shortFieldLabel>BillingDoc</dtel:shortFieldLabel>
        <dtel:mediumFieldLabel>Billing Document</dtel:mediumFieldLabel>
      </dtel:dataElement>
    </dtel:wbobj>"""
    monkeypatch.setattr(
        connector.session_manager,
        "request",
        lambda *a, **kw: SimpleNamespace(status_code=200, text=wbobj_xml),
    )
    res = connector.resolve_data_element("VBELN_VF")
    assert res["abap_data_type"] == "CHAR"
    assert res["domain"] == "VBELN"
    assert res["length"] == 10
    assert res["decimals"] == 0
    assert res["labels"]["mediumfieldlabel"] == "Billing Document"
    assert res["provenance"] == "SAP_VERIFIED"


def test_bounded_ddic_resolver_enriches_target_fields_via_data_elements(monkeypatch) -> None:
    from types import SimpleNamespace
    from app.extraction.ddic_resolver import BoundedDDICResolver
    from app.models.cds import CDSFieldMetadata, CDSViewMetadata
    from app.models.common import TypeVerificationState

    settings = Settings(
        sap_system_id="S3D",
        sap_base_url="https://10.56.7.4:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
        sap_live_read_only=True,
    )
    connector = SAPADTConnector(settings)
    wbobj_xml = """<dtel:wbobj xmlns:dtel="http://www.sap.com/wbobj/dictionary/dtel">
      <dtel:dataElement>
        <dtel:dataType>CURR</dtel:dataType>
        <dtel:dataTypeLength>15</dtel:dataTypeLength>
        <dtel:dataTypeDecimals>2</dtel:dataTypeDecimals>
        <dtel:typeKind>domain</dtel:typeKind>
        <dtel:typeName>WERTV8</dtel:typeName>
      </dtel:dataElement>
    </dtel:wbobj>"""
    monkeypatch.setattr(
        connector.session_manager,
        "request",
        lambda *a, **kw: SimpleNamespace(status_code=200, text=wbobj_xml),
    )

    view = CDSViewMetadata(
        cds_name="I_Test",
        ddls_name="I_TEST",
        package="ZTEST",
        fields=[
            CDSFieldMetadata(technical_name="NETWR", projected_alias="NETWR", ddic_data_element="NETWR_FP"),
            CDSFieldMetadata(technical_name="IRRELEVANT", projected_alias="IRRELEVANT", ddic_data_element="CHAR10"),
        ],
    )
    resolver = BoundedDDICResolver(connector)
    count = resolver.enrich_fields_via_data_elements(view, target_fields={"NETWR"})
    assert count == 1
    assert view.fields[0].abap_data_type == "CURR"
    assert view.fields[0].domain == "WERTV8"
    assert view.fields[0].type_verification == TypeVerificationState.SAP_VERIFIED
    assert view.fields[1].abap_data_type == "UNKNOWN"
