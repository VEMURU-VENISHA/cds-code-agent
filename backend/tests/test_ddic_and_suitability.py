"""Regression tests for Atom software components, DDIC resolution, cycle detection, provenance, and suitability."""

import xml.etree.ElementTree as ET
from unittest.mock import MagicMock

from app.analysis.field_classifier import FieldClassifier
from app.analysis.source_suitability import SourceSuitabilityAnalyzer
from app.config.settings import Settings
from app.connectors.adt_connector import SAPADTConnector
from app.extraction.ddic_resolver import BoundedDDICResolver
from app.extraction.ddl_parser import DDLParser
from app.models.common import CheckStatus, TypeVerificationState


def _make_connector() -> SAPADTConnector:
    return SAPADTConnector(
        Settings(
            _env_file=None,
            sap_base_url="https://YAWSS4HDEV.sapyash.com:44301",
            sap_client="100",
            sap_username="DEV",
            sap_password="SECRET",
            sap_live_read_only=True,
        )
    )


def test_software_components_atom_feed_accept_header_and_parsing() -> None:
    conn = _make_connector()
    assert conn.registry.get("software_components").supported_accept_types[0] == "application/atom+xml;type=feed"

    atom_feed = """<?xml version="1.0" encoding="utf-8"?>
    <atom:feed xmlns:atom="http://www.w3.org/2005/Atom" xmlns:sc="http://www.sap.com/adt/system/components">
      <atom:entry>
        <atom:title>SAP_BASIS</atom:title>
        <sc:component name="SAP_BASIS" release="757" spLevel="0002" type="STANDARD"/>
      </atom:entry>
      <atom:entry>
        <atom:title>S4CORE</atom:title>
        <sc:component name="S4CORE" release="107" spLevel="0003" type="STANDARD"/>
      </atom:entry>
    </atom:feed>
    """
    resp = MagicMock(status_code=200, text=atom_feed, headers={})
    conn.session_manager.request = MagicMock(return_value=resp)
    conn.get_system_information = MagicMock(return_value={"status_code": 200, "data": {"systemID": "S3D"}})

    rel = conn.detect_sap_release()
    assert conn.session_manager.request.call_args.kwargs["headers"]["Accept"] == "application/atom+xml;type=feed"
    assert rel["sap_basis_release"] == "757"
    assert rel["sap_basis_support_package"] == "0002"
    assert rel["s4core_version"] == "107"
    assert rel["s4core_support_package"] == "0003"
    assert rel["canonical_component_count"] == 2
    assert len(rel["raw_components"]) == 2


def test_software_components_duplicate_conflict_empty_and_malformed() -> None:
    import pytest
    from app.connectors.adt_client import ADTClientError

    conn = _make_connector()
    # Duplicate identical entry + conflicting version entry
    atom_dup_conflict = """<?xml version="1.0" encoding="utf-8"?>
    <atom:feed xmlns:atom="http://www.w3.org/2005/Atom" xmlns:sc="http://www.sap.com/adt/system/components">
      <atom:entry><atom:title>SAP_BASIS</atom:title><sc:component name="SAP_BASIS" release="757" spLevel="0002"/></atom:entry>
      <atom:entry><atom:title>SAP_BASIS</atom:title><sc:component name="SAP_BASIS" release="757" spLevel="0002"/></atom:entry>
      <atom:entry><atom:title>SAP_BASIS</atom:title><sc:component name="SAP_BASIS" release="758" spLevel="0001"/></atom:entry>
    </atom:feed>
    """
    conn.session_manager.request = MagicMock(return_value=MagicMock(status_code=200, text=atom_dup_conflict, headers={}))
    res = conn.client.get_software_components()
    assert res["canonical_count"] == 2  # Identical duplicate deduplicated; distinct 758 preserved
    assert len(res["conflicts"]) == 1

    # Empty Atom feed
    empty_feed = '<?xml version="1.0"?><atom:feed xmlns:atom="http://www.w3.org/2005/Atom"/>'
    conn.session_manager.request = MagicMock(return_value=MagicMock(status_code=200, text=empty_feed, headers={}))
    res_empty = conn.client.get_software_components()
    assert res_empty["canonical_count"] == 0

    # Malformed XML
    conn.session_manager.request = MagicMock(return_value=MagicMock(status_code=200, text="<atom:feed><broken", headers={}))
    with pytest.raises(ADTClientError):
        conn.client.get_software_components()


