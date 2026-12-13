@EndUserText.label: 'Basic view over VBRK (HEADER)'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_VBRK_B
  as select from VBRK as Source
{
  key Source.VBELN as VBELN,
      Source.FKDAT as BillingDate,
      Source.VKORG as SalesOrganization,
      Source.KUNAG as Customer,
      Source.FKSTO as Fksto
}
where FKSTO <> 'X'
