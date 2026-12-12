"""Functional validation and SAP data preview orchestration (never fabricates live SAP data)."""

from typing import Any

from app.config.settings import Settings
from app.connectors.adt_connector import SAPADTConnector
from app.models.common import CheckStatus
from app.models.planning import CubeGenerationPlan


class FunctionalTestRunner:
    """Runs data preview (when S3D connected) and analytical functional test checks."""

    def __init__(self, settings: Settings, connector: SAPADTConnector) -> None:
        self.settings = settings
        self.connector = connector

    def preview_cube(self, cube_name: str, row_count: int = 50) -> dict[str, Any]:
        missing = self.settings.missing_sap_connection_fields()
        if missing:
            return {
                "status": CheckStatus.BLOCKED.value,
                "cube_name": cube_name.upper(),
                "rows": [],
                "message": f"Data preview blocked: missing S3D connection settings ({', '.join(missing)}).",
                "limitation": "Raw SQL data preview alone does not test analytical OLAP query aggregation.",
            }
        try:
            res = self.connector.get_data_preview(cube_name, row_count=row_count)
            return {
                "status": CheckStatus.PASS.value,
                "cube_name": cube_name.upper(),
                "preview": res,
                "limitation": "Raw SQL data preview verifies row accessibility; analytical query aggregation requires BW/Analytical Engine execution.",
            }
        except Exception as exc:
            return {
                "status": CheckStatus.FAIL.value,
                "cube_name": cube_name.upper(),
                "rows": [],
                "message": f"SAP data preview failed: {exc}",
            }

    def run_functional_suite(
        self,
        cube_name: str,
        plan: CubeGenerationPlan | None = None,
        parameters: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Execute functional verification suite covering grain, currency/unit, sign, and preview checks."""
        cases: list[dict[str, Any]] = []
        missing = self.settings.missing_sap_connection_fields()
        sap_ready = len(missing) == 0

        # Static/plan-level analytical checks + live SAP preview checks
        if plan:
            cases.append(
                {
                    "test_id": "FT_GRAIN_KEYS",
                    "name": "Source record grain & key alignment",
                    "status": CheckStatus.PASS.value if plan.keys else CheckStatus.WARNING.value,
                    "detail": f"Grain '{plan.grain}' backed by {len(plan.keys)} key field(s).",
                }
            )
            cases.append(
                {
                    "test_id": "FT_CURRENCY_COMPAT",
                    "name": "Currency reference & conversion consistency",
                    "status": CheckStatus.PASS.value if all(m.currency_reference for m in plan.measures if m.data_type == "CURR") else CheckStatus.WARNING.value,
                    "detail": "Every CURR measure binds to an explicit currency code field.",
                }
            )
            cases.append(
                {
                    "test_id": "FT_QUANTITY_COMPAT",
                    "name": "Quantity unit reference consistency",
                    "status": CheckStatus.PASS.value if all(m.quantity_reference for m in plan.measures if m.data_type == "QUAN") else CheckStatus.WARNING.value,
                    "detail": "Every QUAN measure binds to an explicit unit of measure field.",
                }
            )
            cases.append(
                {
                    "test_id": "FT_PARAMETER_VALUES",
                    "name": "Parameterized Cube input check",
                    "status": CheckStatus.PASS.value if (not plan.parameters or parameters) else CheckStatus.NOT_RUN.value,
                    "detail": (
                        "Cube is non-parameterized."
                        if not plan.parameters
                        else f"Requires test parameter values for {[p.name for p in plan.parameters]}."
                    ),
                }
            )

        live_tests = [
            ("FT_SAP_DATA_PREVIEW", "Live S3D data preview execution"),
            ("FT_REVENUE_COST_RECON", "Revenue & cost reconciliation against Basic View"),
            ("FT_DUPLICATE_ROW_CHECK", "Duplicate grain row check on live S3D data"),
            ("FT_SIGN_CANCELLATION", "Sign & cancellation handling verification"),
            ("FT_AUTH_DCL_BEHAVIOR", "Authorization / DCL behavior verification"),
        ]
        if not sap_ready:
            for tid, tname in live_tests:
                cases.append(
                    {
                        "test_id": tid,
                        "name": tname,
                        "status": CheckStatus.BLOCKED.value,
                        "detail": f"Requires live S3D connection (missing: {', '.join(missing)}).",
                    }
                )
        else:
            preview = self.preview_cube(cube_name, row_count=20)
            cases.append(
                {
                    "test_id": "FT_SAP_DATA_PREVIEW",
                    "name": "Live S3D data preview execution",
                    "status": preview["status"],
                    "detail": preview.get("message") or "Live data preview returned rows.",
                }
            )
            for tid, tname in live_tests[1:]:
                cases.append(
                    {
                        "test_id": tid,
                        "name": tname,
                        "status": CheckStatus.NOT_RUN.value,
                        "detail": "Available for manual/analytical query verification in S3D Eclipse ADT / RSRT.",
                    }
                )

        return {
            "cube_name": cube_name.upper(),
            "sap_connected": sap_ready,
            "cases": cases,
            "limitation": "Analytical aggregation and DCL row-level enforcement cannot be fully verified by raw SQL preview alone.",
        }
