@EndUserText.label: 'Basic view over MBEW (PRIMARY_TRANSACTIONAL)'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_MBEW_B
  as select from MBEW as Source
{
  key Source.MATNR as MATNR,
  key Source.BWKEY as ValuationArea,
  key Source.BWTAR as BWTAR,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Semantics.unitOfMeasure: true
      Source.MEINS as MEINS,
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source.LBKUM as ValuatedStockQuantity,
      @Semantics.amount.currencyCode: 'WAERS'
      Source.SALK3 as StockValue
}
