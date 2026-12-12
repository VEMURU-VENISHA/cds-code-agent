"""Regression tests for HTTP 406 fix, Accept header precedence, source URI extraction, SAP release, and TypeVerificationState."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.analysis.field_classifier import FieldClassifier
from app.config.settings import Settings
from app.connectors.adt_client import ADTClientError
from app.connectors.adt_connector import SAPADTConnector, SAPWriteBlockedError
from app.connectors.endpoint_registry import ADTEndpointRegistry
from app.extraction.metadata_extractor import OnDemandMetadataExtractor
from app.models.common import CheckStatus, TypeVerificationState, VerificationStatus
from app.storage.sqlite_store import SQLiteStore


def _make_connector() -> SAPADTConnector:
    settings = Settings(
        _env_file=None,
        sap_base_url="https://YAWSS4HDEV.sapyash.com:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
        sap_live_read_only=True,
    )
    return SAPADTConnector(settings)


def test_endpoint_registry_covers_17_plus_operations_and_406_verified_media_type() -> None:
    reg = ADTEndpointRegistry()
    assert len(reg.endpoints) >= 17
    ddls_meta = reg.get("ddls_metadata")
    assert ddls_meta.supported_accept_types == ["application/vnd.sap.adt.ddlSource+xml"]
    assert ddls_meta.operation_class == "READ_ONLY"
    assert reg.get("ddls_source_code").supported_accept_types == ["text/plain"]
    assert reg.get("object_creation").operation_class == "WRITE"


def test_ddls_metadata_sends_exact_accept_header_and_no_wildcard_global_accept() -> None:
    conn = _make_connector()
    assert "Accept" not in conn.session_manager.session.headers

    ddls_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ddl:ddlSource xmlns:ddl="http://www.sap.com/adt/ddic/ddlsources" '
        'xmlns:adtcore="http://www.sap.com/adt/core" '
        'xmlns:atom="http://www.w3.org/2005/Atom" '
        'adtcore:name="SD_CDS_SALESDOC" adtcore:version="active">'
        '<adtcore:packageRef adtcore:name="VA"/>'
        '<atom:link rel="http://www.sap.com/adt/relations/source" href="/sap/bc/adt/ddic/ddl/sources/sd_cds_salesdoc/source/main"/>'
        "</ddl:ddlSource>"
    )
    resp = MagicMock(status_code=200, text=ddls_xml, headers={"ETag": "etag-1"})
    conn.session_manager.request = MagicMock(return_value=resp)

    meta = conn.get_cds_metadata("SD_CDS_SALESDOC")
    call_kwargs = conn.session_manager.request.call_args.kwargs
    assert call_kwargs["headers"]["Accept"] == "application/vnd.sap.adt.ddlSource+xml"
    assert meta["ddls_name"] == "SD_CDS_SALESDOC"
    assert meta["package"] == "VA"
    assert meta["activation_status"] == "ACTIVE"
    assert meta["source_uri"] == "/sap/bc/adt/ddic/ddl/sources/sd_cds_salesdoc/source/main"


def test_http_406_safe_get_negotiation_retries_once_and_write_never_retries() -> None:
    import requests

    conn = _make_connector()
    req_get = requests.Request("GET", "https://YAWSS4HDEV.sapyash.com:44301/sap/bc/adt/ddic/ddl/sources/ztest").prepare()
    resp_406 = requests.Response()
    resp_406.status_code = 406
    resp_406._content = b"ExceptionResourceNotAcceptable: Accepted content types: application/vnd.sap.adt.ddlSource+xml"
    resp_406.headers["Content-Type"] = "text/plain"
    resp_406.url = req_get.url
    resp_406.request = req_get

    resp_200 = requests.Response()
    resp_200.status_code = 200
    resp_200._content = b'<ddl:ddlSource xmlns:ddl="http://www.sap.com/adt/ddic/ddlsources" xmlns:adtcore="http://www.sap.com/adt/core" adtcore:name="ZTEST"/>'
    resp_200.headers["Content-Type"] = "application/vnd.sap.adt.ddlSource+xml"
    resp_200.url = req_get.url
    resp_200.request = req_get

    conn.session_manager.request = MagicMock(side_effect=[resp_406, resp_200])
    res = conn.client._get_with_406_negotiation(
        "/sap/bc/adt/ddic/ddl/sources/ztest",
        action="get DDLS metadata (ZTEST)",
        accept_header="application/xml",
        allowed_fallbacks=["application/vnd.sap.adt.ddlSource+xml"],
    )
    assert res.status_code == 200
    assert conn.session_manager.request.call_count == 2
    assert conn.session_manager.request.call_args_list[1].kwargs["headers"]["Accept"] == "application/vnd.sap.adt.ddlSource+xml"

    # Write POST must never auto-retry on 406 and must preserve original ADTClientError
    conn_w = _make_connector()
    req_post = requests.Request("POST", "https://YAWSS4HDEV.sapyash.com:44301/sap/bc/adt/ddic/ddl/sources").prepare()
    resp_post_406 = requests.Response()
    resp_post_406.status_code = 406
    resp_post_406._content = b"ExceptionResourceNotAcceptable: Accepted content types: application/vnd.sap.adt.ddlSource+xml"
    resp_post_406.url = req_post.url
    resp_post_406.request = req_post
    conn_w.session_manager.request = MagicMock(return_value=resp_post_406)

    with pytest.raises(ADTClientError) as exc_info:
        conn_w.client.create_ddls_shell("ZI_CUBE", "Desc", "ZPKG", "S3DK900001")
    assert exc_info.value.status_code == 406
    assert conn_w.session_manager.request.call_count == 1


def test_ddl_source_retrieval_uses_text_plain_and_source_uri() -> None:
    conn = _make_connector()
    ddl_src = "@VDM.viewType: #BASIC\ndefine view entity I_SalesDocument as select from vbak { key vbeln as SalesDocument }"
    resp = MagicMock(status_code=200, text=ddl_src, headers={"ETag": "e2"})
    conn.session_manager.request = MagicMock(return_value=resp)

    res = conn.get_ddl_source("SD_SALESDOC", source_uri="/sap/bc/adt/ddic/ddl/sources/sd_salesdoc/source/main")
    assert conn.session_manager.request.call_args.args[1] == "/sap/bc/adt/ddic/ddl/sources/sd_salesdoc/source/main"
    assert conn.session_manager.request.call_args.kwargs["headers"]["Accept"] == "text/plain"
    assert res["source"] == ddl_src


def test_exact_cds_selection_distinguishes_ddls_name_from_entity_name_and_tracks_type_verification(tmp_path: Path) -> None:
    conn = _make_connector()
    conn.search_cds = MagicMock(
        return_value=[
            {"name": "I_SALESDOCUMENTITEMTYPETEXT", "uri": "/sap/bc/adt/ddic/ddl/sources/i_salesdocumentitemtypetext", "package": "VA"},
            {"name": "I_SALESDOCUMENT", "uri": "/sap/bc/adt/ddic/ddl/sources/i_salesdocument", "package": "VA"},
        ]
    )
    resolved = conn.resolve_ddls_object("I_SALESDOCUMENT")
    assert resolved["ddls_name"] == "I_SALESDOCUMENT"
    assert resolved["matched_via"] == "EXACT_REPOSITORY_SEARCH"

    # Full extraction distinguishing DDLS name != CDS entity name + DDIC SAP_VERIFIED vs SEMANTIC_INFERRED
    conn.resolve_ddls_object = MagicMock(
        return_value={
            "requested_name": "I_SALESDOC",
            "ddls_name": "SD_DDL_SALESDOC",
            "uri": "/sap/bc/adt/ddic/ddl/sources/sd_ddl_salesdoc",
            "package": "VA",
        }
    )
    conn.get_cds_metadata = MagicMock(
        return_value={
            "ddls_name": "SD_DDL_SALESDOC",
            "package": "VA",
            "activation_status": "ACTIVE",
            "source_uri": "/sap/bc/adt/ddic/ddl/sources/sd_ddl_salesdoc/source/main",
        }
    )
    conn.get_ddl_source = MagicMock(
        return_value={
            "source": """
            @VDM.viewType: #BASIC
            define view entity I_SalesDoc
              as select from vbak
            {
              key vbeln as SalesDocument,
              @Semantics.currencyCode: true
              waerk as TransactionCurrency,
              @Semantics.amount.currencyCode: 'TransactionCurrency'
              netwr as NetAmount
            }
            """,
            "source_hash": "hash123",
            "uri": "/sap/bc/adt/ddic/ddl/sources/sd_ddl_salesdoc/source/main",
        }
    )
    conn.get_ddic_field_types = MagicMock(
        return_value=({"SalesDocument": {"ddic_data_element": "VBELN_VA", "abap_data_type": "CHAR", "length": 10}}, None)
    )
    conn.get_cds_dependencies = MagicMock(return_value=[{"name": "vbak", "exists": True}])

    store = SQLiteStore(tmp_path / "ext.db")
    extractor = OnDemandMetadataExtractor(conn.settings, conn, store)
    meta = extractor.get_cds_view_metadata("I_SalesDoc")
    assert meta.ddls_name == "SD_DDL_SALESDOC"
    assert meta.cds_name == "I_SalesDoc"
    assert meta.verification_status == VerificationStatus.SAP_VERIFIED

    sym = FieldClassifier.build_symbol_table(meta)
    assert sym.entries["SalesDocument"].type_verification == TypeVerificationState.SAP_VERIFIED
    # NetAmount & TransactionCurrency have NO DDIC type returned here, so MUST NOT be SAP_VERIFIED!
    assert sym.entries["TransactionCurrency"].type_verification == TypeVerificationState.SEMANTIC_INFERRED
    assert sym.entries["NetAmount"].type_verification == TypeVerificationState.SEMANTIC_INFERRED

    # Persistence round-trip through SQLite cache preserves SAP_VERIFIED provenance
    cached_meta = extractor.get_cds_view_metadata("I_SalesDoc", force_refresh=False)
    cached_sym = FieldClassifier.build_symbol_table(cached_meta)
    assert cached_sym.entries["SalesDocument"].type_verification == TypeVerificationState.SAP_VERIFIED
    assert cached_sym.entries["SalesDocument"].ddic_data_element == "VBELN_VA"


def test_ddic_merge_precedence_case_insensitive_renamed_and_conflicts() -> None:
    from app.extraction.ddic_resolver import BoundedDDICResolver
    from app.extraction.ddl_parser import DDLParser
    from app.models.cds import CDSFieldMetadata

    conn = _make_connector()
    # Case-insensitive match on renamed field (vbeln as SalesDocument)
    conn.get_ddic_field_types = MagicMock(
        return_value=({"salesdocument": {"ddic_data_element": "VBELN_VA", "abap_data_type": "CHAR", "length": 10}}, None)
    )
    view = DDLParser.parse(
        "define view entity ZI_Renamed as select from vbak { key vbeln as SalesDocument }",
        cds_name_hint="ZI_Renamed",
    )
    rep = BoundedDDICResolver(conn).resolve_view_fields(view)
    assert rep["resolved_sap_verified"] == 1
    assert view.fields[0].abap_data_type == "CHAR"
    assert view.fields[0].type_verification == TypeVerificationState.SAP_VERIFIED

    # UNKNOWN and SEMANTIC_INFERRED cannot overwrite SAP_VERIFIED; conflicting SAP_VERIFIED records conflict
    field = CDSFieldMetadata(
        technical_name="NetAmount",
        projected_alias="NetAmount",
        abap_data_type="CURR",
        type_verification=TypeVerificationState.SAP_VERIFIED,
    )
    BoundedDDICResolver._apply_ddic_record(field, {"abap_data_type": "UNKNOWN"}, "TEST", rep, TypeVerificationState.UNKNOWN)
    BoundedDDICResolver._apply_ddic_record(field, {"abap_data_type": "DEC"}, "INFER", rep, TypeVerificationState.SEMANTIC_INFERRED)
    assert field.abap_data_type == "CURR"
    assert field.type_verification == TypeVerificationState.SAP_VERIFIED

    BoundedDDICResolver._apply_ddic_record(field, {"abap_data_type": "DECFLOAT34"}, "SAP2", rep, TypeVerificationState.SAP_VERIFIED)
    assert len(rep["conflicts"]) == 1


def test_sap_release_detection_from_components_and_unknown_fallback() -> None:
    conn = _make_connector()
    conn.get_system_information = MagicMock(return_value={"status_code": 200, "data": {"systemID": "S3D", "abapRelease": "757"}})
    conn.client.get_software_components = MagicMock(
        return_value={
            "status_code": 200,
            "components": [
                {"name": "SAP_BASIS", "release": "757", "sp_level": "0002"},
                {"name": "S4CORE", "release": "107", "sp_level": "0002"},
            ],
            "product_versions": [],
        }
    )
    rel = conn.detect_sap_release()
    assert rel["system_id"] == "S3D"
    assert rel["sap_basis_release"] == "757"
    assert rel["sap_basis_support_package"] == "0002"
    assert rel["s4core_version"] == "107"
    assert rel["s4core_support_package"] == "0002"
    assert rel["detected_automatically"] is True

    # Unknown fallback when endpoints are unavailable
    conn2 = _make_connector()
    conn2.get_system_information = MagicMock(side_effect=ADTClientError("Not found", 404))
    conn2.client.get_software_components = MagicMock(side_effect=ADTClientError("Not found", 404))
    rel2 = conn2.detect_sap_release()
    assert rel2["sap_release"] == "UNKNOWN"
    assert rel2["detected_automatically"] is False
    assert "SAP GUI" in rel2["manual_instructions"]


def test_cli_smoke_test_fails_when_ddls_metadata_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.connectors import cli_check

    monkeypatch.setattr(
        cli_check.SAPADTConnector,
        "test_connection",
        lambda self: {"connected": True, "connection_category": "CONNECTED", "system_id": "S3D"},
    )
    monkeypatch.setattr(
        cli_check.SAPADTConnector,
        "resolve_ddls_object",
        lambda self, name: {"ddls_name": name, "uri": f"/sap/bc/adt/ddic/ddl/sources/{name.lower()}"},
    )
    monkeypatch.setattr(
        cli_check.SAPADTConnector,
        "get_cds_metadata",
        lambda self, name, object_uri=None: (_ for _ in ()).throw(ADTClientError("HTTP 406", status_code=406)),
    )
    out, code = cli_check.run_smoke_test("I_SALESDOCUMENT")
    assert code == 1
    assert out["overall_status"] == CheckStatus.FAIL.value
    assert out["stages"]["ddls_metadata_retrieval"] == CheckStatus.FAIL.value


def test_read_only_enforcement_blocks_write_operations() -> None:
    conn = _make_connector()
    with pytest.raises(SAPWriteBlockedError):
        conn.lock_ddls_object("ZI_TEST_CUBE", explicit_approval=True)
    with pytest.raises(SAPWriteBlockedError):
        conn.activate_ddls_object("ZI_TEST_CUBE", explicit_approval=True)
