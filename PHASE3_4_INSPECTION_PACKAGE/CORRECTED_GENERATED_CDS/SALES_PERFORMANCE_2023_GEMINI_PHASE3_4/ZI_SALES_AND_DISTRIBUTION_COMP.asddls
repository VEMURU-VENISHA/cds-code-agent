@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: 'Sales and Distribution Composite View'
@VDM.viewType: #COMPOSITE
define view entity ZI_SALES_AND_DISTRIBUTION_COMP
  as select from ZI_VBRP_B as Source
  inner join ZI_VBRK_B as J1_VBRK
    on Source.BillingDocument = J1_VBRK.VBELN
  left outer join ZI_TVKOT_T as J2_TVKOT
    on  J1_VBRK.SalesOrganization = J2_TVKOT.VKORG
    and J2_TVKOT.SPRAS           = $session.system_language
  left outer join ZI_MAKT_T as J3_MAKT
    on  Source.ProductID = J3_MAKT.MATNR
    and J3_MAKT.SPRAS    = $session.system_language
  left outer join ZI_KNA1_D as J4_KNA1
    on J1_VBRK.KUNAG = J4_KNA1.CustomerID
{
  key Source.BillingDocument,
  key Source.BillingDocumentItem,
      Source.ProductID,
      J1_VBRK.BillingDate,
      J1_VBRK.SalesOrganization,
      J1_VBRK.KUNAG,
      J1_VBRK.Fksto,
      J2_TVKOT.SalesOrganizationDescription,
      J3_MAKT.ProductDescription,
      J4_KNA1.CustomerID,
      J4_KNA1.CustomerName,
      Source.WAERK,
      Source.VRKME,
      @Semantics.quantity.unitOfMeasure: 'VRKME'
      Source.TotalBilledQuantity,
      @Semantics.amount.currencyCode: 'WAERK'
      Source.TotalNetRevenue
}