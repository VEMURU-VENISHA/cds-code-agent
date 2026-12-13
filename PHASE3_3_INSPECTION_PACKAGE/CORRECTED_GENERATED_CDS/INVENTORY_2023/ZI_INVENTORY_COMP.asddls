@EndUserText.label: 'Separate-fact grain UNION ALL Composite preserving non-overl'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #COMPOSITE
define view entity ZI_INVENTORY_COMP
  as select from ZI_MARD_B as Source1
{
  key Source1.Material as Material,
  key Source1.Plant as Plant,
  key Source1.StorageLocation as StorageLocation,
  key cast( '' as abap.char( 40 ) ) as ValuationArea,
      @Semantics.currencyCode: true
      cast( '' as abap.cuky ) as WAERS,
      @Semantics.unitOfMeasure: true
      Source1.MEINS as MEINS,
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source1.CurrentStockQuantity as CurrentStockQuantity,
      @Semantics.amount.currencyCode: 'WAERS'
      cast( 0 as abap.curr( 15, 2 ) ) as StockValue
}
union all
  select from ZI_MBEW_B as Source2
{
  key Source2.MATNR as Material,
  key cast( '' as abap.char( 40 ) ) as Plant,
  key cast( '' as abap.char( 40 ) ) as StorageLocation,
  key Source2.ValuationArea as ValuationArea,
      @Semantics.currencyCode: true
      Source2.WAERS as WAERS,
      @Semantics.unitOfMeasure: true
      cast( '' as abap.unit ) as MEINS,
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      cast( 0 as abap.quan( 13, 3 ) ) as CurrentStockQuantity,
      @Semantics.amount.currencyCode: 'WAERS'
      Source2.StockValue as StockValue
}
