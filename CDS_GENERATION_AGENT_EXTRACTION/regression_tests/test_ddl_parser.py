"""Unit tests for the structural ABAP CDS DDLParser."""

from app.extraction.ddl_parser import DDLParser
from app.models.common import AggregationBehavior, CDSEntityType

SAMPLE_BASIC_VIEW = """
@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: 'Billing Document Item Basic'
@Metadata.ignorePropagatedAnnotations: true
@VDM.viewType: #BASIC
define view entity I_BillingDocItemBasic
  as select from vbrp as Item
  association [0..1] to I_Customer as _Customer
    on $projection.Customer = _Customer.Customer
{
  key Item.vbeln as BillingDocument,
  key Item.posnr as BillingDocumentItem,
      @ObjectModel.foreignKey.association: '_Customer'
      Item.kunrg as Customer,
      Item.matnr as Product,
      Item.vkorg as SalesOrganization,
      Item.fkdat as BillingDate,
      @Semantics.currencyCode: true
      Item.waerk as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      @Aggregation.default: #SUM
      Item.netwr as NetAmount,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      @Aggregation.default: #SUM
      Item.wavwr as CostAmount,
      @Semantics.unitOfMeasure: true
      Item.vrkme as BillingQuantityUnit,
      @Semantics.quantity.unitOfMeasure: 'BillingQuantityUnit'
      @Aggregation.default: #SUM
      Item.fkimg as BillingQuantity,
      _Customer
}
"""


def test_parse_basic_view_entity_metadata() -> None:
    meta = DDLParser.parse(SAMPLE_BASIC_VIEW, cds_name_hint="I_BillingDocItemBasic")
    assert meta.cds_name == "I_BillingDocItemBasic"
    assert meta.entity_type == CDSEntityType.VIEW_ENTITY
    assert meta.vdm_type == "#BASIC"
    assert meta.authorization_behavior == "#CHECK"
    assert meta.primary_source == "vbrp"
    assert len(meta.associations) == 1
    assert meta.associations[0].name == "_Customer"
    assert meta.associations[0].is_exposed is True

    field_map = {f.projected_alias: f for f in meta.fields}
    assert field_map["BillingDocument"].is_key is True
    assert field_map["NetAmount"].currency_reference == "TransactionCurrency"
    assert field_map["NetAmount"].aggregation_behavior == AggregationBehavior.ADDITIVE
    assert field_map["BillingQuantity"].quantity_unit_reference == "BillingQuantityUnit"
    assert field_map["Customer"].foreign_key_association == "_Customer"


def test_parse_parameterized_view_and_multiline_comments() -> None:
    ddl = """
    // Leading comment
    @VDM.viewType: #BASIC
    define view entity ZI_ParamSource
      with parameters
        P_CompanyCode : bukrs,
        @Consumption.defaultValue: 'M'
        P_ExchangeRateType : kurst
      as select from acdoca
    {
      key rbukrs as CompanyCode,
      /* block comment with , comma */
      cast( hsl as abap.decfloat34 ) as AmountInCompanyCodeCurrency
    }
    """
    meta = DDLParser.parse(ddl)
    assert len(meta.parameters) == 2
    assert meta.parameters[0].name == "P_CompanyCode"
    assert meta.parameters[1].default_value == "M"
    assert len(meta.fields) == 2
    assert meta.fields[1].projected_alias == "AmountInCompanyCodeCurrency"
