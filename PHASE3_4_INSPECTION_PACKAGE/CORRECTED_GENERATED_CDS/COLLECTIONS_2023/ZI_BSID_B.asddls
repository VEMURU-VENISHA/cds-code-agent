@EndUserText.label: 'Basic view over BSID (ITEM)'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_BSID_B
  as select from BSID as Source
{
  key Source.BUKRS as CompanyCode,
  key Source.GJAHR as FiscalYear,
  key Source.BUZEI as BUZEI,
  key Source.KUNNR as Customer,
  key Source.BELNR as BELNR,
      Source.NETDT as DueDate,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Semantics.amount.currencyCode: 'WAERS'
      Source.DMBTR as OpenAmount
}
