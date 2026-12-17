"""Unit tests for RequirementAnalyzer, GapAnalyzer, and ArchitecturePlanner."""

from app.analysis.field_classifier import FieldClassifier
from app.analysis.gap_analyzer import GapAnalyzer
from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.config.settings import Settings
from app.extraction.ddl_parser import DDLParser
from app.knowledge.registry_service import KnowledgeBaseService
from app.planning.architecture_planner import ArchitecturePlanner

BASIC_SALES_DDL = """
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity I_BillingItemBasic
  as select from vbrp
  association [0..1] to I_Customer as _Customer on $projection.Customer = _Customer.Customer
{
  key vbeln as BillingDocument,
  key posnr as BillingDocumentItem,
      @ObjectModel.foreignKey.association: '_Customer'
      kunrg as Customer,
      matnr as Product,
      vkorg as SalesOrganization,
      fkdat as BillingDate,
      @Semantics.currencyCode: true
      waerk as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      netwr as NetAmount,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      wavwr as CostAmount,
      @Semantics.unitOfMeasure: true
      vrkme as BillingQuantityUnit,
      @Semantics.quantity.unitOfMeasure: 'BillingQuantityUnit'
      fkimg as BillingQuantity,
      _Customer
}
"""


def test_sales_cube_plan_and_deferred_margin_kpi() -> None:
    settings = Settings(gemini_api_key="", sap_system_id="S3D")
    meta = DDLParser.parse(BASIC_SALES_DDL, cds_name_hint="I_BillingItemBasic")
    sym = FieldClassifier.build_symbol_table(meta)
    analyzer = RequirementAnalyzer(settings)

    req_text = (
        "Create a sales analytical Cube showing net revenue, cost, gross profit, "
        "gross margin percentage and billing quantity by customer, product, "
        "sales organization and billing date in a selected reporting currency."
    )
    req = analyzer.analyze(meta, req_text)
    assert req.business_domain == "Sales"
    assert req.currency_conversion_required is True
    assert "GrossProfit" in req.calculated_measures
    assert "GrossMarginPercentage" in req.kpis

    gap = GapAnalyzer.analyze(meta, sym, req)
    assert gap.unresolved_mandatory_fields == []
    assert "GrossMarginPercentage" in gap.deferred_consumption_kpis

    kb = KnowledgeBaseService()
    plan = ArchitecturePlanner(kb).build_plan(meta, sym, req, gap)
    assert plan.cube_name.startswith("ZI_")
    assert plan.target_system == "S3D"
    assert any(p.name == "P_DisplayCurrency" for p in plan.parameters)
    assert any(c.target_alias == "GrossProfitAmount" for c in plan.calculations)
    assert "GrossMarginPercentage" in plan.deferred_consumption_kpis


def test_gap_analyzer_blocks_unresolved_mandatory_field() -> None:
    settings = Settings(gemini_api_key="", sap_system_id="S3D")
    meta = DDLParser.parse(BASIC_SALES_DDL, cds_name_hint="I_BillingItemBasic")
    sym = FieldClassifier.build_symbol_table(meta)
    req = RequirementAnalyzer(settings).analyze(
        meta, "Create a cube showing NetAmount by WareHouseBinLocation"
    )
    req.dimensions.append("WareHouseBinLocation")
    gap = GapAnalyzer.analyze(meta, sym, req)
    assert "WareHouseBinLocation" in gap.unresolved_mandatory_fields
    assert gap.recommended_architecture == "BLOCKED"


def test_projected_symbol_table_reuses_shared_currency_and_unit_and_flags_conflicts() -> None:
    from app.planning.architecture_planner import ProjectedSymbolTable

    sym = ProjectedSymbolTable()
    assert sym.register("TransactionCurrency", "CURRENCY_CODE", "source:TransactionCurrency") is True
    # Identical semantic reuse -> returns False without conflict
    assert sym.register("transactioncurrency", "CURRENCY_CODE", "source:TransactionCurrency") is False
    assert sym.conflicts == []

    # Conflicting expression with same case-insensitive alias -> blocking conflict
    assert sym.register("NetAmount", "MEASURE", "source:NetAmount") is True
    assert sym.register("netamount", "CALCULATED_MEASURE", "expr:(Source.NetAmount - Source.CostAmount)") is False
    assert len(sym.conflicts) == 1
    assert "collision" in sym.conflicts[0].lower()


