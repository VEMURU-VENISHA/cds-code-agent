"""Integration tests proving consolidated knowledge drives planning, DDL rendering, and validation."""

import pytest

from app.analysis.field_classifier import FieldClassifier
from app.analysis.gap_analyzer import GapAnalyzer
from app.config.settings import Settings
from app.extraction.ddl_parser import DDLParser
from app.generators.static_validator import StaticDDLValidator
from app.generators.template_renderer import CubeTemplateRenderer
from app.knowledge.registry_service import KnowledgeBaseService
from app.knowledge.semantic_decision_engine import SemanticDecisionEngine
from app.models.analysis import StructuredRequirement
from app.models.cds import CDSFieldMetadata, CDSViewMetadata
from app.models.common import CheckStatus
from app.planning.architecture_planner import ArchitecturePlanner
from app.validators import ValidationContext, ValidationEngine


def _make_view(name: str, fields: list[CDSFieldMetadata]) -> CDSViewMetadata:
    return CDSViewMetadata(
        cds_name=name,
        ddls_name=name.upper(),
        package="ZTEST",
        vdm_view_type="#BASIC",
        analytical_category="#FACT",
        fields=fields,
    )


def _field(
    name: str,
    abap_data_type: str = "CHAR",
    is_key: bool = False,
    currency_reference: str | None = None,
    quantity_unit_reference: str | None = None,
) -> CDSFieldMetadata:
    return CDSFieldMetadata(
        technical_name=name,
        projected_alias=name,
        abap_data_type=abap_data_type,
        is_key=is_key,
        currency_reference=currency_reference,
        quantity_unit_reference=quantity_unit_reference,
    )


def test_knowledge_decisions_drive_planner_and_renderer() -> None:
    view = _make_view(
        "I_SalesItem",
        [
            _field("SalesDocument", "CHAR", is_key=True),
            _field("Customer", "CHAR"),
            _field("NetAmount", "CURR", currency_reference="TransactionCurrency"),
            _field("CostAmount", "CURR", currency_reference="TransactionCurrency"),
            _field("TransactionCurrency", "CUKY"),
            _field("OrderQuantity", "QUAN", quantity_unit_reference="OrderQuantityUnit"),
            _field("OrderQuantityUnit", "UNIT"),
        ],
    )
    req = StructuredRequirement(
        business_domain="SALES",
        dimensions=["Customer"],
        measures=["NetAmount", "OrderQuantity"],
        kpis=["GrossMarginPercentage"],
    )
    sym = FieldClassifier.build_symbol_table(view)
    gap = GapAnalyzer.analyze(view, sym, req)

    sde = SemanticDecisionEngine()
    decisions = sde.evaluate_requirement_calculations(req, view, sym, release="2023")
    kb = KnowledgeBaseService()
    planner = ArchitecturePlanner(kb)
    plan = planner.build_plan(view, sym, req, gap, semantic_decisions=decisions)

    assert len(plan.semantic_decisions) == 3
    assert "@Semantics.amount.currencyCode" in plan.selected_annotations
    assert "@Semantics.quantity.unitOfMeasure" in plan.selected_annotations
    assert "GrossMarginPercentage" in plan.deferred_consumption_kpis
    assert len(plan.deferred_kpi_specs) == 1
    assert plan.deferred_kpi_specs[0]["intended_target_layer"] == "CONSUMPTION_QUERY"

    artifact = CubeTemplateRenderer().render(plan)
    assert "@Semantics.amount.currencyCode" in artifact.ddl_code
    assert "@Semantics.quantity.unitOfMeasure" in artifact.ddl_code
    assert "Deferred to Consumption: GrossMarginPercentage" in artifact.explanation


