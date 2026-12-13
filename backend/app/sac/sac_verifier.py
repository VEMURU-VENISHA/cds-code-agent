"""Dedicated SAP Analytics Cloud (SAC) compatibility & verification service (Phase 25)."""

from __future__ import annotations

from typing import Any, Optional

from app.config.settings import Settings
from app.connectors.adt_connector import SAPADTConnector
from app.knowledge.compatibility_engine import CompatibilityEngine
from app.models.planning import GeneratedObjectArtifact, MultiLayerArchitecturePlan, SACVerificationResult


class SACVerificationService:
    """Evaluates Consumption Query readiness for SAC Live Analytical (InA) consumption without Datasphere."""

    def __init__(
        self,
        settings: Settings,
        connector: Optional[SAPADTConnector] = None,
        compatibility: Optional[CompatibilityEngine] = None,
    ) -> None:
        self.settings = settings
        self.connector = connector
        self.compatibility = compatibility or CompatibilityEngine()

    def verify(
        self,
        *,
        consumption_artifact: Optional[GeneratedObjectArtifact],
        arch_plan: Optional[MultiLayerArchitecturePlan] = None,
        static_passed: bool = False,
        sap_syntax_passed: bool = False,
        query_activated: bool = False,
        analytical_engine_verified: bool = False,
        selected_release: str = "2023",
    ) -> SACVerificationResult:
        query_name = consumption_artifact.object_name if consumption_artifact else "UNGENERATED_QUERY"
        ddl = consumption_artifact.ddl_source if consumption_artifact else ""
        checks: list[dict[str, Any]] = []
        blockers: list[str] = []
        warnings: list[str] = []
        manual_steps: list[str] = []

        # 1. Analytical query type & provider contract checks
        is_transient = "provider contract analytical_query" in ddl.lower()
        qtype = "TRANSIENT_ANALYTICAL_QUERY_PROJECTION" if is_transient else "CLASSIC_ANALYTICAL_QUERY_DDIC_VIEW"
        qcompat = self.compatibility.check_query_type_compatibility(qtype, release=selected_release)
        has_query_ann = "@Analytics.query: true" in ddl
        has_vdm_cons = "@VDM.viewType: #CONSUMPTION" in ddl
        has_not_allowed = "@AccessControl.authorizationCheck: #NOT_ALLOWED" in ddl
        has_odata = "@OData.publish" in ddl
        has_datasphere = "@Datasphere" in ddl

        if not consumption_artifact:
            blockers.append("No Consumption Analytical Query artifact has been generated.")
        if is_transient:
            if not has_not_allowed:
                blockers.append("Transient analytical query must declare @AccessControl.authorizationCheck: #NOT_ALLOWED.")
            if not has_vdm_cons:
                warnings.append("Recommend declaring @VDM.viewType: #CONSUMPTION for S/4HANA VDM query classification.")
            if has_query_ann:
                blockers.append("Transient analytical projection view must NOT mix legacy '@Analytics.query: true'.")
        else:
            if not has_query_ann:
                blockers.append("Classic DDIC analytical query must declare '@Analytics.query: true'.")
            if not has_vdm_cons:
                warnings.append("Recommend declaring @VDM.viewType: #CONSUMPTION on classic analytical query.")
        if qtype == "CLASSIC_ANALYTICAL_QUERY_DDIC_VIEW" and selected_release == "2025":
            warnings.append("Classic DDIC analytical query is deprecated for new development in S/4HANA 2025; prefer transient view entity with provider contract analytical_query.")
        if has_datasphere:
            blockers.append("SAP Datasphere annotations are forbidden in S3D S/4HANA scope.")
        if has_odata:
            warnings.append("@OData.publish detected; SAC Live Analytical connection uses InA over analytical query rather than OData exposure.")

        checks.append({
            "check": "Analytical query type & release compatibility",
            "status": "PASS" if not blockers else "FAIL",
            "detail": f"query_type={qtype}, release={selected_release}, status={qcompat.get('status')}",
        })

        # 2. Cube dependency alignment
        deps_ok = bool(consumption_artifact and consumption_artifact.dependencies)
        checks.append({
            "check": "Cube dependency & provider alignment",
            "status": "PASS" if deps_ok else "WARNING",
            "detail": f"Projects on {consumption_artifact.dependencies if consumption_artifact else []}",
        })

        # 3. Live S3D query discoverability (only if activated & S3D connected)
        discoverable = False
        missing_sap = self.settings.missing_sap_connection_fields()
        if query_activated and not missing_sap and self.connector is not None:
            try:
                discoverable = self.connector.check_object_exists(query_name)
            except Exception as exc:
                warnings.append(f"Query discoverability check in S3D failed: {exc}")
        checks.append({
            "check": "SAP S3D analytical query discoverability",
            "status": "PASS" if discoverable else "PENDING",
            "detail": "Object discovered in S3D ADT" if discoverable else "Requires live activation in S3D.",
        })

        # 4. Direct SAC connection / discovery is OUT_OF_SCOPE of agent workflow
        sac_connected = False
        sac_retrieved = False
        sac_kpis_ok = False
        manual_steps.extend([
            f"Intended SAC live connection data source: '{query_name}' (SAC Live InA / Analytical Engine).",
            "Live SAC connectivity, discovery, and story execution are outside the CDS Generation Agent scope (OUT_OF_SCOPE / NOT_TESTED).",
        ])

        overall = "BLOCKED" if blockers else "OUT_OF_SCOPE"

        return SACVerificationResult(
            query_name=query_name,
            selected_release=selected_release,
            cds_query_generated=bool(consumption_artifact),
            static_analytical_validation_passed=static_passed,
            sap_syntax_validation_passed=sap_syntax_passed,
            query_activated=query_activated,
            analytical_engine_execution_verified=analytical_engine_verified,
            query_discoverability_verified=discoverable,
            sac_connection_available=sac_connected,
            sac_query_retrieval_verified=sac_retrieved,
            sac_kpi_results_verified=sac_kpis_ok,
            overall_status=overall,
            exposure_mechanism="SAC_LIVE_ANALYTICAL_INA",
            odata_required=False,
            checks=checks,
            manual_verification_steps=manual_steps,
            blockers=blockers,
            warnings=warnings,
        )