def test_shared_currency_and_unit_across_multiple_measures_produces_zero_duplicates() -> None:
    ddl = """
    @VDM.viewType: #BASIC
    define view entity I_MultiMeasureBasic
      as select from vbrp
    {
      key vbeln as BillingDocument,
      @Semantics.currencyCode: true
      waerk as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      netwr as NetAmount,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      wavwr as CostAmount,
      @Semantics.unitOfMeasure: true
      vrkme as SalesUnit,
      @Semantics.quantity.unitOfMeasure: 'SalesUnit'
      fkimg as BillingQuantity,
      @Semantics.quantity.unitOfMeasure: 'SalesUnit'
      brgew as GrossQuantity
    }
    """
    settings = Settings(gemini_api_key="", sap_system_id="S3D")
    meta = DDLParser.parse(ddl, cds_name_hint="I_MultiMeasureBasic")
    sym = FieldClassifier.build_symbol_table(meta)
    req = RequirementAnalyzer(settings).analyze(
        meta, "Show NetAmount, CostAmount, BillingQuantity, GrossQuantity by BillingDocument"
    )
    req.measures = ["NetAmount", "CostAmount", "BillingQuantity", "GrossQuantity"]
    gap = GapAnalyzer.analyze(meta, sym, req)
    plan = ArchitecturePlanner(KnowledgeBaseService()).build_plan(meta, sym, req, gap)

    assert len(plan.currency_references) == 1
    assert len(plan.quantity_references) == 1
    assert plan.unresolved_requirements == []


