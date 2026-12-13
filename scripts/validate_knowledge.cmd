@echo off
setlocal
pushd "%~dp0.."

if exist ".venv\Scripts\activate.bat" call .venv\Scripts\activate.bat
set "PYTHONPATH=%CD%\backend"

echo [1/4] Validating consolidated SAP CDS knowledge base...
python sap_cds_knowledge_base\validate_knowledge.py
if errorlevel 1 (
    popd
    exit /b 1
)

echo [2/4] Validating annotation knowledge...
python sap_cds_annotation_knowledge\validate_local.py
if errorlevel 1 (
    popd
    exit /b 1
)

echo [3/4] Validating technical knowledge...
python sap_cds_technical_knowledge\validate_local.py
if errorlevel 1 (
    popd
    exit /b 1
)

echo [4/4] Validating TemplateRegistry and Release CompatibilityEngine (2023 and 2025)...
python -c "from app.knowledge import TemplateRegistry, CompatibilityEngine; tr = TemplateRegistry(); ce = CompatibilityEngine(); print('Templates:', len(tr.templates), '2023_Anns:', len(ce.get_compatible_annotations('2023')), '2025_Anns:', len(ce.get_compatible_annotations('2025')))"
set "RC=%ERRORLEVEL%"

popd
exit /b %RC%
