"""Centralized SAP ADT Endpoint & Media Type Registry."""

from typing import Optional

from pydantic import BaseModel, Field

from app.models.common import VerificationStatus


class ADTEndpointSpec(BaseModel):
    """Complete protocol specification for an SAP ADT operation."""

    operation_name: str
    http_method: str
    endpoint_path: str
    discovery_relation: str = ""
    supported_accept_types: list[str] = Field(default_factory=list)
    request_content_type: Optional[str] = None
    request_body_required: bool = False
    expected_response_type: str = "XML"
    xml_namespace: str = ""
    response_parser: str = ""
    requires_csrf: bool = False
    requires_stateful_session: bool = False
    requires_lock: bool = False
    authorization_requirement: str = "SAP_ADT_READ"
    operation_class: str = "READ_ONLY"  # READ_ONLY | WRITE
    sap_release_compatibility: str = "S/4HANA (ABAP 7.50+)"
    verification_status: VerificationStatus = VerificationStatus.DOCUMENTATION_VERIFIED
    evidence_source: str = "SAP ADT REST specification"
    discovered_in_system: bool = False
    discovered_href: Optional[str] = None


def build_default_endpoint_registry() -> dict[str, ADTEndpointSpec]:
    """Build registry covering all 17 core ADT operations with S3D-verified media types."""
    specs = [
        ADTEndpointSpec(
            operation_name="adt_discovery",
            http_method="GET",
            endpoint_path="/sap/bc/adt/discovery",
            discovery_relation="service",
            supported_accept_types=["application/atomsvc+xml", "application/xml"],
            expected_response_type="ATOMSVC_XML",
            xml_namespace="http://www.w3.org/2007/app",
            response_parser="get_discovery",
            requires_csrf=True,  # Used with X-CSRF-Token: Fetch
            verification_status=VerificationStatus.SAP_VERIFIED,
            evidence_source="Verified live on S3D (676 ADT services discovered)",
        ),
        ADTEndpointSpec(
            operation_name="system_information",
            http_method="GET",
            endpoint_path="/sap/bc/adt/core/http/systeminformation",
            discovery_relation="http://www.sap.com/adt/relations/systeminformation",
            supported_accept_types=[
                "application/vnd.sap.adt.core.http.systeminformation.v1+json",
                "application/json",
                "application/xml",
            ],
            expected_response_type="JSON_OR_XML",
            response_parser="get_system_information",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="software_components",
            http_method="GET",
            endpoint_path="/sap/bc/adt/system/components",
            discovery_relation="http://www.sap.com/adt/relations/system/components",
            supported_accept_types=[
                "application/atom+xml;type=feed",
                "application/atom+xml",
                "application/xml",
            ],
            expected_response_type="ATOM_FEED_XML",
            xml_namespace="http://www.w3.org/2005/Atom",
            response_parser="get_software_components",
            verification_status=VerificationStatus.SAP_VERIFIED,
            evidence_source="S3D HTTP 406 explicitly reported Accepted content types: application/atom+xml;type=feed",
        ),
        ADTEndpointSpec(
            operation_name="repository_search",
            http_method="GET",
            endpoint_path="/sap/bc/adt/repository/informationsystem/search",
            discovery_relation="http://www.sap.com/adt/relations/informationsystem/search",
            supported_accept_types=["application/xml"],
            expected_response_type="ADTCORE_OBJECT_REFERENCES_XML",
            xml_namespace="http://www.sap.com/adt/core",
            response_parser="search_repository",
            verification_status=VerificationStatus.SAP_VERIFIED,
            evidence_source="Verified live on S3D",
        ),
        ADTEndpointSpec(
            operation_name="ddls_metadata",
            http_method="GET",
            endpoint_path="/sap/bc/adt/ddic/ddl/sources/{name}",
            discovery_relation="http://www.sap.com/adt/relations/ddic/ddl/sources",
            supported_accept_types=["application/vnd.sap.adt.ddlSource+xml"],
            expected_response_type="DDLS_METADATA_XML",
            xml_namespace="http://www.sap.com/adt/ddic/ddlsources",
            response_parser="get_ddls_object_xml",
            verification_status=VerificationStatus.SAP_VERIFIED,
            evidence_source="S3D HTTP 406 explicitly reported Accept: application/vnd.sap.adt.ddlSource+xml",
        ),
        ADTEndpointSpec(
            operation_name="ddls_source_code",
            http_method="GET",
            endpoint_path="/sap/bc/adt/ddic/ddl/sources/{name}/source/main",
            discovery_relation="http://www.sap.com/adt/relations/source",
            supported_accept_types=["text/plain"],
            expected_response_type="TEXT_PLAIN_ABAP_DDL",
            response_parser="get_ddls_source_main",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="ddic_metadata",
            http_method="GET",
            endpoint_path="/sap/bc/adt/ddic/elementinfo",
            discovery_relation="http://www.sap.com/adt/relations/ddic/elementinfo",
            supported_accept_types=[
                "application/vnd.sap.adt.elementinfo+xml",
                "application/xml",
            ],
            expected_response_type="ELEMENTINFO_XML",
            response_parser="get_ddic_element_info",
            verification_status=VerificationStatus.PROPOSED,
            evidence_source="Read-only DDIC element metadata probe; verify availability via discovery",
        ),
        ADTEndpointSpec(
            operation_name="ddic_tables",
            http_method="GET",
            endpoint_path="/sap/bc/adt/ddic/tables/{name}",
            discovery_relation="http://www.sap.com/adt/relations/ddic/tables",
            supported_accept_types=[
                "application/vnd.sap.adt.blues.v1+xml",
                "application/vnd.sap.adt.tables.v2+xml",
                "application/xml",
            ],
            expected_response_type="DDIC_TABLE_XML",
            response_parser="get_ddic_table_or_structure",
            verification_status=VerificationStatus.PROPOSED,
            evidence_source="Read-only DDIC table metadata fallback; verify via discovery",
        ),
        ADTEndpointSpec(
            operation_name="ddic_dataelements",
            http_method="GET",
            endpoint_path="/sap/bc/adt/ddic/dataelements/{name}",
            discovery_relation="http://www.sap.com/adt/relations/ddic/dataelements",
            supported_accept_types=[
                "application/vnd.sap.adt.dataelements.v2+xml",
                "application/vnd.sap.adt.dataelements+xml",
                "application/xml",
            ],
            expected_response_type="DDIC_DATA_ELEMENT_XML",
            response_parser="get_ddic_data_element",
            verification_status=VerificationStatus.PROPOSED,
            evidence_source="Read-only DDIC data element metadata; verify via discovery",
        ),
        ADTEndpointSpec(
            operation_name="ddic_domains",
            http_method="GET",
            endpoint_path="/sap/bc/adt/ddic/domains/{name}",
            discovery_relation="http://www.sap.com/adt/relations/ddic/domains",
            supported_accept_types=[
                "application/vnd.sap.adt.domains.v2+xml",
                "application/vnd.sap.adt.domains+xml",
                "application/xml",
            ],
            expected_response_type="DDIC_DOMAIN_XML",
            response_parser="get_ddic_domain",
            verification_status=VerificationStatus.PROPOSED,
            evidence_source="Read-only DDIC domain metadata; verify via discovery",
        ),
        ADTEndpointSpec(
            operation_name="package_validation",
            http_method="GET",
            endpoint_path="/sap/bc/adt/packages/{name}",
            discovery_relation="http://www.sap.com/adt/relations/packages",
            supported_accept_types=[
                "application/vnd.sap.adt.packages.v2+xml",
                "application/vnd.sap.adt.packages+xml",
                "application/xml",
            ],
            expected_response_type="PACKAGE_XML",
            response_parser="get_package",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="cds_dependencies",
            http_method="GET",
            endpoint_path="/sap/bc/adt/ddic/ddl/sources/{name}",
            supported_accept_types=["application/vnd.sap.adt.ddlSource+xml"],
            expected_response_type="DDLS_METADATA_XML",
            response_parser="get_cds_dependencies",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="syntax_checking",
            http_method="POST",
            endpoint_path="/sap/bc/adt/checkruns",
            discovery_relation="http://www.sap.com/adt/relations/checkruns",
            supported_accept_types=["application/vnd.sap.adt.checkmessages+xml", "application/xml"],
            request_content_type="application/vnd.sap.adt.checkobjects+xml",
            request_body_required=True,
            expected_response_type="CHECKMESSAGES_XML",
            xml_namespace="http://www.sap.com/adt/checkrun",
            response_parser="run_checkrun",
            requires_csrf=True,
            operation_class="READ_ONLY",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="transport_requests",
            http_method="GET",
            endpoint_path="/sap/bc/adt/cts/transportrequests",
            discovery_relation="http://www.sap.com/adt/relations/cts/transportrequests",
            supported_accept_types=[
                "application/vnd.sap.adt.cts.transportrequests.v1+xml",
                "application/xml",
            ],
            expected_response_type="CTS_TRANSPORTS_XML",
            xml_namespace="http://www.sap.com/cts/adt/tm",
            response_parser="get_transport_requests",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="object_existence_check",
            http_method="GET",
            endpoint_path="/sap/bc/adt/ddic/ddl/sources/{name}",
            supported_accept_types=["application/vnd.sap.adt.ddlSource+xml"],
            expected_response_type="DDLS_METADATA_XML_OR_404",
            response_parser="check_object_exists",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="object_creation",
            http_method="POST",
            endpoint_path="/sap/bc/adt/ddic/ddl/sources",
            supported_accept_types=["application/vnd.sap.adt.ddlSource+xml", "application/xml"],
            request_content_type="application/vnd.sap.adt.ddlSource+xml",
            request_body_required=True,
            expected_response_type="DDLS_METADATA_XML",
            xml_namespace="http://www.sap.com/adt/ddic/ddlsources",
            response_parser="create_ddls_shell",
            requires_csrf=True,
            authorization_requirement="SAP_DEVELOPER_WRITE",
            operation_class="WRITE",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="object_locking",
            http_method="POST",
            endpoint_path="/sap/bc/adt/ddic/ddl/sources/{name}?_action=LOCK&accessMode=MODIFY",
            supported_accept_types=["application/vnd.sap.as+xml", "application/xml"],
            expected_response_type="AS_LOCK_XML",
            response_parser="lock_ddls",
            requires_csrf=True,
            requires_stateful_session=True,
            authorization_requirement="SAP_DEVELOPER_WRITE",
            operation_class="WRITE",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="source_uploading",
            http_method="PUT",
            endpoint_path="/sap/bc/adt/ddic/ddl/sources/{name}/source/main",
            supported_accept_types=["text/plain"],
            request_content_type="text/plain; charset=utf-8",
            request_body_required=True,
            expected_response_type="EMPTY_OR_ETAG",
            response_parser="put_ddls_source",
            requires_csrf=True,
            requires_stateful_session=True,
            requires_lock=True,
            authorization_requirement="SAP_DEVELOPER_WRITE",
            operation_class="WRITE",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="object_activation",
            http_method="POST",
            endpoint_path="/sap/bc/adt/activation",
            supported_accept_types=["application/xml"],
            request_content_type="application/xml",
            request_body_required=True,
            expected_response_type="ACTIVATION_MESSAGES_XML",
            xml_namespace="http://www.sap.com/adt/core",
            response_parser="activate_object",
            requires_csrf=True,
            authorization_requirement="SAP_DEVELOPER_WRITE",
            operation_class="WRITE",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="object_unlocking",
            http_method="POST",
            endpoint_path="/sap/bc/adt/ddic/ddl/sources/{name}?_action=UNLOCK",
            supported_accept_types=["application/xml", "text/plain"],
            expected_response_type="EMPTY",
            response_parser="unlock_ddls",
            requires_csrf=True,
            requires_stateful_session=True,
            requires_lock=True,
            authorization_requirement="SAP_DEVELOPER_WRITE",
            operation_class="WRITE",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="active_source_verification",
            http_method="GET",
            endpoint_path="/sap/bc/adt/ddic/ddl/sources/{name}",
            supported_accept_types=["application/vnd.sap.adt.ddlSource+xml", "text/plain"],
            expected_response_type="DDLS_METADATA_AND_SOURCE",
            response_parser="verify_active_object",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
        ADTEndpointSpec(
            operation_name="data_preview",
            http_method="POST",
            endpoint_path="/sap/bc/adt/datapreview/ddic",
            supported_accept_types=["application/json", "application/xml"],
            request_content_type="text/plain; charset=utf-8",
            request_body_required=True,
            expected_response_type="JSON_OR_XML",
            response_parser="post_data_preview",
            requires_csrf=True,
            authorization_requirement="SAP_DATAPREVIEW",
            operation_class="READ_ONLY",
            verification_status=VerificationStatus.DOCUMENTATION_VERIFIED,
        ),
    ]
    return {s.operation_name: s for s in specs}


class ADTEndpointRegistry:
    """Runtime registry reconciling static specs with live /sap/bc/adt/discovery entries."""

    def __init__(self) -> None:
        self.endpoints: dict[str, ADTEndpointSpec] = build_default_endpoint_registry()

    def get(self, operation_name: str) -> ADTEndpointSpec:
        return self.endpoints[operation_name]

    def update_from_discovery(self, collections: list[dict[str, object]]) -> None:
        """Update discovered_in_system, discovered_href, and accept types from live discovery."""
        for col in collections:
            href = str(col.get("href", "") or "")
            href_low = href.lower()
            accepts = [str(a) for a in (col.get("accepts") or []) if a]
            for spec in self.endpoints.values():
                base_path = spec.endpoint_path.split("?")[0].split("/{")[0].lower()
                if base_path and base_path in href_low:
                    spec.discovered_in_system = True
                    spec.discovered_href = href
                    # Only append accepted types if discovery returns concrete types (not '*/*')
                    for acc in accepts:
                        if acc not in spec.supported_accept_types and acc != "*/*":
                            spec.supported_accept_types.append(acc)

    def summary(self) -> list[dict[str, object]]:
        return [
            {
                "operation_name": s.operation_name,
                "http_method": s.http_method,
                "endpoint_path": s.endpoint_path,
                "supported_accept_types": s.supported_accept_types,
                "request_content_type": s.request_content_type,
                "operation_class": s.operation_class,
                "verification_status": s.verification_status.value,
                "discovered_in_system": s.discovered_in_system,
            }
            for s in self.endpoints.values()
        ]