def test_categorical_dimensions_and_non_additive_measures_protected_across_all_patterns() -> None:
    from app.models.cds import CDSFieldMetadata, CDSViewMetadata
    from app.models.common import AggregationBehavior, AnalyticalRole, TypeVerificationState

    protected_dim_names = [
        "SalesOrganization", "CompanyCode", "DistributionChannel", "Division",
        "SalesOffice", "SalesGroup", "PurchasingOrganization", "PurchasingGroup",
        "Plant", "StorageLocation", "Customer", "Supplier", "Material", "Product",
        "ProductHierarchy", "ProfitCenter", "CostCenter", "BusinessPartner",
        "DocumentType", "BillingType", "FiscalYear", "FiscalPeriod",
        "CalendarYear", "CalendarMonth", "BillingDate", "PostingDate",
        "DocumentNumber", "ItemNumber", "StatusCode", "CurrencyCode", "UnitOfMeasure",
    ]
    fields = [
        CDSFieldMetadata(
            technical_name=name.lower(),
            projected_alias=name,
            abap_data_type="DATS" if "Date" in name else ("CUKY" if name == "CurrencyCode" else ("UNIT" if name == "UnitOfMeasure" else "NUMC" if name in ("FiscalYear", "ItemNumber", "DocumentNumber") else "CHAR")),
            type_verification=TypeVerificationState.SAP_VERIFIED,
            is_key=(name == "DocumentNumber"),
        )
        for name in protected_dim_names
    ]
    # Include genuine additive measures & non-additive numeric subtypes
    # Plus generic / ambiguous numeric fields that MUST NOT become MONETARY_AMOUNT or #SUM
    ambiguous_numeric = [
        "NumericBucketValue",
        "CategoryValue",
        "StatusNumber",
        "SequenceNumber",
        "RankingValue",
        "ScoreValue",
        "TotalCode",
        "GenericSalesValue",
        "UnbackedCostTotal",
    ]
    fields.extend(
        [
            CDSFieldMetadata(technical_name="netwr", projected_alias="NetAmount", abap_data_type="CURR", currency_reference="CurrencyCode", type_verification=TypeVerificationState.SAP_VERIFIED),
            CDSFieldMetadata(technical_name="fkimg", projected_alias="BillingQuantity", abap_data_type="QUAN", quantity_unit_reference="UnitOfMeasure", type_verification=TypeVerificationState.SAP_VERIFIED),
            CDSFieldMetadata(technical_name="netpr", projected_alias="UnitPrice", abap_data_type="CURR", currency_reference="CurrencyCode", type_verification=TypeVerificationState.SAP_VERIFIED),
            CDSFieldMetadata(technical_name="ukurs", projected_alias="ExchangeRate", abap_data_type="DEC", type_verification=TypeVerificationState.SAP_VERIFIED),
            CDSFieldMetadata(technical_name="disc", projected_alias="DiscountPercent", abap_data_type="DEC", type_verification=TypeVerificationState.SAP_VERIFIED),
            CDSFieldMetadata(technical_name="mrat", projected_alias="MarginRatio", abap_data_type="DEC", type_verification=TypeVerificationState.SAP_VERIFIED),
        ]
        + [
            CDSFieldMetadata(
                technical_name=aname.lower(),
                projected_alias=aname,
                abap_data_type="INT4",
                type_verification=TypeVerificationState.SAP_VERIFIED,
            )
            for aname in ambiguous_numeric
        ]
    )
    meta = CDSViewMetadata(cds_name="I_CatTest", ddls_name="I_CATTEST", fields=fields)
    sym = FieldClassifier.build_symbol_table(meta)

    for name in protected_dim_names:
        e = sym.entries[name]
        assert e.aggregation_behavior == AggregationBehavior.NONE, f"{name} must NEVER get ADDITIVE aggregation"
        assert e.analytical_role in (
            AnalyticalRole.KEY, AnalyticalRole.DIMENSION, AnalyticalRole.TIME_DIMENSION,
            AnalyticalRole.CURRENCY_CODE, AnalyticalRole.UNIT_OF_MEASURE,
        ), f"{name} got unexpected role {e.analytical_role}"

    assert sym.entries["NetAmount"].analytical_role == AnalyticalRole.MEASURE
    assert sym.entries["NetAmount"].aggregation_behavior == AggregationBehavior.ADDITIVE
    assert sym.entries["BillingQuantity"].analytical_role == AnalyticalRole.MEASURE
    assert sym.entries["BillingQuantity"].aggregation_behavior == AggregationBehavior.ADDITIVE

    for non_add in ("UnitPrice", "ExchangeRate", "DiscountPercent", "MarginRatio"):
        assert sym.entries[non_add].aggregation_behavior == AggregationBehavior.NON_ADDITIVE

    # Generic / ambiguous INT4 fields without annotations/currency/unit/DDIC backing MUST NEVER auto-sum or become MONETARY_AMOUNT
    from app.models.common import FieldSemanticClass

    for aname in ambiguous_numeric:
        entry = sym.entries[aname]
        assert entry.aggregation_behavior != AggregationBehavior.ADDITIVE, f"{aname} must NOT receive ADDITIVE/#SUM"
        assert FieldSemanticClass.MONETARY_AMOUNT not in entry.semantic_classes, f"{aname} must NOT become MONETARY_AMOUNT"
        assert FieldSemanticClass.ADDITIVE_MEASURE not in entry.semantic_classes
        if entry.analytical_role == AnalyticalRole.UNKNOWN:
            assert entry.needs_review is True


