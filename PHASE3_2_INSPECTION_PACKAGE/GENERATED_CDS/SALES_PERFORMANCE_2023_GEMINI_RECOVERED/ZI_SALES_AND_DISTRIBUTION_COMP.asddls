@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: 'Sales and Distribution Composite View'
@Metadata.ignorePropagatedAnnotations: true
@ObjectModel.usageType: {
  serviceQuality: #C,
  sizeCategory: #XL,
  dataClass: #TRANSACTIONAL
}
@VDM.viewType: #COMPOSITE
define view entity ZI_SALES_AND_DISTRIBUTION_COMP
  as select from ZI_VBRP_B as Source
  left outer join ZI_VBRK_B as J1_VBRK
    on Source.BillingDocument = J1_VBRK.VBELN
  left outer join ZI_TVKOT_T as J2_TVKOT
    on J1_VBRK.SalesOrganization = J2_TVKOT.VKORG
   and J2_TVKOT.SPRAS = $session.system_language
  left outer join ZI_MAKT_T as J3_MAKT
    on Source.ProductID = J3_MAKT.MATNR
   and J3_MAKT.SPRAS = $session.system_language
  left outer join ZI_KNA1_D as J4_KNA1
    on J1_VBRK.KUNAG = J4_KNA1.KUNNR
{
  key Source.BillingDocument,
  key Source.BillingDocumentItem,
      J1_VBRK.BillingDocumentDate,
      substring(cast(J1_VBRK.BillingDocumentDate as abap.char(8)), 1, 4) as CalendarYear,
      substring(cast(J1_VBRK.BillingDocumentDate as abap.char(8)), 5, 2) as CalendarMonth,
      J1_VBRK.SalesOrganization,
      J2_TVKOT.VTEXT as SalesOrganizationDescription,
      J1_VBRK.KUNAG as CustomerID,
      J4_KNA1.NAME1 as CustomerName,
      Source.ProductID,
      J3_MAKT.MAKTX as ProductDescription,
      @Semantics.currencyCode: true
      Source.TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      Source.NetAmount,
      @Semantics.unitOfMeasure: true
      Source.BillingQuantityUnit,
      @Semantics.quantity.unitOfMeasure: 'BillingQuantityUnit'
      Source.BillingQuantity
}
