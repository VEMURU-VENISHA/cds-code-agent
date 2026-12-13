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
  @AnalyticsDetails.query.axis: #COLUMNS
  PurchaseOrderValue,
  @AnalyticsDetails.query.axis: #COLUMNS
  OrderQuantity
}
