@EndUserText.label: 'Basic view over EKKO (HEADER)'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_EKKO_B
  as select from EKKO as Source
{
  key Source.EBELN as EBELN,
      Source.LIFNR as Supplier,
      Source.EKORG as PurchasingOrganization
}
