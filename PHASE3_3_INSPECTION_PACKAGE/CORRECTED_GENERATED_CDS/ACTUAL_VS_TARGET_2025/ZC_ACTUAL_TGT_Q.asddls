@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: 'Analytical Query over ZI_ACTUAL_TGT_CUBE (intended SAC Live '
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity ZC_ACTUAL_TGT_Q
  provider contract analytical_query
  as projection on ZI_ACTUAL_TGT_CUBE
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
  RevenueVariance,
  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'TargetAttainmentPercentage'
  @Aggregation.default: #FORMULA
  @Semantics.quantity.unitOfMeasure: 'PercentUnit'
  ratio_of( portion => curr_to_decfloat_amount( ActualRevenue ), total => curr_to_decfloat_amount( TargetRevenue ) ) * 100 as TargetAttainmentPercentage
}
