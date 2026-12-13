@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: 'Analytical Query over ZI_COLLECTIONS_CUBE (intended SAC Live'
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity ZC_COLLECTIONS_Q
  provider contract analytical_query
  with parameters
    P_KeyDate : abap.dats
  as projection on ZI_COLLECTIONS_CUBE( P_KeyDate : $parameters.P_KeyDate )
{
  @AnalyticsDetails.query.axis: #ROWS
  CompanyCode,
  @AnalyticsDetails.query.axis: #ROWS
  FiscalYear,
  @AnalyticsDetails.query.axis: #ROWS
  Customer,
  @AnalyticsDetails.query.axis: #ROWS
  BELNR,
  @AnalyticsDetails.query.axis: #ROWS
  BUZEI,
  @AnalyticsDetails.query.axis: #ROWS
  AgingBucket,
  @AnalyticsDetails.query.axis: #ROWS
  DueDate,
  WAERS,
  @AnalyticsDetails.query.axis: #COLUMNS
  OpenAmount,
  @Aggregation.default: #NONE
  @AnalyticsDetails.query.axis: #COLUMNS
  DaysOverdue
}
