# Knowledge Registry Coverage

Last Updated: 2026-12-08

| Registry Area | Implementation File | Rule / Item Count | Verification Status |
|---|---|---|---|
| Annotations (Header, Release-Aware `@Aggregation.default` / `@DefaultAggregation`, Dimension, Text, Future Consumption) | [annotations_registry.py](file:///c:/Users/venisha.vemuru/Desktop/New%20folder/project/cds-agets-cube-code/backend/app/knowledge/annotations_registry.py) | 19 rules + `resolve_aggregation_annotation_name` | `DOCUMENTATION_VERIFIED` / `PROPOSED` |
| Parameters & Source Forwarding | [parameters_registry.py](file:///c:/Users/venisha.vemuru/Desktop/New%20folder/project/cds-agets-cube-code/backend/app/knowledge/parameters_registry.py) | 4 rule families | `DOCUMENTATION_VERIFIED` / `REFERENCE_VERIFIED` |
| Data Types & CAST Matrix | [datatypes_casts_registry.py](file:///c:/Users/venisha.vemuru/Desktop/New%20folder/project/cds-agets-cube-code/backend/app/knowledge/datatypes_casts_registry.py) | 18 types + full CAST matrix | `DOCUMENTATION_VERIFIED` / `REFERENCE_VERIFIED` |
| Functions, Expressions & Typed Literals | [functions_expressions_registry.py](file:///c:/Users/venisha.vemuru/Desktop/New%20folder/project/cds-agets-cube-code/backend/app/knowledge/functions_expressions_registry.py) | 15 function signatures + 4 expression rules | `DOCUMENTATION_VERIFIED` / `REFERENCE_VERIFIED` |
| Currency, Quantity, Calculated Units & Non-Additive Aggregation | [currency_quantity_aggregation_registry.py](file:///c:/Users/venisha.vemuru/Desktop/New%20folder/project/cds-agets-cube-code/backend/app/knowledge/currency_quantity_aggregation_registry.py) | 5 rule families | `DOCUMENTATION_VERIFIED` / `REFERENCE_VERIFIED` |
| Business Formulas & Cancellation/Return Governance | [formulas_registry.py](file:///c:/Users/venisha.vemuru/Desktop/New%20folder/project/cds-agets-cube-code/backend/app/knowledge/formulas_registry.py) | 7 reusable formulas | `DOCUMENTATION_VERIFIED` |
| Architecture, Association Closure, Joins, Grain, Auth, Naming | [architecture_governance_rules.py](file:///c:/Users/venisha.vemuru/Desktop/New%20folder/project/cds-agets-cube-code/backend/app/knowledge/architecture_governance_rules.py) | 7 rules + association closure | `DOCUMENTATION_VERIFIED` |
| Historical SAP CDS Error Catalog & Prevention | [errors_registry.py](file:///c:/Users/venisha.vemuru/Desktop/New%20folder/project/cds-agets-cube-code/backend/app/knowledge/errors_registry.py) | 18 known error entries | `REFERENCE_VERIFIED` / `DOCUMENTATION_VERIFIED` |
| Reference Cube Patterns | `reference_examples/` | Reference Cube + error catalog | `REFERENCE_VERIFIED` (not live S3D activated) |
