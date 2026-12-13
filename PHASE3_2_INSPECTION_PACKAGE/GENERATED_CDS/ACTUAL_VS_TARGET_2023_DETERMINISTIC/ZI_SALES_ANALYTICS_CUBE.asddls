@EndUserText.label: 'Analytical Cube for Sales Performance'
@AccessControl.authorizationCheck: #CHECK
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity ZI_SALES_ANALYTICS_CUBE
  as select from ZI_SALES_COMP as Source
{
  key Source.SalesOrganization as SalesOrganization,
  key Source.Customer as Customer,
      @Semantics.currencyCode: true
      Source.WAERK as WAERK,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'WAERK'
      Source.ActualRevenue as ActualRevenue,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'WAERK'
      Source.TargetRevenue as TargetRevenue
}
