// REFERENCE PATTERN ONLY (NOT S3D-VERIFIED LIVE DATA)
// Illustrates a parameterized Analytical Cube with currency conversion and row-level Gross Profit.
@EndUserText.label: 'Sales Billing Analytical Cube'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
@ObjectModel.usageType: { serviceQuality: #C, sizeCategory: #XL, dataClass: #TRANSACTIONAL }
define view entity ZI_SALESBILLING_CUBE_REF
  with parameters
    P_DisplayCurrency : vdm_v_display_currency,
    P_ExchangeRateType : kurst
  as select from I_BillingItemBasic as Source
{
  key Source.BillingDocument as BillingDocument,
  key Source.BillingDocumentItem as BillingDocumentItem,
      Source.Customer as Customer,
      Source.Product as Product,
      Source.SalesOrganization as SalesOrganization,
      Source.BillingDate as BillingDate,
      @Semantics.currencyCode: true
      $parameters.P_DisplayCurrency as DisplayCurrency,
      @Semantics.unitOfMeasure: true
      Source.BillingQuantityUnit as BillingQuantityUnit,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'DisplayCurrency'
      currency_conversion(
        amount => Source.NetAmount,
        source_currency => Source.TransactionCurrency,
        target_currency => $parameters.P_DisplayCurrency,
        exchange_rate_date => Source.BillingDate,
        exchange_rate_type => $parameters.P_ExchangeRateType,
        error_handling => 'SET_TO_NULL'
      ) as NetAmount,
      @Aggregation.default: #SUM
      @Semantics.quantity.unitOfMeasure: 'BillingQuantityUnit'
      Source.BillingQuantity as BillingQuantity
}
