@EndUserText.label: 'Analytical Cube for Sales Performance'
@AccessControl.authorizationCheck: #CHECK
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity ZI_SALES_ANALYTICS_CUBE
  with parameters
    P_KeyDate : abap.dats
  as select from ZI_SALES_COMP( P_KeyDate : $parameters.P_KeyDate ) as Source
{
  key Source.CompanyCode as CompanyCode,
  key Source.Customer as Customer,
  key Source.BELNR as BELNR,
      Source.PostingDate as PostingDate,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'WAERS'
      Source.OpenAmount as OpenAmount,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'WAERS'
      Source.OpenAmount as CustomerOpenAmount,
      @Aggregation.default: #NONE
      dats_days_between( NETDT, $parameters.P_KeyDate ) as AgingBucket
}