def test_blocked_semantic_decision_populates_blocking_reasons() -> None:
    view = _make_view(
        "I_SalesItem",
        [
            _field("SalesDocument", "CHAR", is_key=True),
            _field("NetAmount", "CURR", currency_reference="TransactionCurrency"),
            _field("CostAmount", "CURR", currency_reference="TransactionCurrency"),
            _field("TransactionCurrency", "CUKY"),
        ],
    )
    req = StructuredRequirement(
        business_domain="SALES",
        dimensions=[],
        measures=["NetAmount"],
        kpis=["UnsupportedCastKPI"],
    )
    sym = FieldClassifier.build_symbol_table(view)
    gap = GapAnalyzer.analyze(view, sym, req)

    blocked_decisions = [
        {
            "requested_kpi": "UnsupportedCastKPI",
            "operation": "CAST",
            "technical_compatibility": "UNSUPPORTED",
            "implementation_disposition": "BLOCK",
            "blocking_reasons": ["Direct CAST from CURR to DECFLOAT34 is unsupported."],
            "required_annotations": [],
            "required_functions": [],
            "required_casts": [],
            "canonical_knowledge_ids": ["CAST_CURR_DECFLOAT34_BLOCKED"],
        }
    ]
    planner = ArchitecturePlanner(KnowledgeBaseService())
    plan = planner.build_plan(view, sym, req, gap, semantic_decisions=blocked_decisions)
    assert "Direct CAST from CURR to DECFLOAT34 is unsupported." in plan.blocking_reasons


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
def test_multi_scenario_offline_cube_generation(
    domain: str, view_name: str, key_col: str, dim_col: str, amt_col: str, curr_col: str
) -> None:
    ddl = f"""
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity {view_name}
  as select from ztab_{domain.lower()}
{{
  key {key_col} as {key_col},
      {dim_col} as {dim_col},
      @Semantics.currencyCode: true
      {curr_col} as {curr_col},
      @Semantics.amount.currencyCode: '{curr_col}'
      {amt_col} as {amt_col}
}}
"""
    view = DDLParser.parse(ddl)
    view.ddls_name = view_name.upper()
    for f in view.fields:
        if f.projected_alias == amt_col:
            f.abap_data_type = "CURR"
        elif f.projected_alias == curr_col:
            f.abap_data_type = "CUKY"
        else:
            f.abap_data_type = "CHAR"
    req = StructuredRequirement(
        business_domain=domain,
        business_objective=f"{domain} analytical performance reporting",
        dimensions=[dim_col],
        measures=[amt_col],
        kpis=[],
    )
    sym = FieldClassifier.build_symbol_table(view)
    gap = GapAnalyzer.analyze(view, sym, req)
    kb = KnowledgeBaseService()
    plan = ArchitecturePlanner(kb).build_plan(view, sym, req, gap)
    artifact = CubeTemplateRenderer().render(plan)

    assert plan.blocking_reasons == []
    assert amt_col in artifact.ddl_code
    assert curr_col in artifact.ddl_code
    ctx = ValidationContext(
        settings=Settings(),
        kb=kb,
        basic_view=view,
        symbol_table=sym,
        requirement=req,
        gap=gap,
        plan=plan,
    )
    pre_val = ValidationEngine().run_pre_generation(ctx)
    assert pre_val.blocking_failures == 0, [
        r.model_dump() for r in pre_val.results if r.status == CheckStatus.FAIL
    ]


def test_gap_analyzer_strips_aggregation_prefixes_and_resolves_concepts() -> None:
    net_rev_candidates = GapAnalyzer._candidate_normalized_names("TotalNetRevenue")
    assert "netrevenue" in net_rev_candidates
    assert "netamount" in net_rev_candidates

    billed_qty_candidates = GapAnalyzer._candidate_normalized_names("BilledQuantity")
    assert "billingquantity" in billed_qty_candidates
    assert "vtext" in GapAnalyzer._candidate_normalized_names("SalesOrganizationName")
    assert "vtweg" in GapAnalyzer._candidate_normalized_names("DistributionChannel")
    assert "spart" in GapAnalyzer._candidate_normalized_names("Division")
    assert "kunag" in GapAnalyzer._candidate_normalized_names("SoldToParty")
    assert "kunrg" in GapAnalyzer._candidate_normalized_names("PayerParty")
    assert "kunrg" not in GapAnalyzer._candidate_normalized_names("SoldToParty")
    assert "maktx" in GapAnalyzer._candidate_normalized_names("MaterialName")
    assert "netwr" in GapAnalyzer._candidate_normalized_names("ItemNetAmount")


