"""Application configuration and secret-safe settings management."""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Always resolve project root and backend root regardless of process CWD
BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = Path(__file__).resolve().parents[3]
PROJECT_ENV_PATH = PROJECT_ROOT / ".env"
BACKEND_ENV_PATH = BACKEND_ROOT / ".env"
PARENT_ENV_PATH = PROJECT_ROOT.parent / ".env"
PROJECT_ENV_EXAMPLE_PATH = PROJECT_ROOT / ".env.example"


class Settings(BaseSettings):
    """Typed environment settings for S3D ADT, Gemini LLM, and runtime behavior."""

    model_config = SettingsConfigDict(
        env_file=(
            str(PARENT_ENV_PATH),
            str(BACKEND_ENV_PATH),
            str(PROJECT_ENV_PATH),
        ),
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
    gemini_fallback_models: str = Field(default="gemini-3.6-flash,gemini-3.8-flash")

    def gemini_model_candidates(self) -> list[str]:
        """Return deduplicated ordered Gemini model priority list."""
        primary = (getattr(self, "gemini_model", "") or "").strip() or "gemini-3.5-flash"
        raw_fb = (self.gemini_fallback_models or "").split(",")
        out = [primary]
        for m in raw_fb:
            ms = m.strip()
            if ms and ms not in out:
                out.append(ms)
        return out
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
    gemini_model: str = Field(default="gemini-3.8-flash")
    analysis_mode: str = Field(default="AUTO")  # AUTO | DETERMINISTIC
    allow_gemini_metadata: bool = Field(default=True)
    gemini_metadata_authorized: bool = Field(default=True)
    gemini_max_requests_per_workflow: int = Field(default=30, ge=1, le=200)
    gemini_max_tokens_per_workflow: int = Field(default=250000, ge=1000, le=5000000)
    gemini_max_output_tokens: int = Field(default=8192, ge=256, le=65536)
    gemini_retry_max_attempts: int = Field(default=3, ge=0, le=6)
    gemini_max_concurrency: int = Field(default=1, ge=1, le=4)
    gemini_thinking_budget: int = Field(default=2048, ge=0, le=24576)

    # Runtime
    backend_host: str = Field(default="127.0.0.1")
    backend_port: int = Field(default=8000)
    frontend_origin: str = Field(default="http://localhost:5173")
    sqlite_db_path: str = Field(default="./data/cds_cube_agent.db")
    auto_correction_max_attempts: int = Field(default=3, ge=1, le=10)
    ddic_max_depth: int = Field(default=2, ge=1, le=5)
    ddic_max_requests: int = Field(default=20, ge=5, le=100)
    metadata_cache_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    gemini_timeout_seconds: int = Field(default=120, ge=5, le=300)

    @staticmethod
    def env_file_status() -> dict[str, object]:
        active_env: Optional[Path] = None
        if PROJECT_ENV_PATH.exists():
            active_env = PROJECT_ENV_PATH
        elif BACKEND_ENV_PATH.exists():
            active_env = BACKEND_ENV_PATH
        elif PARENT_ENV_PATH.exists():
            active_env = PARENT_ENV_PATH
        return {
            "project_root": str(PROJECT_ROOT),
            "project_env_path": str(PROJECT_ENV_PATH),
            "project_env_exists": PROJECT_ENV_PATH.exists(),
            "env_file_exists": active_env is not None,
            "active_env_path": str(active_env) if active_env else None,
            "env_example_path": str(PROJECT_ENV_EXAMPLE_PATH),
        }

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

    def missing_gemini_fields(self) -> list[str]:
        """Return missing or disabled Gemini configuration variables."""
        missing: list[str] = []
        if not self.gemini_api_key.strip():
            missing.append("GEMINI_API_KEY")
        if not self.gemini_model.strip():
            missing.append("GEMINI_MODEL")
        if not self.allow_gemini_metadata:
            missing.append("ALLOW_GEMINI_METADATA=true")
        if not self.gemini_metadata_authorized:
            missing.append("GEMINI_METADATA_AUTHORIZED=true")
        return missing

    def gemini_status(self) -> str:
        """Return safe Gemini readiness classification."""
        if self.analysis_mode.strip().upper() == "DETERMINISTIC":
            return "EXPLICIT_DETERMINISTIC_MODE"
        if not self.allow_gemini_metadata:
            return "DISABLED_BY_POLICY"
        if not self.gemini_metadata_authorized:
            return "METADATA_NOT_AUTHORIZED"
        if not self.gemini_api_key.strip():
            return "API_KEY_MISSING"
        if not self.gemini_model.strip():
            return "MODEL_MISSING"
        return "READY"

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
        """Resolve SQLite path relative to project root when relative, and ensure parent dir exists."""
        path = Path(self.sqlite_db_path)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def configuration_instructions(self) -> list[str]:
        """Return secret-free instructions when .env or credentials are missing."""
        env_info = self.env_file_status()
        missing_sap = self.missing_sap_connection_fields()
        missing_gem = self.missing_gemini_fields()
        notes: list[str] = []
        if not env_info["env_file_exists"]:
            notes.append(
                f"Create '{env_info['project_env_path']}' by copying '{env_info['env_example_path']}' "
                "(copy .env.example .env) and fill in your SAP S3D and Gemini settings."
            )
        if missing_sap:
            notes.append(
                f"Set required SAP connection variables in .env: {', '.join(missing_sap)}."
            )
        if missing_gem:
            notes.append(
                f"Configure Gemini LLM variables in .env for live LLM mode: {', '.join(missing_gem)}."
            )
        if notes:
            notes.append("After updating .env, restart the backend (or click Reload Config) and resume the workflow.")
        return notes

    def redacted_summary(self) -> dict[str, object]:
        """Return configuration summary safe for logs and UI responses."""
        env_info = self.env_file_status()
        missing_sap = self.missing_sap_connection_fields()
        gem_status = self.gemini_status()
        return {
            **env_info,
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
            "sap_connection_ready": len(missing_sap) == 0,
            "sap_package": self.sap_package or None,
            "sap_transport_request": self.sap_transport_request or None,
            "gemini_configured": bool(self.gemini_api_key.strip()),
            "gemini_model": self.gemini_model.strip() or "gemini-3.8-flash",
            "analysis_mode": self.analysis_mode.strip().upper(),
            "allow_gemini_metadata": self.allow_gemini_metadata,
            "gemini_metadata_authorized": self.gemini_metadata_authorized,
            "gemini_max_requests_per_workflow": self.gemini_max_requests_per_workflow,
            "gemini_max_tokens_per_workflow": self.gemini_max_tokens_per_workflow,
            "gemini_max_output_tokens": self.gemini_max_output_tokens,
            "gemini_retry_max_attempts": self.gemini_retry_max_attempts,
            "gemini_max_concurrency": self.gemini_max_concurrency,
            "gemini_status": gem_status,
            "missing_gemini_fields": self.missing_gemini_fields(),
            "candidate_ports": self.candidate_ports_for_instance(),
            "missing_connection_fields": missing_sap,
            "configuration_instructions": self.configuration_instructions(),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()


def reload_settings() -> Settings:
    """Reload .env from project root (or fallback root) and clear Settings cache."""
    env_files = [str(p) for p in (PARENT_ENV_PATH, BACKEND_ENV_PATH, PROJECT_ENV_PATH) if p.exists()]
    get_settings.cache_clear()
    return Settings(_env_file=env_files or None)
