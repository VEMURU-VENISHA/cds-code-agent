@EndUserText.label: 'Analytical Cube for Procurement Performance'
@AccessControl.authorizationCheck: #CHECK
@VDM.viewType: #COMPOSITE
@Analytics.dataCategory: #CUBE
@Analytics.internalName: #LOCAL
@Metadata.ignorePropagatedAnnotations: true
@AbapCatalog.viewEnhancementCategory: [#NONE]
define view entity ZI_PROCUREMENT_PERF_CUBE
  as select from ZI_PROCUREMENT_COMP as Source
{
  key Source.PurchaseOrder as PurchaseOrder,
  key Source.PoItem as PoItem,
      Source.Supplier as Supplier,
      Source.SupplierName as SupplierName,
      Source.Material as Material,
      Source.PurchasingOrganization as PurchasingOrganization,
      @Semantics.currencyCode: true
      Source.WAERS as WAERS,
      @Semantics.unitOfMeasure: true
      Source.MEINS as MEINS,
      @Aggregation.default: #SUM
      @Semantics.amount.currencyCode: 'WAERS'
      Source.PurchaseOrderValue as PurchaseOrderValue,
      @Aggregation.default: #SUM
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source.OrderQuantity as OrderQuantity
}
