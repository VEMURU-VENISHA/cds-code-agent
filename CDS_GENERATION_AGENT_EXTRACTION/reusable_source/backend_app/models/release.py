"""Release-aware context models for S/4HANA 2023 and 2025."""

from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class ReleaseContext(BaseModel):
    """Centralized release and system compatibility context propagated across all stages."""

    selected_release: Literal["2023", "2025"] = "2023"
    detected_release: str = "UNKNOWN"
    sap_system_id: str = "S3D"
    sap_client: str = ""
    sap_basis: str = ""
    s4core: str = ""
    support_package: str = ""
    installed_components: list[dict[str, Any]] = Field(default_factory=list)
    adt_capabilities: dict[str, bool] = Field(default_factory=dict)
    metadata_access_permitted: bool = False
    deployment_permitted: bool = False
    knowledge_version: str = "1.0.0"
    supported_cds_features: list[str] = Field(default_factory=list)
    supported_analytical_query_types: list[str] = Field(default_factory=list)
    compatibility_status: Literal[
        "COMPATIBLE",
        "OFFLINE_TARGET_ONLY",
        "RELEASE_MISMATCH",
        "INCOMPATIBLE",
        "UNKNOWN",
    ] = "OFFLINE_TARGET_ONLY"
    live_deployment_allowed: bool = False
    mismatch_reason: Optional[str] = None
    evidence: list[str] = Field(default_factory=list)
    verified_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
