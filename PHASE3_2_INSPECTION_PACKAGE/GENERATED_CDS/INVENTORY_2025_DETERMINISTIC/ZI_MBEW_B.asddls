@EndUserText.label: 'Basic view over MBEW (ITEM)'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_MBEW_B
  as select from MBEW as Source
{
  key Source.MATNR as MATNR,
  key Source.BWKEY as BWKEY,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Semantics.amount.currencyCode: 'WAERS'
      Source.SALK3 as StockValue
}
