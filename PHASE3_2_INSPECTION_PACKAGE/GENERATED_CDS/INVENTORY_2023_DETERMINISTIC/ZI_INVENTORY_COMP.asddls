@EndUserText.label: 'Multi-source Composite view combining verified transactional'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #COMPOSITE
define view entity ZI_INVENTORY_COMP
  with parameters
    P_KeyDate : abap.dats
  as select from ZI_MARD_B( P_KeyDate : $parameters.P_KeyDate ) as Source
  left outer join ZI_MBEW_B as J1_MBEW
    on Source.Material = J1_MBEW.MATNR
{
  key Source.Material as Material,
  key Source.Plant as Plant,
  key Source.StorageLocation as StorageLocation,
      @Semantics.currencyCode: true
      J1_MBEW.WAERS as WAERS,
      @Semantics.unitOfMeasure: true
      Source.MEINS as MEINS,
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source.StockQuantity as StockQuantity,
      @Semantics.amount.currencyCode: 'WAERS'
      J1_MBEW.StockValue as StockValue
}
