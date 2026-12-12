# Final Technical Knowledge Audit (`sap_cds_technical_knowledge/`)

- **Existing CDS Agent & `sap_cds_annotation_knowledge/`:** Untouched.
- **Populated Categories (2023 & 2025):**
  - Built-in functions, data types, casting, typed literals, session fields, parameters, arithmetic/CASE rules, currency/quantity semantics, calculated units, SQL/analytical/exception aggregation, analytical projection formulas, restricted measures, calculated measures, KPI patterns, joins, associations, cardinality, activation errors, and templates (`basic_view_entity`, `cube_view_entity`, `consumption_query`, `analytical_projection`).
- **Note on Validator:** `validate_local.py` counts list-based JSON records (`data` as `list`) and does not include single-object template JSONs in its `Documentation-verified records` count.
- **ADT Verification:** `0` (`adt_verified: false` across all records).
- **Validation Execution Status:** `NOT_RUN` (terminal execution is blocked in this environment).
