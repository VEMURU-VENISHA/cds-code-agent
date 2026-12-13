@EndUserText.label: 'Multi-source Composite view combining verified transactional'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #COMPOSITE
define view entity ZI_COLLECTIONS_COMP
  as select from ZI_BSID_B as Source
{
  key Source.CompanyCode as CompanyCode,
  key Source.FiscalYear as FiscalYear,
  key Source.BUZEI as BUZEI,
  key Source.Customer as Customer,
  key Source.BELNR as BELNR,
      Source.DueDate as DueDate,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Semantics.amount.currencyCode: 'WAERS'
      Source.OpenAmount as OpenAmount
}
