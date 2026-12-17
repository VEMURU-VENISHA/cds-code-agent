"""ReleaseContextService: Builds and verifies S/4HANA 2023/2025 ReleaseContext."""

from datetime import datetime, timezone
from typing import Any, Literal, Optional

from app.knowledge.unified_loader import UnifiedKnowledgeLoader
from app.models.release import ReleaseContext


_RELEASE_FEATURES: dict[str, dict[str, list[str]]] = {
    "2023": {
        "supported_cds_features": [
            "define_view_entity",
            "define_transient_view_entity_analytical_query",
            "provider_contract_analytical_query",
            "aggregation_default",
            "currency_conversion",
            "unit_conversion",
            "curr_to_decfloat_amount",
            "get_numeric_value",
            "typed_literals",
            "dcl_access_control",
        ],
        "supported_analytical_query_types": [
            "TRANSIENT_ANALYTICAL_QUERY_PROJECTION",
            "CLASSIC_ANALYTICAL_QUERY_DDIC_VIEW",
        ],
    },
    "2025": {
        "supported_cds_features": [
            "define_view_entity",
            "define_transient_view_entity_analytical_query",
            "provider_contract_analytical_query",
            "aggregation_default",
            "currency_conversion",
            "unit_conversion",
            "curr_to_decfloat_amount",
            "get_numeric_value",
            "typed_literals",
            "dcl_access_control",
        ],
        "supported_analytical_query_types": [
            "TRANSIENT_ANALYTICAL_QUERY_PROJECTION",
        ],
    },
}


class ReleaseContextService:
    """Builds centralized, honest ReleaseContext without conflating 2023 and 2025 systems."""

    def __init__(self, loader: Optional[UnifiedKnowledgeLoader] = None) -> None:
        self.loader = loader or UnifiedKnowledgeLoader()

    @staticmethod
    def normalize_release(raw_release: Optional[str]) -> Literal["2023", "2025"]:
        text = str(raw_release or "").strip()
        if "2025" in text or "816" in text or "109" in text:
            return "2025"
        return "2023"

    def build_context(
        self,
        selected_release: str = "2023",
        connection_result: Optional[dict[str, Any]] = None,
        sap_system_id: str = "S3D",
        sap_client: str = "",
        sap_live_read_only: bool = True,
    ) -> ReleaseContext:
        norm_selected = self.normalize_release(selected_release)
        feature_info = _RELEASE_FEATURES[norm_selected]
        evidence: list[str] = [
            f"Knowledge source mode: {self.loader.source_mode}",
            f"Target S/4HANA release selected by user: {norm_selected}",
        ]

        if not connection_result or not connection_result.get("connected"):
            reason = "SAP S3D is not connected; running offline target-release generation only."
            if connection_result and connection_result.get("message"):
                reason = f"SAP S3D unavailable ({connection_result.get('message')}); offline target-release mode."
            evidence.append(reason)
            return ReleaseContext(
                selected_release=norm_selected,
                detected_release="UNKNOWN",
                sap_system_id=sap_system_id,
                sap_client=sap_client,
                adt_capabilities={},
                metadata_access_permitted=False,
                deployment_permitted=False,
                supported_cds_features=feature_info["supported_cds_features"],
                supported_analytical_query_types=feature_info["supported_analytical_query_types"],
                compatibility_status="OFFLINE_TARGET_ONLY",
                live_deployment_allowed=False,
                mismatch_reason=reason,
                evidence=evidence,
                verified_at=datetime.now(timezone.utc),
            )

        rel_details = connection_result.get("release_details") or {}
        detected_raw = str(
            rel_details.get("sap_release")
            or connection_result.get("sap_release")
            or "UNKNOWN"
        )
        sap_basis = str(rel_details.get("sap_basis") or "")
        s4core = str(rel_details.get("s4core") or "")
        support_pkg = str(rel_details.get("support_package") or rel_details.get("s4core_sp") or "")
        installed = list(rel_details.get("components") or rel_details.get("installed_components") or [])
        services = dict(connection_result.get("services") or {})
        metadata_ok = bool(services.get("repository_search", True) and services.get("ddls_sources", True))
        deploy_ok = (not sap_live_read_only) and metadata_ok

        detected_norm: Optional[str] = None
        if "2025" in detected_raw or sap_basis.startswith("816"):
            detected_norm = "2025"
        elif "2023" in detected_raw or sap_basis.startswith("758") or s4core.startswith("108"):
            detected_norm = "2023"
        elif "2022" in detected_raw or sap_basis.startswith("757") or s4core.startswith("107"):
            detected_norm = "2022"
        elif "2021" in detected_raw or sap_basis.startswith("756") or s4core.startswith("106"):
            detected_norm = "2021"

        if detected_norm is None:
            compat_status: Literal[
                "COMPATIBLE", "OFFLINE_TARGET_ONLY", "RELEASE_MISMATCH", "INCOMPATIBLE", "UNKNOWN"
            ] = "UNKNOWN"
            live_deploy = False
            mismatch_reason = (
                f"Connected SAP release '{detected_raw}' could not be conclusively matched to S/4HANA {norm_selected}; "
                "live deployment blocked."
            )
        elif detected_norm == norm_selected:
            compat_status = "COMPATIBLE"
            live_deploy = deploy_ok
            mismatch_reason = None if deploy_ok else "SAP_LIVE_READ_ONLY=true blocks live deployment."
        else:
            compat_status = "RELEASE_MISMATCH"
            live_deploy = False
            mismatch_reason = (
                f"Selected target release S/4HANA {norm_selected} differs from connected system release "
                f"'{detected_raw}' (SAP_BASIS={sap_basis}, S4CORE={s4core}). Offline target generation is permitted, "
                "but live deployment is blocked and 2023 metadata does not prove 2025 runtime compatibility."
            )

        evidence.append(
            f"Connected system={connection_result.get('system_id', sap_system_id)} client={sap_client} "
            f"detected={detected_raw} SAP_BASIS={sap_basis} S4CORE={s4core}"
        )

        return ReleaseContext(
            selected_release=norm_selected,
            detected_release=detected_raw,
            sap_system_id=str(connection_result.get("system_id") or sap_system_id),
            sap_client=sap_client,
            sap_basis=sap_basis,
            s4core=s4core,
            support_package=support_pkg,
            installed_components=installed,
            adt_capabilities=services,
            metadata_access_permitted=metadata_ok,
            deployment_permitted=deploy_ok,
            supported_cds_features=feature_info["supported_cds_features"],
            supported_analytical_query_types=feature_info["supported_analytical_query_types"],
            compatibility_status=compat_status,
            live_deployment_allowed=live_deploy,
            mismatch_reason=mismatch_reason,
            evidence=evidence,
            verified_at=datetime.now(timezone.utc),
        )
