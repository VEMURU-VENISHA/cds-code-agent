@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: 'Analytical Query over ZI_SALES_ANALYTICS_CUBE (intended SAC '
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity ZC_SALES_ANALYTICS_Q
  provider contract analytical_query
  as projection on ZI_SALES_ANALYTICS_CUBE
{
  @AnalyticsDetails.query.axis: #ROWS
  SalesOrganization,
  @AnalyticsDetails.query.axis: #ROWS
  Customer,
  WAERK,
  @EndUserText.label: 'Percent Unit'
  cast( '%' as abap.unit( 3 ) ) as PercentUnit,
  @AnalyticsDetails.query.axis: #COLUMNS
  ActualRevenue,
  @AnalyticsDetails.query.axis: #COLUMNS
  TargetRevenue,
  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'TargetAttainmentPercentage'
  @Aggregation.default: #FORMULA
  @Semantics.quantity.unitOfMeasure: 'PercentUnit'
  ratio_of( portion => curr_to_decfloat_amount( ActualRevenue ), total => curr_to_decfloat_amount( TargetRevenue ) ) * 100 as TargetAttainmentPercentage
}
