# Consolidation Report (`sap_cds_knowledge_base/`)

- **Source Libraries:** `sap_cds_annotation_knowledge/`, `sap_cds_technical_knowledge/`, `sap_cds_graph_knowledge/`.
- **Consolidator:** `consolidate.py` builds `master_knowledge.json`, `knowledge_manifest.json`, `knowledge_index.json`, `reports/conflicting_knowledge.json`, and `reports/deduplication_report.json`.
- **Validator:** `validate_knowledge.py` checks JSON syntax, unique `canonical_id`s, and manifest count consistency.
- **Execution Status:** `NOT_RUN` (terminal execution is blocked in this environment).
