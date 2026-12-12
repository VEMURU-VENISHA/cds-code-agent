"""Cross-layer validation across Basic, Cube, and Consumption CDS artifacts."""

import re
from typing import Any

from app.models.planning import CubeGenerationPlan, GeneratedCubeArtifact


class CrossLayerValidator:
    """Validates dependency order, KPI coverage, and forbidden expressions across CDS layers."""

    @staticmethod
    def validate(
        basic_artifact: GeneratedCubeArtifact,
        cube_artifact: GeneratedCubeArtifact,
        consumption_artifact: GeneratedCubeArtifact,
        plan: CubeGenerationPlan,
    ) -> dict[str, Any]:
        errors: list[str] = []
        warnings: list[str] = []

        if "@VDM.viewType: #BASIC" not in basic_artifact.ddl_code:
            errors.append("Basic CDS artifact is missing @VDM.viewType: #BASIC.")

        for layer_name, ddl in (
            ("Basic", basic_artifact.ddl_code),
            ("Cube", cube_artifact.ddl_code),
            ("Consumption", consumption_artifact.ddl_code),
        ):
            if re.search(r"^\s*@[^\n]+,\s*$", ddl, re.MULTILINE):
                errors.append(f"{layer_name} CDS contains an invalid trailing comma after an annotation.")

        for ref in re.findall(r"@Semantics\.(?:amount\.currencyCode|quantity\.unitOfMeasure)\s*:\s*'([^']+)'", basic_artifact.ddl_code):
            if not re.search(rf"\bas\s+{re.escape(ref)}\b", basic_artifact.ddl_code):
                errors.append(f"Basic CDS references '{ref}' in @Semantics annotation, but '{ref}' is not projected.")

        if f"as select from {basic_artifact.cube_name}" not in cube_artifact.ddl_code:
            errors.append(
                f"Cube CDS '{cube_artifact.cube_name}' must select from generated Basic '{basic_artifact.cube_name}'."
            )

        if f"as projection on {cube_artifact.cube_name}" not in consumption_artifact.ddl_code:
            errors.append(f"Consumption CDS does not project on Cube '{cube_artifact.cube_name}'.")

        if "NDIV0(" in basic_artifact.ddl_code.upper() or "NDIV0(" in cube_artifact.ddl_code.upper():
            errors.append("NDIV0 is forbidden in Basic/Cube ABAP CDS select lists.")

        for spec in getattr(plan, "deferred_kpi_specs", []) or []:
            kpi = spec.get("kpi_name", "")
            if kpi and kpi not in consumption_artifact.ddl_code:
                errors.append(f"Deferred KPI '{kpi}' is missing from Consumption CDS.")

        return {
            "passed": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "activation_order": [
                basic_artifact.cube_name,
                cube_artifact.cube_name,
                consumption_artifact.cube_name,
            ],
        }
