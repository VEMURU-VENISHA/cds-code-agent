"""Regression tests for ADT discovery headers, single sap-client query, HTTP 400 SAP XML diagnostics, and security."""

from unittest.mock import MagicMock

import pytest
import requests

from app.config.settings import Settings
from app.connectors.adt_client import ADTClientError
from app.connectors.adt_connector import SAPADTConnector, SAPWriteBlockedError
from app.connectors.adt_session import ADTSessionError


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "sap_system_id": "S3D",
        "sap_base_url": "https://YAWSS4HDEV.sapyash.com:44301",
        "sap_client": "100",
        "sap_username": "DEVUSER",
        "sap_password": "TopSecretPassword123",
        "sap_language": "EN",
        "sap_verify_ssl": True,
        "sap_live_read_only": True,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_discovery_uses_endpoint_accept_header_single_sap_client_and_merges_session_headers() -> None:
    conn = SAPADTConnector(_make_settings())
    assert "Accept" not in conn.session_manager.session.headers

    captured_calls: list[dict] = []

    def fake_request(method, url, *, params=None, headers=None, data=None, timeout=None, allow_redirects=True, **kwargs):
        if method.upper() == "GET":
            assert data is None
        prep = conn.session_manager.session.prepare_request(
            requests.Request(method, url, params=params, headers=headers, data=data)
        )
        captured_calls.append(
            {
                "method": prep.method,
                "url": prep.url,
                "headers": dict(prep.headers),
                "data": data,
                "allow_redirects": allow_redirects,
            }
        )
        resp = requests.Response()
        resp.status_code = 200
        resp.url = prep.url
        resp.request = prep
        resp.headers["X-CSRF-Token"] = "csrf-tok-123"
        resp.headers["Content-Type"] = "application/atomsvc+xml"
        resp._content = (
            b'<?xml version="1.0" encoding="utf-8"?>'
            b'<app:service xmlns:app="http://www.w3.org/2007/app" xmlns:atom="http://www.w3.org/2005/Atom">'
            b'<app:workspace><app:collection href="/sap/bc/adt/ddic/ddl/sources">'
            b"<atom:title>DDL Sources</atom:title></app:collection></app:workspace>"
            b"</app:service>"
        )
        return resp

    conn.session_manager.session.get = lambda url, **kw: fake_request("GET", url, **kw)
    conn.session_manager.session.request = fake_request

    csrf = conn.session_manager.fetch_csrf_token()
    assert csrf == "csrf-tok-123"
    discovery = conn.discover_services()
    assert len(discovery["collections"]) == 1

    # Inspect both CSRF fetch and discovery prepared requests
    assert len(captured_calls) == 2
    for call in captured_calls:
        assert call["headers"]["Accept"] == "application/atomsvc+xml, application/xml"
        assert "*/*" not in call["headers"]["Accept"]
        assert call["headers"]["sap-client"] == "100"
        assert call["headers"]["sap-language"] == "EN"
        assert call["url"].count("sap-client=100") == 1
        assert call["allow_redirects"] is False
    assert captured_calls[0]["headers"]["X-CSRF-Token"] == "Fetch"


def test_discovery_does_not_duplicate_sap_client_if_already_in_base_url() -> None:
    conn = SAPADTConnector(_make_settings())
    params = conn.session_manager._client_params("https://YAWSS4HDEV.sapyash.com:44301/sap/bc/adt/discovery?sap-client=100")
    assert params is None


