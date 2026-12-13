@EndUserText.label: 'Sales Organization Text'
@AccessControl.authorizationCheck: #NOT_REQUIRED
@ObjectModel.dataCategory: #TEXT
@ObjectModel.representativeKey: 'VKORG'
define view entity ZI_TVKOT_T
  as select from tvkot
{
  @Semantics.language: true
  key spras as SPRAS,
  key vkorg as VKORG,
      @Semantics.text: true
      vtext as SalesOrganizationDescription
}