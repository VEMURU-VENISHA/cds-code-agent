@EndUserText.label: 'Basic view over EKPO (ITEM)'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_EKPO_B
  as select from EKPO as Source
{
  key Source.EBELN as PurchaseOrder,
  key Source.EBELP as PoItem,
      Source.MATNR as Material,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Semantics.unitOfMeasure: true
      Source.MEINS as MEINS,
      @Semantics.amount.currencyCode: 'WAERS'
      Source.NETWR as PurchaseOrderValue,
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source.MENGE as OrderQuantity
}
