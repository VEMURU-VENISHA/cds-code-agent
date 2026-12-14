@echo off
setlocal
set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "PYTHONPATH=%ROOT%\backend"
if "%~1"=="" (
    set "TABLES=VBRK VBRP KNA1 MAKT TVKOT"
) else (
    set "TABLES=%*"
)
"%ROOT%\.venv\Scripts\python.exe" -c "import json, sys; from pathlib import Path; from app.config.settings import Settings; from app.connectors.adt_connector import SAPADTConnector; from app.extraction.table_extractor import BatchTableMetadataExtractor; from app.storage.sqlite_store import SQLiteStore; s=Settings(); assert s.sap_live_read_only; c=SAPADTConnector(s); st=SQLiteStore(s.resolved_db_path()); ex=BatchTableMetadataExtractor(s, c, st); res=ex.extract_batch(sys.argv[1:], sap_release='2023', force_refresh=True); out={'submitted': res.submitted_count, 'verified': res.verified_count, 'incomplete': res.incomplete_count, 'tables': [{'table_name': t.table_name, 'status': t.retrieval_status, 'field_count': len(t.fields), 'primary_keys': t.primary_keys, 'unknown_types': sum(1 for f in t.fields if f.abap_data_type=='UNKNOWN'), 'sample_fields': [{'field_name': f.field_name, 'is_key': f.is_key, 'data_element': f.data_element, 'abap_data_type': f.abap_data_type} for f in t.fields[:10]]} for t in res.tables]}; p=Path('data/reports/production_table_metadata_diagnostic.json'); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(out, indent=2), encoding='utf-8'); print(json.dumps(out, indent=2))" %TABLES%
endlocal
