@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: 'Analytical Query over ZI_INVENTORY_ANALYTICS_CUBE (intended '
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity ZC_INVENTORY_ANALYTICS_Q
  provider contract analytical_query
  as projection on ZI_INVENTORY_ANALYTICS_CUBE
{
  @AnalyticsDetails.query.axis: #ROWS
  Material,
  @AnalyticsDetails.query.axis: #ROWS
  Plant,
  @AnalyticsDetails.query.axis: #ROWS
  ValuationArea,
  @AnalyticsDetails.query.axis: #ROWS
  StorageLocation,
  @AnalyticsDetails.query.axis: #ROWS
  BWTAR,
  WAERS,
  MEINS,
  @EndUserText.label: 'Calculated Price Unit'
  virtual CalcPriceUnit : dd_cds_calculated_unit,
  @AnalyticsDetails.query.axis: #COLUMNS
  CurrentStockQuantity,
  @AnalyticsDetails.query.axis: #COLUMNS
  StockValue,
  @AnalyticsDetails.query.axis: #COLUMNS
  ValuatedStockQuantity,
  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'ValuationRatio'
  @Aggregation.default: #FORMULA
  @Semantics.quantity.unitOfMeasure: 'CalcPriceUnit'
  ratio_of( portion => curr_to_decfloat_amount( StockValue ), total => ValuatedStockQuantity ) as ValuationRatio
}
