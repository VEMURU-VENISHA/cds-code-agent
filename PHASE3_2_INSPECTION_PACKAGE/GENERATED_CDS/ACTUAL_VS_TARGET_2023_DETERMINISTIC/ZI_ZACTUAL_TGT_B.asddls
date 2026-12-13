@EndUserText.label: 'Basic view over ZACTUAL_TGT (TARGET_PLANNING)'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_ZACTUAL_TGT_B
  as select from ZACTUAL_TGT as Source
{
  key Source.VKORG as SalesOrganization,
  key Source.KUNNR as Customer,
      @Semantics.currencyCode: true
      Source.WAERK as WAERK,
      @Semantics.amount.currencyCode: 'WAERK'
      Source.ACTUAL_AMT as ActualRevenue,
      @Semantics.amount.currencyCode: 'WAERK'
      Source.TARGET_AMT as TargetRevenue
}
