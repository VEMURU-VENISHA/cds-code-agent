@EndUserText.label: 'Separate-fact grain UNION ALL Composite preserving non-overl'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #COMPOSITE
define view entity ZI_INVENTORY_COMP
  as select from ZI_MARD_B as Source1
left outer join ZI_T001W_B as Lkp1
  on Source1.Plant = Lkp1.Werks
{
  key Source1.Material as Material,
  key Source1.Plant as Plant,
  key Source1.StorageLocation as StorageLocation,
  key Lkp1.Bwkey as ValuationArea,
  key cast( '' as abap.char( 40 ) ) as BWTAR,
      @Semantics.currencyCode: true
      cast( '' as abap.cuky ) as WAERS,
      @Semantics.unitOfMeasure: true
      Source1.MEINS as MEINS,
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source1.CurrentStockQuantity as CurrentStockQuantity,
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      cast( 0 as abap.quan( 13, 3 ) ) as ValuatedStockQuantity,
      @Semantics.amount.currencyCode: 'WAERS'
      cast( 0 as abap.curr( 15, 2 ) ) as StockValue
}
union all
  select from ZI_MBEW_B as Source2
left outer join ZI_T001W_B as Lkp2
  on Source2.ValuationArea = Lkp2.Bwkey
{
  key Source2.MATNR as Material,
  key Lkp2.Werks as Plant,
  key cast( '' as abap.char( 40 ) ) as StorageLocation,
  key Source2.ValuationArea as ValuationArea,
  key Source2.BWTAR as BWTAR,
      @Semantics.currencyCode: true
      Source2.WAERS as WAERS,
      @Semantics.unitOfMeasure: true
      Source2.MEINS as MEINS,
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      cast( 0 as abap.quan( 13, 3 ) ) as CurrentStockQuantity,
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source2.ValuatedStockQuantity as ValuatedStockQuantity,
      @Semantics.amount.currencyCode: 'WAERS'
      Source2.StockValue as StockValue
}
