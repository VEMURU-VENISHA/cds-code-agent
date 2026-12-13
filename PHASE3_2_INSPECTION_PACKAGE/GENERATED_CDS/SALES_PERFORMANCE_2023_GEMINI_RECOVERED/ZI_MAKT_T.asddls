@EndUserText.label: 'Product Text'
@ObjectModel.dataCategory: #TEXT
@ObjectModel.representativeKey: 'MATNR'
@AccessControl.authorizationCheck: #NOT_REQUIRED
define view entity ZI_MAKT_T
  as select from makt as Source
{
  @Semantics.language: true
  key Source.spras as SPRAS,
  key Source.matnr as MATNR,
      @Semantics.text: true
      Source.maktx as ProductDescription
}