def test_ddic_elementinfo_parsing_and_field_level_provenance() -> None:
    conn = _make_connector()
    elem_xml = """<?xml version="1.0" encoding="utf-8"?>
    <elementInfo name="I_BILLINGBASIC">
      <children>
        <elementInfo name="BillingDocument" dataType="CHAR" dataElement="VBELN_VF" domain="VBELN" length="10"/>
        <elementInfo name="NetAmount" dataType="CURR" dataElement="NETWR" domain="WERT7" length="15" decimals="2"/>
      </children>
    </elementInfo>
    """
    conn.get_ddic_field_types = MagicMock(
        side_effect=lambda k: (conn.client.get_ddic_element_info(k) if str(k).upper() == "I_BILLINGBASIC" else {}, None)
    )
    conn.client.get_ddic_table_or_structure = MagicMock(return_value={})
    conn.get_ddl_source = MagicMock(side_effect=RuntimeError("offline mock"))
    conn.client.get_ddic_element_info = MagicMock(
        return_value=conn.client._parse_elementinfo_xml(ET.fromstring(elem_xml))
    )

    ddl = """
    @VDM.viewType: #BASIC
    define view entity I_BillingBasic
      as select from vbrp
    {
      key vbeln as BillingDocument,
          kunrg as Customer,
          @Semantics.currencyCode: true
          waerk as TransactionCurrency,
          @Semantics.amount.currencyCode: 'TransactionCurrency'
          netwr as NetAmount,
          cast( netwr as abap.decfloat34 ) as NetAmountDecfloat
    }
    """
    view = DDLParser.parse(ddl, cds_name_hint="I_BillingBasic")
    report = BoundedDDICResolver(conn).resolve_view_fields(view)
    sym = FieldClassifier.build_symbol_table(view)

    assert report["executed"] is True
    assert report["resolved_sap_verified"] == 2
    assert sym.entries["BillingDocument"].type_verification == TypeVerificationState.SAP_VERIFIED
    assert sym.entries["BillingDocument"].domain == "VBELN"
    assert sym.entries["NetAmount"].ddic_data_element == "NETWR"
    assert sym.entries["NetAmountDecfloat"].type_verification == TypeVerificationState.SOURCE_PARSED
    assert sym.entries["TransactionCurrency"].type_verification == TypeVerificationState.SEMANTIC_INFERRED
    # Customer exists in CDS source, but its DDIC data type was not returned -> stays UNKNOWN!
    assert sym.entries["Customer"].data_type == "UNKNOWN"
    assert sym.entries["Customer"].type_verification == TypeVerificationState.UNKNOWN


def test_recursive_ddic_resolution_and_cycle_detection() -> None:
    conn = _make_connector()
    # 1. Two-node cycle: I_VIEW_A -> I_VIEW_B -> I_VIEW_A
    conn.get_ddic_field_types = MagicMock(return_value=({}, None))
    conn.client.get_ddic_table_or_structure = MagicMock(return_value={})
    conn.get_ddl_source = MagicMock(
        side_effect=[
            {"source": "define view entity I_VIEW_B as select from I_VIEW_A { key f1 as F1 }"},
        ]
    )
    view_a = DDLParser.parse("define view entity I_VIEW_A as select from I_VIEW_B { key f1 as F1 }", cds_name_hint="I_VIEW_A")
    report = BoundedDDICResolver(conn, max_depth=3, max_requests=10).resolve_view_fields(view_a)
    assert "I_VIEW_A" in report["cycles_detected"]
    assert "I_VIEW_A -> I_VIEW_B -> I_VIEW_A" in report["cycle_paths"]


