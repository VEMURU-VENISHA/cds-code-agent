@EndUserText.label: 'Analytical Cube for Inventory Performance'
@AccessControl.authorizationCheck: #CHECK
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity ZI_INVENTORY_ANALYTICS_CUBE
  as select from ZI_INVENTORY_COMP as Source
{
  key Source.Material as Material,
  key Source.Plant as Plant,
  key Source.ValuationArea as ValuationArea,
  key Source.StorageLocation as StorageLocation,
  key Source.BWTAR as BWTAR,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Semantics.unitOfMeasure: true
      Source.MEINS as MEINS,
      @Aggregation.default: #SUM
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source.CurrentStockQuantity as CurrentStockQuantity,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'WAERS'
      Source.StockValue as StockValue,
      @Aggregation.default: #SUM
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source.ValuatedStockQuantity as ValuatedStockQuantity
}
