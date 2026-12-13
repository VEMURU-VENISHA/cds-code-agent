@EndUserText.label: 'Analytical Cube for Sales Performance'
@AccessControl.authorizationCheck: #CHECK
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity ZI_SALES_PERFORMANCE_CUBE
  with parameters
    P_DisplayCurrency : vdm_v_display_currency,
    P_ExchangeRateType : kurst,
    P_CurrentYear : abap.numc(4),
    P_PreviousYear : abap.numc(4)
  as select from ZI_SALES_COMP as Source
{
  key Source.BillingDocument as BillingDocument,
  key Source.BillingDocumentItem as BillingDocumentItem,
      Source.Customer as Customer,
      Source.CustomerName as CustomerName,
      Source.Product as Product,
      Source.ProductDescription as ProductDescription,
      Source.SalesOrganization as SalesOrganization,
      Source.SalesOrganizationDescription as SalesOrganizationDescription,
      Source.BillingDate as BillingDate,
      substring( cast( Source.BillingDate as abap.char(8) ), 1, 4 ) as CalendarYear,
      substring( cast( Source.BillingDate as abap.char(8) ), 5, 2 ) as CalendarMonth,
      @Semantics.currencyCode: true
      Source.WAERK as WAERK,
      @Semantics.currencyCode: true
      $parameters.P_DisplayCurrency as DisplayCurrency,
      @Semantics.unitOfMeasure: true
      Source.VRKME as VRKME,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'WAERK'
      Source.NetRevenue as NetRevenue,
      @Aggregation.default: #SUM
      @Semantics.quantity.unitOfMeasure: 'VRKME'
      Source.BilledQuantity as BilledQuantity,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'DisplayCurrency'
      currency_conversion( amount => Source.NetRevenue, source_currency => Source.WAERK, target_currency => $parameters.P_DisplayCurrency, exchange_rate_date => Source.BillingDate, exchange_rate_type => $parameters.P_ExchangeRateType, error_handling => 'SET_TO_NULL' ) as NetRevenueInDisplayCurrency,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'DisplayCurrency'
      case when substring( cast( Source.BillingDate as abap.char(8) ), 1, 4 ) = $parameters.P_CurrentYear then currency_conversion( amount => Source.NetRevenue, source_currency => Source.WAERK, target_currency => $parameters.P_DisplayCurrency, exchange_rate_date => Source.BillingDate, exchange_rate_type => $parameters.P_ExchangeRateType, error_handling => 'SET_TO_NULL' ) else cast( 0 as abap.curr(15,2) ) end as CurrentYearNetRevenue,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'DisplayCurrency'
      case when substring( cast( Source.BillingDate as abap.char(8) ), 1, 4 ) = $parameters.P_PreviousYear then currency_conversion( amount => Source.NetRevenue, source_currency => Source.WAERK, target_currency => $parameters.P_DisplayCurrency, exchange_rate_date => Source.BillingDate, exchange_rate_type => $parameters.P_ExchangeRateType, error_handling => 'SET_TO_NULL' ) else cast( 0 as abap.curr(15,2) ) end as PreviousYearNetRevenue
}