def test_dependency_graph_self_three_node_diamond_case_limits_and_failures() -> None:
    conn = _make_connector()
    conn.get_ddic_field_types = MagicMock(return_value=({}, None))
    conn.client.get_ddic_table_or_structure = MagicMock(return_value={})
    resolver = BoundedDDICResolver(conn, max_depth=5, max_requests=20)

    # 1. Direct self-reference (A -> A)
    self_v = DDLParser.parse("define view entity ZI_SELF as select from zi_self { key a as A }", cds_name_hint="ZI_SELF")
    r_self = resolver.resolve_view_fields(self_v)
    assert "ZI_SELF" in r_self["cycles_detected"]

    # 2. Three-node cycle (A -> B -> C -> A) with case-insensitive identity
    conn.get_ddl_source = MagicMock(
        side_effect=[
            {"source": "define view entity I_B as select from i_c { key a as A }"},
            {"source": "define view entity I_C as select from i_a { key a as A }"},
        ]
    )
    v_a = DDLParser.parse("define view entity I_A as select from I_B { key a as A }", cds_name_hint="I_A")
    r_3 = resolver.resolve_view_fields(v_a)
    assert "I_A" in r_3["cycles_detected"]
    assert "I_A -> I_B -> I_C -> I_A" in r_3["cycle_paths"]

    # 3. Non-circular chain resolving through base table/view
    conn2 = _make_connector()
    conn2.get_ddic_field_types = MagicMock(
        side_effect=lambda name: ({"F1": {"abap_data_type": "CHAR", "ddic_data_element": "CHAR10", "length": 10}}, None)
        if name == "I_LEAF"
        else ({}, None)
    )
    conn2.client.get_ddic_table_or_structure = MagicMock(return_value={})
    conn2.get_ddl_source = MagicMock(
        side_effect=[
            {"source": "define view entity I_MID as select from I_LEAF { key f1 as F1 }"},
        ]
    )
    v_top = DDLParser.parse("define view entity I_TOP as select from I_MID { key f1 as F1 }", cds_name_hint="I_TOP")
    r_chain = BoundedDDICResolver(conn2, max_depth=3, max_requests=15).resolve_view_fields(v_top)
    assert r_chain["cycles_detected"] == []
    assert r_chain["resolved_sap_verified"] == 1

    # 4. Shared diamond dependency without cycle (via association paths -> SHARED_DIM visited twice safely)
    conn3 = _make_connector()
    conn3.get_ddic_field_types = MagicMock(
        side_effect=lambda name: ({"Text": {"abap_data_type": "CHAR"}}, None) if name == "I_SHARED" else ({}, None)
    )
    conn3.client.get_ddic_table_or_structure = MagicMock(return_value={})
    v_diamond = DDLParser.parse(
        """
        define view entity I_DIAMOND
          as select from vbak
          association [0..1] to I_SHARED as _A on $projection.K = _A.K
          association [0..1] to I_SHARED as _B on $projection.K = _B.K
        {
          key k as K,
          _A.Text as TextA,
          _B.Text as TextB
        }
        """,
        cds_name_hint="I_DIAMOND",
    )
    r_diam = BoundedDDICResolver(conn3, max_depth=2, max_requests=15).resolve_view_fields(v_diamond)
    assert r_diam["cycles_detected"] == []

    # 5. Depth limit & failed dependency tracking
    conn4 = _make_connector()
    conn4.get_ddic_field_types = MagicMock(return_value=({}, None))
    conn4.client.get_ddic_table_or_structure = MagicMock(return_value={})
    conn4.get_ddl_source = MagicMock(side_effect=RuntimeError("403 Unauthorized"))
    v_fail = DDLParser.parse("define view entity I_ROOT as select from I_RESTRICTED { key x as X }", cds_name_hint="I_ROOT")
    r_fail = BoundedDDICResolver(conn4, max_depth=2, max_requests=10).resolve_view_fields(v_fail)
    assert "I_RESTRICTED" in r_fail["failed_dependencies"]

    r_depth = BoundedDDICResolver(conn4, max_depth=0, max_requests=10).resolve_view_fields(v_fail)
    assert r_depth["depth_limit_reached"] is True


