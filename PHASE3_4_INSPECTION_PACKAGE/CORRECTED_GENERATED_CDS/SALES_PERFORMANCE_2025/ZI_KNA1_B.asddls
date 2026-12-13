@EndUserText.label: 'Basic master-data view for KNA1'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_KNA1_B
  as select from KNA1 as Source
{
  key Source.KUNNR as KUNNR,
      Source.NAME1 as CustomerName
}
