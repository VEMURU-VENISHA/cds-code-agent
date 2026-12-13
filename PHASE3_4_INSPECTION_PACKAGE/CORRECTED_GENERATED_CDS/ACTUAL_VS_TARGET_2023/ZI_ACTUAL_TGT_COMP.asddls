@EndUserText.label: 'Multi-source Composite view combining verified transactional'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #COMPOSITE
define view entity ZI_ACTUAL_TGT_COMP
  as select from ZI_ZACTUAL_TGT_B as Source
{
  key Source.SalesOrganization as SalesOrganization,
  key Source.Customer as Customer,
      @Semantics.currencyCode: true
      Source.WAERK as WAERK,
      @Semantics.amount.currencyCode: 'WAERK'
      Source.ActualRevenue as ActualRevenue,
      @Semantics.amount.currencyCode: 'WAERK'
      Source.TargetRevenue as TargetRevenue
}
