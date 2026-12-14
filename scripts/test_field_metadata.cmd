@echo off
setlocal
set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "PYTHONPATH=%ROOT%\backend"
if "%~1"=="" (
    echo Usage: test_field_metadata.cmd TABLE FIELD1 FIELD2 ...
    exit /b 1
)
"%ROOT%\.venv\Scripts\python.exe" -c "import json, sys; from app.config.settings import Settings; from app.connectors.adt_connector import SAPADTConnector; s=Settings(); assert s.sap_live_read_only; c=SAPADTConnector(s); tbl=sys.argv[1].upper(); wanted={f.upper() for f in sys.argv[2:]}; meta=c.get_ddic_table_or_structure(tbl); out=[]; [out.append({**f, **c.resolve_data_element(f.get('data_element','UNKNOWN'))}) for f in meta.get('fields',[]) if not wanted or f['name'].upper() in wanted]; print(json.dumps({'table': tbl, 'fields': out}, indent=2))" %*
endlocal
