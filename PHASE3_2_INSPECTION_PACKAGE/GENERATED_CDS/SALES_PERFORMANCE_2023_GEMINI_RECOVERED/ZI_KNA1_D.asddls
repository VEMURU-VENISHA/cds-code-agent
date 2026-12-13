@EndUserText.label: 'Customer Dimension'
@Analytics.dataCategory: #DIMENSION
@ObjectModel.representativeKey: 'CustomerID'
@AccessControl.authorizationCheck: #CHECK
@ObjectModel.usageType: {
  serviceQuality: #A,
  sizeCategory: #M,
  dataClass: #MASTER
}
define view entity ZI_KNA1_D
  as select from ZI_KNA1_B
{
  key CustomerID,
      CustomerName
}
