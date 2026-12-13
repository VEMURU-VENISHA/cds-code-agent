@EndUserText.label: 'Analytical Dimension view for LFA1'
@AccessControl.authorizationCheck: #CHECK
@Analytics.dataCategory: #DIMENSION
@ObjectModel.representativeKey: 'LIFNR'
@VDM.viewType: #BASIC
define view entity ZI_LFA1_D
  as select from ZI_LFA1_B as Source
{
  key Source.LIFNR as LIFNR,
      Source.SupplierName as SupplierName
}
