@EndUserText.label: 'Basic master-data view for LFA1'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_LFA1_B
  as select from LFA1 as Source
{
  key Source.LIFNR as LIFNR,
      Source.NAME1 as SupplierName
}