def test_source_suitability_rejects_dimension_and_parses_grouped_vdm_annotations() -> None:
    dim_ddl = """
    @VDM: { viewType: #BASIC }
    @Analytics: { dataCategory: #DIMENSION }
    define view entity I_SalesDocument
      as select from vbak
    {
      key vbeln as SalesDocument,
          kunnr as SoldToParty,
          @Semantics.currencyCode: true
          waerk as TransactionCurrency
    }
    """
    view = DDLParser.parse(dim_ddl, cds_name_hint="I_SalesDocument")
    assert view.vdm_type == "#BASIC"
    assert view.analytical_category == "#DIMENSION"

    sym = FieldClassifier.build_symbol_table(view)
    suit = SourceSuitabilityAnalyzer.evaluate(view, sym)
    assert suit.suitable_for_cube_generation is False
    assert suit.status == CheckStatus.FAIL
    assert suit.classification == "UNSUITABLE_DIMENSION_OR_TEXT"

    # Reviewed architect override permits proceeding with WARNING
    suit_override = SourceSuitabilityAnalyzer.evaluate(
        view,
        sym,
        allow_reviewed_override=True,
        override_justification="Intentional header count cube reviewed by architect",
    )
    assert suit_override.suitable_for_cube_generation is True
    assert suit_override.status == CheckStatus.WARNING


def test_s3d_semicolon_software_components_and_release_detection() -> None:
    """Verify real S3D Atom <id> + semicolon <title> parsing and SAP_BASIS/S4CORE release detection."""
    conn = _make_connector()
    s3d_feed = """<?xml version="1.0" encoding="utf-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>ARBCI1</id>
        <title>10S;SAPK-10S19INARBCI1;0019;ARBCI1 100: Add-On Installation</title>
      </entry>
      <entry>
        <id>ARBCI2</id>
        <title>10S;SAPK-10S19INARBCI2;0019;ARBCI2 100: Add-On Installation</title>
      </entry>
      <entry>
        <id>ARBCIGR</id>
        <title>10S;SAPK-10S19INARBCIGR;0019;ARBCIGR 100; extra detail</title>
      </entry>
      <entry>
        <id>COMP_A</id>
        <title>808;SAPK-80801INCOMPA;0001;Component A</title>
      </entry>
      <entry>
        <id>COMP_B</id>
        <title>808;SAPK-80801INCOMPB;0001;Component B</title>
      </entry>
      <entry>
        <id>SAP_BASIS</id>
        <title>758;n/a;0000;SAP Basis Component</title>
      </entry>
      <entry>
        <id>S4CORE</id>
        <title>108;SAPK-10802INS4CORE;0002;S/4HANA Core</title>
      </entry>
    </feed>
    """
    conn.session_manager.request = MagicMock(return_value=MagicMock(status_code=200, text=s3d_feed, headers={}))
    conn.get_system_information = MagicMock(return_value={"status_code": 200, "data": {"systemID": "S3D"}})

    rel = conn.detect_sap_release()
    comps_by_name = {c["name"]: c for c in rel["raw_components"]}

    # Distinct components sharing releases 10S and 808 are NEVER collapsed into release-named rows
    assert "10S" not in comps_by_name
    assert "808" not in comps_by_name
    assert set(["ARBCI1", "ARBCI2", "ARBCIGR", "COMP_A", "COMP_B", "SAP_BASIS", "S4CORE"]).issubset(
        comps_by_name.keys()
    )
    assert comps_by_name["ARBCI1"]["release"] == "10S"
    assert comps_by_name["ARBCIGR"]["description"] == "ARBCIGR 100; extra detail"
    assert rel["raw_entry_count"] == 7
    assert rel["canonical_component_count"] == 7
    assert rel["duplicate_component_count"] == 0
    assert rel["conflict_count"] == 0

    assert rel["sap_basis_release"] == "758"
    assert rel["sap_basis_support_package"] == "0000"
    assert rel["s4core_version"] == "108"
    assert rel["s4core_support_package"] == "0002"
    assert rel["abap_platform_release"] == "ABAP Platform 2023"
    assert rel["sap_release"] == "S4CORE 108"
    assert rel["release_verification_status"] == "SAP_VERIFIED"
    assert any("SAP_BASIS=758" in ev for ev in rel["release_evidence"])
    assert any("S4CORE=108" in ev for ev in rel["release_evidence"])


