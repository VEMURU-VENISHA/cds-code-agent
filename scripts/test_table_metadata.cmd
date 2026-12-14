@echo off
setlocal
set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "PYTHONPATH=%ROOT%\backend"
if "%~1"=="" (
    set "TABLES=VBRK VBRP VBAK VBAP KNA1 KNVV KNB1 MARA MAKT MARC TVKO TVKOT TVTW TVTWT TSPA TSPAT T001 T005T TCURR TCURX VBPA BKPF"
) else (
    set "TABLES=%*"
)
"%ROOT%\.venv\Scripts\python.exe" -c "import json, sys; from app.config.settings import Settings; from app.connectors.adt_connector import SAPADTConnector; s=Settings(); assert s.sap_live_read_only; c=SAPADTConnector(s); res={}; [res.setdefault(t, c.get_ddic_table_or_structure(t)) for t in sys.argv[1:]]; print(json.dumps({k: {'status': v.get('status'), 'provenance': v.get('provenance'), 'direct_fields': v.get('direct_field_count', 0), 'includes': v.get('includes', []), 'expanded_fields': len(v.get('fields', [])), 'uri': v.get('uri')} for k,v in res.items()}, indent=2))" %TABLES%
endlocal
