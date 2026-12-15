# Annotation & Template Integration Audit

## 1. Annotation Knowledge & Selection
- **Runtime Selector:** `UnifiedKnowledgeLoader.select_annotations_for_context` (`backend/app/knowledge/unified_loader.py`)
- **Coverage:** Supports all 45 annotation categories across Cube/General (`@Analytics.dataCategory: #CUBE`, `@EndUserText.label`, `@AccessControl.authorizationCheck`, `@Metadata.allowExtensions`, `@ObjectModel.usageType.*`, `@AbapCatalog.*` classic-only), Measure/Aggregation (`@DefaultAggregation: #SUM/#MIN/#MAX/#AVG/#COUNT/#COUNT_DISTINCT/#NONE/#FORMULA`, `@Semantics.amount.currencyCode`, `@Semantics.currencyCode`, `@Semantics.quantity.unitOfMeasure`, `@Semantics.unitOfMeasure`), Dimension/Association (`@ObjectModel.foreignKey.association`, `@ObjectModel.text.association`, `@ObjectModel.text.element`, `@ObjectModel.representativeKey`, `@ObjectModel.semanticKey`, `@ObjectModel.dataCategory: #DIMENSION/#TEXT/#HIERARCHY`, `@Analytics.dataCategory: #DIMENSION`, `@Semantics.text`, `@Semantics.language`), and Analytical Query (`@AnalyticsDetails.query.axis`, `sortDirection`, `totals`, `display`, `hidden`, `formula`, `decimals`, `scaling`, `variableSequence`, `@AnalyticsDetails.exceptionAggregationSteps`).
- **Syntax & Layer Separation:**
  - Classic `@AbapCatalog.sqlViewName`, `@AbapCatalog.compiler.compareFilter`, and `@AbapCatalog.preserveKey` are marked `forbidden` in `VIEW_ENTITY` and `TRANSIENT_ANALYTICAL_QUERY`.
  - `@AnalyticsDetails.query.*` annotations are marked `forbidden` in `BASIC`, `COMPOSITE`, and `CUBE`.
  - `TEXT` and `DIMENSION` views do not receive measure/currency/quantity annotations.

## 2. Production Integration
- `WorkflowOrchestrator._execute_31_stage` (`backend/app/workflow/orchestrator.py`) computes `selected_annotations_by_object` per planned CDS object and attaches `selected_annotations` to `session.context["object_contracts"][obj_name]` consumed by `gen.generate_all(...)`.

## 3. Test Execution Status
- **Test execution:** `NOT_RUN` (terminal execution is blocked in this environment).
- **Windows CMD verification commands:**
```cmd
.venv\Scripts\python.exe -m pytest backend\tests\test_annotation_selection.py backend\tests\test_problem_statement_e2e.py -vv
scripts\run_tests.cmd
cd frontend && npm run build
```
