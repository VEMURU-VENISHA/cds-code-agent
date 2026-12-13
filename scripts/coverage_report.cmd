@echo off
setlocal
pushd "%~dp0.."

if exist ".venv\Scripts\activate.bat" call .venv\Scripts\activate.bat
set "PYTHONPATH=%CD%\backend"

echo [INFO] Generating Technical Knowledge ^& Template Coverage Report...
python -c "import json, pathlib; from app.knowledge.coverage_report import generate_knowledge_coverage_report; r=generate_knowledge_coverage_report(); out=pathlib.Path('docs/KNOWLEDGE_COVERAGE_REPORT.json'); out.write_text(json.dumps(r, indent=2), encoding='utf-8'); print('Saved', out); print(json.dumps(r, indent=2))"
set "RC=%ERRORLEVEL%"

popd
exit /b %RC%
