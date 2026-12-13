@EndUserText.label: 'Sales Organization Text'
@ObjectModel.dataCategory: #TEXT
@ObjectModel.representativeKey: 'SalesOrganization'
@AccessControl.authorizationCheck: #NOT_REQUIRED
define view entity ZI_TVKOT_T
  as select from tvkot
{
  @Semantics.language: true
  key spras as Language,
  key vkorg as SalesOrganization,
      @Semantics.text: true
      vtext as SalesOrganizationDescription
}
