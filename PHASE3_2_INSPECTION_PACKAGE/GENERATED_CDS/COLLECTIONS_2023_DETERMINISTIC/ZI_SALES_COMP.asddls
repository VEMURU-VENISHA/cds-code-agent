@EndUserText.label: 'Multi-source Composite view combining verified transactional'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #COMPOSITE
define view entity ZI_SALES_COMP
  with parameters
    P_KeyDate : abap.dats
  as select from ZI_BSID_B( P_KeyDate : $parameters.P_KeyDate ) as Source
{
  key Source.CompanyCode as CompanyCode,
  key Source.Customer as Customer,
  key Source.BELNR as BELNR,
      Source.PostingDate as PostingDate,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Semantics.amount.currencyCode: 'WAERS'
      Source.OpenAmount as OpenAmount
}
