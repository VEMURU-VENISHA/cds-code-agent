@EndUserText.label: 'Analytical Cube for Collections Performance'
@AccessControl.authorizationCheck: #CHECK
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity ZI_COLLECTIONS_CUBE
  with parameters
    P_KeyDate : abap.dats
  as select from ZI_COLLECTIONS_COMP as Source
{
  key Source.CompanyCode as CompanyCode,
  key Source.Customer as Customer,
  key Source.BELNR as BELNR,
      Source.PostingDate as PostingDate,
      Source.DueDate as DueDate,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'WAERS'
      Source.OpenAmount as OpenAmount,
      @Aggregation.default: #NONE
      case when dats_days_between( Source.DueDate, $parameters.P_KeyDate ) <= 0 then 'Current' when dats_days_between( Source.DueDate, $parameters.P_KeyDate ) <= 30 then '1-30 Days' when dats_days_between( Source.DueDate, $parameters.P_KeyDate ) <= 60 then '31-60 Days' when dats_days_between( Source.DueDate, $parameters.P_KeyDate ) <= 90 then '61-90 Days' else '90+ Days' end as AgingBucket,
      @Aggregation.default: #NONE
      dats_days_between( Source.DueDate, $parameters.P_KeyDate ) as DaysOverdue
}
