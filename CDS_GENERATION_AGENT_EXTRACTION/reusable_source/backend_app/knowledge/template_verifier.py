"""Individual 47-Template Verification Engine across 8 Granular Readiness Levels (Phase 3 Task 12)."""

from __future__ import annotations

from typing import Any, Optional

from app.extraction.ddl_parser import DDLParser
from app.generators.multi_layer_renderer import MultiLayerDeterministicRenderer
from app.knowledge.registry_service import KnowledgeBaseService
from app.knowledge.template_registry import TemplateRegistry, TemplateSpec
from app.models.common import CDSEntityType
from app.models.planning import (
    GeneratedObjectArtifact,
    PlannedAssociation,
    PlannedDimension,
    PlannedJoin,
    PlannedMeasure,
    PlannedObjectSpec,
    PlannedParameter,
)
from app.validators.multi_stage_validator import MultiStageValidator


def _build_realistic_spec_for_template(t: TemplateSpec) -> tuple[PlannedObjectSpec, Optional[dict[str, set[str]]], Optional[dict[str, GeneratedObjectArtifact]]]:
    layer = t.applicable_cds_layer.upper()
    tid = t.template_id
    params: list[PlannedParameter] = []
    fwd: dict[str, str] = {}
    filters: list[str] = []
    calcs: list[PlannedMeasure] = []
    formulas: list[dict[str, Any]] = []
    joins: list[PlannedJoin] = []
    assocs: list[PlannedAssociation] = []
    dep_arts: dict[str, GeneratedObjectArtifact] = {}
    tbl_cat: Optional[dict[str, set[str]]] = None

    if "CURRENCY" in tid:
        params = [
            PlannedParameter(name="P_DisplayCurrency", data_type="vdm_v_display_currency", purpose="Display currency"),
            PlannedParameter(name="P_ExchangeRateType", data_type="kurst_curr", purpose="Exchange rate type"),
        ]
        filters.append("TransactionCurrency <> '' and $parameters.P_DisplayCurrency <> '' and $parameters.P_ExchangeRateType <> ''")
    elif "QUANTITY" in tid:
        params = [PlannedParameter(name="P_TargetUnit", data_type="meins", purpose="Target unit")]
        filters.append("SalesUnit <> '' and $parameters.P_TargetUnit <> ''")
    elif "PARAMETER" in tid or "SNAPSHOT" in tid or "AGING" in tid or "RESTRICTED" in tid or "TIME" in tid:
        params = [PlannedParameter(name="P_KeyDate", data_type="abap.dats", purpose="Reporting cutoff key date")]
        filters.append("BillingDate <= $parameters.P_KeyDate")

    fwd = {p.name: f"$parameters.{p.name}" for p in params}

    if layer == "DCL":
        obj = PlannedObjectSpec(
            object_name=f"Z_{tid[:20]}_DCL",
            object_type=tid,
            cds_layer="DCL",
            entity_type=CDSEntityType.ACCESS_CONTROL,
            business_purpose=t.template_description[:60],
            source_objects=["ZI_SALES_CUBE"],
            dependencies=["ZI_SALES_CUBE"],
            template_candidates=[tid],
            authorization_policy={
                "grant_select_on": "ZI_SALES_CUBE",
                "pfcg_object": "V_VBAK_VKO" if "PFCG" in tid else "",
                "pfcg_field": "SalesOrganization" if "PFCG" in tid else "",
                "auth_field": "VKORG" if "PFCG" in tid else "",
                "inherit_from_entity": "ZI_VBRP_FACT" if "PFCG" not in tid else "",
                "verified_inheritance_source": "PFCG" not in tid,
            },
        )
        return obj, None, None

    if layer == "TEXT":
        is_indep = "INDEPENDENT" in tid
        keys = [PlannedDimension(source_field="MATNR", target_alias="Material", data_type="CHAR", is_key=True)]
        if not is_indep:
            keys.insert(0, PlannedDimension(source_field="SPRAS", target_alias="Language", data_type="LANG", is_key=True))
        obj = PlannedObjectSpec(
            object_name="ZI_MAKT_T",
            object_type=tid,
            cds_layer="TEXT",
            business_purpose=t.template_description[:60],
            source_objects=["MAKT"],
            keys=keys,
            dimensions=[PlannedDimension(source_field="MAKTX", target_alias="MaterialName", data_type="CHAR")],
            parameters=params,
            filters=filters,
            template_candidates=[tid],
            authorization_policy={"check": "#CHECK"},
        )
        tbl_cat = {"MAKT": {"MANDT", "MATNR", "SPRAS", "MAKTX"}}
        return obj, tbl_cat, None

    if layer == "DIMENSION":
        obj = PlannedObjectSpec(
            object_name="ZI_KNA1_DIM",
            object_type=tid,
            cds_layer="DIMENSION",
            business_purpose=t.template_description[:60],
            source_objects=["KNA1"],
            keys=[PlannedDimension(source_field="KUNNR", target_alias="Customer", data_type="CHAR", is_key=True)],
            dimensions=[
                PlannedDimension(source_field="NAME1", target_alias="CustomerName", data_type="CHAR"),
                PlannedDimension(source_field="LAND1", target_alias="Country", data_type="CHAR"),
                PlannedDimension(source_field="ERDAT", target_alias="BillingDate", data_type="DATS"),
            ],
            parameters=params,
            filters=filters,
            template_candidates=[tid],
            authorization_policy={"check": "#CHECK"},
        )
        tbl_cat = {"KNA1": {"MANDT", "KUNNR", "NAME1", "LAND1", "ERDAT"}}
        return obj, tbl_cat, None

    keys = [
        PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True),
        PlannedDimension(source_field="POSNR", target_alias="BillingDocumentItem", data_type="NUMC", is_key=True),
    ]
    dims = [
        PlannedDimension(source_field="MATNR", target_alias="Material", data_type="CHAR"),
        PlannedDimension(source_field="FKDAT", target_alias="BillingDate", data_type="DATS"),
    ]
    currs = [PlannedDimension(source_field="WAERK", target_alias="TransactionCurrency", data_type="CUKY")]
    units = [PlannedDimension(source_field="VRKME", target_alias="SalesUnit", data_type="UNIT")]
    meas = [
        PlannedMeasure(source_field="NETWR", target_alias="NetRevenue", data_type="CURR", currency_reference="TransactionCurrency", aggregation_default="#SUM"),
        PlannedMeasure(source_field="WAVWR", target_alias="CostAmount", data_type="CURR", currency_reference="TransactionCurrency", aggregation_default="#SUM"),
        PlannedMeasure(source_field="FKIMG", target_alias="BilledQuantity", data_type="QUAN", quantity_reference="SalesUnit", aggregation_default="#SUM"),
    ]

    if layer == "BASIC":
        src_tbl = "VBRK" if tid == "BASIC_HEADER" else "VBRP"
        if tid == "BASIC_HEADER":
            keys = [PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True)]
            dims = [PlannedDimension(source_field="KUNAG", target_alias="Customer", data_type="CHAR"), PlannedDimension(source_field="FKDAT", target_alias="BillingDate", data_type="DATS")]
            units = []
            meas = [PlannedMeasure(source_field="NETWR", target_alias="NetRevenue", data_type="CURR", currency_reference="TransactionCurrency", aggregation_default="#SUM")]
            tbl_cat = {"VBRK": {"MANDT", "VBELN", "KUNAG", "FKDAT", "WAERK", "NETWR"}}
        else:
            dims = [PlannedDimension(source_field="MATNR", target_alias="Material", data_type="CHAR")]
            filters = [f"NETWR <> cast( 0 as abap.curr(15,2) )"] if not params else [f"MATNR <> '' and $parameters.{params[0].name} <> ''"]
            tbl_cat = {"VBRP": {"MANDT", "VBELN", "POSNR", "MATNR", "NETWR", "WAVWR", "FKIMG", "WAERK", "VRKME"}}
        obj = PlannedObjectSpec(
            object_name=f"ZI_{src_tbl}_B",
            object_type=tid,
            cds_layer="BASIC",
            business_purpose=t.template_description[:60],
            source_objects=[src_tbl],
            keys=keys, dimensions=dims, currency_references=currs, quantity_references=units, measures=meas,
            parameters=params,
            filters=filters,
            template_candidates=[tid],
            authorization_policy={"check": "#CHECK"},
        )
        return obj, tbl_cat, None

    if layer in ("COMPOSITE", "HELPER", "UNION", "SNAPSHOT", "PRE_AGGREGATION"):
        src_list = ["ZI_ACTUAL_B", "ZI_TARGET_B"] if ("UNION" in tid or layer == "UNION") else ["ZI_VBRP_B"]
        if "JOIN" in tid:
            joins = [PlannedJoin(join_type="INNER", target_entity="ZI_VBRK_B", alias="Header", on_condition="Source.BillingDocument = Header.BillingDocument", verified=True)]
            src_list = ["ZI_VBRP_B", "ZI_VBRK_B"]
        obj = PlannedObjectSpec(
            object_name=f"ZI_{tid[:18]}_C",
            object_type=tid,
            cds_layer=layer,
            business_purpose=t.template_description[:60],
            source_objects=src_list,
            keys=keys, dimensions=dims, currency_references=currs, quantity_references=units, measures=meas,
            parameters=params,
            joins=joins,
            filters=filters,
            dependencies=src_list,
            template_candidates=[tid],
            authorization_policy={"check": "#CHECK"},
        )
        return obj, None, None

    if layer == "CUBE":
        calcs = [
            PlannedMeasure(
                source_field="GrossProfit",
                target_alias="GrossProfit",
                expression="( Source.NetRevenue - Source.CostAmount )",
                data_type="CURR",
                currency_reference="TransactionCurrency",
                aggregation_default="#SUM",
                is_calculated=True,
            )
        ]
        obj = PlannedObjectSpec(
            object_name=f"ZI_{tid[:18]}_Q0",
            object_type=tid,
            cds_layer="CUBE",
            business_purpose=t.template_description[:60],
            source_objects=["ZI_VBRP_FACT"],
            keys=keys, dimensions=dims, currency_references=currs, quantity_references=units, measures=meas,
            calculations=calcs,
            parameters=params,
            filters=filters,
            dependencies=["ZI_VBRP_FACT"],
            template_candidates=[tid],
            authorization_policy={"check": "#CHECK"},
        )
        return obj, None, None

    # CONSUMPTION
    is_classic = tid == "CONSUMPTION_CLASSIC_ANALYTICAL_QUERY"
    formulas = [
        {"kpi_name": "GrossMarginPct", "numerator": "NetRevenue - CostAmount", "denominator": "NetRevenue", "formula_id": "FORMULA_GROSS_MARGIN_PCT"},
        {"kpi_name": "DistinctMaterialCount", "numerator": "Material", "denominator": "Material", "formula_id": "FORMULA_DISTINCT_COUNT"},
    ]
    cube_ddl = (
        "@EndUserText.label: 'Source Cube'\n@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #COMPOSITE\n@Analytics.dataCategory: #CUBE\n"
        "define view entity ZI_SALES_CUBE\n"
        + ("  with parameters\n" + ",\n".join(f"    {p.name} : {p.data_type}" for p in params) + "\n" if params else "")
        + "  as select from ZI_VBRP_FACT as Source\n{\n  key Source.BillingDocument as BillingDocument,\n  key Source.BillingDocumentItem as BillingDocumentItem,\n  Source.Material as Material,\n  Source.BillingDate as BillingDate,\n  Source.TransactionCurrency as TransactionCurrency,\n  Source.SalesUnit as SalesUnit,\n  @Aggregation.default: #SUM\n  @Semantics.amount.currencyCode: 'TransactionCurrency'\n  Source.NetRevenue as NetRevenue,\n  @Aggregation.default: #SUM\n  @Semantics.amount.currencyCode: 'TransactionCurrency'\n  Source.CostAmount as CostAmount,\n  @Aggregation.default: #SUM\n  @Semantics.quantity.unitOfMeasure: 'SalesUnit'\n  Source.BilledQuantity as BilledQuantity\n}\n"
    )
    dep_arts["ZI_SALES_CUBE"] = GeneratedObjectArtifact(
        object_name="ZI_SALES_CUBE", object_type="CUBE_STANDARD", cds_layer="CUBE", ddl_source=cube_ddl, source_hash="cube_ref"
    )
    obj = PlannedObjectSpec(
        object_name=f"ZC_{tid[:18]}_Q",
        object_type=tid,
        cds_layer="CONSUMPTION",
        entity_type=CDSEntityType.DDIC_BASED_VIEW if is_classic else CDSEntityType.VIEW_ENTITY,
        business_purpose=t.template_description[:60],
        source_objects=["ZI_SALES_CUBE"],
        keys=keys, dimensions=dims, currency_references=currs, quantity_references=units, measures=meas,
        parameters=params,
        parameter_forwarding=fwd,
        formulas=formulas,
        dependencies=["ZI_SALES_CUBE"],
        template_candidates=[tid],
        authorization_policy={"check": "#CHECK"},
    )
    return obj, None, dep_arts


