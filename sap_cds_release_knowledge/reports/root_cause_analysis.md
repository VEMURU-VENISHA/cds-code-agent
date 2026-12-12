# Root Cause Analysis: Why `--all` Exited After 16 Records

1. **Validation & Comparison Ran Before Extraction:** `run_extraction.py` executed `validate_knowledge_tree()` and `compare_releases()` on pre-existing static JSON files before fetching anything.
2. **Index-Only Fetching:** `run_extraction.py` only called `fetcher.fetch(index_url)` for `2023` and `2025`, logged `ok=True status=200`, and exited without parsing HTML, discovering child CDS URLs, calling an LLM extractor, or merging new records.
3. **False `only_2023` Comparison:** `release_comparator.py` treated absence from `s4hana_2025/all_annotations.json` as `only_2023` instead of `NOT_EXTRACTED` / `UNKNOWN`.
4. **Resolution:** Implemented `content_parser.py`, `source_discovery.py`, `llm_extractor.py`, `knowledge_merger.py`, fail-fast JS-shell/zero-discovery checks, and `NOT_EXTRACTED` status in `release_comparator.py`.