def test_http_400_extracts_sanitized_sap_xml_exception_without_leaking_secrets() -> None:
    conn = SAPADTConnector(_make_settings())
    sap_400_xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<exc:exception xmlns:exc="http://www.sap.com/abapxml/types/communicationserver">'
        "<exc:type>ExceptionBadRequest</exc:type>"
        "<exc:localizedMessage>Invalid Accept header or parameter for discovery (Password=TopSecretPassword123)</exc:localizedMessage>"
        "</exc:exception>"
    )
    resp_400 = MagicMock(
        status_code=400,
        headers={"Content-Type": "application/xml", "sap-adt-request-id": "corr-400-abc"},
        text=sap_400_xml,
    )
    conn.session_manager.session.get = MagicMock(return_value=resp_400)

    with pytest.raises(ADTSessionError) as exc_info:
        conn.session_manager.fetch_csrf_token()
    err = exc_info.value
    assert err.category == "ADT_DISCOVERY_FAILURE"
    assert "400" in str(err)
    assert "ExceptionBadRequest" in str(err)
    assert "TopSecretPassword123" not in str(err)
    assert err.details["correlation_id"] == "corr-400-abc"
    assert err.details["selected_accept_header"] == "application/atomsvc+xml, application/xml"


def test_discovery_security_guards_missing_creds_ssl_redirect_html_and_readonly() -> None:
    # Missing credentials / client -> CONFIG_INCOMPLETE
    res_missing = SAPADTConnector(_make_settings(sap_client="")).test_connection()
    assert res_missing["connection_category"] == "CONFIG_INCOMPLETE"

    res_no_pass = SAPADTConnector(_make_settings(sap_password="")).test_connection()
    assert res_no_pass["connection_category"] == "CONFIG_INCOMPLETE"

    # External host & redirect blocked
    conn = SAPADTConnector(_make_settings())
    assert conn.session_manager.session.verify is True
    with pytest.raises(ADTSessionError):
        conn.session_manager._full_url("https://attacker.example.com/sap/bc/adt/discovery")

    resp_302 = MagicMock(status_code=302, headers={"Location": "https://attacker.example.com"}, text="")
    conn.session_manager.session.get = MagicMock(return_value=resp_302)
    with pytest.raises(ADTSessionError) as redir:
        conn.session_manager.fetch_csrf_token()
    assert redir.value.category == "HOST_SECURITY_BLOCK"

    # HTML 200 rejected
    resp_html = MagicMock(status_code=200, headers={"X-CSRF-Token": "tok"}, text="<!DOCTYPE html><html>Login</html>")
    conn.session_manager.request = MagicMock(return_value=resp_html)
    with pytest.raises(ADTClientError):
        conn.discover_services()

    # Read-only blocks writes
    with pytest.raises(SAPWriteBlockedError):
        conn.create_ddls_shell("ZI_CUBE", "Desc", "ZPKG", "S3DK900001", explicit_approval=True)


