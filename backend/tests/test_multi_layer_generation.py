"""Tests for multi-layer Basic, Cube, and Consumption CDS generation and cross-layer validation."""

import pytest

from app.analysis.field_classifier import FieldClassifier
from app.analysis.gap_analyzer import GapAnalyzer
from app.generators.multi_layer_renderer import BasicCDSRenderer, ConsumptionCDSRenderer
from app.generators.template_renderer import CubeTemplateRenderer
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.analysis import StructuredRequirement
from app.models.cds import CDSFieldMetadata, CDSViewMetadata
from app.planning.architecture_planner import ArchitecturePlanner
from app.validators.cross_layer import CrossLayerValidator


def _field(
    name: str,
    abap_data_type: str = "CHAR",
    is_key: bool = False,
    currency_reference: str | None = None,
) -> CDSFieldMetadata:
    return CDSFieldMetadata(
        technical_name=name,
        projected_alias=name,
        abap_data_type=abap_data_type,
        is_key=is_key,
        currency_reference=currency_reference,
    )


@pytest.mark.parametrize(
    "domain,view_name,key_col,dim_col,amt_col,curr_col",
    [
        ("SALES", "I_SalesDocItem", "SalesDocument", "Customer", "NetAmount", "TransactionCurrency"),
        ("PROCUREMENT", "I_PurchaseOrderItem", "PurchaseOrder", "Supplier", "NetAmount", "DocumentCurrency"),
        ("INVENTORY", "I_MaterialStock", "Material", "Plant", "StockValue", "CompanyCodeCurrency"),
        ("FINANCE", "I_JournalEntryItem", "AccountingDocument", "CompanyCode", "AmountInCompanyCodeCurrency", "CompanyCodeCurrency"),
        ("MANUFACTURING", "I_ProductionOrder", "ManufacturingOrder", "Plant", "ActualCost", "CompanyCodeCurrency"),
    ],
)
def test_multi_layer_basic_cube_consumption_generation(
    domain: str, view_name: str, key_col: str, dim_col: str, amt_col: str, curr_col: str
) -> None:
    view = CDSViewMetadata(
        cds_name=view_name,
        ddls_name=view_name.upper(),
        package="ZTEST",
        vdm_view_type="#BASIC",
        analytical_category="#FACT",
        fields=[
            _field(key_col, "CHAR", is_key=True),
            _field(dim_col, "CHAR"),
            _field(amt_col, "CURR", currency_reference=curr_col),
            _field(curr_col, "CUKY"),
        ],
    )
    req = StructuredRequirement(
        business_domain=domain,
        dimensions=[dim_col],
        measures=[amt_col],
        kpis=[],
    )
    sym = FieldClassifier.build_symbol_table(view)
    gap = GapAnalyzer.analyze(view, sym, req)
    plan = ArchitecturePlanner(KnowledgeBaseService()).build_plan(view, sym, req, gap)

    basic_art = BasicCDSRenderer.render(plan, view)
    cube_plan = plan.model_copy(update={"source_view": basic_art.cube_name})
    cube_art = CubeTemplateRenderer().render(cube_plan)
    cons_art = ConsumptionCDSRenderer.render(cube_plan, release="2023")

    assert "@VDM.viewType: #BASIC" in basic_art.ddl_code
    assert "@VDM.viewType: #COMPOSITE" in cube_art.ddl_code
    assert "@Analytics.dataCategory: #CUBE" in cube_art.ddl_code
    assert "@VDM.viewType: #CONSUMPTION" in cons_art.ddl_code
    assert "provider contract analytical_query" in cons_art.ddl_code

    cross = CrossLayerValidator.validate(basic_art, cube_art, cons_art, cube_plan)
    assert cross["passed"] is True, cross["errors"]
    assert len(cross["activation_order"]) == 3


def test_cross_layer_rejects_cube_referencing_original_source() -> None:
    view = CDSViewMetadata(
        cds_name="I_SalesDocItem",
        ddls_name="I_SALESDOCITEM",
        package="ZTEST",
        vdm_view_type="#BASIC",
        analytical_category="#FACT",
        fields=[
            _field("SalesDocument", "CHAR", is_key=True),
            _field("Customer", "CHAR"),
            _field("NetAmount", "CURR", currency_reference="TransactionCurrency"),
            _field("TransactionCurrency", "CUKY"),
        ],
    )
    req = StructuredRequirement(
        business_domain="SALES",
        dimensions=["Customer"],
        measures=["NetAmount"],
        kpis=[],
    )
    sym = FieldClassifier.build_symbol_table(view)
    gap = GapAnalyzer.analyze(view, sym, req)
    plan = ArchitecturePlanner(KnowledgeBaseService()).build_plan(view, sym, req, gap)

    basic_art = BasicCDSRenderer.render(plan, view)
    bad_cube = CubeTemplateRenderer().render(plan)  # still selects from I_SalesDocItem
    cons_art = ConsumptionCDSRenderer.render(plan, release="2023")

    bad_cross = CrossLayerValidator.validate(basic_art, bad_cube, cons_art, plan)
    assert bad_cross["passed"] is False
    assert any("must select from generated Basic" in e for e in bad_cross["errors"])
