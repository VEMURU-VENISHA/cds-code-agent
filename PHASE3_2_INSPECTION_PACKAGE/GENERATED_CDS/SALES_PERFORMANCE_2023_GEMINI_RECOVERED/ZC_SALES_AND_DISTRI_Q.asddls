@EndUserText.label: 'Sales Performance Query'
@AccessControl.authorizationCheck: #NOT_ALLOWED
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity ZC_SALES_AND_DISTRI_Q
  provider contract analytical_query
  with parameters
    P_DisplayCurrency  : vdm_v_display_currency,
    P_ExchangeRateType : kurst,
    P_CurrentYear      : abap.numc(4),
    P_PreviousYear     : abap.numc(4)
  as projection on ZI_SALES_AND_DISTRIBU_CUBE(
    P_DisplayCurrency  : $parameters.P_DisplayCurrency,
    P_ExchangeRateType : $parameters.P_ExchangeRateType,
    P_CurrentYear      : $parameters.P_CurrentYear,
    P_PreviousYear     : $parameters.P_PreviousYear
  )
{
  @AnalyticsDetails.query.axis: #ROWS
  CustomerID,

  @AnalyticsDetails.query.axis: #ROWS
  CustomerName,

  @AnalyticsDetails.query.axis: #ROWS
  ProductID,

  @AnalyticsDetails.query.axis: #ROWS
  ProductDescription,

  @AnalyticsDetails.query.axis: #ROWS
  SalesOrganization,

  @AnalyticsDetails.query.axis: #ROWS
  SalesOrganizationDescription,

  @AnalyticsDetails.query.axis: #ROWS
  BillingDocument,

  @AnalyticsDetails.query.axis: #ROWS
  BillingDocumentItem,

  @AnalyticsDetails.query.axis: #ROWS
  BillingDate,

  @AnalyticsDetails.query.axis: #ROWS
  CalendarYear,

  @AnalyticsDetails.query.axis: #ROWS
  CalendarMonth,

  DisplayCurrency,

  VRKME,

  @EndUserText.label: 'Percent Unit'
  cast( '%' as abap.unit( 3 ) ) as PercentUnit,

  @AnalyticsDetails.query.axis: #COLUMNS
  @Semantics.amount.currencyCode: 'DisplayCurrency'
  TotalNetRevenue,

  @AnalyticsDetails.query.axis: #COLUMNS
  @Semantics.quantity.unitOfMeasure: 'VRKME'
  TotalBilledQuantity,

  @AnalyticsDetails.query.axis: #COLUMNS
  @Semantics.amount.currencyCode: 'DisplayCurrency'
  CurrentYearRevenue,

  @AnalyticsDetails.query.axis: #COLUMNS
  @Semantics.amount.currencyCode: 'DisplayCurrency'
  PreviousYearRevenue,

  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'Distinct Billing Document Count'
  @Aggregation.default: #FORMULA
  @AnalyticsDetails.exceptionAggregationSteps: [{
    exceptionAggregation: #COUNT_DISTINCT,
    exceptionAggregationElements: [ 'BillingDocument' ]
  }]
  1 as DistinctBillingDocumentCount,

  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'Distinct Customer Count'
  @Aggregation.default: #FORMULA
  @AnalyticsDetails.exceptionAggregationSteps: [{
    exceptionAggregation: #COUNT_DISTINCT,
    exceptionAggregationElements: [ 'CustomerID' ]
  }]
  1 as DistinctCustomerCount,

  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'YoY Revenue Growth Percentage'
  @Aggregation.default: #FORMULA
  @Semantics.quantity.unitOfMeasure: 'PercentUnit'
  ratio_of(
    portion => $projection.CurrentYearRevenue - $projection.PreviousYearRevenue,
    total   => $projection.PreviousYearRevenue
  ) * 100 as YoYRevenueGrowthPercentage,

  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'Average Invoice Value'
  @Aggregation.default: #FORMULA
  ratio_of(
    portion => $projection.TotalNetRevenue,
    total   => $projection.DistinctBillingDocumentCount
  ) as AverageInvoiceValue,

  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'Average Selling Price'
  @Aggregation.default: #FORMULA
  ratio_of(
    portion => $projection.TotalNetRevenue,
    total   => $projection.TotalBilledQuantity
  ) as AverageSellingPrice
}