def test_detect_sap_release_remains_unknown_without_basis_or_s4core() -> None:
    conn = _make_connector()
    partial_feed = """<?xml version="1.0" encoding="utf-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>ARBCI1</id>
        <title>10S;SAPK-10S19INARBCI1;0019;ARBCI1 100: Add-On Installation</title>
      </entry>
    </feed>
    """
    conn.session_manager.request = MagicMock(return_value=MagicMock(status_code=200, text=partial_feed, headers={}))
    conn.get_system_information = MagicMock(return_value={"status_code": 200, "data": {"systemID": "S3D"}})

    rel = conn.detect_sap_release()
    assert rel["sap_release"] == "UNKNOWN"
    assert rel["release_verification_status"] == "UNKNOWN"
    assert rel["detected_automatically"] is False
    assert rel["canonical_component_count"] == 1


def test_ddic_stob_dof_existence_vs_verified_type_provenance() -> None:
    """Verify SAP STOB/DOF elementinfo marks field existence without faking verified ABAP types."""
    conn = _make_connector()
    stob_xml = """<?xml version="1.0" encoding="utf-8"?>
    <elementInfo name="I_SALESDOCUMENT">
      <children>
        <elementInfo name="SalesOrganization" type="STOB/DOF"/>
        <elementInfo name="NetAmount" type="STOB/DOF"/>
      </children>
    </elementInfo>
    """
    vbak_table_xml = """<?xml version="1.0" encoding="utf-8"?>
    <table name="VBAK">
      <field name="VKORG" dataType="CHAR" dataElement="VKORG" domain="VKORG" length="4"/>
      <field name="NETWR" dataType="CURR" dataElement="NETWR_AK" domain="WERT7" length="15" precision="15" decimals="2"/>
    </table>
    """

    def mock_ef(name: str):
        if name == "I_SALESDOCUMENT":
            return conn.client._parse_elementinfo_xml(ET.fromstring(stob_xml)), None
        if name == "VBAK":
            return conn.client._parse_elementinfo_xml(ET.fromstring(vbak_table_xml), endpoint="/sap/bc/adt/ddic/tables/vbak"), None
        return {}, None

    conn.get_ddic_field_types = MagicMock(side_effect=mock_ef)
    conn.client.get_ddic_table_or_structure = MagicMock(return_value={})
    conn.get_ddl_source = MagicMock(side_effect=RuntimeError("transparent table"))

    ddl = """
    @VDM.viewType: #BASIC
    define view entity I_SalesDocument
      as select from vbak
    {
      vkorg as SalesOrganization,
      @Semantics.currencyCode: true
      waerk as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      netwr as NetAmount
    }
    """
    view = DDLParser.parse(ddl, cds_name_hint="I_SALESDOCUMENT")
    rep = BoundedDDICResolver(conn, max_depth=2, max_requests=10).resolve_view_fields(view)
    sym = FieldClassifier.build_symbol_table(view)

    # STOB/DOF must NEVER appear as abap_data_type!
    assert "STOB/DOF" not in sym.entries["SalesOrganization"].data_type
    # Traversal resolved VBAK real DDIC properties
    assert rep["sap_verified_field_existence"] == 2
    assert rep["resolved_sap_verified"] == 2
    assert rep["resolved_data_elements"] == 2
    assert rep["resolved_domains"] == 2
    assert sym.entries["SalesOrganization"].data_type == "CHAR"
    assert sym.entries["SalesOrganization"].ddic_data_element == "VKORG"
    assert sym.entries["NetAmount"].data_type == "CURR"
    assert sym.entries["NetAmount"].decimals == 2


