@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: 'Billing Document Item Basic View'
@Metadata.ignorePropagatedAnnotations: true
@ObjectModel.usageType: {
  serviceQuality: #A,
  sizeCategory: #XL,
  dataClass: #TRANSACTIONAL
}
@VDM.viewType: #BASIC
define view entity ZI_VBRP_B
  as select from vbrp
{
  key vbeln as BillingDocument,
  key posnr as BillingDocumentItem,
      matnr as ProductID,
      waerk as WAERK,
      vrkme as VRKME,
      @Semantics.quantity.unitOfMeasure: 'VRKME'
      fkimg as TotalBilledQuantity,
      @Semantics.amount.currencyCode: 'WAERK'
      netwr as TotalNetRevenue
}