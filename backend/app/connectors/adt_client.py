"""Low-level SAP ADT REST/XML protocol client for S3D using ADTEndpointRegistry."""

import re
import xml.etree.ElementTree as ET
from typing import Any, Optional
from urllib.parse import quote

import requests

from app.connectors.adt_session import (
    ADTSessionError,
    ADTSessionManager,
    extract_safe_sap_http_diagnostics,
)
from app.connectors.endpoint_registry import ADTEndpointRegistry


class ADTClientError(Exception):
    """Raised when an ADT endpoint returns an error or invalid payload."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        raw: str = "",
        accepted_types: Optional[list[str]] = None,
        diagnostics: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.raw = raw
        self.accepted_types = accepted_types or []
        self.diagnostics = diagnostics or {}


class SAPADTClient:
    """Low-level HTTP/XML client for SAP ABAP Development Tools (ADT) REST resources."""

    DISCOVERY_PATH = "/sap/bc/adt/discovery"
    SEARCH_PATH = "/sap/bc/adt/repository/informationsystem/search"
    DDLS_BASE_PATH = "/sap/bc/adt/ddic/ddl/sources"
    DDIC_ELEMENTINFO_PATH = "/sap/bc/adt/ddic/elementinfo"
    CHECKRUNS_PATH = "/sap/bc/adt/checkruns"
    ACTIVATION_PATH = "/sap/bc/adt/activation"
    TRANSPORTS_PATH = "/sap/bc/adt/cts/transportrequests"
    PACKAGES_BASE_PATH = "/sap/bc/adt/packages"
    SYSTEM_INFO_PATH = "/sap/bc/adt/core/http/systeminformation"
    COMPONENTS_PATH = "/sap/bc/adt/system/components"
    DATA_PREVIEW_PATH = "/sap/bc/adt/datapreview/ddic"

    def __init__(
        self,
        session_manager: ADTSessionManager,
        registry: Optional[ADTEndpointRegistry] = None,
    ) -> None:
        self.session_manager = session_manager
        self.registry = registry or ADTEndpointRegistry()

    @staticmethod
    def _validate_xml_payload(text: str, endpoint: str) -> ET.Element:
        stripped = text.strip()
        if not stripped:
            raise ADTClientError(f"Empty XML response from {endpoint}")
        low = stripped.lower()
        if low.startswith("<!doctype html") or low.startswith("<html"):
            raise ADTClientError(
                f"Expected ADT XML from {endpoint}, but received HTML login/error page."
            )
        if "<!entity" in low or "<!doctype" in low:
            raise ADTClientError(
                f"Rejected unsafe XML DTD/ENTITY declaration from {endpoint}."
            )
        try:
            return ET.fromstring(stripped)
        except ET.ParseError as exc:
            raise ADTClientError(f"Malformed XML from {endpoint}: {exc}", raw=stripped[:500]) from exc

    @classmethod
    def extract_accepted_types_from_406(cls, resp: Any) -> list[str]:
        """Safely parse SAP ADT 406 accepted content types without failing on None/non-mapping headers."""
        found: list[str] = []
        raw_text = getattr(resp, "text", None)
        if isinstance(raw_text, bytes):
            raw = raw_text.decode("utf-8", errors="replace")
        elif isinstance(raw_text, str):
            raw = raw_text
        else:
            raw_content = getattr(resp, "content", None)
            raw = raw_content.decode("utf-8", errors="replace") if isinstance(raw_content, bytes) else ""

        if raw:
            for match in re.findall(
                r"application/[A-Za-z0-9.+_-]+(?:;[A-Za-z0-9=._-]+)?|text/[A-Za-z0-9.+_-]+",
                raw,
            ):
                if match not in found:
                    found.append(match)

        headers_obj = getattr(resp, "headers", None)
        if headers_obj is not None and hasattr(headers_obj, "items"):
            try:
                for hk, hv in headers_obj.items():
                    if isinstance(hk, str) and hk.lower() == "accept" and isinstance(hv, str):
                        for part in hv.split(","):
                            tok = part.split(";")[0].strip()
                            if tok and tok not in found:
                                found.append(tok)
            except Exception:
                pass
        elif headers_obj is not None and hasattr(headers_obj, "get"):
            try:
                accept_hdr = headers_obj.get("Accept") or headers_obj.get("accept")
                if isinstance(accept_hdr, str):
                    for part in accept_hdr.split(","):
                        tok = part.split(";")[0].strip()
                        if tok and tok not in found:
                            found.append(tok)
            except Exception:
                pass

        return found

    @classmethod
    def _raise_for_adt_error(
        cls,
        resp: Any,
        action: str,
        *,
        method: str = "",
        path: str = "",
        accept_header: str = "",
        explicit_secrets: tuple[str, ...] = (),
    ) -> None:
        if resp.status_code < 400:
            return
        code = resp.status_code
        try:
            accepted = cls.extract_accepted_types_from_406(resp) if code == 406 else []
        except Exception:
            accepted = []
        try:
            diag = extract_safe_sap_http_diagnostics(
                resp,
                method=method,
                url=getattr(resp, "url", None),
                fallback_url=path or None,
                operation_name=action,
                accept_header=accept_header,
                explicit_secrets=explicit_secrets,
            )
        except Exception:
            diag = {"status_code": code, "operation_name": action}
        hints = {
            400: "Bad Request: verify ADT parameters or XML payload schema.",
            401: "Unauthorized: verify SAP_USERNAME, SAP_PASSWORD, and SAP_CLIENT.",
            403: "Forbidden: missing SAP authorization or expired CSRF token.",
            404: "Not Found: object or ADT resource does not exist in S3D.",
            406: "Not Acceptable: unsupported Accept media type.",
            409: "Conflict: object already exists or is locked by another user/session.",
            412: "Precondition Failed: ETag mismatch; re-fetch source before PUT.",
            415: "Unsupported Media Type: verify request Content-Type header.",
            429: "Too Many Requests: SAP/ICM rate limit reached; retry later.",
            500: "SAP Internal Server Error: inspect ST22 / ADT server logs.",
        }
        hint = hints.get(code, "ADT HTTP error.")
        sap_msg = diag.get("sap_error_message") or diag.get("sanitized_body") or ""
        exc_type = f" [{diag['sap_exception_type']}]" if diag.get("sap_exception_type") else ""
        raise ADTClientError(
            f"ADT {action} failed with HTTP {code}{exc_type} ({hint}): {sap_msg}",
            status_code=code,
            raw=resp.text if isinstance(getattr(resp, "text", None), str) else "",
            accepted_types=accepted,
            diagnostics=diag,
        )

    def _get_with_406_negotiation(
        self,
        path: str,
        *,
        action: str,
        accept_header: str,
        params: Optional[dict[str, Any]] = None,
        allowed_fallbacks: Optional[list[str]] = None,
    ) -> requests.Response:
        """Execute read-only GET with controlled single-retry media-type negotiation on HTTP 406."""
        used_accept = accept_header
        resp = self.session_manager.request(
            "GET",
            path,
            params=params,
            headers={"Accept": accept_header},
        )
        if resp.status_code == 406:
            reported = self.extract_accepted_types_from_406(resp)
            candidates = [
                t
                for t in reported
                if (not allowed_fallbacks or t in allowed_fallbacks or t.startswith("application/vnd.sap.adt."))
                and t != accept_header
            ]
            if candidates:
                used_accept = candidates[0]
                resp = self.session_manager.request(
                    "GET",
                    path,
                    params=params,
                    headers={"Accept": used_accept},
                )
        self._raise_for_adt_error(
            resp,
            action,
            method="GET",
            path=path,
            accept_header=used_accept,
            explicit_secrets=(
                self.session_manager.settings.sap_password,
                self.session_manager.settings.gemini_api_key,
            ),
        )
        return resp

    def get_discovery(self) -> dict[str, Any]:
        """Retrieve and parse /sap/bc/adt/discovery AtomPub service document and update endpoint registry."""
        spec = self.registry.get("adt_discovery")
        params = self.session_manager._client_params(self.DISCOVERY_PATH)
        resp = self._get_with_406_negotiation(
            self.DISCOVERY_PATH,
            action="discovery",
            accept_header=", ".join(spec.supported_accept_types),
            params=params,
            allowed_fallbacks=spec.supported_accept_types,
        )
        root = self._validate_xml_payload(resp.text, self.DISCOVERY_PATH)

        collections: list[dict[str, Any]] = []
        for elem in root.iter():
            if elem.tag.endswith("collection"):
                href = elem.attrib.get("href", "")
                title_el = next((c for c in elem if c.tag.endswith("title")), None)
                accepts = [c.text for c in elem if c.tag.endswith("accept") and c.text]
                collections.append(
                    {
                        "title": title_el.text if title_el is not None else "",
                        "href": href,
                        "accepts": accepts,
                    }
                )
        if not collections:
            raise ADTClientError(
                "ADT discovery returned HTTP 200 but zero service collections were found."
            )
        self.registry.update_from_discovery(collections)
        return {"status_code": resp.status_code, "collections": collections, "raw": resp.text}

    def get_system_information(self) -> dict[str, Any]:
        """Query ADT system information endpoint (parses both JSON and XML formats)."""
        spec = self.registry.get("system_information")
        resp = self._get_with_406_negotiation(
            self.SYSTEM_INFO_PATH,
            action="system information",
            accept_header=", ".join(spec.supported_accept_types),
            allowed_fallbacks=spec.supported_accept_types,
        )
        ctype = resp.headers.get("Content-Type", "").lower()
        if "json" in ctype or resp.text.strip().startswith("{"):
            return {"status_code": resp.status_code, "data": resp.json()}

        # Parse XML system information if SAP returns XML
        parsed: dict[str, str] = {}
        try:
            root = self._validate_xml_payload(resp.text, self.SYSTEM_INFO_PATH)
            for k, v in root.attrib.items():
                parsed[k.split("}")[-1]] = v
            for elem in root.iter():
                tag = elem.tag.split("}")[-1]
                if elem.text and elem.text.strip():
                    parsed[tag] = elem.text.strip()
        except ADTClientError:
            pass
        return {"status_code": resp.status_code, "data": parsed, "raw": resp.text}

    def get_software_components(self) -> dict[str, Any]:
        """Query /sap/bc/adt/system/components Atom feed supporting S3D semicolon titles and nested component XML."""
        spec = self.registry.get("software_components")
        target = spec.discovered_href or self.COMPONENTS_PATH
        resp = self._get_with_406_negotiation(
            target,
            action="software components",
            accept_header=spec.supported_accept_types[0],
            allowed_fallbacks=spec.supported_accept_types,
        )
        root = self._validate_xml_payload(resp.text, target)
        components: list[dict[str, Any]] = []
        raw_evidence: list[dict[str, Any]] = []
        product_versions: list[str] = []
        conflicts: list[str] = []
        unrecognized_entries: list[dict[str, str]] = []
        seen_exact: set[tuple[str, str, str, str, str]] = set()
        seen_versions_by_name: dict[str, set[tuple[str, str, str]]] = {}
        duplicate_count = 0

        entries = [e for e in root.iter() if e.tag.split("}")[-1].lower() == "entry"]
        if entries:
            for entry_el in entries:
                atom_id = ""
                title = ""
                summary = ""
                comp_name = ""
                release = ""
                sp_id = ""
                sp_level = ""
                description = ""
                comp_type = ""

                # Direct Atom children first (namespace-aware)
                for child in entry_el:
                    ctag = child.tag.split("}")[-1].lower()
                    ctext = (child.text or "").strip()
                    if ctag == "id" and ctext:
                        atom_id = ctext
                    elif ctag == "title" and ctext:
                        title = ctext
                    elif ctag == "summary" and ctext:
                        summary = ctext

                # Nested component XML metadata if present
                for child in entry_el.iter():
                    if child is entry_el:
                        continue
                    ctag = child.tag.split("}")[-1].lower()
                    ctext = (child.text or "").strip()
                    if ctag in ("name", "component", "componentname") and ctext:
                        comp_name = ctext
                    elif ctag in ("release", "version") and ctext:
                        release = ctext
                    elif ctag in ("supportpackageidentifier", "spid", "patch") and ctext:
                        sp_id = ctext
                    elif ctag in ("splevel", "supportpackage", "supportpackagelevel", "level", "patchlevel") and ctext:
                        sp_level = ctext
                    elif ctag in ("type", "componenttype") and ctext:
                        comp_type = ctext
                    for ak, av in child.attrib.items():
                        alow = ak.split("}")[-1].lower()
                        if alow in ("name", "component") and av:
                            comp_name = av
                        elif alow in ("release", "version") and av:
                            release = av
                        elif alow in ("splevel", "level", "supportpackagelevel") and av:
                            sp_level = av

                # Actual S3D Atom format: <id>ARBCI1</id> and <title>10S;SAPK-10S19INARBCI1;0019;ARBCI1 100: Add-On Installation</title>
                if title and title.count(";") >= 3:
                    seg_rel, seg_sp_id, seg_sp_lvl, seg_desc = [s.strip() for s in title.split(";", 3)]
                    if atom_id and not comp_name:
                        comp_name = atom_id.split("/")[-1].strip()
                    release = release or seg_rel
                    sp_id = sp_id or seg_sp_id
                    sp_level = sp_level or seg_sp_lvl
                    description = seg_desc
                elif not comp_name and atom_id and not title:
                    comp_name = atom_id.split("/")[-1].strip()
                elif not comp_name and atom_id and title:
                    # Atom entry with <id> + non-semicolon <title>
                    comp_name = atom_id.split("/")[-1].strip()
                    description = title
                elif not comp_name and title:
                    m = re.match(r"^\s*([A-Za-z0-9_/-]+)(?:\s+([0-9.]+))?(?:\s*(?:SP|Level)?\s*([0-9]+))?", title, re.I)
                    if m:
                        comp_name = m.group(1)
                        release = release or (m.group(2) or "")
                        sp_level = sp_level or (m.group(3) or "")

                if not release and summary:
                    rm = re.search(r"(?:release|version)\s*[:=]?\s*([A-Za-z0-9.]+)", summary, re.I)
                    if rm:
                        release = rm.group(1)
                    sm = re.search(r"(?:sp|support\s*package|level)\s*[:=]?\s*([0-9]+)", summary, re.I)
                    if sm:
                        sp_level = sm.group(1)

                raw_xml = ET.tostring(entry_el, encoding="unicode")
                raw_evidence.append({"id": atom_id, "title": title, "summary": summary, "raw_xml": raw_xml})

                if not comp_name:
                    unrecognized_entries.append({"id": atom_id, "title": title, "summary": summary})
                    continue

                dedup_key = (comp_name.upper(), release, sp_id, sp_level, comp_type.upper())
                if dedup_key in seen_exact:
                    duplicate_count += 1
                    continue
                seen_exact.add(dedup_key)

                ver_tuple = (release, sp_id, sp_level)
                prev_vers = seen_versions_by_name.setdefault(comp_name.upper(), set())
                if prev_vers and ver_tuple not in prev_vers:
                    conflicts.append(
                        f"Component '{comp_name}' has conflicting versions: {sorted(prev_vers | {ver_tuple})}"
                    )
                prev_vers.add(ver_tuple)

                components.append(
                    {
                        "name": comp_name,
                        "release": release,
                        "sp_id": sp_id,
                        "sp_level": sp_level,
                        "description": description,
                        "type": comp_type,
                        "raw_id": atom_id,
                        "raw_title": title,
                        "raw_summary": summary,
                    }
                )
                if "product" in comp_type.lower() or comp_name.upper().startswith("S/4HANA"):
                    product_versions.append(f"{comp_name} {release}".strip())
        else:
            for elem in root.iter():
                tag = elem.tag.split("}")[-1].lower()
                if tag in ("component", "softwarecomponent"):
                    attrs = {k.split("}")[-1]: v for k, v in elem.attrib.items()}
                    name = attrs.get("name") or attrs.get("component") or ""
                    release = attrs.get("release") or attrs.get("version") or ""
                    sp_level = attrs.get("spLevel") or attrs.get("supportPackageLevel") or attrs.get("level") or ""
                    if name:
                        dedup_key = (name.upper(), release, "", sp_level, "")
                        if dedup_key in seen_exact:
                            duplicate_count += 1
                            continue
                        seen_exact.add(dedup_key)
                        components.append({"name": name, "release": release, "sp_id": "", "sp_level": sp_level})

        return {
            "status_code": resp.status_code,
            "components": components,
            "raw_entry_count": len(entries) if entries else len(components) + duplicate_count,
            "canonical_count": len(components),
            "duplicate_count": duplicate_count,
            "conflict_count": len(conflicts),
            "unrecognized_entries": unrecognized_entries,
            "product_versions": product_versions,
            "conflicts": conflicts,
            "raw_evidence": raw_evidence,
            "raw": resp.text,
        }

    def search_repository(
        self, query: str, object_type: str = "DDLS/DF", max_results: int = 25
    ) -> list[dict[str, str]]:
        """Search ABAP repository objects via ADT information system."""
        spec = self.registry.get("repository_search")
        params = {
            "operation": "quickSearch",
            "query": query,
            "maxResults": str(max_results),
        }
        if object_type:
            params["objectType"] = object_type
        resp = self._get_with_406_negotiation(
            self.SEARCH_PATH,
            action="repository search",
            accept_header=", ".join(spec.supported_accept_types),
            params=params,
            allowed_fallbacks=spec.supported_accept_types,
        )
        root = self._validate_xml_payload(resp.text, self.SEARCH_PATH)
        results: list[dict[str, str]] = []
        for elem in root.iter():
            if elem.tag.endswith("objectReference"):
                results.append(
                    {
                        "name": elem.attrib.get("{http://www.sap.com/adt/core}name", elem.attrib.get("name", "")),
                        "type": elem.attrib.get("{http://www.sap.com/adt/core}type", elem.attrib.get("type", "")),
                        "uri": elem.attrib.get("{http://www.sap.com/adt/core}uri", elem.attrib.get("uri", "")),
                        "package": elem.attrib.get(
                            "{http://www.sap.com/adt/core}packageName", elem.attrib.get("packageName", "")
                        ),
                        "description": elem.attrib.get(
                            "{http://www.sap.com/adt/core}description", elem.attrib.get("description", "")
                        ),
                    }
                )
        return results

    def get_ddls_object_xml(self, ddls_name: str, object_uri: Optional[str] = None) -> dict[str, Any]:
        """Fetch DDLS object metadata XML using S3D-verified Accept: application/vnd.sap.adt.ddlSource+xml."""
        spec = self.registry.get("ddls_metadata")
        encoded = quote(ddls_name.strip().lower(), safe="")
        path = object_uri or f"{self.DDLS_BASE_PATH}/{encoded}"
        resp = self._get_with_406_negotiation(
            path,
            action=f"get DDLS metadata ({ddls_name})",
            accept_header=spec.supported_accept_types[0],
            allowed_fallbacks=spec.supported_accept_types,
        )
        root = self._validate_xml_payload(resp.text, path)

        # Extract source URI from metadata XML (atom:link or sourceUri attribute)
        source_uri: Optional[str] = None
        for elem in root.iter():
            for ak, av in elem.attrib.items():
                if ak.endswith("sourceUri") and av:
                    source_uri = av
                    break
            if elem.tag.endswith("link"):
                rel = elem.attrib.get("rel", "")
                href = elem.attrib.get("href", "")
                if href and ("source/main" in href or "relations/source" in rel):
                    source_uri = href
                    break

        if source_uri and not source_uri.startswith("/"):
            source_uri = f"{path.rstrip('/')}/{source_uri.lstrip('/')}"
        if not source_uri:
            source_uri = f"{path.rstrip('/')}/source/main"

        return {
            "status_code": resp.status_code,
            "etag": resp.headers.get("ETag"),
            "xml_root": root,
            "raw": resp.text,
            "uri": path,
            "source_uri": source_uri,
        }

    def get_ddls_source_main(
        self, ddls_name: str, source_uri: Optional[str] = None
    ) -> dict[str, Any]:
        """Retrieve main DDL source code using metadata source URI and Accept: text/plain."""
        spec = self.registry.get("ddls_source_code")
        encoded = quote(ddls_name.strip().lower(), safe="")
        path = source_uri or f"{self.DDLS_BASE_PATH}/{encoded}/source/main"
        resp = self._get_with_406_negotiation(
            path,
            action=f"get DDL source ({ddls_name})",
            accept_header=spec.supported_accept_types[0],
            allowed_fallbacks=spec.supported_accept_types,
        )
        text = resp.text
        stripped = text.strip()
        if (
            not stripped
            or stripped.lower().startswith("<!doctype html")
            or stripped.lower().startswith("<html")
            or stripped.startswith("<?xml")
        ):
            raise ADTClientError(
                f"DDL source response for {ddls_name} is empty, HTML, or XML rather than ABAP CDS DDL."
            )
        if not re.search(r"(?is)\bdefine\s+(?:root\s+)?(?:view|projection|custom|abstract)\b", stripped):
            raise ADTClientError(
                f"Response from {path} does not appear to contain a valid ABAP CDS definition."
            )
        return {
            "status_code": resp.status_code,
            "etag": resp.headers.get("ETag"),
            "source": text,
            "uri": path,
        }

    def get_ddls_source_etag(self, ddls_name: str) -> Optional[str]:
        """Retrieve the ETag for a DDLS source (allows empty inactive shells; rejects HTML/XML)."""
        path = f"/sap/bc/adt/ddic/ddl/sources/{ddls_name.strip().lower()}/source/main"
        resp = self._get_with_406_negotiation(
            path,
            action=f"get DDLS source ETag ({ddls_name})",
            accept_header="text/plain, */*",
            allowed_fallbacks=["text/plain", "*/*"],
        )
        stripped = (resp.text or "").strip().lower()
        if stripped.startswith("<!doctype html") or stripped.startswith("<html"):
            raise ADTClientError(
                f"DDL source ETag response for {ddls_name} returned HTML instead of ADT source."
            )
        return resp.headers.get("ETag")

    def get_ddic_element_info(self, entity_name: str) -> dict[str, dict[str, Any]]:
        """Retrieve read-only DDIC element metadata supporting ADT elementinfo XML shapes."""
        spec = self.registry.get("ddic_metadata")
        target = spec.discovered_href or self.DDIC_ELEMENTINFO_PATH
        resp = self._get_with_406_negotiation(
            target,
            action=f"get DDIC elementinfo ({entity_name})",
            accept_header=", ".join(spec.supported_accept_types),
            params={"path": entity_name.strip().upper()},
            allowed_fallbacks=spec.supported_accept_types,
        )
        root = self._validate_xml_payload(resp.text, target)
        return self._parse_elementinfo_xml(root)

    _VALID_ABAP_TYPE_CODES = {
        "ACCP", "CHAR", "CLNT", "CUKY", "CURR", "DATS", "DEC", "DECFLOAT16",
        "DECFLOAT34", "DF16_DEC", "DF16_RAW", "DF34_DEC", "DF34_RAW", "FLTP",
        "INT1", "INT2", "INT4", "INT8", "LANG", "LCHR", "LRAW", "NUMC",
        "PREC", "QUAN", "RAW", "RAWSTRING", "SSTRING", "STRING", "TIMS",
        "TIMESTAMPL", "TIMESTAMP", "UNIT", "UTCLONG", "VARC",
    }

    @classmethod
    def _normalize_verified_abap_type(cls, raw_val: str) -> str:
        """Accept only genuine ABAP/DDIC data types; reject ADT object-type identifiers like STOB/DOF."""
        tok = (raw_val or "").strip().upper()
        if not tok or "/" in tok:
            return "UNKNOWN"
        # Strip optional 'ABAP.' prefix if present
        if tok.startswith("ABAP."):
            tok = tok[5:].split("(")[0].strip()
        if tok in cls._VALID_ABAP_TYPE_CODES:
            return tok
        return "UNKNOWN"

    @classmethod
    def _parse_elementinfo_xml(
        cls,
        root: ET.Element,
        *,
        endpoint: str = "/sap/bc/adt/ddic/elementinfo",
    ) -> dict[str, dict[str, Any]]:
        """Parse SAP ADT elementinfo/table XML distinguishing field existence from DDIC type/element/domain."""
        fields_info: dict[str, dict[str, Any]] = {}
        for elem in root.iter():
            tag = elem.tag.split("}")[-1].lower()
            if tag not in ("elementinfo", "element", "entry", "field", "column", "component"):
                continue
            attrs = {k.split("}")[-1].lower(): v for k, v in elem.attrib.items()}
            child_vals: dict[str, str] = {}
            for ch in elem:
                ctag = ch.tag.split("}")[-1].lower()
                if ch.text and ch.text.strip() and ctag not in ("children", "elementinfo"):
                    child_vals[ctag] = ch.text.strip()
                for ck, cv in ch.attrib.items():
                    child_vals.setdefault(ck.split("}")[-1].lower(), cv)

            fname = (
                attrs.get("name")
                or attrs.get("elementname")
                or attrs.get("fieldname")
                or child_vals.get("name")
                or child_vals.get("elementname")
                or child_vals.get("fieldname")
                or ""
            )
            if not fname:
                continue

            raw_adt_obj_type = attrs.get("type") or child_vals.get("type") or ""
            # Only treat `type` as an ABAP type if explicit abap/ddic type attributes are absent AND it isn't e.g. STOB/DOF
            raw_type_candidate = (
                attrs.get("datatype")
                or attrs.get("abaptype")
                or attrs.get("ddictype")
                or attrs.get("simpletype")
                or child_vals.get("datatype")
                or child_vals.get("abaptype")
                or child_vals.get("ddictype")
                or child_vals.get("simpletype")
                or raw_adt_obj_type
            )
            abap_t = cls._normalize_verified_abap_type(raw_type_candidate)

            data_elem = (
                attrs.get("dataelement")
                or attrs.get("rollname")
                or attrs.get("dtel")
                or child_vals.get("dataelement")
                or child_vals.get("rollname")
                or child_vals.get("dtel")
                or "UNKNOWN"
            )
            domain = (
                attrs.get("domain")
                or attrs.get("domname")
                or child_vals.get("domain")
                or child_vals.get("domname")
                or "UNKNOWN"
            )
            length_s = attrs.get("length") or attrs.get("leng") or child_vals.get("length") or child_vals.get("leng")
            prec_s = attrs.get("precision") or child_vals.get("precision")
            dec_s = attrs.get("decimals") or attrs.get("scale") or child_vals.get("decimals") or child_vals.get("scale")
            curr_ref = attrs.get("currencyfield") or child_vals.get("currencyfield")
            unit_ref = attrs.get("unitfield") or child_vals.get("unitfield")
            is_key_s = attrs.get("iskey") or attrs.get("key") or child_vals.get("iskey") or ""

            # Preserve SAP field existence even when elementinfo only returned STOB/DOF without ABAP type
            fields_info[fname] = {
                "field_exists": True,
                "adt_object_type": raw_adt_obj_type if "/" in raw_adt_obj_type else "",
                "ddic_data_element": data_elem if data_elem else "UNKNOWN",
                "domain": domain if domain else "UNKNOWN",
                "abap_data_type": abap_t,
                "length": int(length_s) if length_s and length_s.isdigit() else None,
                "precision": int(prec_s) if prec_s and prec_s.isdigit() else None,
                "decimal_places": int(dec_s) if dec_s and dec_s.isdigit() else None,
                "currency_reference": curr_ref or None,
                "quantity_unit_reference": unit_ref or None,
                "is_key": True if is_key_s.lower() in ("true", "x", "1") else None,
                "endpoint": endpoint,
                "raw_evidence_ref": f"{endpoint}#{fname}({raw_adt_obj_type or abap_t})",
            }
        return fields_info

    @classmethod
    def _parse_abap_table_source(
        cls,
        table_src: str,
        *,
        endpoint: str,
    ) -> dict[str, dict[str, Any]]:
        """Parse ABAP Dictionary table/structure source inside `{ ... }` body cleanly."""
        fields_info: dict[str, dict[str, Any]] = {}
        cleaned = re.sub(r"//[^\n]*", "", table_src or "")
        cleaned = re.sub(r"/\*.*?\*/", "", cleaned, flags=re.DOTALL)

        # Isolate table/structure body between outermost `{` and `}` so header annotations/define header never leak into field #1
        body = cleaned
        lbrace = cleaned.find("{")
        rbrace = cleaned.rfind("}")
        if lbrace != -1 and rbrace > lbrace:
            body = cleaned[lbrace + 1 : rbrace]

        for stmt in body.split(";"):
            stmt_lines = [ln.strip() for ln in stmt.splitlines() if ln.strip()]
            ann_lines = [ln for ln in stmt_lines if ln.startswith("@")]
            raw_lines = [ln for ln in stmt_lines if not ln.startswith("@")]
            decl = re.sub(r"\s+", " ", " ".join(raw_lines)).strip()
            if not decl:
                continue
            ann_block = " ".join(ann_lines)

            # Extract field-level DDIC annotations when present
            desc_m = re.search(r"@EndUserText\.label\s*:\s*'([^']*)'", ann_block, re.IGNORECASE)
            curr_m = re.search(r"@Semantics\.amount\.currencyCode\s*:\s*'([^']+)'", ann_block, re.IGNORECASE)
            unit_m = re.search(r"@Semantics\.quantity\.unitOfMeasure\s*:\s*'([^']+)'", ann_block, re.IGNORECASE)
            fk_ann_m = re.search(r"@AbapCatalog\.foreignKey(?:\.checkTable)?\s*:\s*'([^']+)'", ann_block, re.IGNORECASE)

            # Handle `.include <StructureName>` directives cleanly without breaking real fields
            inc_m = re.match(r"(?is)^\.?include\s+([A-Za-z0-9_/]+)", decl)
            if inc_m:
                fields_info[f"__include__:{inc_m.group(1).upper()}"] = {
                    "field_exists": True,
                    "is_include": True,
                    "include_target": inc_m.group(1).upper(),
                    "abap_data_type": "UNKNOWN",
                    "ddic_data_element": "UNKNOWN",
                    "domain": "UNKNOWN",
                    "endpoint": endpoint,
                }
                continue
            if ":" not in decl:
                continue

            lhs, rhs = decl.split(":", 1)
            is_key = bool(re.match(r"(?is)^key\s+", lhs))
            fname = re.sub(r"(?is)^key\s+", "", lhs).strip()
            if not fname or fname.startswith(".") or not re.fullmatch(r"[A-Za-z0-9_/]+", fname):
                continue

            # Parse optional `with foreign key [..] <TABLE> where ...` clause on RHS
            fk_table: Optional[str] = fk_ann_m.group(1).strip().upper() if fk_ann_m else None
            fk_field: Optional[str] = None
            fk_clause_m = re.search(r"(?is)\bwith\s+foreign\s+key\s+(?:\[[^\]]*\]\s*)?([A-Za-z0-9_/]+)", rhs)
            if fk_clause_m:
                fk_table = fk_clause_m.group(1).strip().upper()
                where_m = re.search(r"(?is)\bwhere\s+([A-Za-z0-9_/]+)\s*=", rhs)
                if where_m:
                    fk_field = where_m.group(1).strip().upper()

            not_null = bool(re.search(r"(?is)\bnot\s+null\b", rhs))
            rhs_clean = re.sub(r"(?is)\b(?:not\s+null|with\s+foreign\s+key|with\s+value\s+help)\b.*$", "", rhs).strip()
            tok = rhs_clean.split()[0].strip() if rhs_clean else ""
            if not tok:
                continue

            abap_t = "UNKNOWN"
            delem = "UNKNOWN"
            length: Optional[int] = None
            dec: Optional[int] = None
            abap_m = re.match(r"(?is)^abap\.([a-z0-9_]+)(?:\(\s*(\d+)(?:\s*,\s*(\d+))?\s*\))?", tok)
            if abap_m:
                abap_t = cls._normalize_verified_abap_type(abap_m.group(1))
                length = int(abap_m.group(2)) if abap_m.group(2) else None
                dec = int(abap_m.group(3)) if abap_m.group(3) else None
            else:
                # Data-element-based field: NEVER fabricate ABAP type until underlying data element/domain resolves
                delem = tok.upper()

            curr_ref_table: Optional[str] = None
            curr_ref_field: Optional[str] = None
            if curr_m:
                cval = curr_m.group(1).strip()
                if "." in cval:
                    curr_ref_table, curr_ref_field = [p.strip().upper() for p in cval.split(".", 1)]
                else:
                    curr_ref_field = cval.upper()

            unit_ref_table: Optional[str] = None
            unit_ref_field: Optional[str] = None
            if unit_m:
                uval = unit_m.group(1).strip()
                if "." in uval:
                    unit_ref_table, unit_ref_field = [p.strip().upper() for p in uval.split(".", 1)]
                else:
                    unit_ref_field = uval.upper()

            fields_info[fname] = {
                "field_exists": True,
                "adt_object_type": "TABL/FIELD",
                "description": desc_m.group(1).strip() if desc_m else "",
                "ddic_data_element": delem,
                "domain": "UNKNOWN",
                "abap_data_type": abap_t,
                "length": length,
                "precision": length,
                "decimal_places": dec,
                "is_key": is_key,
                "not_null": not_null,
                "check_table": fk_table,
                "foreign_key_table": fk_table,
                "foreign_key_field": fk_field,
                "currency_ref_table": curr_ref_table,
                "currency_reference": curr_ref_field,
                "quantity_ref_table": unit_ref_table,
                "quantity_unit_reference": unit_ref_field,
                "endpoint": endpoint,
                "raw_evidence_ref": f"{endpoint}#{fname}:{tok}",
            }
        return fields_info

    def get_ddic_table_or_structure(self, table_name: str) -> dict[str, dict[str, Any]]:
        """Retrieve read-only DDIC table/structure metadata & field definitions without hardcoding URLs."""
        spec = self.registry.get("ddic_tables")
        encoded = quote(table_name.strip().lower(), safe="")
        last_exc: Optional[Exception] = None
        for base_path in (f"/sap/bc/adt/ddic/tables/{encoded}", f"/sap/bc/adt/ddic/structures/{encoded}"):
            try:
                resp = self._get_with_406_negotiation(
                    base_path,
                    action=f"get DDIC table/structure ({table_name})",
                    accept_header=", ".join(spec.supported_accept_types),
                    allowed_fallbacks=spec.supported_accept_types,
                )
                root = self._validate_xml_payload(resp.text, base_path)
                parsed = self._parse_elementinfo_xml(root, endpoint=base_path)
                if parsed and any(v.get("abap_data_type", "UNKNOWN") != "UNKNOWN" or v.get("ddic_data_element", "UNKNOWN") != "UNKNOWN" for v in parsed.values()):
                    return parsed

                # Inspect <atom:link rel=".../source"> inside table/structure XML to retrieve field source definitions
                source_href: Optional[str] = None
                for elem in root.iter():
                    if elem.tag.endswith("link"):
                        rel = elem.attrib.get("rel", "")
                        href = elem.attrib.get("href", "")
                        if href and ("source/main" in href or "relations/source" in rel):
                            source_href = href
                            break
                if source_href and not source_href.startswith("/"):
                    source_href = f"{base_path.rstrip('/')}/{source_href.lstrip('/')}"
                if not source_href:
                    source_href = f"{base_path.rstrip('/')}/source/main"

                src_resp = self._get_with_406_negotiation(
                    source_href,
                    action=f"get DDIC table source ({table_name})",
                    accept_header="text/plain",
                    allowed_fallbacks=["text/plain", "application/xml"],
                )
                if src_resp.text and not src_resp.text.strip().startswith("<?xml"):
                    src_fields = self._parse_abap_table_source(src_resp.text, endpoint=source_href)
                    if src_fields:
                        return src_fields
                return parsed
            except ADTClientError as exc:
                last_exc = exc
                if exc.status_code == 404:
                    continue
                raise
        if last_exc is not None:
            raise last_exc
        return {}

    def get_ddic_data_element(self, element_name: str) -> dict[str, Any]:
        """Retrieve read-only DDIC data element metadata via /sap/bc/adt/ddic/dataelements/{name}."""
        spec = self.registry.get("ddic_dataelements")
        encoded = quote(element_name.strip().lower(), safe="")
        path = f"/sap/bc/adt/ddic/dataelements/{encoded}"
        resp = self._get_with_406_negotiation(
            path,
            action=f"get data element ({element_name})",
            accept_header=", ".join(spec.supported_accept_types),
            allowed_fallbacks=spec.supported_accept_types,
        )
        root = self._validate_xml_payload(resp.text, path)
        out: dict[str, Any] = {"ddic_data_element": element_name.upper(), "abap_data_type": "UNKNOWN", "domain": "UNKNOWN"}
        for elem in root.iter():
            tag = elem.tag.split("}")[-1].lower()
            text = (elem.text or "").strip()
            if tag in ("datatype", "abapdatatype") and text:
                out["abap_data_type"] = text.upper()
            elif tag in ("domain", "domainname") and text:
                out["domain"] = text.upper()
            elif tag == "length" and text.isdigit():
                out["length"] = int(text)
            elif tag == "decimals" and text.isdigit():
                out["decimal_places"] = int(text)
        return out

    def get_ddic_domain(self, domain_name: str) -> dict[str, Any]:
        """Retrieve read-only DDIC domain metadata via /sap/bc/adt/ddic/domains/{name}."""
        spec = self.registry.get("ddic_domains")
        encoded = quote(domain_name.strip().lower(), safe="")
        path = f"/sap/bc/adt/ddic/domains/{encoded}"
        resp = self._get_with_406_negotiation(
            path,
            action=f"get DDIC domain ({domain_name})",
            accept_header=", ".join(spec.supported_accept_types),
            allowed_fallbacks=spec.supported_accept_types,
        )
        root = self._validate_xml_payload(resp.text, path)
        out: dict[str, Any] = {"domain": domain_name.upper(), "abap_data_type": "UNKNOWN"}
        for elem in root.iter():
            tag = elem.tag.split("}")[-1].lower()
            text = (elem.text or "").strip()
            if tag in ("datatype", "abapdatatype") and text:
                out["abap_data_type"] = text.upper()
            elif tag == "length" and text.isdigit():
                out["length"] = int(text)
            elif tag == "decimals" and text.isdigit():
                out["decimal_places"] = int(text)
        return out

    def get_package(self, package_name: str) -> dict[str, Any]:
        """Retrieve package metadata from ADT to verify package existence."""
        encoded = quote(package_name.strip().upper(), safe="")
        path = f"{self.PACKAGES_BASE_PATH}/{encoded}"
        resp = self._get_with_406_negotiation(
            path,
            action=f"get package ({package_name})",
            accept_header="application/vnd.sap.adt.packages.v2+xml, application/xml",
            allowed_fallbacks=["application/vnd.sap.adt.packages+xml", "application/xml"],
        )
        root = self._validate_xml_payload(resp.text, path)
        return {"status_code": resp.status_code, "raw": resp.text, "xml_root": root}

    def get_transport_requests(self, username: Optional[str] = None) -> list[dict[str, str]]:
        """List modifiable workbench transport requests via CTS ADT resource."""
        spec = self.registry.get("transport_requests")
        params: dict[str, str] = {"targets": "true"}
        if username:
            params["user"] = username.upper()
        resp = self._get_with_406_negotiation(
            self.TRANSPORTS_PATH,
            action="get transport requests",
            accept_header=", ".join(spec.supported_accept_types),
            params=params,
            allowed_fallbacks=spec.supported_accept_types,
        )
        root = self._validate_xml_payload(resp.text, self.TRANSPORTS_PATH)
        transports: list[dict[str, str]] = []
        for elem in root.iter():
            if elem.tag.endswith("request"):
                number = elem.attrib.get("{http://www.sap.com/cts/adt/tm}number", elem.attrib.get("number", ""))
                if number:
                    transports.append(
                        {
                            "number": number,
                            "owner": elem.attrib.get("{http://www.sap.com/cts/adt/tm}owner", elem.attrib.get("owner", "")),
                            "status": elem.attrib.get("{http://www.sap.com/cts/adt/tm}status", elem.attrib.get("status", "")),
                            "desc": elem.attrib.get("{http://www.sap.com/cts/adt/tm}desc", elem.attrib.get("desc", "")),
                        }
                    )
        return transports

    def create_ddls_shell(
        self,
        ddls_name: str,
        description: str,
        package_name: str,
        transport_request: Optional[str] = None,
    ) -> dict[str, Any]:
        """Create an empty DDLS shell object in the specified package/transport (no automatic retry)."""
        spec = self.registry.get("object_creation")
        name_upper = ddls_name.strip().upper()
        pkg_upper = package_name.strip().upper()
        payload = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<ddl:ddlSource xmlns:ddl="http://www.sap.com/adt/ddic/ddlsources" '
            'xmlns:adtcore="http://www.sap.com/adt/core" '
            f'adtcore:description="{self._xml_escape(description[:60])}" '
            'adtcore:language="EN" '
            f'adtcore:name="{name_upper}" '
            'adtcore:type="DDLS/DF">'
            f'<adtcore:packageRef adtcore:name="{pkg_upper}"/>'
            "</ddl:ddlSource>"
        )
        params = {"corrNr": transport_request.strip().upper()} if transport_request else None
        resp = self.session_manager.request(
            "POST",
            self.DDLS_BASE_PATH,
            params=params,
            headers={
                "Content-Type": spec.request_content_type or "application/vnd.sap.adt.ddlSource+xml",
                "Accept": ", ".join(spec.supported_accept_types),
            },
            data=payload.encode("utf-8"),
            require_csrf=True,
        )
        self._raise_for_adt_error(
            resp,
            f"create DDLS shell ({name_upper})",
            method="POST",
            path=self.DDLS_BASE_PATH,
            accept_header=", ".join(spec.supported_accept_types),
            explicit_secrets=(
                self.session_manager.settings.sap_password,
                self.session_manager.settings.gemini_api_key,
            ),
        )
        return {"status_code": resp.status_code, "raw": resp.text}

    def lock_ddls(self, ddls_name: str) -> str:
        """Acquire a stateful ADT lock handle for a DDLS object."""
        encoded = quote(ddls_name.strip().lower(), safe="")
        path = f"{self.DDLS_BASE_PATH}/{encoded}"
        self.session_manager.set_stateful(True)
        resp = self.session_manager.request(
            "POST",
            path,
            params={"_action": "LOCK", "accessMode": "MODIFY"},
            headers={"Accept": "application/vnd.sap.as+xml, application/xml"},
            require_csrf=True,
            stateful=True,
        )
        self._raise_for_adt_error(resp, f"lock DDLS ({ddls_name})")
        root = self._validate_xml_payload(resp.text, path)
        for elem in root.iter():
            if elem.tag.endswith("LOCK_HANDLE") and elem.text:
                return elem.text.strip()
        raise ADTClientError(f"Lock response for {ddls_name} did not contain LOCK_HANDLE.")

    def unlock_ddls(self, ddls_name: str, lock_handle: str) -> None:
        """Release an ADT lock handle safely."""
        encoded = quote(ddls_name.strip().lower(), safe="")
        path = f"{self.DDLS_BASE_PATH}/{encoded}"
        try:
            resp = self.session_manager.request(
                "POST",
                path,
                params={"_action": "UNLOCK", "lockHandle": lock_handle},
                require_csrf=True,
                stateful=True,
            )
            self._raise_for_adt_error(resp, f"unlock DDLS ({ddls_name})")
        finally:
            self.session_manager.set_stateful(False)

    def put_ddls_source(
        self,
        ddls_name: str,
        ddl_source: str,
        lock_handle: str,
        etag: Optional[str] = None,
        transport_request: Optional[str] = None,
    ) -> dict[str, Any]:
        """Upload DDL source code to /source/main using lock handle and ETag concurrency check."""
        encoded = quote(ddls_name.strip().lower(), safe="")
        path = f"{self.DDLS_BASE_PATH}/{encoded}/source/main"
        params: dict[str, str] = {"lockHandle": lock_handle}
        if transport_request:
            params["corrNr"] = transport_request.strip().upper()
        headers = {
            "Content-Type": "text/plain; charset=utf-8",
            "Accept": "text/plain",
        }
        if etag:
            headers["If-Match"] = etag

        resp = self.session_manager.request(
            "PUT",
            path,
            params=params,
            headers=headers,
            data=ddl_source.encode("utf-8"),
            require_csrf=True,
            stateful=True,
        )
        self._raise_for_adt_error(resp, f"upload DDL source ({ddls_name})")
        return {"status_code": resp.status_code, "etag": resp.headers.get("ETag")}

    def run_checkrun(self, ddls_name: str) -> dict[str, Any]:
        """Execute ADT checkruns validation for a DDLS object."""
        encoded = quote(ddls_name.strip().lower(), safe="")
        object_uri = f"{self.DDLS_BASE_PATH}/{encoded}"
        payload = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<chkrun:checkObjectList xmlns:chkrun="http://www.sap.com/adt/checkrun" '
            'xmlns:adtcore="http://www.sap.com/adt/core">'
            f'<chkrun:checkObject adtcore:uri="{object_uri}" chkrun:version="inactive"/>'
            "</chkrun:checkObjectList>"
        )
        resp = self.session_manager.request(
            "POST",
            self.CHECKRUNS_PATH,
            params={"reporters": "abapCheckRun"},
            headers={
                "Content-Type": "application/vnd.sap.adt.checkobjects+xml",
                "Accept": "application/vnd.sap.adt.checkmessages+xml, application/xml",
            },
            data=payload.encode("utf-8"),
            require_csrf=True,
        )
        self._raise_for_adt_error(resp, f"syntax check ({ddls_name})")
        root = self._validate_xml_payload(resp.text, self.CHECKRUNS_PATH)
        return {"status_code": resp.status_code, "xml_root": root, "raw": resp.text}

    def activate_object(self, ddls_name: str) -> dict[str, Any]:
        """Activate a DDLS object via /sap/bc/adt/activation and return parsed XML."""
        name_upper = ddls_name.strip().upper()
        encoded = quote(ddls_name.strip().lower(), safe="")
        object_uri = f"{self.DDLS_BASE_PATH}/{encoded}"
        payload = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<adtcore:objectReferences xmlns:adtcore="http://www.sap.com/adt/core">'
            f'<adtcore:objectReference adtcore:uri="{object_uri}" adtcore:name="{name_upper}"/>'
            "</adtcore:objectReferences>"
        )
        resp = self.session_manager.request(
            "POST",
            self.ACTIVATION_PATH,
            params={"method": "activate", "preauditRequested": "true"},
            headers={
                "Content-Type": "application/xml",
                "Accept": "application/xml",
            },
            data=payload.encode("utf-8"),
            require_csrf=True,
        )
        self._raise_for_adt_error(resp, f"activate DDLS ({name_upper})")
        return {"status_code": resp.status_code, "raw": resp.text}

    def post_data_preview(
        self, entity_name: str, row_count: int = 50, sql_query: Optional[str] = None
    ) -> dict[str, Any]:
        """Run ADT DDIC data preview if authorized in S3D."""
        query = sql_query or f"SELECT * FROM {entity_name.strip().upper()}"
        resp = self.session_manager.request(
            "POST",
            self.DATA_PREVIEW_PATH,
            params={"rowCount": str(row_count), "outputFormat": "json"},
            headers={
                "Content-Type": "text/plain; charset=utf-8",
                "Accept": "application/json, application/xml",
            },
            data=query.encode("utf-8"),
            require_csrf=True,
        )
        self._raise_for_adt_error(resp, f"data preview ({entity_name})")
        ctype = resp.headers.get("Content-Type", "")
        if "json" in ctype.lower():
            return {"status_code": resp.status_code, "data": resp.json()}
        return {"status_code": resp.status_code, "raw": resp.text}

    @staticmethod
    def _xml_escape(text: str) -> str:
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&apos;")
        )
