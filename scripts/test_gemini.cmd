@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0\.."

set "PYTHON_EXE=python"
if exist "backend\.venv\Scripts\python.exe" set "PYTHON_EXE=backend\.venv\Scripts\python.exe"
if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=.venv\Scripts\python.exe"

set "PYTHONPATH=%CD%\backend"
"%PYTHON_EXE%" -c "from app.config.settings import get_settings; from app.analysis.requirement_analyzer import RequirementAnalyzer; from app.extraction.ddl_parser import DDLParser; s = get_settings(); print('=== Gemini Production Pipeline Check ==='); print('GEMINI_API_KEY configured:', bool((s.gemini_api_key or '').strip())); print('GEMINI_MODEL:', (s.gemini_model or '').strip() or 'NOT_CONFIGURED'); print('ANALYSIS_MODE:', s.analysis_mode); view = DDLParser.parse('@VDM.viewType: #BASIC\ndefine view entity I_SampleSales as select from vbak { key SalesDocument, SalesOrganization, @Semantics.amount.currencyCode: \'TransactionCurrency\' NetAmount, TransactionCurrency }'); req = RequirementAnalyzer(s).analyze(view, 'Analyze net amount by sales organization.'); print('Engine:', req.analysis_engine); print('Fallback:', req.fallback_reason); print('Domain:', req.business_domain, '| Subject:', req.analytical_subject); assert req.analysis_engine.startswith('GEMINI:'), f'Expected GEMINI engine, got {req.analysis_engine} ({req.fallback_reason})'"
exit /b %ERRORLEVEL%
