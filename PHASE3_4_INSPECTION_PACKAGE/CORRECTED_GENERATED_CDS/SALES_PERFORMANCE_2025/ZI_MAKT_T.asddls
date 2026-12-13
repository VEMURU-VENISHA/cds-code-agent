@EndUserText.label: 'Language-dependent text view for MAKT'
@AccessControl.authorizationCheck: #NOT_REQUIRED
@ObjectModel.dataCategory: #TEXT
@VDM.viewType: #BASIC
@ObjectModel.representativeKey: 'SPRAS'
define view entity ZI_MAKT_T
  as select from MAKT as Source
{
  key Source.MATNR as MATNR,
  @Semantics.language: true
  key Source.SPRAS as SPRAS,
      @Semantics.text: true
      Source.MAKTX as ProductDescription
}