def test_http_diagnostics_resilient_against_missing_malformed_and_non_string_metadata() -> None:
    from app.connectors.adt_session import extract_safe_sap_http_diagnostics

    # 1. Valid response URL with embedded credentials stripped + XML exception parsed
    req = requests.Request("GET", "https://user:TopSecretPassword123@YAWSS4HDEV.sapyash.com:44301/sap/bc/adt/discovery").prepare()
    real_resp = requests.Response()
    real_resp.status_code = 400
    real_resp.url = req.url
    real_resp.request = req
    real_resp.headers["Content-Type"] = "application/xml"
    real_resp._content = b'<exc:exception xmlns:exc="http://www.sap.com/abapxml"><exc:type>BadReq</exc:type><exc:message>Missing param</exc:message></exc:exception>'
    d_valid = extract_safe_sap_http_diagnostics(
        real_resp,
        method="",
        url=real_resp.url,
        operation_name="adt_discovery",
        explicit_secrets=("TopSecretPassword123",),
    )
    assert d_valid["http_method"] == "GET"
    assert "TopSecretPassword123" not in (d_valid["sanitized_url"] or "")
    assert d_valid["sap_exception_type"] == "BadReq"
    assert d_valid["sap_error_message"] == "Missing param"

    # 2. Missing URL, None URL, empty URL, non-string URL (MagicMock / int), missing request, missing headers
    for bad_url in (None, "", "   ", MagicMock(), 12345):
        mock_resp = MagicMock(status_code=406, text="Not acceptable plain error Password=TopSecretPassword123")
        mock_resp.url = bad_url
        mock_resp.request = None
        mock_resp.headers = None
        d = extract_safe_sap_http_diagnostics(
            mock_resp,
            method="",
            url=bad_url,
            fallback_url="/sap/bc/adt/ddic/ddl/sources/ztest",
            operation_name="ddls_metadata",
            explicit_secrets=("TopSecretPassword123",),
        )
        assert d["http_method"] == "UNKNOWN"
        assert d["sanitized_url"] == "/sap/bc/adt/ddic/ddl/sources/ztest"
        assert d["status_code"] == 406
        assert "TopSecretPassword123" not in d["sanitized_body"]

    # 3. No fallback URL and no valid URL -> sanitized_url stays None (never fabricated)
    mock_no_url = MagicMock(status_code=400, text="Bad request", request=None, headers={})
    mock_no_url.url = MagicMock()
    d_none = extract_safe_sap_http_diagnostics(mock_no_url, url=None, fallback_url=None)
    assert d_none["sanitized_url"] is None

    # 4. Malformed URL does not raise ValueError
    mock_malformed = MagicMock(status_code=400, text="Bad URL", request=None, headers={})
    d_mal = extract_safe_sap_http_diagnostics(mock_malformed, url="https://[::1/badport")
    assert d_mal["sanitized_url"] == "https://[::1/badport"

    # 5. _raise_for_adt_error never masks original HTTP 406/400 when resp has MagicMock attributes
    conn = SAPADTConnector(_make_settings())
    bad_mock_resp = MagicMock(status_code=406, text="ExceptionResourceNotAcceptable")
    bad_mock_resp.request = None
    bad_mock_resp.headers = None
    with pytest.raises(ADTClientError) as exc_406:
        conn.client._raise_for_adt_error(bad_mock_resp, "test_op", method="POST", path="/sap/bc/adt/ddic/ddl/sources")
    assert exc_406.value.status_code == 406


def test_extract_accepted_types_from_406_handles_none_non_mapping_headers_and_non_string_body() -> None:
    from app.connectors.adt_client import SAPADTClient

    # headers=None, text=None
    r1 = MagicMock(status_code=406, text=None, content=None, headers=None)
    assert SAPADTClient.extract_accepted_types_from_406(r1) == []

    # non-mapping headers (str / int / list), bytes body & bytes content fallback
    r2 = MagicMock(status_code=406, text=b"Supported: application/atom+xml;type=feed", headers="not-a-dict")
    assert "application/atom+xml;type=feed" in SAPADTClient.extract_accepted_types_from_406(r2)

    r2b = MagicMock(status_code=406, text=None, content=b"application/xml", headers=["Accept"])
    assert "application/xml" in SAPADTClient.extract_accepted_types_from_406(r2b)

    r3 = MagicMock(status_code=406, text=MagicMock(), content=12345, headers=12345)
    assert SAPADTClient.extract_accepted_types_from_406(r3) == []

    # mapping headers (case-insensitive accept / ACCEPT) + text tokens deduplicated
    r4 = MagicMock(
        status_code=406,
        text="ExceptionResourceNotAcceptable application/vnd.sap.adt.oo.classes.v4+xml",
        headers={"ACCEPT": "application/atom+xml;type=feed, text/plain"},
    )
    accepted = SAPADTClient.extract_accepted_types_from_406(r4)
    assert "application/vnd.sap.adt.oo.classes.v4+xml" in accepted
    assert "application/atom+xml" in accepted
    assert "text/plain" in accepted

    # Broken headers.get raises -> _raise_for_adt_error still raises ADTClientError(406)
    class BadHeaders:
        def get(self, *_args, **_kwargs):
            raise RuntimeError("broken headers")

    conn = SAPADTConnector(_make_settings())
    r5 = MagicMock(status_code=406, text=None, content=None, request=None, headers=BadHeaders())
    with pytest.raises(ADTClientError) as exc:
        conn.client._raise_for_adt_error(r5, "test_406_broken_headers", method="GET", path="/sap/bc/adt/system/components")
    assert exc.value.status_code == 406


