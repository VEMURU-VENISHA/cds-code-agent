@EndUserText.label: 'Basic view over MARD (PRIMARY_TRANSACTIONAL)'
@AccessControl.authorizationCheck: #CHECK
@AbapCatalog.viewEnhancementCategory: [#NONE]
@VDM.viewType: #BASIC
define view entity ZI_MARD_B
  as select from MARD as Source
{
  key Source.MATNR as Material,
  key Source.WERKS as Plant,
  key Source.LGORT as StorageLocation,
      @Semantics.unitOfMeasure: true
      Source.MEINS as MEINS,
      @Semantics.quantity.unitOfMeasure: 'MEINS'
      Source.LABST as CurrentStockQuantity
}
