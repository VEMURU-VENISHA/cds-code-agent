@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: 'Analytical Query over ZI_SALES_ANALYTICS_CUBE (intended SAC '
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity ZC_SALES_ANALYTICS_Q
  provider contract analytical_query
  with parameters
    P_KeyDate : abap.dats
  as projection on ZI_SALES_ANALYTICS_CUBE( P_KeyDate : $parameters.P_KeyDate )
{
  @AnalyticsDetails.query.axis: #ROWS
  CompanyCode,
  @AnalyticsDetails.query.axis: #ROWS
  Customer,
  @AnalyticsDetails.query.axis: #ROWS
  BELNR,
  @AnalyticsDetails.query.axis: #ROWS
  PostingDate,
  WAERS,
  @AnalyticsDetails.query.axis: #COLUMNS
  OpenAmount,
  @AnalyticsDetails.query.axis: #COLUMNS
  CustomerOpenAmount,
  @AnalyticsDetails.query.axis: #COLUMNS
  AgingBucket,
  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'DistinctCustomerCount'
  @Aggregation.default: #FORMULA
  @AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregationBehavior: #COUNT_DISTINCT, exceptionAggregationElements: ['Customer'] }]
  cast( 1 as abap.int4 ) as DistinctCustomerCount
}
