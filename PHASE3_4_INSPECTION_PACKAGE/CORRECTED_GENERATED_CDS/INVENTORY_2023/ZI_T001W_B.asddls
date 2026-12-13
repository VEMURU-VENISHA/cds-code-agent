@EndUserText.label: 'Basic view over T001W (CONFIGURATION)'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_T001W_B
  as select from T001W as Source
{
  key Source.WERKS as Werks,
      Source.BWKEY as Bwkey,
      Source.NAME1 as Name1
}