def test_business_cube_naming_avoids_truncation_trailing_underscore_and_sap_collisions() -> None:
    from unittest.mock import MagicMock

    assert ArchitecturePlanner.default_cube_name(
        "P_BillingDocumentItemBasic", "Sales", "Create a Sales Performance Cube"
    ) == "ZI_SALES_PERFORMANCE_CUBE"
    assert ArchitecturePlanner.default_cube_name(
        "I_PurchaseOrderItem", "Procurement", "Create a procurement analytical Cube"
    ) == "ZI_PROCUREMENT_PERF_CUBE"
    no_trail = ArchitecturePlanner.default_cube_name("P_BillingDocumentItemBasic")
    assert not no_trail.endswith("_")
    assert len(no_trail) <= 30

    # Collision avoidance skips existing SAP objects without overwriting (28 chars <= 30)
    mock_conn = MagicMock()
    mock_conn.check_object_exists = MagicMock(side_effect=lambda name: name.upper() == "ZI_SALES_PERFORMANCE_CUBE")
    assert (
        ArchitecturePlanner.default_cube_name(
            "P_BillingDocumentItemBasic", "Sales", "Sales Performance Cube", connector=mock_conn
        )
        == "ZI_SALES_PERFORMANCE_CUBE_02"
    )

    # Multiple sequential collisions pick _03 cleanly
    mock_conn.check_object_exists = MagicMock(
        side_effect=lambda name: name.upper() in ("ZI_SALES_PERFORMANCE_CUBE", "ZI_SALES_PERFORMANCE_CUBE_02")
    )
    assert (
        ArchitecturePlanner.default_cube_name(
            "P_BillingDocumentItemBasic", "Sales", "Sales Performance Cube", connector=mock_conn
        )
        == "ZI_SALES_PERFORMANCE_CUBE_03"
    )


def test_requirement_analyzer_gemini_fallback_reason_distinction(monkeypatch) -> None:
    meta = DDLParser.parse(BASIC_SALES_DDL, cds_name_hint="I_BillingItemBasic")
    txt = "Analyze NetAmount by SalesOrganization"

    r_key = RequirementAnalyzer(Settings(_env_file=None, gemini_api_key="")).analyze(meta, txt)
    assert "GEMINI_API_KEY_NOT_CONFIGURED" in (r_key.fallback_reason or "")

    r_pol = RequirementAnalyzer(Settings(_env_file=None, gemini_api_key="x", allow_gemini_metadata=False)).analyze(meta, txt)
    assert "GEMINI_DISABLED_BY_POLICY" in (r_pol.fallback_reason or "")

    r_auth = RequirementAnalyzer(Settings(_env_file=None, gemini_api_key="x", allow_gemini_metadata=True, gemini_metadata_authorized=False)).analyze(meta, txt)
    assert "METADATA_SHARING_NOT_AUTHORIZED" in (r_auth.fallback_reason or "")

    r_det = RequirementAnalyzer(Settings(_env_file=None, analysis_mode="DETERMINISTIC")).analyze(meta, txt)
    assert "EXPLICIT_DETERMINISTIC_MODE" in (r_det.fallback_reason or "")

    assert "GEMINI_RATE_LIMIT" in RequirementAnalyzer._classify_gemini_failure(RuntimeError("429 Quota exceeded"))
    assert "GEMINI_SERVICE_UNAVAILABLE" in RequirementAnalyzer._classify_gemini_failure(RuntimeError("503 Service Unavailable"))
    assert "GEMINI_MODEL_NOT_AVAILABLE" in RequirementAnalyzer._classify_gemini_failure(RuntimeError("404 model not found"))
    assert "GEMINI_SCHEMA_VALIDATION_FAILED" in RequirementAnalyzer._classify_gemini_failure(ValueError("Invalid structured response"))



def test_deterministic_fallback_separates_sentence_boundaries_and_technical_instructions() -> None:
    from app.analysis.requirement_analyzer import RequirementAnalyzer
    from app.extraction.ddl_parser import DDLParser

    ddl = """
    @VDM.viewType: #BASIC
    @Analytics.dataCategory: #FACT
    define view entity I_PurchaseOrderItem as select from ekpo {
      key PurchaseOrder,
      key PurchaseOrderItem,
      Material,
      Plant,
      SupplierMaterialNumber,
      @Semantics.amount.currencyCode: 'DocumentCurrency'
      NetAmount,
      DocumentCurrency,
      @Semantics.quantity.unitOfMeasure: 'OrderQuantityUnit'
      OrderQuantity,
      OrderQuantityUnit
    }
    """
    view = DDLParser.parse(ddl)
    view.ddls_name = "I_PURCHASEORDERITEM"
    req_text = (
        "Create a Procurement Performance Cube to analyze purchase order net amount and order quantity "
        "by purchasing organization, supplier, material and plant.\n\n"
        "Include appropriate currency and quantity semantics, aggregation annotations and required associations."
    )
    req = RequirementAnalyzer._analyze_deterministic(view, req_text)
    all_req = set(req.required_output)
    assert "PlantIncludeAppropriateCurrency" not in all_req
    assert "QuantitySemantics" not in all_req
    assert "AggregationAnnotations" not in all_req
    assert "RequiredAssociations" not in all_req
    assert req.technical_requirements.get("currency_semantics") is True
    assert req.technical_requirements.get("quantity_semantics") is True
    assert req.technical_requirements.get("aggregation_annotations") is True
    assert req.technical_requirements.get("association_resolution") is True


