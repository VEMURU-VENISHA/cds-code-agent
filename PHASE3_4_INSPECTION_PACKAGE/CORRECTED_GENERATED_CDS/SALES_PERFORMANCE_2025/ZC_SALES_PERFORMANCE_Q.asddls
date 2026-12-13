@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: 'Analytical Query over ZI_SALES_PERFORMANCE_CUBE (intended SA'
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity ZC_SALES_PERFORMANCE_Q
  provider contract analytical_query
  with parameters
    P_DisplayCurrency : vdm_v_display_currency,
    P_ExchangeRateType : kurst,
    P_CurrentYear : abap.numc(4),
    P_PreviousYear : abap.numc(4)
  as projection on ZI_SALES_PERFORMANCE_CUBE( P_DisplayCurrency : $parameters.P_DisplayCurrency, P_ExchangeRateType : $parameters.P_ExchangeRateType, P_CurrentYear : $parameters.P_CurrentYear, P_PreviousYear : $parameters.P_PreviousYear )
{
  @AnalyticsDetails.query.axis: #ROWS
  BillingDocument,
  @AnalyticsDetails.query.axis: #ROWS
  BillingDocumentItem,
  @AnalyticsDetails.query.axis: #ROWS
  Customer,
  @AnalyticsDetails.query.axis: #ROWS
  CustomerName,
  @AnalyticsDetails.query.axis: #ROWS
  Product,
  @AnalyticsDetails.query.axis: #ROWS
  ProductDescription,
  @AnalyticsDetails.query.axis: #ROWS
  SalesOrganization,
  @AnalyticsDetails.query.axis: #ROWS
  SalesOrganizationDescription,
  @AnalyticsDetails.query.axis: #ROWS
  BillingDate,
  @AnalyticsDetails.query.axis: #ROWS
  CalendarYear,
  @AnalyticsDetails.query.axis: #ROWS
  CalendarMonth,
  WAERK,
  DisplayCurrency,
  VRKME,
  @EndUserText.label: 'Calculated Price Unit'
  virtual CalcPriceUnit : dd_cds_calculated_unit,
  @EndUserText.label: 'Percent Unit'
  cast( '%' as abap.unit( 3 ) ) as PercentUnit,
  @AnalyticsDetails.query.axis: #COLUMNS
  NetRevenue,
  @AnalyticsDetails.query.axis: #COLUMNS
  BilledQuantity,
  @AnalyticsDetails.query.axis: #COLUMNS
  NetRevenueInDisplayCurrency,
  @AnalyticsDetails.query.axis: #COLUMNS
  CurrentYearNetRevenue,
  @AnalyticsDetails.query.axis: #COLUMNS
  PreviousYearNetRevenue,
  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'DistinctBillingDocumentCount'
  @Aggregation.default: #FORMULA
  @AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregationBehavior: #COUNT_DISTINCT, exceptionAggregationElements: ['BillingDocument'] }]
  cast( 1 as abap.int4 ) as DistinctBillingDocumentCount,
  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'DistinctCustomerCount'
  @Aggregation.default: #FORMULA
  @AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregationBehavior: #COUNT_DISTINCT, exceptionAggregationElements: ['Customer'] }]
  cast( 1 as abap.int4 ) as DistinctCustomerCount,
  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'AverageSellingPrice'
  @Aggregation.default: #FORMULA
  @Semantics.quantity.unitOfMeasure: 'CalcPriceUnit'
  ratio_of( portion => curr_to_decfloat_amount( NetRevenueInDisplayCurrency ), total => BilledQuantity ) as AverageSellingPrice,
  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'YoYGrowthPercentage'
  @Aggregation.default: #FORMULA
  @Semantics.quantity.unitOfMeasure: 'PercentUnit'
  ratio_of( portion => curr_to_decfloat_amount( CurrentYearNetRevenue ) - curr_to_decfloat_amount( PreviousYearNetRevenue ), total => curr_to_decfloat_amount( PreviousYearNetRevenue ) ) * 100 as YoYGrowthPercentage,
  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'AverageInvoiceValue'
  @Aggregation.default: #FORMULA
  @Semantics.amount.currencyCode: 'DisplayCurrency'
  ratio_of( portion => curr_to_decfloat_amount( NetRevenueInDisplayCurrency ), total => $projection.DistinctBillingDocumentCount ) as AverageInvoiceValue
}
