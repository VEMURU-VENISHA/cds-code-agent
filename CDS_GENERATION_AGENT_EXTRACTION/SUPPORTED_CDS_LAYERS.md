# Supported CDS Layers

| Layer | Status | Entity Type | Notes |
|---|---|---|---|
| `BASIC` | `IMPLEMENTED_AND_TESTED` | `VIEW_ENTITY` | `@VDM.viewType: #BASIC`; single-source or cross-table semantic ref |
| `TEXT` | `IMPLEMENTED_AND_TESTED` | `VIEW_ENTITY` | `@ObjectModel.dataCategory: #TEXT`, `@Semantics.text`, `@Semantics.language` |
| `DIMENSION` | `IMPLEMENTED_AND_TESTED` | `VIEW_ENTITY` | `@Analytics.dataCategory: #DIMENSION`, `@ObjectModel.representativeKey` |
| `COMPOSITE` | `IMPLEMENTED_AND_TESTED` | `VIEW_ENTITY` | `@VDM.viewType: #COMPOSITE`; joins, unions, grain preservation |
| `HELPER` | `IMPLEMENTED_AND_TESTED` | `VIEW_ENTITY` | Pre-aggregation / snapshot helper views |
| `CUBE` | `IMPLEMENTED_AND_TESTED` | `VIEW_ENTITY` | `@Analytics.dataCategory: #CUBE`, `@Aggregation.default: #SUM` |
| `CONSUMPTION` | `IMPLEMENTED_AND_TESTED` | `PROJECTION_VIEW` / `DDIC_BASED_VIEW` | Transient `provider contract analytical_query` & Classic `@Analytics.query: true` (2023) |
| `DCL` | `IMPLEMENTED_AND_TESTED` | `ACCESS_CONTROL` | `@MappingRole: true define role ...` (deferred when auth metadata is missing) |
| `HIERARCHY` / `EXTENSION` / `METADATA_EXTENSION` / `TABLE_FUNCTION` | `PARTIALLY_IMPLEMENTED` / `PLANNED` | — | Supported in parser/knowledge metadata; not primary multi-layer generator outputs |