def test_cli_check_summary_and_complete_json_report_export(tmp_path) -> None:
    import json
    from app.connectors.cli_check import format_human_summary, write_json_report

    sample_result: dict[str, object] = {
        "overall_status": "PASS",
        "connection": {
            "system_id": "S3D",
            "client": "100",
            "status": "PASS",
            "connection_category": "CONNECTED",
            "verify_ssl": True,
            "read_only": True,
            "discovered_services_count": 676,
            "sap_release": "S4CORE 108",
            "release_details": {
                "sap_release": "S4CORE 108",
                "release_verification_status": "SAP_VERIFIED",
                "sap_basis_release": "758",
                "sap_basis_support_package": "0000",
                "s4core_version": "108",
                "s4core_support_package": "0002",
                "raw_entry_count": 400,
                "canonical_component_count": 400,
                "duplicate_component_count": 0,
                "conflict_count": 0,
                "raw_evidence": [{"entry": "<entry><id>VERY_LARGE_XML</id></entry>"} for _ in range(50)],
                "raw_components": [{"name": f"C{i}"} for i in range(50)],
            },
        },
        "cds_summary": {
            "ddls_name": "I_SALESDOCUMENT",
            "cds_entity_name": "I_SalesDocument",
            "package": "VDM_SD_SLS",
            "activation_status": "ACTIVE",
            "vdm_type": "#BASIC",
            "analytical_category": "#DIMENSION",
            "primary_source": "vbak",
            "total_fields": 10,
            "key_count": 1,
            "association_count": 2,
            "parameter_count": 0,
            "ddic_resolution_report": {
                "resolved_sap_verified": 8,
                "resolved_source_parsed": 2,
                "unresolved_unknown": 0,
                "resolved_data_elements": 8,
                "resolved_domains": 8,
                "resolved_lengths_scales": 8,
            },
            "suitability": {"status": "FAIL", "classification": "UNSUITABLE_DIMENSION_OR_TEXT", "reasons": ["Dimension view"]},
        },
        "stages": {"connection": "PASS", "ddic_type_resolution": "PASS", "source_suitability": "FAIL"},
    }

    report_file = tmp_path / "cli_smoke_I_SALESDOCUMENT.json"
    written_path = write_json_report(sample_result, report_file)
    parsed_json = json.loads(report_file.read_text(encoding="utf-8"))
    assert parsed_json["connection"]["system_id"] == "S3D"
    assert len(parsed_json["connection"]["release_details"]["raw_evidence"]) == 50

    summary = format_human_summary(sample_result, report_path=written_path)
    assert "[Connection]" in summary
    assert "[CDS Metadata]" in summary
    assert "[DDIC Resolution]" in summary
    assert "VERY_LARGE_XML" not in summary
    assert written_path in summary


