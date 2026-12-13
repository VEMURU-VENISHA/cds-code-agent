@AccessControl.authorizationCheck: #NOT_ALLOWED
@EndUserText.label: 'Analytical Query over ZI_PROCUREMENT_PERF_CUBE (intended SAC'
@VDM.viewType: #CONSUMPTION
@ObjectModel.modelingPattern: #ANALYTICAL_QUERY
@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]
define transient view entity ZC_PROCUREMENT_PERF_Q
  provider contract analytical_query
  as projection on ZI_PROCUREMENT_PERF_CUBE
{
  @AnalyticsDetails.query.axis: #ROWS
  PurchaseOrder,
  @AnalyticsDetails.query.axis: #ROWS
  PoItem,
  @AnalyticsDetails.query.axis: #ROWS
  Supplier,
  @AnalyticsDetails.query.axis: #ROWS
  SupplierName,
  @AnalyticsDetails.query.axis: #ROWS
  Material,
  @AnalyticsDetails.query.axis: #ROWS
  PurchasingOrganization,
  WAERS,
  MEINS,
  @EndUserText.label: 'Calculated Price Unit'
  virtual CalcPriceUnit : dd_cds_calculated_unit,
  @AnalyticsDetails.query.axis: #COLUMNS
  PurchaseOrderValue,
  @AnalyticsDetails.query.axis: #COLUMNS
  OrderQuantity,
  @AnalyticsDetails.query.axis: #COLUMNS
  @EndUserText.label: 'AverageUnitPrice'
  @Aggregation.default: #FORMULA
  @Semantics.quantity.unitOfMeasure: 'CalcPriceUnit'
  ratio_of( portion => curr_to_decfloat_amount( PurchaseOrderValue ), total => OrderQuantity ) as AverageUnitPrice
}