def test_gap_analyzer_analyze_resolves_sales_and_billing_concepts() -> None:
    ddl = """
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity I_BillingItemTest
  as select from vbrp
{
  key BillingDocument as BillingDocument,
  key BillingDocumentItem as BillingDocumentItem,
      KUNAG as KUNAG,
      KUNRG as KUNRG,
      VTWEG as VTWEG,
      SPART as SPART,
      VTEXT as VTEXT,
      @Semantics.currencyCode: true
      TransactionCurrency as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      NetAmount as NetAmount,
      @Semantics.unitOfMeasure: true
      BillingQuantityUnit as BillingQuantityUnit,
      @Semantics.quantity.unitOfMeasure: 'BillingQuantityUnit'
      BillingQuantity as BillingQuantity
}
"""
    view = DDLParser.parse(ddl)
    view.ddls_name = "I_BILLINGITEMTEST"
    for f in view.fields:
        if f.projected_alias == "NetAmount":
            f.abap_data_type = "CURR"
        elif f.projected_alias == "TransactionCurrency":
            f.abap_data_type = "CUKY"
        elif f.projected_alias == "BillingQuantity":
            f.abap_data_type = "QUAN"
        elif f.projected_alias == "BillingQuantityUnit":
            f.abap_data_type = "UNIT"
        else:
            f.abap_data_type = "CHAR"

    req = StructuredRequirement(
        business_domain="SALES",
        business_objective="Billing performance analysis",
        dimensions=["SoldToParty", "PayerParty", "DistributionChannel", "Division", "SalesOrganizationName"],
        measures=["TotalNetRevenue", "BilledQuantity"],
        kpis=[],
    )
    sym = FieldClassifier.build_symbol_table(view)
    gap = GapAnalyzer.analyze(view, sym, req)
    assert gap.unresolved_mandatory_fields == []
    mapped = {m.required_business_field: m.actual_source_field for m in gap.mappings}
    assert mapped["SoldToParty"] == "KUNAG"
    assert mapped["PayerParty"] == "KUNRG"
    assert mapped["DistributionChannel"] == "VTWEG"
    assert mapped["Division"] == "SPART"
    assert mapped["SalesOrganizationName"] == "VTEXT"
    assert mapped["TotalNetRevenue"] == "NetAmount"
    assert mapped["BilledQuantity"] == "BillingQuantity"

    req_missing = StructuredRequirement(
        business_domain="SALES",
        business_objective="Billing performance analysis",
        dimensions=["NonExistentMandatoryDim"],
        measures=["TotalNetRevenue"],
        kpis=[],
    )
    gap_missing = GapAnalyzer.analyze(view, sym, req_missing)
    assert "NonExistentMandatoryDim" in gap_missing.unresolved_mandatory_fields


def test_gap_analyzer_analyze_resolves_procurement_concepts() -> None:
    ddl = """
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity I_POItemTest
  as select from ekpo
{
  key PurchaseOrder as PurchaseOrder,
  key PurchaseOrderItem as PurchaseOrderItem,
      Supplier as Supplier,
      Material as Material,
      @Semantics.currencyCode: true
      DocumentCurrency as DocumentCurrency,
      @Semantics.amount.currencyCode: 'DocumentCurrency'
      NetAmount as NetAmount,
      @Semantics.unitOfMeasure: true
      OrderQuantityUnit as OrderQuantityUnit,
      @Semantics.quantity.unitOfMeasure: 'OrderQuantityUnit'
      OrderQuantity as OrderQuantity
}
"""
    view = DDLParser.parse(ddl)
    view.ddls_name = "I_POITEMTEST"
    for f in view.fields:
        if f.projected_alias == "NetAmount":
            f.abap_data_type = "CURR"
        elif f.projected_alias == "DocumentCurrency":
            f.abap_data_type = "CUKY"
        elif f.projected_alias == "OrderQuantity":
            f.abap_data_type = "QUAN"
        elif f.projected_alias == "OrderQuantityUnit":
            f.abap_data_type = "UNIT"
        else:
            f.abap_data_type = "CHAR"

    req = StructuredRequirement(
        business_domain="PROCUREMENT",
        business_objective="Procurement spend analysis",
        dimensions=["Supplier", "Product"],
        measures=["PurchaseOrderValue", "OrderedQuantity"],
        kpis=[],
    )
    sym = FieldClassifier.build_symbol_table(view)
    gap = GapAnalyzer.analyze(view, sym, req)
    assert gap.unresolved_mandatory_fields == []
    mapped = {m.required_business_field: m.actual_source_field for m in gap.mappings}
    assert mapped["Supplier"] == "Supplier"
    assert mapped["Product"] == "Material"
    assert mapped["PurchaseOrderValue"] == "NetAmount"
    assert mapped["OrderedQuantity"] == "OrderQuantity"
    static_val = StaticDDLValidator(kb).validate(artifact.ddl_code, plan)
    assert static_val.status != CheckStatus.FAIL, static_val.errors
    assert not static_val.errors


