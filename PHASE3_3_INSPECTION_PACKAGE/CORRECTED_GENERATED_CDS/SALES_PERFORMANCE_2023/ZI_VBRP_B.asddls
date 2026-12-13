@EndUserText.label: 'Basic view over VBRP (ITEM)'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_VBRP_B
  as select from VBRP as Source
{
  key Source.VBELN as BillingDocument,
  key Source.POSNR as BillingDocumentItem,
      Source.MATNR as Product,
      @Semantics.currencyCode: true
      Source.WAERK as WAERK,
      @Semantics.unitOfMeasure: true
      Source.VRKME as VRKME,
      @Semantics.quantity.unitOfMeasure: 'VRKME'
      Source.FKIMG as BilledQuantity,
      @Semantics.amount.currencyCode: 'WAERK'
      Source.NETWR as NetRevenue
}
