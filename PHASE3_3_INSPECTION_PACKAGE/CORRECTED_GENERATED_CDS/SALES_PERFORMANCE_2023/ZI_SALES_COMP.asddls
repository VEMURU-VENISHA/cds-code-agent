@EndUserText.label: 'Multi-source Composite view combining verified transactional'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #COMPOSITE
define view entity ZI_SALES_COMP
  as select from ZI_VBRP_B as Source
  left outer join ZI_VBRK_B as J1_VBRK
    on Source.BillingDocument = J1_VBRK.VBELN
  left outer join ZI_TVKOT_T as J2_TVKOT
    on J1_VBRK.SalesOrganization = J2_TVKOT.VKORG and J2_TVKOT.SPRAS = $session.system_language
  left outer join ZI_MAKT_T as J3_MAKT
    on Source.Product = J3_MAKT.MATNR and J3_MAKT.SPRAS = $session.system_language
  left outer join ZI_KNA1_D as J4_KNA1
    on J1_VBRK.Customer = J4_KNA1.KUNNR
{
  key Source.BillingDocument as BillingDocument,
  key Source.BillingDocumentItem as BillingDocumentItem,
      Source.Product as Product,
      J1_VBRK.BillingDate as BillingDate,
      J1_VBRK.SalesOrganization as SalesOrganization,
      J1_VBRK.Customer as Customer,
      J1_VBRK.Fksto as Fksto,
      J2_TVKOT.SalesOrganizationDescription as SalesOrganizationDescription,
      J3_MAKT.ProductDescription as ProductDescription,
      J4_KNA1.CustomerName as CustomerName,
      @Semantics.currencyCode: true
      Source.WAERK as WAERK,
      @Semantics.unitOfMeasure: true
      Source.VRKME as VRKME,
      @Semantics.quantity.unitOfMeasure: 'VRKME'
      Source.BilledQuantity as BilledQuantity,
      @Semantics.amount.currencyCode: 'WAERK'
      Source.NetRevenue as NetRevenue
}