def test_domain_aware_and_dependency_aware_candidate_discovery_for_sales_vs_procurement() -> None:
    from app.analysis.source_suitability import CandidateBasicViewFinder

    conn = _make_connector()
    ddl_map = {
        "I_PURCHASEORDERITEM": (
            "VDM_MM_PUR_PO",
            """
            @VDM.viewType: #BASIC
            define view entity I_PurchaseOrderItem as select from ekpo {
              key ebeln as PurchaseOrder, key ebelp as PurchaseOrderItem,
              matnr as Material, werks as Plant,
              @Semantics.currencyCode: true waers as DocumentCurrency,
              @Semantics.amount.currencyCode: 'DocumentCurrency' netwr as NetAmount,
              @Semantics.unitOfMeasure: true meins as PurchaseOrderQuantityUnit,
              @Semantics.quantity.unitOfMeasure: 'PurchaseOrderQuantityUnit' menge as OrderQuantity
            }""",
        ),
        "I_BILLINGDOCUMENTITEM": (
            "VDM_SD_BIL_BD",
            """
            @VDM.viewType: #BASIC
            @Analytics.dataCategory: #DIMENSION
            define view entity I_BillingDocumentItem as select from I_BillingDocumentItemBasic {
              key vbeln as BillingDocument, key posnr as BillingDocumentItem,
              vkorg as SalesOrganization, bukrs as CompanyCode, kunag as Customer,
              @Semantics.currencyCode: true waerk as TransactionCurrency,
              @Semantics.amount.currencyCode: 'TransactionCurrency' netwr as NetAmount
            }""",
        ),
        "I_BILLINGDOCUMENTITEMBASIC": (
            "VDM_SD_BIL_BD",
            """
            @VDM.viewType: #BASIC
            define view entity I_BillingDocumentItemBasic as select from vbrp {
              key vbeln as BillingDocument, key posnr as BillingDocumentItem,
              vkorg as SalesOrganization, bukrs as CompanyCode, kunag as Customer, matnr as Material, fkdat as BillingDate,
              @Semantics.currencyCode: true waerk as TransactionCurrency,
              @Semantics.amount.currencyCode: 'TransactionCurrency' netwr as NetAmount,
              @Semantics.unitOfMeasure: true vrkme as BillingQuantityUnit,
              @Semantics.quantity.unitOfMeasure: 'BillingQuantityUnit' fkimg as BillingQuantity
            }""",
        ),
    }

    conn.search_cds = MagicMock(
        side_effect=lambda pat, max_results=4: [{"name": pat, "uri": f"/sap/bc/adt/ddic/ddl/sources/{pat.lower()}"}]
        if pat in ddl_map
        else []
    )
    conn.get_cds_metadata = MagicMock(
        side_effect=lambda name, object_uri=None: {
            "ddls_name": name,
            "package": ddl_map[name][0],
            "activation_status": "ACTIVE",
            "source_uri": f"/sap/bc/adt/ddic/ddl/sources/{name.lower()}/source/main",
        }
    )
    conn.get_ddl_source = MagicMock(side_effect=lambda name, source_uri=None: {"source": ddl_map[name][1]})

    # Scenario A: Sales -> inspects I_BILLINGDOCUMENTITEM -> traverses to I_BILLINGDOCUMENTITEMBASIC; rejects Procurement
    sales_cands = CandidateBasicViewFinder.find_candidates(
        conn,
        query_patterns=["I_PURCHASEORDERITEM", "I_BILLINGDOCUMENTITEM"],
        target_domain="Sales",
        required_terms=["SalesOrganization", "CompanyCode", "Customer", "Material", "BillingDate", "NetAmount", "BillingQuantity"],
        limit=6,
    )
    assert sales_cands[0]["ddls_name"] == "I_BILLINGDOCUMENTITEMBASIC"
    assert sales_cands[0]["suitable"] is True
    po_entry = next(c for c in sales_cands if c["ddls_name"] == "I_PURCHASEORDERITEM")
    assert po_entry["domain_compatibility"] == "DOMAIN_MISMATCH"
    assert po_entry["suitable"] is False

    # Scenario B: Procurement -> selects I_PURCHASEORDERITEM cleanly and rejects Billing/Sales
    proc_cands = CandidateBasicViewFinder.find_candidates(
        conn,
        query_patterns=["I_PURCHASEORDERITEM", "I_BILLINGDOCUMENTITEMBASIC"],
        target_domain="Procurement",
        required_terms=["Material", "Plant", "NetAmount", "OrderQuantity"],
        limit=6,
    )
    assert proc_cands[0]["ddls_name"] == "I_PURCHASEORDERITEM"
    assert proc_cands[0]["domain_compatibility"] == "COMPATIBLE"
    assert proc_cands[0]["suitable"] is True


