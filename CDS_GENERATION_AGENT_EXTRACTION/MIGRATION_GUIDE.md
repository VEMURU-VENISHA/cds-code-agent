# Migration Guide (Search Agent -> Generation Agent Integration)

1. **Consuming Search Agent Results:**
   - Pass verified standard CDS objects, field mappings, and `REUSE`/`EXTEND`/`WRAP`/`CREATE` decisions via `GENERATION_INPUT_CONTRACT.json` directly into `ArchitecturePlanner` / `GenerationContextBuilder`, skipping redundant table discovery.
2. **Exclude Out-of-Scope Targets:**
   - Keep `SAP_LIVE_READ_ONLY=true` by default; target `S3D` only; do not invoke S3X, Datasphere, SAC, or RSRT.
3. **Windows CMD Commands to Complete & Zip Extraction:**
```cmd
xcopy /E /I /Y sap_cds_release_knowledge CDS_GENERATION_AGENT_EXTRACTION\knowledge\sap_cds_release_knowledge
copy /Y backend\requirements.txt CDS_GENERATION_AGENT_EXTRACTION\requirements.txt
copy /Y frontend\package.json CDS_GENERATION_AGENT_EXTRACTION\package.json
copy /Y frontend\index.html CDS_GENERATION_AGENT_EXTRACTION\index.html
copy /Y .env.example CDS_GENERATION_AGENT_EXTRACTION\.env.example
for /d /r CDS_GENERATION_AGENT_EXTRACTION %d in (__pycache__ .pytest_cache node_modules) do @if exist "%d" rd /s /q "%d"
del /s /q CDS_GENERATION_AGENT_EXTRACTION\*.pyc 2>nul
tar -a -c -f CDS_GENERATION_AGENT_EXTRACTION_FINAL.zip CDS_GENERATION_AGENT_EXTRACTION
```
