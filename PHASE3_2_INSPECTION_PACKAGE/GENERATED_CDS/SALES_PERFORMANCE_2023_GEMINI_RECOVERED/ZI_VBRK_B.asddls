@AbapCatalog.viewEnhancementCategory: [#NONE]
@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: 'Billing Document Header Basic View'
@VDM.viewType: #BASIC
define view entity ZI_VBRK_B
  as select from vbrk
{
  key vbeln as VBELN,
      fkdat as CalendarYear,
      vkorg as SalesOrganization,
      fksto as IsCancelled
}
