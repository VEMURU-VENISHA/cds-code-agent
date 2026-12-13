@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: 'Billing Document Item'
@Metadata.ignorePropagatedAnnotations: true
@ObjectModel.usageType: {
  serviceQuality: #C,
  sizeCategory: #XL,
  dataClass: #TRANSACTIONAL
}
@VDM.viewType: #BASIC
define view entity ZI_VBRP_B
  as select from vbrp
{
  key vbeln                     as BillingDocument,
  key posnr                     as BillingDocumentItem,
      matnr                     as ProductID,
      @Semantics.quantity.unitOfMeasure: 'VRKME'
      fkimg                     as TotalBilledQuantity,
      @Semantics.unitOfMeasure: true
      vrkme                     as VRKME,
      @Semantics.amount.currencyCode: 'WAERK'
      netwr                     as CurrentYearRevenue,
      @Semantics.currencyCode: true
      waerk                     as WAERK
}
