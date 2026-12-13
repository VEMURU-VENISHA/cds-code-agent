@EndUserText.label: 'Analytical Dimension view for KNA1'
@AccessControl.authorizationCheck: #CHECK
@Analytics.dataCategory: #DIMENSION
@ObjectModel.representativeKey: 'KUNNR'
@VDM.viewType: #BASIC
define view entity ZI_KNA1_D
  as select from ZI_KNA1_B as Source
{
  key Source.KUNNR as KUNNR,
      Source.CustomerName as CustomerName
}
