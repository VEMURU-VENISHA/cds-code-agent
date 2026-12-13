@EndUserText.label: 'Language-dependent text view for TVKOT'
@AccessControl.authorizationCheck: #NOT_REQUIRED
@ObjectModel.dataCategory: #TEXT
@VDM.viewType: #BASIC
@ObjectModel.representativeKey: 'VKORG'
define view entity ZI_TVKOT_T
  as select from TVKOT as Source
{
  @Semantics.language: true
  key Source.SPRAS as SPRAS,
  key Source.VKORG as VKORG,
      @Semantics.text: true
      Source.VTEXT as SalesOrganizationDescription
}
