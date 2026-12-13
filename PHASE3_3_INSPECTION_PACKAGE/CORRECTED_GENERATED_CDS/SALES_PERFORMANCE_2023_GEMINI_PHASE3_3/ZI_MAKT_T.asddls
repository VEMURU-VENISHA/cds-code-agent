@EndUserText.label: 'Product Text'
@AccessControl.authorizationCheck: #NOT_REQUIRED
@ObjectModel.dataCategory: #TEXT
@ObjectModel.representativeKey: 'MATNR'
define view entity ZI_MAKT_T
  as select from makt
{
      @Semantics.language: true
  key spras as SPRAS,
  key matnr as MATNR,
      @Semantics.text: true
      maktx as ProductDescription
}