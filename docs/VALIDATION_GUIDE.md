# Validation Guide (23 Pre-Generation Validators + Static & SAP Checks)

`ValidationEngine` (`backend/app/validators/engine.py`) executes 23 deterministic pre-generation validators plus `StaticDDLValidator` (`backend/app/generators/static_validator.py`):

1. `SAPEnvironmentValidator`
2. `SourceMetadataValidator`
3. `RequirementValidator`
4. `FieldReferenceValidator`
5. `AnnotationValidator`
6. `ParameterValidator`
7. `DataTypeValidator`
8. `CastValidator`
9. `FunctionValidator`
10. `ExpressionValidator`
11. `LiteralValidator`
12. `CurrencyValidator`
13. `QuantityValidator`
14. `CalculatedUnitValidator`
15. `AggregationValidator`
16. `AssociationValidator`
17. `JoinValidator`
18. `GrainValidator`
19. `FormulaValidator`
20. `DependencyValidator`
21. `AuthorizationValidator`
22. `NamingValidator`
23. `CompatibilityValidator`
24. `StaticSyntaxValidator` (post-generation DDL re-parse)

Real statuses (`PASS`, `FAIL`, `WARNING`, `NOT_RUN`, `BLOCKED`) are always preserved.