def test_gap_analyzer_does_not_map_supplier_to_supplier_material_number() -> None:
    from app.analysis.gap_analyzer import GapAnalyzer
    from app.analysis.requirement_analyzer import RequirementAnalyzer
    from app.extraction.ddl_parser import DDLParser
    from app.analysis.field_classifier import FieldClassifier

    ddl = """
    @VDM.viewType: #BASIC
    define view entity I_PurchaseOrderItem as select from ekpo {
      key PurchaseOrder,
      key PurchaseOrderItem,
      Material,
      Plant,
      SupplierMaterialNumber,
      @Semantics.amount.currencyCode: 'DocumentCurrency'
      NetAmount,
      DocumentCurrency
    }
    """
    view = DDLParser.parse(ddl)
    view.ddls_name = "I_PURCHASEORDERITEM"
    req_text = "Create a Procurement Performance Cube to analyze net amount by supplier, material and plant."
    req = RequirementAnalyzer._analyze_deterministic(view, req_text)
    sym = FieldClassifier.build_symbol_table(view, business_context=req_text)
    gap = GapAnalyzer.analyze(view, sym, req)
    supplier_maps = [m for m in gap.mappings if m.required_business_field.lower() == "supplier"]
    assert supplier_maps
    assert supplier_maps[0].actual_source_field != "SupplierMaterialNumber"
    assert supplier_maps[0].actual_source_field is None


def test_gemini_failure_classification_categories() -> None:
    import json
    from app.analysis.requirement_analyzer import RequirementAnalyzer

    assert RequirementAnalyzer._classify_gemini_failure(ValueError("Empty Gemini response body.")).startswith("GEMINI_EMPTY_RESPONSE")
    assert RequirementAnalyzer._classify_gemini_failure(json.JSONDecodeError("bad", "{", 0)).startswith("GEMINI_INVALID_JSON")
    assert RequirementAnalyzer._classify_gemini_failure(RuntimeError("429 RESOURCE_EXHAUSTED")).startswith("GEMINI_RATE_LIMITED")
    assert RequirementAnalyzer._classify_gemini_failure(ValueError("bad schema")).startswith("GEMINI_SCHEMA_VALIDATION_FAILED")


def test_gemini_payload_normalization_handles_nulls_and_string_lists() -> None:
    from app.analysis.requirement_analyzer import RequirementAnalyzer
    from app.models.analysis import StructuredRequirement

    raw = {
        "business_domain": None,
        "analytical_subject": "Sales Performance",
        "business_objective": None,
        "dimensions": "SalesOrganization",
        "measures": ["NetAmount"],
        "aggregation_requirements": ["NetAmount"],
        "technical_requirements": ["currency_semantics"],
        "measure_specs": ["NetAmount"],
        "ambiguities": None,
    }
    norm = RequirementAnalyzer._normalize_gemini_payload(raw, "Analyze NetAmount by SalesOrganization")
    req = StructuredRequirement.model_validate(norm)
    assert req.business_domain == "General"
    assert req.dimensions == ["SalesOrganization"]
    assert req.aggregation_requirements == {}
    assert req.technical_requirements == {}
    assert req.measure_specs == [{"concept": "NetAmount"}]