def test_e2e_basic_to_cube_workflow_produces_valid_ddl_and_report(tmp_path) -> None:
    from app.analysis import FieldClassifier, GapAnalyzer, RequirementAnalyzer, SourceSuitabilityAnalyzer
    from app.extraction.ddl_parser import DDLParser
    from app.generators import CubeTemplateRenderer
    from app.knowledge import KnowledgeBaseService
    from app.planning import ArchitecturePlanner
    from app.validators import ValidationContext, ValidationEngine

    basic_ddl = """
    @VDM.viewType: #BASIC
    @Analytics.dataCategory: #FACT
    define view entity I_BillingDocumentItemBasic
      as select from vbrp
      association [0..1] to I_SalesOrganization as _SalesOrganization on $projection.SalesOrganization = _SalesOrganization.SalesOrganization
    {
      key vbeln as BillingDocument,
      key posnr as BillingDocumentItem,
          vkorg as SalesOrganization,
          @Semantics.currencyCode: true
          waerk as TransactionCurrency,
          @Semantics.amount.currencyCode: 'TransactionCurrency'
          netwr as NetAmount,
          @Semantics.unitOfMeasure: true
          vrkme as BillingQuantityUnit,
          @Semantics.quantity.unitOfMeasure: 'BillingQuantityUnit'
          fkimg as BillingQuantity,
          _SalesOrganization
    }
    """
    settings = _make_settings(gemini_api_key="")
    meta = DDLParser.parse(basic_ddl, cds_name_hint="I_BILLINGDOCUMENTITEMBASIC")
    meta.package = "VDM_SD_BIL"
    meta.activation_status = "ACTIVE"
    sym = FieldClassifier.build_symbol_table(meta)
    suit = SourceSuitabilityAnalyzer.evaluate(meta, sym)
    assert suit.suitable_for_cube_generation is True

    req = RequirementAnalyzer(settings).analyze(
        meta, "Analyze NetAmount and BillingQuantity by SalesOrganization"
    )
    gap = GapAnalyzer.analyze(meta, sym, req)
    kb = KnowledgeBaseService()
    plan = ArchitecturePlanner(kb).build_plan(meta, sym, req, gap)
    ctx = ValidationContext(settings, kb, meta, sym, req, gap, plan)
    engine = ValidationEngine()
    pre = engine.run_pre_generation(ctx)
    assert pre.can_proceed_to_generation is True

    artifact = CubeTemplateRenderer().render(plan)
    assert "@Analytics.dataCategory: #CUBE" in artifact.ddl_code
    assert "@VDM.viewType: #COMPOSITE" in artifact.ddl_code
    assert "@Aggregation.default: #SUM" in artifact.ddl_code
    assert len(plan.keys) == 2
    assert len(plan.dimensions) == 1
    assert plan.dimensions[0].target_alias == "SalesOrganization"
    assert len(plan.measures) == 2
    assert "@Aggregation.default: #SUM\n  Source.SalesOrganization" not in artifact.ddl_code.replace("\r\n", "\n")
    full = engine.run_full(ctx, artifact.ddl_code)
    assert full.can_proceed_to_generation is True