@pytest.mark.parametrize(
    "amt_col,curr_col",
    [
        ("AmountInCompanyCodeCurrency", "CompanyCodeCurrency"),
        ("AmountInTransactionCurrency", "TransactionCurrency"),
        ("AmountInGlobalCurrency", "GlobalCurrency"),
        ("NetAmountInDisplayCurrency", "DisplayCurrency"),
    ],
)
def test_currency_named_monetary_amounts_pass_aggregation_validation(
    amt_col: str, curr_col: str
) -> None:
    ddl = f"""
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity I_FinTest
  as select from ztab_fin
{{
  key AccountingDocument as AccountingDocument,
      CompanyCode as CompanyCode,
      @Semantics.currencyCode: true
      {curr_col} as {curr_col},
      @Semantics.amount.currencyCode: '{curr_col}'
      {amt_col} as {amt_col}
}}
"""
    view = DDLParser.parse(ddl)
    view.ddls_name = "I_FINTEST"
    for f in view.fields:
        if f.projected_alias == amt_col:
            f.abap_data_type = "CURR"
        elif f.projected_alias == curr_col:
            f.abap_data_type = "CUKY"
        else:
            f.abap_data_type = "CHAR"

    req = StructuredRequirement(
        business_domain="FINANCE",
        business_objective="Finance analytical reporting",
        dimensions=["CompanyCode"],
        measures=[amt_col],
        kpis=[],
    )
    sym = FieldClassifier.build_symbol_table(view)
    gap = GapAnalyzer.analyze(view, sym, req)
    kb = KnowledgeBaseService()
    plan = ArchitecturePlanner(kb).build_plan(view, sym, req, gap)
    ctx = ValidationContext(
        settings=Settings(),
        kb=kb,
        basic_view=view,
        symbol_table=sym,
        requirement=req,
        gap=gap,
        plan=plan,
    )
    pre_val = ValidationEngine().run_pre_generation(ctx)
    assert pre_val.blocking_failures == 0, [
        r.model_dump() for r in pre_val.results if r.status == CheckStatus.FAIL
    ]


def test_gap_analyzer_strips_aggregation_prefixes_and_resolves_concepts() -> None:
    net_rev_candidates = GapAnalyzer._candidate_normalized_names("TotalNetRevenue")
    assert "netrevenue" in net_rev_candidates
    assert "netamount" in net_rev_candidates

    billed_qty_candidates = GapAnalyzer._candidate_normalized_names("BilledQuantity")
    assert "billingquantity" in billed_qty_candidates
    assert "vtext" in GapAnalyzer._candidate_normalized_names("SalesOrganizationName")
    assert "vtweg" in GapAnalyzer._candidate_normalized_names("DistributionChannel")
    assert "spart" in GapAnalyzer._candidate_normalized_names("Division")
    assert "kunag" in GapAnalyzer._candidate_normalized_names("SoldToParty")
    assert "kunrg" in GapAnalyzer._candidate_normalized_names("PayerParty")
    assert "kunrg" not in GapAnalyzer._candidate_normalized_names("SoldToParty")
    assert "maktx" in GapAnalyzer._candidate_normalized_names("MaterialName")
    assert "netwr" in GapAnalyzer._candidate_normalized_names("ItemNetAmount")


