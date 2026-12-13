"""Regression tests for security hardening, XXE guard, DDIC domain/limit resolution, cache TTL, and association paths."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.config.settings import Settings
from app.connectors.adt_client import ADTClientError, SAPADTClient
from app.connectors.adt_connector import SAPADTConnector
from app.connectors.adt_session import ADTSessionError, ADTSessionManager
from app.extraction.ddic_resolver import BoundedDDICResolver
from app.extraction.ddl_parser import DDLParser
from app.extraction.metadata_extractor import OnDemandMetadataExtractor
from app.generators.template_renderer import CubeTemplateRenderer
from app.models.cds import CDSViewMetadata
from app.models.common import CDSEntityType
from app.models.planning import CubeGenerationPlan, PlannedDimension
from app.storage.sqlite_store import SQLiteStore


def test_adt_session_blocks_external_host_and_redirects() -> None:
    settings = Settings(
        _env_file=None,
        sap_base_url="https://YAWSS4HDEV.sapyash.com:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
    )
    mgr = ADTSessionManager(settings)
    with pytest.raises(ADTSessionError) as exc:
        mgr._full_url("https://evil.example.com/steal-creds")
    assert exc.value.category == "HOST_SECURITY_BLOCK"

    # 302 redirect must be blocked rather than forwarding auth headers
    resp_302 = MagicMock(status_code=302, headers={"Location": "https://evil.example.com"}, text="")
    mgr._csrf_token = "tok"
    mgr.session.request = MagicMock(return_value=resp_302)
    with pytest.raises(ADTSessionError) as redir_exc:
        mgr.request("GET", "/sap/bc/adt/discovery")
    assert redir_exc.value.category == "HOST_SECURITY_BLOCK"


def test_xml_parser_rejects_dtd_and_entity_declarations() -> None:
    xxe_payload = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><foo>&xxe;</foo>'
    with pytest.raises(ADTClientError):
        SAPADTClient._validate_xml_payload(xxe_payload, "/sap/bc/adt/discovery")


def test_ddic_resolver_chains_data_element_to_domain_and_respects_request_limit() -> None:
    settings = Settings(
        _env_file=None,
        sap_base_url="https://YAWSS4HDEV.sapyash.com:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
    )
    conn = SAPADTConnector(settings)
    conn.get_ddic_field_types = MagicMock(
        side_effect=lambda k: (conn.client.get_ddic_element_info(k) if str(k).upper() == "ZI_TEST" else {}, None)
    )
    conn.client.get_ddic_table_or_structure = MagicMock(return_value={})
    conn.get_ddl_source = MagicMock(side_effect=RuntimeError("offline mock"))
    conn.client.get_ddic_element_info = MagicMock(
        return_value={"Customer": {"ddic_data_element": "KUNAG", "domain": "UNKNOWN", "abap_data_type": "UNKNOWN"}}
    )
    conn.client.get_ddic_data_element = MagicMock(
        return_value={"ddic_data_element": "KUNAG", "domain": "KUNNR", "abap_data_type": "UNKNOWN"}
    )
    conn.client.get_ddic_domain = MagicMock(
        return_value={"domain": "KUNNR", "abap_data_type": "CHAR", "length": 10}
    )

    view = DDLParser.parse(
        "define view entity ZI_Test as select from vbak { key vbeln as SalesDoc, kunnr as Customer }",
        cds_name_hint="ZI_Test",
    )
    rep = BoundedDDICResolver(conn, max_depth=1, max_requests=10).resolve_view_fields(
        view, priority_fields=["Customer"]
    )
    cust = next(f for f in view.fields if f.projected_alias == "Customer")
    assert cust.abap_data_type == "CHAR"
    assert cust.domain == "KUNNR"
    assert cust.length == 10
    assert rep["limit_reached"] is False

    # Tight request cap triggers limit_reached=True transparently
    rep_tight = BoundedDDICResolver(conn, max_depth=1, max_requests=1).resolve_view_fields(view)
    assert rep_tight["limit_reached"] is True


def test_sqlite_cache_ttl_invalidation(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        sap_base_url="https://YAWSS4HDEV.sapyash.com:44301",
        sap_client="100",
        sap_username="DEV",
        sap_password="SECRET",
        metadata_cache_ttl_seconds=60,
    )
    store = SQLiteStore(tmp_path / "cache.db")
    conn = SAPADTConnector(settings)
    ext = OnDemandMetadataExtractor(settings, conn, store)

    stale_ts = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    assert ext._is_cache_fresh({"retrieved_at": stale_ts}) is False
    fresh_ts = datetime.now(timezone.utc).isoformat()
    assert ext._is_cache_fresh({"retrieved_at": fresh_ts}) is True


def test_requirement_analyzer_policy_gate_and_fallback_transparency() -> None:
    settings = Settings(_env_file=None, gemini_api_key="dummy-key", allow_gemini_metadata=False)
    view = CDSViewMetadata(cds_name="I_Test", ddls_name="I_TEST")
    res = RequirementAnalyzer(settings).analyze(view, "Show NetAmount by Customer")
    assert res.analysis_engine == "DETERMINISTIC_FALLBACK"
    assert "ALLOW_GEMINI_METADATA=false" in (res.fallback_reason or "")


def test_template_renderer_preserves_association_path_dimensions() -> None:
    plan = CubeGenerationPlan(
        plan_id="p-assoc-path",
        source_view="I_BillingItemBasic",
        target_entity_type=CDSEntityType.VIEW_ENTITY,
        cube_name="ZI_ASSOCPATH_CUBE",
        business_requirement="Test",
        grain="BillingDocument",
        keys=[PlannedDimension(source_field="BillingDocument", target_alias="BillingDocument", is_key=True)],
        dimensions=[
            PlannedDimension(
                source_alias="_Customer",
                source_field="CustomerName",
                target_alias="CustomerName",
            )
        ],
    )
    art = CubeTemplateRenderer().render(plan)
    assert "Source._Customer.CustomerName as CustomerName" in art.ddl_code
