@echo off
setlocal
pushd "%~dp0.."

if exist ".venv\Scripts\activate.bat" call .venv\Scripts\activate.bat
set "PYTHONPATH=%CD%\backend"
set "SAP_LIVE_TEST=false"

echo ============================================================
echo Phase 2 Offline Verification Suite ^(No SAP S3D Required^)
echo ============================================================
echo.
echo [1/4] Validating Knowledge Bases, 47 Templates ^& Release Matrix...
call scripts\validate_knowledge.cmd
if errorlevel 1 (
    popd
    exit /b 1
)

echo.
echo [2/4] Generating Knowledge Coverage Report...
python -c "import json; from app.knowledge.coverage_report import generate_knowledge_coverage_report; print(json.dumps(generate_knowledge_coverage_report(), indent=2))"
if errorlevel 1 (
    popd
    exit /b 1
)

echo.
echo [3/4] Running Offline Positive, Negative, Mutation ^& Math Pytest Suites...
python -m pytest backend\tests\test_phase2_knowledge_validators_lab.py backend\tests\test_unified_knowledge.py backend\tests\test_ddl_parser.py backend\tests\test_knowledge_driven_generation.py backend\tests\test_validators_and_errors.py backend\tests\test_multi_layer_generation.py backend\tests\test_table_pipeline_and_release.py backend\tests\test_workflow_orchestrator.py -v
if errorlevel 1 (
    popd
    exit /b 1
)

echo.
echo [4/4] Running Frontend Production Build...
pushd frontend
call npm run build
set "FE_RC=%ERRORLEVEL%"
popd
popd
exit /b %FE_RC%