def test_repository_object_type_routing_table_source_and_reconciled_counters() -> None:
    """Verify VBAK (TABL/DT) never triggers CDS DDL 404 lookup and DDIC counters reconcile exactly."""
    conn = _make_connector()
    conn.client.search_repository = MagicMock(
        return_value=[{"name": "VBAK", "type": "TABL/DT", "uri": "/sap/bc/adt/ddic/tables/vbak", "package": "VA"}]
    )
    repo_obj = conn.resolve_repository_object("VBAK")
    assert repo_obj["category"] == "TRANSPARENT_TABLE"

    # ABAP Dictionary table source parser extracts keys + data elements + inline abap types
    table_src = """
    @EndUserText.label : 'Sales Document Header'
    define table vbak {
      key vbeln : vbeln_va not null;
      vkorg     : vkorg;
      netwr     : abap.curr(15,2);
    }
    """
    parsed_tbl = conn.client._parse_abap_table_source(table_src, endpoint="/sap/bc/adt/ddic/tables/vbak/source/main")
    assert parsed_tbl["vbeln"]["ddic_data_element"] == "VBELN_VA"
    assert parsed_tbl["vkorg"]["ddic_data_element"] == "VKORG"
    assert parsed_tbl["netwr"]["abap_data_type"] == "CURR"
    assert parsed_tbl["netwr"]["length"] == 15
    assert parsed_tbl["netwr"]["decimal_places"] == 2

    # When VBAK is resolved via repo classification as TRANSPARENT_TABLE, get_ddl_source is NEVER called!
    conn.get_ddic_field_types = MagicMock(side_effect=lambda name: (parsed_tbl, None) if name == "VBAK" else ({}, None))
    conn.client.get_ddic_table_or_structure = MagicMock(return_value={})
    conn.client.get_ddic_data_element = MagicMock(return_value={})
    conn.get_ddl_source = MagicMock(side_effect=AssertionError("Must NOT call get_ddl_source on TRANSPARENT_TABLE VBAK!"))

    ddl = """
    @VDM.viewType: #BASIC
    define view entity I_SalesDocTableTest
      as select from vbak
    {
      key vbeln as vbeln,
      vkorg as vkorg,
      @Semantics.currencyCode: true
      waerk as TransactionCurrency,
      netwr as netwr,
      cast( netwr as abap.decfloat34 ) as CastAmount
    }
    """
    view = DDLParser.parse(ddl, cds_name_hint="I_SALESDOCTABLETEST")
    rep = BoundedDDICResolver(conn, max_depth=2, max_requests=10).resolve_view_fields(view)
    sym = FieldClassifier.build_symbol_table(view)
    reconciled = BoundedDDICResolver.compute_reconciled_counts(view, symbol_table=sym)

    assert rep["repository_object_types"].get("VBAK") == "TRANSPARENT_TABLE"
    assert conn.get_ddl_source.call_count == 0
    assert reconciled["reconciled_type_sum"] == reconciled["total_fields"] == 5
    assert reconciled["field_existence_sap_verified"] >= 3
    assert reconciled["ddic_data_element_verified"] >= 2


def test_private_p_prefix_cds_flagged_as_private_internal_review_not_clean_pass() -> None:
    p_ddl = """
    @VDM.viewType: #BASIC
    @VDM.private: true
    define view entity P_BillingDocumentItemBasic as select from vbrp {
      key vbeln as BillingDocument,
      @Semantics.currencyCode: true waerk as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency' netwr as NetAmount
    }
    """
    meta = DDLParser.parse(p_ddl, cds_name_hint="P_BILLINGDOCUMENTITEMBASIC")
    meta.package = "VF_XPRA"
    sym = FieldClassifier.build_symbol_table(meta)
    suit = SourceSuitabilityAnalyzer.evaluate(meta, sym, target_domain="Sales")
    assert suit.reuse_classification == "PRIVATE_INTERNAL_REVIEW"
    assert suit.status == CheckStatus.WARNING
    assert suit.overall_recommendation == "REVIEW_REQUIRED_PRIVATE_SOURCE"
    assert any("private/internal" in w for w in suit.warnings)
