"""Application configuration and secret-safe settings management."""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed environment settings for S3D ADT, Gemini LLM, and runtime behavior."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # SAP ADT Connector
    sap_connector_enabled: bool = Field(default=True)
    sap_connector_type: str = Field(default="adt")

    sap_system_id: str = Field(default="S3D")
    sap_application_server: str = Field(default="10.56.7.4")
    sap_instance_number: str = Field(default="01")
    sap_hostname: str = Field(default="YAWSS4HDEV.sapyash.com")
    sap_http_port: int = Field(default=8001)
    sap_https_port: int = Field(default=44301)

    sap_base_url: str = Field(default="https://YAWSS4HDEV.sapyash.com:44301")
    sap_client: str = Field(default="")
    sap_username: str = Field(default="")
    sap_password: str = Field(default="")
    sap_language: str = Field(default="EN")

    sap_release: str = Field(default="")
    sap_verify_ssl: bool = Field(default=True)
    sap_live_read_only: bool = Field(default=True)

    sap_connect_timeout_seconds: int = Field(default=15, ge=1, le=120)
    sap_request_timeout_seconds: int = Field(default=60, ge=5, le=300)

    sap_package: str = Field(default="")
    sap_transport_request: str = Field(default="")

    # LLM (Gemini)
    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-2.5-flash")
    analysis_mode: str = Field(default="AUTO")  # AUTO | DETERMINISTIC
    allow_gemini_metadata: bool = Field(default=True)
    gemini_metadata_authorized: bool = Field(default=True)

    # Runtime
    backend_host: str = Field(default="127.0.0.1")
    backend_port: int = Field(default=8000)
    frontend_origin: str = Field(default="http://localhost:5173")
    sqlite_db_path: str = Field(default="./data/cds_cube_agent.db")
    auto_correction_max_attempts: int = Field(default=3, ge=1, le=10)
    ddic_max_depth: int = Field(default=2, ge=1, le=5)
    ddic_max_requests: int = Field(default=20, ge=5, le=100)
    metadata_cache_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    gemini_timeout_seconds: int = Field(default=30, ge=5, le=120)

    def missing_sap_connection_fields(self) -> list[str]:
        """Return list of required SAP connection fields that are currently empty."""
        missing: list[str] = []
        if not self.sap_base_url.strip():
            missing.append("SAP_BASE_URL")
        if not self.sap_client.strip():
            missing.append("SAP_CLIENT")
        if not self.sap_username.strip():
            missing.append("SAP_USERNAME")
        if not self.sap_password.strip():
            missing.append("SAP_PASSWORD")
        return missing

    def is_sap_write_configured(self) -> bool:
        """True only when read-only mode is disabled and package/transport are set."""
        return (
            not self.sap_live_read_only
            and bool(self.sap_package.strip())
            and bool(self.sap_transport_request.strip())
            and len(self.missing_sap_connection_fields()) == 0
        )

    def candidate_ports_for_instance(self) -> dict[str, int]:
        """Return conventional SAP ports derived from instance number (unverified)."""
        inst = self.sap_instance_number.strip().zfill(2)
        suffix = inst[-2:] if inst.isdigit() else "01"
        return {
            "http_candidate": int(f"80{suffix}"),
            "https_candidate": int(f"443{suffix}"),
            "sapgui_dispatcher_candidate": int(f"32{suffix}"),
        }

    def resolved_db_path(self) -> Path:
        """Resolve SQLite path and ensure parent directory exists."""
        path = Path(self.sqlite_db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def redacted_summary(self) -> dict[str, object]:
        """Return configuration summary safe for logs and UI responses."""
        return {
            "sap_connector_enabled": self.sap_connector_enabled,
            "sap_connector_type": self.sap_connector_type,
            "sap_system_id": self.sap_system_id,
            "sap_application_server": self.sap_application_server,
            "sap_instance_number": self.sap_instance_number,
            "sap_hostname": self.sap_hostname,
            "sap_http_port": self.sap_http_port,
            "sap_https_port": self.sap_https_port,
            "sap_base_url": self.sap_base_url or None,
            "sap_client": self.sap_client or None,
            "sap_username_configured": bool(self.sap_username.strip()),
            "sap_password_configured": bool(self.sap_password.strip()),
            "sap_language": self.sap_language,
            "sap_release": self.sap_release or "UNKNOWN",
            "sap_verify_ssl": self.sap_verify_ssl,
            "sap_live_read_only": self.sap_live_read_only,
            "sap_package": self.sap_package or None,
            "sap_transport_request": self.sap_transport_request or None,
            "gemini_configured": bool(self.gemini_api_key.strip()),
            "gemini_model": self.gemini_model.strip() or "gemini-2.5-flash",
            "candidate_ports": self.candidate_ports_for_instance(),
            "missing_connection_fields": self.missing_sap_connection_fields(),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