def test_e2e_runner_nonzero_exit_when_prevalidation_fails_and_passes_on_valid_report(tmp_path, monkeypatch) -> None:
    from app.connectors.cli_cube_e2e import run_single_scenario
    from app.extraction.ddl_parser import DDLParser
    from app.knowledge import KnowledgeBaseService

    monkeypatch.chdir(tmp_path)
    settings = _make_settings(gemini_api_key="")
    kb = KnowledgeBaseService()
    conn = SAPADTConnector(settings)

    sales_ddl = """
    @VDM.viewType: #BASIC
    define view entity I_BillingItemFact
      as select from vbrp
    {
      key vbeln as BillingDocument,
      key posnr as BillingDocumentItem,
          vkorg as SalesOrganization,
          @Semantics.currencyCode: true
          waerk as TransactionCurrency,
          @Semantics.amount.currencyCode: 'TransactionCurrency'
          netwr as NetAmount,
          @Semantics.unitOfMeasure: true
          vrkme as BillingQuantityUnit,
          @Semantics.quantity.unitOfMeasure: 'BillingQuantityUnit'
          fkimg as BillingQuantity
    }
    """
    meta = DDLParser.parse(sales_ddl, cds_name_hint="I_BILLINGITEMFACT")
    meta.package = "VDM_SD_BIL"
    meta.activation_status = "ACTIVE"

    extractor = MagicMock()
    extractor.get_cds_view_metadata = MagicMock(return_value=meta)

    # 1. Pre-validation fails on Sales/Billing domain with missing mandatory dimension -> report saved, NO DDL, nonzero exit!
    out_fail, rc_fail = run_single_scenario(
        scenario_label="FAIL_CASE",
        cds_hint="I_BILLINGITEMFACT",
        requirement_text="Analyze NetAmount by CustomerRegionChannel",
        connector=conn,
        extractor=extractor,
        kb=kb,
        settings=settings,
    )
    assert rc_fail != 0
    assert out_fail["statuses"]["report_export_status"] == "PASS"
    assert out_fail["statuses"]["pre_validation_status"] == "FAIL"
    assert out_fail["statuses"]["ddl_generation_status"] == "SKIPPED_BLOCKED"
    assert out_fail["statuses"]["static_validation_status"] == "NOT_RUN"
    assert out_fail["statuses"]["overall_generation_status"] == "FAIL"
    assert "ddl_output_file" not in out_fail

    # 2. Domain mismatch blocked BEFORE pre-validation -> pre_validation_status stays NOT_RUN
    out_mismatch, rc_mismatch = run_single_scenario(
        scenario_label="MISMATCH_CASE",
        cds_hint="I_BILLINGITEMFACT",
        requirement_text="Analyze purchase order NetAmount by WarehouseBin",
        connector=conn,
        extractor=extractor,
        kb=kb,
        settings=settings,
    )
    assert rc_mismatch == 2
    assert out_mismatch["statuses"]["report_export_status"] == "PASS"
    assert out_mismatch["statuses"]["business_domain_suitability_status"] == "DOMAIN_MISMATCH"
    assert out_mismatch["statuses"]["pre_validation_status"] == "NOT_RUN"
    assert out_mismatch["statuses"]["ddl_generation_status"] == "NOT_RUN"
    assert out_mismatch["statuses"]["overall_generation_status"] == "BLOCKED"

    # 3. Ambiguous / General domain blocked before source selection without fabricating PASS
    out_ambig, rc_ambig = run_single_scenario(
        scenario_label="AMBIGUOUS_CASE",
        cds_hint="",
        requirement_text="Analyze generic metric X by unknown dimension Y",
        connector=conn,
        extractor=extractor,
        kb=kb,
        settings=settings,
    )
    assert rc_ambig == 2
    assert out_ambig["statuses"]["report_export_status"] == "PASS"
    assert out_ambig["statuses"]["business_domain_suitability_status"] == "AMBIGUOUS_DOMAIN_REQUIRES_CLARIFICATION"
    assert out_ambig["statuses"]["pre_validation_status"] == "NOT_RUN"

    # 4. Valid Sales Performance requirement -> exit 0, business-oriented Cube name, DDL created, no SUM on SalesOrganization
    out_ok, rc_ok = run_single_scenario(
        scenario_label="PASS_CASE",
        cds_hint="I_BILLINGITEMFACT",
        requirement_text="Create a Sales Performance Cube to analyze NetAmount and BillingQuantity by SalesOrganization",
        connector=conn,
        extractor=extractor,
        kb=kb,
        settings=settings,
    )
    assert rc_ok == 0
    assert out_ok["plan"]["cube_name"] == "ZI_SALES_PERFORMANCE_CUBE"
    assert not out_ok["plan"]["cube_name"].endswith("_")
    assert out_ok["statuses"]["overall_generation_status"] in ("PASS", "GENERATED_WITH_WARNINGS")
    assert out_ok["statuses"]["sap_syntax_validation_status"] == "BLOCKED_READ_ONLY"
    assert out_ok["statuses"]["static_validation_status"] in ("PASS", "WARNING")
    assert "ddl_output_file" in out_ok
    ddl_written = (tmp_path / out_ok["ddl_output_file"]).read_text(encoding="utf-8")
    assert "@Aggregation.default: #SUM" in ddl_written
    assert "define view entity ZI_SALES_PERFORMANCE_CUBE" in ddl_written
