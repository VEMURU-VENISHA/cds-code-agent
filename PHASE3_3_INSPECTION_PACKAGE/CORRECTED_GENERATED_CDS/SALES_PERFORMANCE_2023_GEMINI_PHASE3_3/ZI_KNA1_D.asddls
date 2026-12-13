@EndUserText.label: 'Customer Dimension'
@Analytics.dataCategory: #DIMENSION
@ObjectModel.representativeKey: 'CustomerID'
@ObjectModel.modelingPattern: #ANALYTICAL_DIMENSION
@ObjectModel.supportedCapabilities: [ #ANALYTICAL_DIMENSION, #CDS_MODELING_DATA_SOURCE ]
@AccessControl.authorizationCheck: #CHECK
@Metadata.ignorePropagatedAnnotations: true
define view entity ZI_KNA1_D
  as select from ZI_KNA1_B
{
  key CustomerID,
      CustomerName
}