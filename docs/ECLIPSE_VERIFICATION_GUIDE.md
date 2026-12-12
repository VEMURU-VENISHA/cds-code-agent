# Eclipse ADT Verification Guide

1. Open Eclipse with ABAP Development Tools (ADT).
2. Switch to the **ABAP** perspective.
3. Connect to the **S3D** ABAP Project and confirm the SAP client matches `.env`.
4. Refresh the target development package if needed.
5. Press `Ctrl+Shift+A` (Open ABAP Development Object).
6. Search for the generated Cube CDS name (e.g., `ZI_..._CUBE`).
7. Open the Data Definition, verify the DDL source matches the approved hash, and confirm `Active` status.
8. Run **Data Preview** (and **RSRT** / analytical query test once a Consumption View is built).
