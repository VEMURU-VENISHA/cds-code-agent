# Integration Recommendations for Existing CDS Agent

1. Load `sap_cds_annotation_knowledge/sources/release_mapping.json` to map detected `SAP_BASIS` (`758` -> `2023`, `816` -> `2025`) to the target annotation knowledge folder.
2. Use `annotation_dependencies.json` and `annotation_validation_rules.json` in `AnnotationValidator` to enforce scope-aware validation (e.g., allowing `@Consumption.defaultValue` on `PARAMETER` scope in Cubes, requiring `@AccessControl.authorizationCheck: #NOT_ALLOWED` on `provider contract analytical_query`).
3. Use `s4hana_2023/templates/` for deterministic Cube and Analytical Projection generation.
