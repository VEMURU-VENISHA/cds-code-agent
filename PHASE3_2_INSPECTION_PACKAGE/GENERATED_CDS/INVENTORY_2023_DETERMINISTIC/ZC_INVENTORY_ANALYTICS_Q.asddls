@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: 'Analytical Query over ZI_INVENTORY_ANALYTICS_CUBE (intended '
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity ZC_INVENTORY_ANALYTICS_Q
  provider contract analytical_query
  with parameters
    P_KeyDate : abap.dats
  as projection on ZI_INVENTORY_ANALYTICS_CUBE( P_KeyDate : $parameters.P_KeyDate )
{
  @AnalyticsDetails.query.axis: #ROWS
  Material,
  @AnalyticsDetails.query.axis: #ROWS
  Plant,
  @AnalyticsDetails.query.axis: #ROWS
  StorageLocation,
  WAERS,
  MEINS,
  @AnalyticsDetails.query.axis: #COLUMNS
  StockQuantity,
  @AnalyticsDetails.query.axis: #COLUMNS
  StockValue
}
