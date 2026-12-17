"""SAP ADT HTTP session management with CSRF tokens, cookies, host pinning, and safe error diagnostics."""

import logging
import re
import xml.etree.ElementTree as ET
from typing import Any, Optional
from urllib.parse import parse_qsl, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.config.logging_config import SecretRedactionFilter
from app.config.settings import Settings

logger = logging.getLogger("cds_cube_agent.adt_session")


class ADTSessionError(Exception):
    """Raised when ADT session, authentication, network, SSL, or CSRF token retrieval fails."""

    def __init__(
        self,
        message: str,
        category: str = "SESSION_ERROR",
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.details = details or {}


def extract_safe_sap_http_diagnostics(
    resp: Any,
    *,
    method: str = "",
    url: Any = None,
    fallback_url: Optional[str] = None,
    operation_name: str = "",
    accept_header: str = "",
    explicit_secrets: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Build secret-safe diagnostic details from an SAP HTTP error response without masking failures."""
    redactor = SecretRedactionFilter(explicit_secrets=explicit_secrets)

    # Resolve HTTP method safely (argument -> resp.request.method -> UNKNOWN)
    req_obj = getattr(resp, "request", None)
    req_method = getattr(req_obj, "method", None) if req_obj is not None else None
    if isinstance(method, str) and method.strip():
        resolved_method = method.strip().upper()
    elif isinstance(req_method, str) and req_method.strip():
        resolved_method = req_method.strip().upper()
    else:
        resolved_method = "UNKNOWN"

    # Resolve URL safely without fabricating; reject non-string values (e.g. MagicMock, int)
    req_url = getattr(req_obj, "url", None) if req_obj is not None else None
    raw_url: Optional[str] = None
    for candidate in (url, getattr(resp, "url", None), req_url, fallback_url):
        if isinstance(candidate, str) and candidate.strip():
            raw_url = candidate.strip()
            break

    sanitized_url: Optional[str] = None
    if raw_url is not None:
        try:
            parsed_url = urlparse(raw_url)
            if parsed_url.netloc:
                clean_netloc = parsed_url.netloc.split("@")[-1]
                sanitized_url = redactor.redact_text(parsed_url._replace(netloc=clean_netloc).geturl())
            else:
                sanitized_url = redactor.redact_text(raw_url)
        except ValueError:
            sanitized_url = redactor.redact_text(raw_url)

    headers_obj = getattr(resp, "headers", None)
    has_headers = headers_obj is not None and hasattr(headers_obj, "get")
    ctype_raw = (headers_obj.get("Content-Type") or headers_obj.get("content-type")) if has_headers else None
    ctype = ctype_raw if isinstance(ctype_raw, str) else ""
    corr_raw = (
        (
            headers_obj.get("sap-adt-request-id")
            or headers_obj.get("x-correlation-id")
            or headers_obj.get("sap-perf-fesrec")
        )
        if has_headers
        else None
    )
    corr_id = corr_raw if isinstance(corr_raw, str) else ""

    sap_exc_type = ""
    sap_msg = ""
    raw_text = getattr(resp, "text", None)
    body_text = raw_text.strip() if isinstance(raw_text, str) else ""
    if body_text and "<!entity" not in body_text.lower() and "<!doctype" not in body_text.lower():
        if body_text.startswith("<"):
            try:
                root = ET.fromstring(body_text)
                for elem in root.iter():
                    tag = elem.tag.split("}")[-1].lower()
                    txt = (elem.text or "").strip()
                    if tag in ("type", "exception") and txt and not sap_exc_type:
                        sap_exc_type = txt
                    elif elem.tag.endswith("exception") and elem.attrib:
                        for ak, av in elem.attrib.items():
                            if ak.endswith("type") and av:
                                sap_exc_type = av
                    if tag in ("localizedmessage", "message", "shorttext", "text") and txt and not sap_msg:
                        sap_msg = txt
            except ET.ParseError:
                pass

    status_val = getattr(resp, "status_code", None)
    sanitized_body = redactor.redact_text(body_text[:400])
    return {
        "http_method": resolved_method,
        "sanitized_url": sanitized_url,
        "status_code": status_val if isinstance(status_val, int) else None,
        "response_content_type": ctype,
        "operation_name": operation_name,
        "selected_accept_header": accept_header,
        "correlation_id": corr_id or None,
        "sap_exception_type": redactor.redact_text(sap_exc_type) if sap_exc_type else None,
        "sap_error_message": redactor.redact_text(sap_msg) if sap_msg else None,
        "sanitized_body": sanitized_body,
    }


class ADTSessionManager:
    """Manages authenticated HTTP sessions, cookies, CSRF tokens, and ADT stateful headers."""

    DISCOVERY_ACCEPT = "application/atomsvc+xml, application/xml"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._session: Optional[requests.Session] = None
        self._csrf_token: Optional[str] = None
        self._stateful: bool = False

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        retry = Retry(
            total=2,
            backoff_factor=0.5,
            status_forcelist=(502, 503, 504),
            allowed_methods=frozenset({"GET", "HEAD", "OPTIONS"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("http://", adapter)
        session.mount("https://", adapter)

        if self.settings.sap_username and self.settings.sap_password:
            session.auth = (self.settings.sap_username, self.settings.sap_password)

        session.verify = self.settings.sap_verify_ssl
        # Remove requests.Session's default 'Accept: */*' so endpoint-specific Accept headers govern negotiation.
        for key in [k for k in list(session.headers.keys()) if k.lower() == "accept"]:
            del session.headers[key]
        session.headers.update(
            {
                "sap-client": self.settings.sap_client,
                "sap-language": self.settings.sap_language,
            }
        )
        return session

    @property
    def session(self) -> requests.Session:
        if self._session is None:
            self._session = self._build_session()
        return self._session

    def reset(self) -> None:
        if self._session is not None:
            self._session.close()
        self._session = None
        self._csrf_token = None
        self._stateful = False

    def _full_url(self, path: str) -> str:
        base = self.settings.sap_base_url.rstrip("/")
        if not base:
            raise ADTSessionError(
                "SAP_BASE_URL is not configured. Configure the verified S3D ADT endpoint in .env."
            )
        parsed_base = urlparse(base)
        if path.startswith("http://") or path.startswith("https://"):
            parsed_target = urlparse(path)
            if (
                parsed_target.scheme.lower() != parsed_base.scheme.lower()
                or parsed_target.netloc.lower() != parsed_base.netloc.lower()
            ):
                raise ADTSessionError(
                    f"Blocked ADT request to unrelated host '{parsed_target.netloc}'; "
                    f"requests are pinned to '{parsed_base.netloc}'.",
                    category="HOST_SECURITY_BLOCK",
                )
            return path
        if not path.startswith("/"):
            path = "/" + path
        return f"{base}{path}"

    def _client_params(self, url: str, params: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
        """Ensure sap-client appears at most once in query parameters when needed."""
        merged: dict[str, Any] = dict(params or {})
        existing_qs_keys = {k.lower() for k, _ in parse_qsl(urlparse(url).query)}
        existing_param_keys = {k.lower() for k in merged.keys()}
        if (
            self.settings.sap_client.strip()
            and "sap-client" not in existing_qs_keys
            and "sap-client" not in existing_param_keys
        ):
            merged["sap-client"] = self.settings.sap_client.strip()
        return merged or None

    def _timeout(self) -> tuple[int, int]:
        return (
            self.settings.sap_connect_timeout_seconds,
            self.settings.sap_request_timeout_seconds,
        )

    def ensure_configured(self) -> None:
        missing = self.settings.missing_sap_connection_fields()
        if missing:
            raise ADTSessionError(
                f"SAP S3D connection configuration incomplete. Missing: {', '.join(missing)}",
                category="CONFIG_INCOMPLETE",
            )

    def fetch_csrf_token(
        self,
        discovery_path: str = "/sap/bc/adt/discovery",
        accept_header: Optional[str] = None,
    ) -> str:
        """Fetch X-CSRF-Token via endpoint-specific Accept on /sap/bc/adt/discovery."""
        self.ensure_configured()
        url = self._full_url(discovery_path)
        effective_accept = accept_header or self.DISCOVERY_ACCEPT
        headers = {
            "X-CSRF-Token": "Fetch",
            "Accept": effective_accept,
        }
        if self._stateful:
            headers["X-sap-adt-sessiontype"] = "stateful"

        params = self._client_params(url)

        try:
            resp = self.session.get(
                url,
                params=params,
                headers=headers,
                timeout=self._timeout(),
                allow_redirects=False,
            )
        except requests.exceptions.SSLError as exc:
            raise ADTSessionError(
                f"SSL certificate verification failed for {url}: {exc}",
                category="SSL_FAILURE",
            ) from exc
        except requests.exceptions.ConnectionError as exc:
            msg = str(exc)
            if "getaddrinfo failed" in msg.lower() or "nameresolutionerror" in msg.lower():
                raise ADTSessionError(
                    f"DNS resolution failed for {self.settings.sap_hostname or url}: {exc}",
                    category="DNS_FAILURE",
                ) from exc
            raise ADTSessionError(
                f"Network connection to {url} failed: {exc}",
                category="NETWORK_FAILURE",
            ) from exc
        except requests.exceptions.Timeout as exc:
            raise ADTSessionError(
                f"Network timeout connecting to {url}: {exc}",
                category="NETWORK_FAILURE",
            ) from exc

        if 300 <= resp.status_code < 400:
            raise ADTSessionError(
                f"Unexpected HTTP redirect ({resp.status_code}) on GET {discovery_path}; blocked to protect credentials.",
                category="HOST_SECURITY_BLOCK",
            )

        if resp.status_code >= 400:
            diag = extract_safe_sap_http_diagnostics(
                resp,
                method="GET",
                url=url,
                operation_name="adt_discovery_csrf",
                accept_header=effective_accept,
                explicit_secrets=(self.settings.sap_password, self.settings.gemini_api_key),
            )
            cat_map = {
                400: "ADT_DISCOVERY_FAILURE",
                401: "AUTH_FAILURE",
                403: "AUTHORIZATION_FAILURE",
                404: "ADT_DISCOVERY_FAILURE",
                406: "ADT_DISCOVERY_FAILURE",
            }
            cat = cat_map.get(resp.status_code, "ADT_DISCOVERY_FAILURE")
            sap_detail = diag.get("sap_error_message") or diag.get("sanitized_body") or ""
            exc_type = f" [{diag['sap_exception_type']}]" if diag.get("sap_exception_type") else ""
            raise ADTSessionError(
                f"ADT discovery/CSRF fetch failed at {discovery_path} with HTTP {resp.status_code}{exc_type} "
                f"(Accept={effective_accept}, Content-Type={diag.get('response_content_type')}): {sap_detail}",
                category=cat,
                details=diag,
            )

        token = resp.headers.get("X-CSRF-Token") or resp.headers.get("x-csrf-token")
        if not token:
            raise ADTSessionError(
                "SAP ADT did not return an X-CSRF-Token header. Check ICM/ADT configuration.",
                category="ADT_DISCOVERY_FAILURE",
            )
        self._csrf_token = token
        return token

    def set_stateful(self, stateful: bool) -> None:
        self._stateful = stateful

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
        data: Optional[bytes | str] = None,
        require_csrf: bool = False,
        stateful: Optional[bool] = None,
    ) -> requests.Response:
        """Execute an HTTP request against S3D ADT with automatic CSRF and session handling."""
        self.ensure_configured()
        url = self._full_url(path)
        req_headers: dict[str, str] = {}
        if headers:
            existing_lower = {k.lower(): k for k in self.session.headers.keys()}
            for hk, hv in headers.items():
                if hk.lower() in existing_lower and existing_lower[hk.lower()] != hk:
                    del self.session.headers[existing_lower[hk.lower()]]
                req_headers[hk] = hv

        use_stateful = self._stateful if stateful is None else stateful
        if use_stateful:
            req_headers["X-sap-adt-sessiontype"] = "stateful"

        upper_method = method.upper()
        if require_csrf or upper_method in ("POST", "PUT", "DELETE", "PATCH"):
            if not self._csrf_token:
                self.fetch_csrf_token()
            req_headers["X-CSRF-Token"] = self._csrf_token or ""

        try:
            resp = self.session.request(
                method=upper_method,
                url=url,
                params=params,
                headers=req_headers,
                data=data,
                timeout=self._timeout(),
                allow_redirects=False,
            )
        except requests.exceptions.SSLError as exc:
            raise ADTSessionError(f"SSL failure on {upper_method} {path}: {exc}", category="SSL_FAILURE") from exc
        except requests.exceptions.Timeout as exc:
            raise ADTSessionError(f"Timeout on {upper_method} {path}: {exc}", category="NETWORK_FAILURE") from exc
        except requests.exceptions.ConnectionError as exc:
            raise ADTSessionError(f"Network connection failure on {upper_method} {path}: {exc}", category="NETWORK_FAILURE") from exc

        if 300 <= resp.status_code < 400:
            raise ADTSessionError(
                f"Unexpected HTTP redirect ({resp.status_code}) on {upper_method} {path}; blocked to protect credentials.",
                category="HOST_SECURITY_BLOCK",
            )

        # Retry once if CSRF token expired (HTTP 403 with CSRF header hint)
        if (
            resp.status_code == 403
            and upper_method in ("POST", "PUT", "DELETE", "PATCH")
            and "csrf" in (resp.headers.get("x-csrf-token", "") + resp.text).lower()
        ):
            logger.info("Refreshing expired ADT CSRF token and retrying %s %s", upper_method, path)
            req_headers["X-CSRF-Token"] = self.fetch_csrf_token()
            resp = self.session.request(
                method=upper_method,
                url=url,
                params=params,
                headers=req_headers,
                data=data,
                timeout=self._timeout(),
                allow_redirects=False,
            )
        return resp