def test_gap_analyzer_analyze_resolves_sales_and_billing_concepts() -> None:
    ddl = """
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity I_BillingItemTest
  as select from vbrp
{
  key BillingDocument as BillingDocument,
  key BillingDocumentItem as BillingDocumentItem,
      KUNAG as KUNAG,
      KUNRG as KUNRG,
      VTWEG as VTWEG,
      SPART as SPART,
      VTEXT as VTEXT,
      @Semantics.currencyCode: true
      TransactionCurrency as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      NetAmount as NetAmount,
      @Semantics.unitOfMeasure: true
      BillingQuantityUnit as BillingQuantityUnit,
      @Semantics.quantity.unitOfMeasure: 'BillingQuantityUnit'
      BillingQuantity as BillingQuantity
}
"""
    view = DDLParser.parse(ddl)
    view.ddls_name = "I_BILLINGITEMTEST"
    for f in view.fields:
        if f.projected_alias == "NetAmount":
            f.abap_data_type = "CURR"
        elif f.projected_alias == "TransactionCurrency":
            f.abap_data_type = "CUKY"
        elif f.projected_alias == "BillingQuantity":
            f.abap_data_type = "QUAN"
        elif f.projected_alias == "BillingQuantityUnit":
            f.abap_data_type = "UNIT"
        else:
            f.abap_data_type = "CHAR"

    req = StructuredRequirement(
        business_domain="SALES",
        business_objective="Billing performance analysis",
        dimensions=["SoldToParty", "PayerParty", "DistributionChannel", "Division", "SalesOrganizationName"],
        measures=["TotalNetRevenue", "BilledQuantity"],
        kpis=[],
    )
    sym = FieldClassifier.build_symbol_table(view)
    gap = GapAnalyzer.analyze(view, sym, req)
    assert gap.unresolved_mandatory_fields == []
    mapped = {m.required_business_field: m.actual_source_field for m in gap.mappings}
    assert mapped["SoldToParty"] == "KUNAG"
    assert mapped["PayerParty"] == "KUNRG"
    assert mapped["DistributionChannel"] == "VTWEG"
    assert mapped["Division"] == "SPART"
    assert mapped["SalesOrganizationName"] == "VTEXT"
    assert mapped["TotalNetRevenue"] == "NetAmount"
    assert mapped["BilledQuantity"] == "BillingQuantity"

    req_missing = StructuredRequirement(
        business_domain="SALES",
        business_objective="Billing performance analysis",
        dimensions=["NonExistentMandatoryDim"],
        measures=["TotalNetRevenue"],
        kpis=[],
    )
    gap_missing = GapAnalyzer.analyze(view, sym, req_missing)
    assert "NonExistentMandatoryDim" in gap_missing.unresolved_mandatory_fields


def test_gap_analyzer_analyze_resolves_procurement_concepts() -> None:
    ddl = """
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity I_POItemTest
  as select from ekpo
{
  key PurchaseOrder as PurchaseOrder,
  key PurchaseOrderItem as PurchaseOrderItem,
      Supplier as Supplier,
      Material as Material,
      @Semantics.currencyCode: true
      DocumentCurrency as DocumentCurrency,
      @Semantics.amount.currencyCode: 'DocumentCurrency'
      NetAmount as NetAmount,
      @Semantics.unitOfMeasure: true
      OrderQuantityUnit as OrderQuantityUnit,
      @Semantics.quantity.unitOfMeasure: 'OrderQuantityUnit'
      OrderQuantity as OrderQuantity
}
"""
    view = DDLParser.parse(ddl)
    view.ddls_name = "I_POITEMTEST"
    for f in view.fields:
        if f.projected_alias == "NetAmount":
            f.abap_data_type = "CURR"
        elif f.projected_alias == "DocumentCurrency":
            f.abap_data_type = "CUKY"
        elif f.projected_alias == "OrderQuantity":
            f.abap_data_type = "QUAN"
        elif f.projected_alias == "OrderQuantityUnit":
            f.abap_data_type = "UNIT"
        else:
            f.abap_data_type = "CHAR"

    req = StructuredRequirement(
        business_domain="PROCUREMENT",
        business_objective="Procurement spend analysis",
        dimensions=["Supplier", "Product"],
        measures=["PurchaseOrderValue", "OrderedQuantity"],
        kpis=[],
    )
    sym = FieldClassifier.build_symbol_table(view)
    gap = GapAnalyzer.analyze(view, sym, req)
    assert gap.unresolved_mandatory_fields == []
    mapped = {m.required_business_field: m.actual_source_field for m in gap.mappings}
    assert mapped["Supplier"] == "Supplier"
    assert mapped["Product"] == "Material"
    assert mapped["PurchaseOrderValue"] == "NetAmount"
    assert mapped["OrderedQuantity"] == "OrderQuantity"
