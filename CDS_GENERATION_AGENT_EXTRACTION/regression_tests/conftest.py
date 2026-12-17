"""Offline pytest safeguards preventing accidental live SAP network connections."""

from __future__ import annotations

import os
import socket
import pytest


_ALLOWED_OFFLINE_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver", "testclient"}


@pytest.fixture(autouse=True)
def offline_sap_network_guard(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail immediately if an offline test attempts outbound network TCP/HTTP calls (e.g. SAP S3D)."""
    live_enabled = (
        os.environ.get("SAP_RUN_LIVE_TESTS", "").lower() == "true"
        or os.environ.get("SAP_LIVE_TEST", "").lower() == "true"
    )
    read_only = os.environ.get("SAP_LIVE_READ_ONLY", "true").lower() == "true"
    is_live_node = bool(
        request.node.get_closest_marker("live_sap")
        or request.node.name == "test_live_s3d_read_only_connection"
    )
    if live_enabled and read_only and is_live_node:
        return

    orig_connect = socket.socket.connect

    def _guarded_connect(self_sock, address):  # type: ignore[no-untyped-def]
        host = str(address[0]).lower() if isinstance(address, (tuple, list)) and address else ""
        if host and host not in _ALLOWED_OFFLINE_HOSTS:
            raise AssertionError(
                f"OFFLINE_NETWORK_GUARD: Unexpected outbound TCP connect to '{address}' "
                f"from offline test '{request.node.nodeid}'. Mock the transport layer cleanly."
            )
        return orig_connect(self_sock, address)

    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)

    try:
        import requests
        orig_request = requests.Session.request

        def _guarded_http_request(self_sess, method, url, *args, **kwargs):  # type: ignore[no-untyped-def]
            from urllib.parse import urlparse
            host = (urlparse(str(url)).hostname or "").lower()
            if host and host not in _ALLOWED_OFFLINE_HOSTS:
                raise AssertionError(
                    f"OFFLINE_NETWORK_GUARD: Unexpected outbound HTTP {method} to '{url}' "
                    f"from offline test '{request.node.nodeid}'. Mock the transport layer cleanly."
                )
            return orig_request(self_sess, method, url, *args, **kwargs)

        monkeypatch.setattr(requests.Session, "request", _guarded_http_request)
    except Exception:
        pass
