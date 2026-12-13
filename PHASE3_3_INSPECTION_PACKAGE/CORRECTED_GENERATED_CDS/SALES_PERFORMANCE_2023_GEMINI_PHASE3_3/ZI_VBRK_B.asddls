@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: 'Billing Document Header Basic View'
@VDM.viewType: #BASIC
define view entity ZI_VBRK_B
  as select from vbrk
{
  key vbeln as VBELN,
      fkdat as BillingDate,
      vkorg as SalesOrganization,
      kunag as KUNAG,
      fksto as Fksto
}
where
  fksto <> 'X'