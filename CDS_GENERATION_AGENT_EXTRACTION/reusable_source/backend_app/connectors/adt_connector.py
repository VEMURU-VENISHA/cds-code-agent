"""High-level SAP S3D ADT Connector orchestrating read and guarded write operations."""

import hashlib
import logging
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Optional

from app.config.settings import Settings
from app.connectors.adt_client import ADTClientError, SAPADTClient
from app.connectors.adt_session import ADTSessionError, ADTSessionManager
from app.connectors.endpoint_registry import ADTEndpointRegistry
from app.models.activation import SAPDiagnostic
from app.models.common import CheckStatus

logger = logging.getLogger("cds_cube_agent.adt_connector")


class SAPWriteBlockedError(Exception):
    """Raised when a write operation is attempted while read-only or unapproved."""


class SAPADTConnector:
    """High-level S3D ADT connector implementing full read, check, create, and activation flows."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.registry = ADTEndpointRegistry()
        self.session_manager = ADTSessionManager(settings)
        self.client = SAPADTClient(self.session_manager, self.registry)
        self._last_verified: Optional[datetime] = None
        self._dtel_cache: dict[str, dict[str, Any]] = {}

    def _guard_write(self, operation: str, explicit_approval: bool) -> None:
        if self.settings.sap_live_read_only:
            raise SAPWriteBlockedError(
                f"Operation '{operation}' blocked: SAP_LIVE_READ_ONLY=true."
            )
        if not explicit_approval:
            raise SAPWriteBlockedError(
                f"Operation '{operation}' blocked: explicit user approval token required."
            )
        if self.settings.sap_system_id.upper() != "S3D":
            raise SAPWriteBlockedError(
                f"Operation '{operation}' blocked: expected target system S3D, got {self.settings.sap_system_id}."
            )

    def detect_sap_release(self) -> dict[str, Any]:
        """Attempt read-only detection of SAP_BASIS, S4CORE, SAP_ABA, UI components, and product version in S3D."""
        manual_rel = self.settings.sap_release.strip()
        info: dict[str, Any] = {
            "system_id": self.settings.sap_system_id,
            "sap_basis_release": "UNKNOWN",
            "sap_basis_support_package": "UNKNOWN",
            "sap_basis_support_package_id": "UNKNOWN",
            "s4core_version": "UNKNOWN",
            "s4core_support_package": "UNKNOWN",
            "s4core_support_package_id": "UNKNOWN",
            "sap_aba_version": "UNKNOWN",
            "ui_components": [],
            "abap_platform_release": "UNKNOWN",
            "product_versions": [],
            "sap_release": manual_rel or "UNKNOWN",
            "release_verification_status": "MANUALLY_CONFIGURED" if manual_rel else "UNKNOWN",
            "release_evidence": [],
            "raw_entry_count": 0,
            "canonical_component_count": 0,
            "duplicate_component_count": 0,
            "conflict_count": 0,
            "unrecognized_entries": [],
            "raw_components": [],
            "detected_automatically": False,
            "release_errors": [],
            "manual_instructions": (
                "If automatic release detection returns UNKNOWN, open SAP GUI -> System -> Status "
                "-> SAP System data (Product version / Installed Software Component Versions) to read "
                "SAP_BASIS, S4CORE, and Support Package levels, and set SAP_RELEASE in .env."
            ),
        }

        try:
            sys_res = self.get_system_information()
            data = sys_res.get("data", {})
            if isinstance(data, dict):
                sid = data.get("systemID") or data.get("systemId") or data.get("sysid")
                if sid:
                    info["system_id"] = sid
                rel = (
                    data.get("sapRelease")
                    or data.get("release")
                    or data.get("abapRelease")
                    or data.get("kernelRelease")
                )
                if rel:
                    info["abap_platform_release"] = str(rel)
                    info["sap_release"] = str(rel)
                    info["release_verification_status"] = "SAP_VERIFIED"
                    info["release_evidence"].append(f"systeminformation: release={rel}")
                    info["detected_automatically"] = True
        except Exception as exc:
            info["release_errors"].append(f"systeminformation: {exc}")

        try:
            comp_res = self.client.get_software_components()
            comps = comp_res.get("components", []) if isinstance(comp_res, dict) else comp_res
            info["raw_components"] = comps
            info["canonical_component_count"] = len(comps)
            if isinstance(comp_res, dict):
                info["raw_entry_count"] = comp_res.get("raw_entry_count", len(comps))
                info["duplicate_component_count"] = comp_res.get("duplicate_count", 0)
                info["conflict_count"] = comp_res.get("conflict_count", 0)
                info["unrecognized_entries"] = comp_res.get("unrecognized_entries", [])
                if comp_res.get("product_versions"):
                    info["product_versions"] = comp_res["product_versions"]
                if comp_res.get("conflicts"):
                    info["component_conflicts"] = comp_res["conflicts"]
                    info["release_verification_status"] = "CONFLICTING"
                if comp_res.get("raw_evidence"):
                    info["raw_evidence"] = comp_res["raw_evidence"]

            for comp in comps:
                cname = str(comp.get("name", "")).upper()
                crel = str(comp.get("release", "")).strip()
                csp_lvl = str(comp.get("sp_level", "")).strip()
                csp_id = str(comp.get("sp_id", "")).strip()

                if cname == "SAP_BASIS" and crel:
                    info["sap_basis_release"] = crel
                    info["sap_basis_support_package"] = csp_lvl or "UNKNOWN"
                    info["sap_basis_support_package_id"] = csp_id or "UNKNOWN"
                    info["detected_automatically"] = True
                    info["release_evidence"].append(
                        f"SAP_BASIS={crel} (sp_id={csp_id or 'n/a'}, sp_level={csp_lvl or 'n/a'})"
                    )
                    if info["sap_release"] == "UNKNOWN":
                        info["sap_release"] = f"SAP_BASIS {crel}"
                        if info["release_verification_status"] != "CONFLICTING":
                            info["release_verification_status"] = "SAP_VERIFIED"
                    # Reliable SAP_BASIS -> ABAP Platform release mapping evidence (documented)
                    basis_to_abap = {"757": "ABAP Platform 2022", "758": "ABAP Platform 2023"}
                    if crel in basis_to_abap and info["abap_platform_release"] == "UNKNOWN":
                        info["abap_platform_release"] = basis_to_abap[crel]
                        if info["release_verification_status"] == "UNKNOWN":
                            info["release_verification_status"] = "DERIVED_FROM_VERIFIED_COMPONENT"
                elif cname == "S4CORE" and crel:
                    info["s4core_version"] = crel
                    info["s4core_support_package"] = csp_lvl or "UNKNOWN"
                    info["s4core_support_package_id"] = csp_id or "UNKNOWN"
                    info["detected_automatically"] = True
                    info["sap_release"] = f"S4CORE {crel}"
                    if info["release_verification_status"] != "CONFLICTING":
                        info["release_verification_status"] = "SAP_VERIFIED"
                    info["release_evidence"].append(
                        f"S4CORE={crel} (sp_id={csp_id or 'n/a'}, sp_level={csp_lvl or 'n/a'})"
                    )
                elif cname == "SAP_ABA" and crel:
                    info["sap_aba_version"] = crel
                elif cname.startswith("SAP_UI") or cname.startswith("UI"):
                    if len(info["ui_components"]) < 10:
                        info["ui_components"].append({"name": cname, "release": crel, "sp_level": csp_lvl})
        except Exception as exc:
            info["release_errors"].append(f"software_components: {exc}")

        return info

    def test_connection(self) -> dict[str, Any]:
        """Verify S3D connectivity via CSRF fetch, /sap/bc/adt/discovery, system info, and key ADT services."""
        missing = self.settings.missing_sap_connection_fields()
        if missing:
            return {
                "connected": False,
                "status": CheckStatus.BLOCKED.value,
                "connection_category": "CONFIG_INCOMPLETE",
                "system_id": self.settings.sap_system_id,
                "client": self.settings.sap_client or None,
                "application_server": self.settings.sap_application_server,
                "hostname": self.settings.sap_hostname,
                "base_url": self.settings.sap_base_url or None,
                "read_only": self.settings.sap_live_read_only,
                "verify_ssl": self.settings.sap_verify_ssl,
                "sap_release": self.settings.sap_release or "UNKNOWN",
                "last_verified": None,
                "message": f"Missing required S3D connection settings: {', '.join(missing)}",
                "candidate_ports": self.settings.candidate_ports_for_instance(),
                "discovered_services_count": 0,
                "adt_services_available": {},
            }

        try:
            csrf = self.session_manager.fetch_csrf_token()
            discovery = self.client.get_discovery()
            collections = discovery.get("collections", [])
            hrefs = " ".join(c.get("href", "").lower() for c in collections)
            adt_services_available = {
                "ddls_sources": "/sap/bc/adt/ddic/ddl/sources" in hrefs,
                "repository_search": "/sap/bc/adt/repository/informationsystem/search" in hrefs,
                "ddic_elementinfo": "/sap/bc/adt/ddic/elementinfo" in hrefs,
                "ddic_tables": "/sap/bc/adt/ddic/tables" in hrefs,
                "ddic_structures": "/sap/bc/adt/ddic/structures" in hrefs,
                "ddic_dataelements": "/sap/bc/adt/ddic/dataelements" in hrefs,
                "ddic_domains": "/sap/bc/adt/ddic/domains" in hrefs,
                "checkruns": "/sap/bc/adt/checkruns" in hrefs,
                "activation": "/sap/bc/adt/activation" in hrefs,
                "transportrequests": "/sap/bc/adt/cts/transportrequests" in hrefs,
                "datapreview": "/sap/bc/adt/datapreview" in hrefs,
            }

            release_info = self.detect_sap_release()
            reported_sid = release_info.get("system_id")
            if reported_sid and reported_sid.upper() != self.settings.sap_system_id.upper():
                return {
                    "connected": False,
                    "status": CheckStatus.FAIL.value,
                    "connection_category": "SYSTEM_MISMATCH",
                    "system_id": self.settings.sap_system_id,
                    "reported_system_id": reported_sid,
                    "client": self.settings.sap_client,
                    "application_server": self.settings.sap_application_server,
                    "hostname": self.settings.sap_hostname,
                    "base_url": self.settings.sap_base_url,
                    "read_only": self.settings.sap_live_read_only,
                    "verify_ssl": self.settings.sap_verify_ssl,
                    "sap_release": release_info.get("sap_release", "UNKNOWN"),
                    "release_details": release_info,
                    "last_verified": None,
                    "message": f"Connected system '{reported_sid}' does not match expected '{self.settings.sap_system_id}'.",
                    "discovered_services_count": len(collections),
                    "adt_services_available": adt_services_available,
                }

            self._last_verified = datetime.now(timezone.utc)
            return {
                "connected": True,
                "status": CheckStatus.PASS.value,
                "connection_category": "CONNECTED",
                "system_id": reported_sid or self.settings.sap_system_id,
                "client": self.settings.sap_client,
                "application_server": self.settings.sap_application_server,
                "hostname": self.settings.sap_hostname,
                "base_url": self.settings.sap_base_url,
                "read_only": self.settings.sap_live_read_only,
                "verify_ssl": self.settings.sap_verify_ssl,
                "sap_release": release_info.get("sap_release", "UNKNOWN"),
                "release_details": release_info,
                "last_verified": self._last_verified.isoformat(),
                "csrf_obtained": bool(csrf),
                "discovered_services_count": len(collections),
                "adt_services_available": adt_services_available,
                "message": "Connected to S3D ADT via HTTPS and validated discovery service document.",
            }
        except ADTSessionError as exc:
            logger.warning("S3D connection verification failed (%s): %s", exc.category, exc)
            return {
                "connected": False,
                "status": CheckStatus.FAIL.value,
                "connection_category": exc.category,
                "system_id": self.settings.sap_system_id,
                "client": self.settings.sap_client or None,
                "application_server": self.settings.sap_application_server,
                "hostname": self.settings.sap_hostname,
                "base_url": self.settings.sap_base_url or None,
                "read_only": self.settings.sap_live_read_only,
                "verify_ssl": self.settings.sap_verify_ssl,
                "sap_release": self.settings.sap_release or "UNKNOWN",
                "last_verified": None,
                "message": str(exc),
                "discovered_services_count": 0,
                "adt_services_available": {},
            }
        except (ADTClientError, Exception) as exc:
            logger.warning("S3D discovery verification failed: %s", exc)
            return {
                "connected": False,
                "status": CheckStatus.FAIL.value,
                "connection_category": "ADT_DISCOVERY_FAILURE",
                "system_id": self.settings.sap_system_id,
                "client": self.settings.sap_client or None,
                "application_server": self.settings.sap_application_server,
                "hostname": self.settings.sap_hostname,
                "base_url": self.settings.sap_base_url or None,
                "read_only": self.settings.sap_live_read_only,
                "verify_ssl": self.settings.sap_verify_ssl,
                "sap_release": self.settings.sap_release or "UNKNOWN",
                "last_verified": None,
                "message": str(exc),
                "discovered_services_count": 0,
                "adt_services_available": {},
            }

    def discover_services(self) -> dict[str, Any]:
        return self.client.get_discovery()

    def get_system_information(self) -> dict[str, Any]:
        return self.client.get_system_information()

    def search_cds(self, query: str, max_results: int = 25) -> list[dict[str, str]]:
        return self.client.search_repository(query=query, object_type="DDLS/DF", max_results=max_results)

    def resolve_repository_object(self, object_name: str) -> dict[str, str]:
        """Classify a SAP repository object strictly using ADT repository search metadata (never by name alone)."""
        target = object_name.strip().upper()
        type_to_category = {
            "DDLS/DF": "CDS_DDL_SOURCE",
            "STOB/DO": "CDS_ENTITY",
            "TABL/DT": "TRANSPARENT_TABLE",
            "TABL/DS": "DDIC_STRUCTURE",
            "STRU/DS": "DDIC_STRUCTURE",
            "VIEW/DV": "DDIC_VIEW",
            "DDLS/TF": "TABLE_FUNCTION",
            "STOB/TF": "TABLE_FUNCTION",
            "DTEL/DE": "DATA_ELEMENT",
            "DOMA/DO": "DOMAIN",
        }
        try:
            hits = self.client.search_repository(query=target, object_type="", max_results=25)
            exact = next((h for h in hits if h.get("name", "").upper() == target), None)
            if exact:
                adt_type = exact.get("type", "").upper()
                return {
                    "name": exact["name"].upper(),
                    "adt_type": adt_type or "UNKNOWN",
                    "category": type_to_category.get(adt_type, "UNKNOWN"),
                    "uri": exact.get("uri", ""),
                    "package": exact.get("package", "UNKNOWN"),
                    "matched_via": "EXACT_REPOSITORY_SEARCH",
                }
        except Exception:
            pass
        return {
            "name": target,
            "adt_type": "UNKNOWN",
            "category": "UNKNOWN",
            "uri": "",
            "package": "UNKNOWN",
            "matched_via": "UNRESOLVED",
        }

    def resolve_ddls_object(self, cds_name: str) -> dict[str, str]:
        """Search exact CDS name via ADT repository and distinguish DDL source name from entity name."""
        target = cds_name.strip().upper()
        hits = self.search_cds(target, max_results=25)
        exact = next((h for h in hits if h.get("name", "").upper() == target), None)
        if exact:
            return {
                "requested_name": target,
                "ddls_name": exact["name"].upper(),
                "uri": exact.get("uri") or f"/sap/bc/adt/ddic/ddl/sources/{exact['name'].lower()}",
                "package": exact.get("package", "UNKNOWN"),
                "matched_via": "EXACT_REPOSITORY_SEARCH",
            }
        # Fallback: direct DDLS path probe when entity name matches DDLS name or search omits it
        return {
            "requested_name": target,
            "ddls_name": target,
            "uri": f"/sap/bc/adt/ddic/ddl/sources/{target.lower()}",
            "package": "UNKNOWN",
            "matched_via": "DIRECT_URI_FALLBACK",
        }

    def get_ddl_source(self, cds_name: str, source_uri: Optional[str] = None) -> dict[str, Any]:
        res = self.client.get_ddls_source_main(cds_name, source_uri=source_uri)
        src = res["source"]
        res["source_hash"] = hashlib.sha256(src.encode("utf-8")).hexdigest()
        return res

    def get_cds_metadata(self, cds_name: str, object_uri: Optional[str] = None) -> dict[str, Any]:
        obj_meta = self.client.get_ddls_object_xml(cds_name, object_uri=object_uri)
        root: ET.Element = obj_meta["xml_root"]
        package_name = "UNKNOWN"
        activation_status = "UNKNOWN"
        ddls_name = cds_name.strip().upper()
        for elem in root.iter():
            for attr_k, attr_v in elem.attrib.items():
                if attr_k.endswith("version"):
                    activation_status = attr_v.upper()
                elif attr_k.endswith("name") and elem.tag.endswith("ddlSource"):
                    ddls_name = attr_v.upper()
            if elem.tag.endswith("packageRef"):
                package_name = elem.attrib.get(
                    "{http://www.sap.com/adt/core}name", elem.attrib.get("name", "UNKNOWN")
                )
        return {
            "ddls_name": ddls_name,
            "package": package_name,
            "activation_status": activation_status,
            "etag": obj_meta.get("etag"),
            "uri": obj_meta.get("uri"),
            "source_uri": obj_meta.get("source_uri"),
        }

    def get_ddic_field_types(self, entity_name: str) -> tuple[dict[str, dict[str, Any]], Optional[str]]:
        """Attempt read-only DDIC elementinfo retrieval; never fabricates types on failure."""
        try:
            fields = self.client.get_ddic_element_info(entity_name)
            return fields, None
        except Exception as exc:
            return {}, f"DDIC elementinfo unavailable for {entity_name}: {exc}"

    def get_cds_dependencies(self, cds_name: str, parsed_sources: list[str]) -> list[dict[str, Any]]:
        """Check existence and activation status for referenced source views/tables on demand."""
        deps: list[dict[str, Any]] = []
        for dep_name in parsed_sources:
            try:
                meta = self.get_cds_metadata(dep_name)
                deps.append({"name": dep_name, "exists": True, **meta})
            except Exception as exc:
                deps.append({"name": dep_name, "exists": False, "error": str(exc)})
        return deps

    def get_package_metadata(self, package_name: str) -> dict[str, Any]:
        return self.client.get_package(package_name)

    def get_transport_requests(self, username: Optional[str] = None) -> list[dict[str, str]]:
        return self.client.get_transport_requests(username=username or self.settings.sap_username)

    def check_object_exists(self, ddls_name: str) -> bool:
        try:
            self.client.get_ddls_object_xml(ddls_name)
            return True
        except ADTClientError as exc:
            if exc.status_code == 404:
                return False
            raise

    def create_ddls_shell(
        self,
        ddls_name: str,
        description: str,
        package_name: str,
        transport_request: Optional[str],
        explicit_approval: bool = False,
    ) -> dict[str, Any]:
        self._guard_write("create_ddls_shell", explicit_approval)
        return self.client.create_ddls_shell(
            ddls_name=ddls_name,
            description=description,
            package_name=package_name,
            transport_request=transport_request,
        )

    def lock_ddls_object(self, ddls_name: str, explicit_approval: bool = False) -> str:
        self._guard_write("lock_ddls_object", explicit_approval)
        return self.client.lock_ddls(ddls_name)

    def get_ddl_source_etag(self, ddls_name: str) -> Optional[str]:
        return self.client.get_ddls_source_etag(ddls_name)

    def upload_ddl_source(
        self,
        ddls_name: str,
        ddl_source: str,
        lock_handle: str,
        etag: Optional[str],
        transport_request: Optional[str],
        explicit_approval: bool = False,
    ) -> dict[str, Any]:
        self._guard_write("upload_ddl_source", explicit_approval)
        return self.client.put_ddls_source(
            ddls_name=ddls_name,
            ddl_source=ddl_source,
            lock_handle=lock_handle,
            etag=etag,
            transport_request=transport_request,
        )

    def run_syntax_check(self, ddls_name: str) -> dict[str, Any]:
        raw_res = self.client.run_checkrun(ddls_name)
        root: ET.Element = raw_res["xml_root"]

        def _attr(el: ET.Element, key: str, default: str = "") -> str:
            if key in el.attrib:
                return el.attrib[key]
            suffix = f"}}{key}"
            for k, v in el.attrib.items():
                if k.endswith(suffix):
                    return v
            return default

        diagnostics: list[SAPDiagnostic] = []
        for elem in root.iter():
            if elem.tag.endswith("checkMessage"):
                sev = _attr(elem, "type", "").upper()
                if not sev:
                    continue
                mapped_sev = {"E": "ERROR", "A": "ERROR", "W": "WARNING", "I": "INFO"}.get(sev, sev)
                short_child = next((c for c in elem if c.tag.endswith("shortText") and c.text), None)
                msg = _attr(elem, "shortText", "") or (short_child.text if short_child is not None else "") or (elem.text or "")
                msg_clean = msg.strip()
                if not msg_clean:
                    continue
                line_val = _attr(elem, "line", "")
                diagnostics.append(
                    SAPDiagnostic(
                        severity=mapped_sev,
                        message=msg_clean,
                        line=int(line_val) if line_val and line_val.isdigit() else None,
                        object_name=ddls_name.upper(),
                    )
                )
        return {
            "status_code": raw_res["status_code"],
            "diagnostics": diagnostics,
            "raw": raw_res["raw"],
        }

    def activate_ddls_object(
        self, ddls_name: str, explicit_approval: bool = False
    ) -> dict[str, Any]:
        self._guard_write("activate_ddls_object", explicit_approval)
        res = self.client.activate_object(ddls_name)
        diagnostics: list[SAPDiagnostic] = []
        raw_text = res.get("raw", "")
        if raw_text.strip():
            try:
                root = ET.fromstring(raw_text)
                for elem in root.iter():
                    if elem.tag.endswith("msg"):
                        sev = elem.attrib.get("type", "E").upper()
                        mapped_sev = {"E": "ERROR", "A": "ERROR", "W": "WARNING", "I": "INFO"}.get(sev, sev)
                        short_el = next((c for c in elem if c.tag.endswith("shortText")), None)
                        msg_text = short_el.text if short_el is not None and short_el.text else (elem.text or "")
                        diagnostics.append(
                            SAPDiagnostic(
                                severity=mapped_sev,
                                message=msg_text.strip(),
                                object_name=ddls_name.upper(),
                            )
                        )
            except ET.ParseError:
                pass
        return {
            "status_code": res["status_code"],
            "diagnostics": diagnostics,
            "raw": raw_text,
        }

    def unlock_ddls_object(self, ddls_name: str, lock_handle: str) -> None:
        self.client.unlock_ddls(ddls_name, lock_handle)

    def verify_active_object(self, ddls_name: str) -> dict[str, Any]:
        meta = self.get_cds_metadata(ddls_name)
        src = self.get_ddl_source(ddls_name, source_uri=meta.get("source_uri"))
        return {
            "ddls_name": meta.get("ddls_name", ddls_name.upper()),
            "activation_status": meta["activation_status"],
            "package": meta["package"],
            "source": src["source"],
            "source_hash": src["source_hash"],
            "uri": meta["uri"],
            "source_uri": meta.get("source_uri"),
        }

    def get_data_preview(self, entity_name: str, row_count: int = 50) -> dict[str, Any]:
        return self.client.post_data_preview(entity_name=entity_name, row_count=row_count)

    @staticmethod
    def _parse_abap_table_source(source_text: str) -> tuple[str, list[dict[str, Any]], list[str]]:
        """Parse ABAP table/structure definition source into (description, fields, includes)."""
        import re

        desc = ""
        m_desc = re.search(r"@EndUserText\.label\s*:\s*'([^']*)'", source_text)
        if m_desc:
            desc = m_desc.group(1)

        m_body = re.search(r"define\s+(?:table|structure)\s+[A-Za-z0-9_]+\s*\{(.*)\}", source_text, re.DOTALL | re.IGNORECASE)
        if not m_body:
            return desc, [], []

        body = re.sub(r"//[^\n]*", "", m_body.group(1))
        body = re.sub(r"/\*.*?\*/", "", body, flags=re.DOTALL)

        fields: list[dict[str, Any]] = []
        includes: list[str] = []
        pos = 0
        for raw_stmt in body.split(";"):
            stmt = raw_stmt.strip()
            if not stmt:
                continue
            # Strip leading @annotations while capturing @Semantics references
            curr_ref = None
            qty_ref = None
            lines = [ln.strip() for ln in stmt.splitlines() if ln.strip()]
            decl_lines: list[str] = []
            for ln in lines:
                if ln.startswith("@"):
                    mc = re.search(r"@Semantics\.amount\.currencyCode\s*:\s*'([^']+)'", ln)
                    if mc:
                        curr_ref = mc.group(1)
                    mq = re.search(r"@Semantics\.quantity\.unitOfMeasure\s*:\s*'([^']+)'", ln)
                    if mq:
                        qty_ref = mq.group(1)
                else:
                    decl_lines.append(ln)
            decl = " ".join(decl_lines).strip()
            if not decl:
                continue

            m_inc = re.match(r"^include\s+([A-Za-z0-9_/]+)", decl, re.IGNORECASE)
            if m_inc:
                includes.append(m_inc.group(1).upper())
                continue

            m_fld = re.match(
                r"^(key\s+)?([A-Za-z0-9_/]+)\s*:\s*([A-Za-z0-9_.()]+(?:\s*\(\s*\d+(?:\s*,\s*\d+)?\s*\))?)",
                decl,
                re.IGNORECASE,
            )
            if not m_fld:
                continue

            pos += 1
            is_key = bool(m_fld.group(1))
            fname = m_fld.group(2).upper()
            raw_type = m_fld.group(3).strip()
            is_builtin = raw_type.lower().startswith("abap.")
            abap_type = raw_type.split(".", 1)[1].split("(")[0].upper() if is_builtin else "UNKNOWN"
            data_element = "UNKNOWN" if is_builtin else raw_type.upper()

            fk_match = re.search(r"with\s+foreign\s+key\s+(?:\[([^\]]+)\]\s+)?([A-Za-z0-9_/]+)", decl, re.IGNORECASE)
            fk_info = {"cardinality": fk_match.group(1) or "", "target_table": fk_match.group(2).upper()} if fk_match else None

            fields.append({
                "name": fname,
                "position": pos,
                "is_key": is_key,
                "abap_data_type": abap_type,
                "data_element": data_element,
                "domain": "UNKNOWN",
                "nullable": "not null" not in decl.lower(),
                "currency_reference": curr_ref,
                "quantity_reference": qty_ref,
                "foreign_key": fk_info,
                "provenance": "SOURCE_PARSED",
            })

        return desc, fields, includes

    def resolve_data_element(self, data_element: str) -> dict[str, Any]:
        """Retrieve and cache read-only DDIC data element technical metadata from SAP ADT."""
        dtel = data_element.strip().upper()
        if not dtel or dtel == "UNKNOWN":
            return {"data_element": "UNKNOWN", "abap_data_type": "UNKNOWN", "domain": "UNKNOWN"}
        if dtel in self._dtel_cache:
            return self._dtel_cache[dtel]

        uri = f"/sap/bc/adt/ddic/dataelements/{dtel.lower()}"
        info: dict[str, Any] = {
            "data_element": dtel,
            "abap_data_type": "UNKNOWN",
            "domain": "UNKNOWN",
            "length": None,
            "decimals": None,
            "provenance": "UNKNOWN",
        }
        try:
            res = self.session_manager.request(
                "GET", uri, headers={"Accept": "application/xml, application/vnd.sap.adt.dataelements.v2+xml, */*"}
            )
            if getattr(res, "status_code", 200) < 400:
                xml_text = getattr(res, "text", "") or ""
                if xml_text.strip().startswith("<"):
                    root = ET.fromstring(xml_text)
                    for elem in root.iter():
                        tag = elem.tag.split("}")[-1].lower()
                        val = (elem.text or elem.attrib.get("name") or "").strip()
                        if tag in ("datatype", "type") and val:
                            info["abap_data_type"] = val.upper()
                        elif tag == "domain" and val:
                            info["domain"] = val.upper()
                        elif tag == "typekind" and val:
                            info["type_kind"] = val.lower()
                        elif tag == "typename" and val:
                            info["type_name"] = val.upper()
                        elif tag in ("length", "datatypelength") and val.isdigit():
                            info["length"] = int(val)
                        elif tag in ("decimals", "datatypedecimals") and val.isdigit():
                            info["decimals"] = int(val)
                        elif tag in ("shortfieldlabel", "mediumfieldlabel", "longfieldlabel", "headingfieldlabel") and val:
                            info.setdefault("labels", {})[tag] = val
                    if info.get("domain", "UNKNOWN") == "UNKNOWN" and info.get("type_name") and info.get("type_kind", "domain") == "domain":
                        info["domain"] = info["type_name"]
                    if info["abap_data_type"] != "UNKNOWN":
                        info["provenance"] = "SAP_VERIFIED"
        except (ADTClientError, ADTSessionError):
            pass

        self._dtel_cache[dtel] = info
        return info

    def get_ddic_table_or_structure(
        self, name: str, _visited: Optional[set[str]] = None, _depth: int = 0
    ) -> dict[str, Any]:
        """Retrieve read-only DDIC table or structure metadata from SAP ADT with bounded include expansion."""
        obj_name = name.strip().upper()
        if not obj_name:
            raise ValueError("DDIC table or structure name must not be empty.")
        visited = set(_visited or set())
        if obj_name in visited or _depth > 4:
            return {
                "table_name": obj_name,
                "object_type": "UNKNOWN",
                "uri": "",
                "status": "SKIPPED_CYCLE_OR_DEPTH",
                "package": "UNKNOWN",
                "description": "",
                "fields": [],
                "includes": [],
                "direct_field_count": 0,
                "provenance": "UNKNOWN",
            }
        visited.add(obj_name)

        uri_candidates = [
            ("TABL/DT", f"/sap/bc/adt/ddic/tables/{obj_name.lower()}"),
            ("TABL/DS", f"/sap/bc/adt/ddic/structures/{obj_name.lower()}"),
        ]
        last_err: Optional[Exception] = None
        for obj_type, uri in uri_candidates:
            try:
                res = self.session_manager.request(
                    "GET",
                    uri,
                    headers={"Accept": "application/xml, application/vnd.sap.adt.ddic.tables.v2+xml, */*"},
                )
                status_code = getattr(res, "status_code", 200)
                if status_code >= 400:
                    raise ADTClientError(
                        f"HTTP {status_code} retrieving {uri}",
                        status_code=status_code,
                    )
                xml_text = getattr(res, "text", "") or ""
                fields: list[dict[str, Any]] = []
                package = "UNKNOWN"
                description = ""
                status = "UNKNOWN"
                source_href: Optional[str] = None
                includes: list[str] = []
                if xml_text.strip().startswith("<"):
                    root = ET.fromstring(xml_text)
                    for elem in root.iter():
                        tag = elem.tag.split("}")[-1].lower()
                        if tag in ("packageref", "package") and elem.attrib.get("name"):
                            package = elem.attrib["name"]
                        elif tag in ("table", "structure", "bluesource"):
                            description = elem.attrib.get("description", description)
                            status = elem.attrib.get("version", status)
                        elif tag == "link" and "relations/source" in (elem.attrib.get("rel") or ""):
                            source_href = elem.attrib.get("href")
                        elif tag in ("field", "component"):
                            fname = elem.attrib.get("name") or elem.attrib.get("fieldName") or ""
                            if fname:
                                fields.append({
                                    "name": fname,
                                    "is_key": elem.attrib.get("key", "").lower() == "true",
                                    "abap_data_type": elem.attrib.get("dataType", "UNKNOWN"),
                                    "data_element": elem.attrib.get("rollName") or elem.attrib.get("dataElement") or "UNKNOWN",
                                    "domain": elem.attrib.get("domain", "UNKNOWN"),
                                    "length": elem.attrib.get("length"),
                                    "decimals": elem.attrib.get("decimals"),
                                    "currency_reference": elem.attrib.get("currencyField"),
                                    "quantity_reference": elem.attrib.get("quantityField"),
                                    "provenance": "SAP_VERIFIED",
                                })
                if not fields and source_href:
                    from urllib.parse import urljoin

                    base_dir = uri.rsplit("/", 1)[0] + "/"
                    source_uri = urljoin(base_dir, source_href)
                    if source_uri.startswith("/sap/bc/adt/"):
                        src_res = self.session_manager.request(
                            "GET", source_uri, headers={"Accept": "text/plain, */*"}
                        )
                        if getattr(src_res, "status_code", 200) < 400:
                            src_text = getattr(src_res, "text", "") or ""
                            parsed_desc, parsed_fields, includes = self._parse_abap_table_source(src_text)
                            if parsed_desc and not description:
                                description = parsed_desc
                            fields = parsed_fields

                direct_count = len(fields)
                seen_names = {f["name"].upper() for f in fields if f.get("name")}
                for inc_name in includes:
                    try:
                        inc_res = self.get_ddic_table_or_structure(
                            inc_name, _visited=visited, _depth=_depth + 1
                        )
                        for inc_f in inc_res.get("fields", []):
                            fname = str(inc_f.get("name", "")).upper()
                            if fname and fname not in seen_names:
                                seen_names.add(fname)
                                merged = dict(inc_f)
                                merged["included_from"] = merged.get("included_from") or inc_name
                                fields.append(merged)
                    except (ADTClientError, ADTSessionError):
                        pass

                return {
                    "table_name": obj_name,
                    "object_type": obj_type,
                    "uri": uri,
                    "status": status,
                    "package": package,
                    "description": description,
                    "fields": fields,
                    "direct_field_count": direct_count,
                    "includes": includes,
                    "source_text": locals().get("src_text", ""),
                    "provenance": "SOURCE_PARSED" if (fields and fields[0].get("provenance") == "SOURCE_PARSED") else ("SAP_VERIFIED" if fields else "UNKNOWN"),
                }
            except (ADTClientError, ADTSessionError) as exc:
                last_err = exc
                continue

        if last_err is not None:
            raise last_err
        raise ADTClientError(f"DDIC object '{obj_name}' could not be retrieved.")
