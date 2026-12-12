# Annotation Knowledge Reference

All annotation rules are implemented in `backend/app/knowledge/annotations_registry.py` and enforced by `AnnotationValidator` and `StaticDDLValidator`.

## Candidate Cube Header Annotations
- `@EndUserText.label` (`MANDATORY`)
- `@VDM.viewType: #COMPOSITE` (`MANDATORY`)
- `@Analytics.dataCategory: #CUBE` (`MANDATORY`)
- `@Analytics.internalName: #LOCAL` (`CONDITIONAL`)
- `@AccessControl.authorizationCheck: #CHECK | #NOT_REQUIRED` (`MANDATORY` — never silently downgraded)
- `@Metadata.ignorePropagatedAnnotations: true` (`MANDATORY` — forces explicit field semantic/aggregation restatement)
- `@AbapCatalog.viewEnhancementCategory: [#NONE]` (`CONDITIONAL`)
- `@ObjectModel.usageType` (`OPTIONAL`)
- `@ObjectModel.modelingPattern: #ANALYTICAL_CUBE` / `@ObjectModel.supportedCapabilities: [#ANALYTICAL_PROVIDER]` (`PROPOSED` until verified against S3D release)

## Field-Level Cube Annotations
- `@Aggregation.default: #SUM | #MIN | #MAX | #NONE | #FORMULA`
- `@Semantics.amount.currencyCode` (mandatory on `CURR` measures)
- `@Semantics.quantity.unitOfMeasure` (mandatory on `QUAN` measures)
- `@Semantics.currencyCode: true` / `@Semantics.unitOfMeasure: true`
- `@ObjectModel.foreignKey.association` / `@ObjectModel.text.association` (only when association exists and is exposed)

## Future Consumption Boundary
`@Analytics.query`, `@AnalyticsDetails.query.*`, `@Consumption.filter`, and `@UI.*` are retained in knowledge only and blocked inside Cube DDL.
