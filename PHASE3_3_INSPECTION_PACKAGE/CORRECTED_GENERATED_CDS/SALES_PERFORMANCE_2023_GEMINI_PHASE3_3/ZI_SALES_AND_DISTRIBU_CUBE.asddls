@EndUserText.label: 'Sales and Distribution Cube'
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity ZI_SALES_AND_DISTRIBU_CUBE
  with parameters
    P_DisplayCurrency : vdm_v_display_currency,
    P_ExchangeRateType : kurst,
    P_CurrentYear     : abap.numc(4),
    P_PreviousYear    : abap.numc(4)
  as select from ZI_SALES_AND_DISTRIBUTION_COMP as Source
{
  key Source.CustomerID,
  key Source.BillingDocument,
  key Source.BillingDocumentItem,
      Source.CustomerName,
      Source.ProductID,
      Source.ProductDescription,
      Source.SalesOrganization,
      Source.SalesOrganizationDescription,
      Source.BillingDate,
      substring( cast( Source.BillingDate as abap.char(8) ), 1, 4 ) as CalendarYear,
      substring( cast( Source.BillingDate as abap.char(8) ), 5, 2 ) as CalendarMonth,
      @Semantics.currencyCode: true
      Source.WAERK,
      @Semantics.currencyCode: true
      $parameters.P_DisplayCurrency as DisplayCurrency,
      @Semantics.unitOfMeasure: true
      Source.VRKME,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'WAERK'
      Source.TotalNetRevenue,
      @Aggregation.default: #SUM
      @Semantics.quantity.unitOfMeasure: 'VRKME'
      Source.TotalBilledQuantity,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'DisplayCurrency'
      currency_conversion(
        amount => case
                    when substring( cast( Source.BillingDate as abap.char(8) ), 1, 4 ) = $parameters.P_CurrentYear
                    then Source.TotalNetRevenue
                    else cast( 0 as abap.curr(15,2) )
                  end,
        source_currency => Source.WAERK,
        target_currency => $parameters.P_DisplayCurrency,
        exchange_rate_date => Source.BillingDate,
        exchange_rate_type => $parameters.P_ExchangeRateType,
        error_handling => 'SET_TO_NULL'
      ) as CurrentYearRevenue,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'DisplayCurrency'
      currency_conversion(
        amount => case
                    when substring( cast( Source.BillingDate as abap.char(8) ), 1, 4 ) = $parameters.P_PreviousYear
                    then Source.TotalNetRevenue
                    else cast( 0 as abap.curr(15,2) )
                  end,
        source_currency => Source.WAERK,
        target_currency => $parameters.P_DisplayCurrency,
        exchange_rate_date => Source.BillingDate,
        exchange_rate_type => $parameters.P_ExchangeRateType,
        error_handling => 'SET_TO_NULL'
      ) as PreviousYearRevenue,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'DisplayCurrency'
      currency_conversion(
        amount => Source.TotalNetRevenue,
        source_currency => Source.WAERK,
        target_currency => $parameters.P_DisplayCurrency,
        exchange_rate_date => Source.BillingDate,
        exchange_rate_type => $parameters.P_ExchangeRateType,
        error_handling => 'SET_TO_NULL'
      ) as TotalNetRevenueInDisplayCurrency
}