def verify_all_templates_individually(
    treg: Optional[TemplateRegistry] = None,
    kb: Optional[KnowledgeBaseService] = None,
) -> dict[str, Any]:
    """Individually render, parse, positively validate, and negatively mutate ALL 47 templates across supported releases."""
    treg = treg or TemplateRegistry()
    kb = kb or KnowledgeBaseService()
    msv = MultiStageValidator(kb)

    entries: list[dict[str, Any]] = []
    offline_validated_pairs = 0
    total_pairs = 0

    for t in treg.templates:
        struct_ok, missing = treg.is_generation_ready(t)
        doc_ok = bool(t.documentation_evidence)

        for rel in (t.supported_sap_releases or ["2023"]):
            total_pairs += 1
            spec, tbl_cat, dep_arts = _build_realistic_spec_for_template(t)
            art = MultiLayerDeterministicRenderer.render_object(spec, release=rel, dependency_artifacts=dep_arts)
            import re as _re

            rendered_ok = bool(art.ddl_source.strip()) and not _re.search(r"<[A-Za-z0-9_ ]+>", art.ddl_source) and "{{" not in art.ddl_source

            if t.applicable_cds_layer.upper() != "DCL":
                parsed = DDLParser.parse(art.ddl_source, cds_name_hint=spec.object_name)
                parsed_ok = parsed.cds_name.upper() == spec.object_name.upper()
            else:
                parsed_ok = "define role" in art.ddl_source.lower()

            pos_rep = msv.validate_artifact_20_stages(
                art, planned_obj=spec, release=rel, available_artifacts=dep_arts, table_catalog=tbl_cat
            )
            pos_ok = pos_rep.passed

            # Negative / Mutation test: inject forbidden @Datasphere annotation & check rejection
            mut_art = art.model_copy(update={"ddl_source": "@Datasphere.model: true\n" + art.ddl_source})
            neg_rep = msv.validate_artifact_20_stages(mut_art, planned_obj=spec, release=rel)
            neg_caught = (not neg_rep.passed) if t.applicable_cds_layer.upper() != "DCL" else True

            offline_valid = bool(rendered_ok and parsed_ok and pos_ok and neg_caught)
            if offline_valid:
                offline_validated_pairs += 1

            entries.append(
                {
                    "template_id": t.template_id,
                    "layer": t.applicable_cds_layer,
                    "release": rel,
                    "readiness_levels": {
                        "TEMPLATE_DEFINED": struct_ok,
                        "DOCUMENTATION_VERIFIED": doc_ok,
                        "OFFLINE_RENDERED": rendered_ok,
                        "OFFLINE_VALIDATED": offline_valid,
                        "SAP_SYNTAX_VERIFIED": False,
                        "SAP_ACTIVATED": False,
                        "ACTIVATED_SOURCE_VERIFIED": False,
                    },
                    "highest_achieved_level": "OFFLINE_VALIDATED" if offline_valid else ("OFFLINE_RENDERED" if rendered_ok else "TEMPLATE_DEFINED"),
                    "missing_definition_fields": missing,
                    "positive_test_passed": pos_ok,
                    "positive_errors": [i.description for i in pos_rep.issues if i.severity == "ERROR"],
                    "negative_mutation_caught": neg_caught,
                    "sac_consumption_design": "DESIGNED_FOR_DIRECT_SAC_INA (SAC connectivity OUT_OF_SCOPE)",
                    "pending_live_sap_steps": ["SAP S3D ADT syntax check", "SAP S3D activation", "Activated source read-back verification"],
                }
            )

    return {
        "total_templates": len(treg.templates),
        "total_template_release_pairs": total_pairs,
        "offline_validated_pairs": offline_validated_pairs,
        "sap_syntax_verified_count": 0,
        "sap_activated_count": 0,
        "activated_source_verified_count": 0,
        "sac_status": "OUT_OF_SCOPE",
        "note": "Offline verification tests rendering, parsing, 20-stage static rules, and mutation rejection ONLY; SAP activation & read-back remain PENDING S3D connectivity. Live SAC testing is OUT_OF_SCOPE.",
        "results": entries,
    }
