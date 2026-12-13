@EndUserText.label: 'Analytical Cube for Inventory Performance'
@AccessControl.authorizationCheck: #CHECK
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity ZI_INVENTORY_ANALYTICS_CUBE
  with parameters
    P_KeyDate : abap.dats
  as select from ZI_INVENTORY_COMP( P_KeyDate : $parameters.P_KeyDate ) as Source
{
  key Source.Material as Material,
  key Source.Plant as Plant,
  key Source.StorageLocation as StorageLocation,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Semantics.unitOfMeasure: true
      Source.MEINS as MEINS,
      @Aggregation.default: #SUM
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source.StockQuantity as StockQuantity,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'WAERS'
      Source.StockValue as StockValue
}
