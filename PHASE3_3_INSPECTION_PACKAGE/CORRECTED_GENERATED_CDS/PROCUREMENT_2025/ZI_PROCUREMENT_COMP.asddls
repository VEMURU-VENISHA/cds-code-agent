@EndUserText.label: 'Multi-source Composite view combining verified transactional'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #COMPOSITE
define view entity ZI_PROCUREMENT_COMP
  as select from ZI_EKPO_B as Source
  left outer join ZI_EKKO_B as J1_EKKO
    on Source.PurchaseOrder = J1_EKKO.EBELN
  left outer join ZI_MAKT_T as J2_MAKT
    on Source.Material = J2_MAKT.MATNR and J2_MAKT.SPRAS = $session.system_language
  left outer join ZI_LFA1_D as J3_LFA1
    on J1_EKKO.Supplier = J3_LFA1.LIFNR
{
  key Source.PurchaseOrder as PurchaseOrder,
  key Source.PoItem as PoItem,
      Source.Material as Material,
      J1_EKKO.Supplier as Supplier,
      J1_EKKO.PurchasingOrganization as PurchasingOrganization,
      J3_LFA1.SupplierName as SupplierName,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Semantics.unitOfMeasure: true
      Source.MEINS as MEINS,
      @Semantics.amount.currencyCode: 'WAERS'
      Source.PurchaseOrderValue as PurchaseOrderValue,
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source.OrderQuantity as OrderQuantity
}
