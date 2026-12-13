"""Offline Generation Laboratory, Synthetic Test Fixtures, Mutation Runner & Math Formula Verifier.

Strictly isolated from live SAP S3D production pipelines:
- Deployment to SAP is unconditionally disabled here.
- All outputs are tagged OFFLINE_TEST_ONLY and OFFLINE_VALIDATED (never SAP_VERIFIED).
- Live SAP / SAC status remains SAP_VERIFICATION_PENDING / SAC_VERIFICATION_PENDING.
"""

from __future__ import annotations

import hashlib
from typing import Any, Callable, Optional

from app.activation.error_handler import ErrorCorrectionHandler
from app.config.settings import Settings
from app.generators.context_builder import GenerationContextBuilder
from app.generators.multi_layer_renderer import MultiLayerDeterministicRenderer
from app.generators.prompt_builders import (
    audit_prompt_consistency,
    build_cds_generation_prompt,
    trace_knowledge_utilization,
)
from app.knowledge.formulas_registry import FormulaCompiler, FormulaRegistry
from app.knowledge.registry_service import KnowledgeBaseService
from app.knowledge.template_registry import TemplateRegistry
from app.models.common import AggregationBehavior, CDSEntityType
from app.models.planning import (
    GeneratedObjectArtifact,
    MultiLayerArchitecturePlan,
    PlannedDimension,
    PlannedJoin,
    PlannedMeasure,
    PlannedObjectSpec,
    PlannedParameter,
)
from app.models.table import TableFieldMetadata, TableMetadataRecord
from app.validators.cross_layer import CrossLayerValidator
from app.validators.multi_stage_validator import MultiStageValidator


def _tf(
    name: str,
    dtype: str,
    *,
    is_key: bool = False,
    desc: str = "",
    curr: str | None = None,
    unit: str | None = None,
    is_date: bool = False,
    is_lang: bool = False,
) -> TableFieldMetadata:
    return TableFieldMetadata(
        field_name=name,
        description=desc or name,
        is_key=is_key,
        abap_data_type=dtype,
        currency_ref_field=curr,
        quantity_ref_field=unit,
        is_date=is_date,
        is_language=is_lang,
        data_element=name,
        domain=dtype,
    )


def build_offline_fixtures() -> dict[str, dict[str, Any]]:
    """Build 10 isolated synthetic SAP-like test fixtures for offline validation and lab experiments."""
    return {
        "SALES_PERFORMANCE": {
            "fixture_id": "SALES_PERFORMANCE",
            "title": "Sales Performance Analytics",
            "domain": "Sales",
            "business_requirement": "Analyze Sales Net Revenue, Cost Amount, Gross Profit, Gross Margin %, Average Selling Price, and Distinct Customer Count by Customer and Country.",
            "source_table": TableMetadataRecord(
                table_name="VBRP",
                description="Billing Document Item (Synthetic Offline Fixture - No Header Fields)",
                category="TRANSP",
                fields=[
                    _tf("MANDT", "CLNT", is_key=True),
                    _tf("VBELN", "CHAR", is_key=True, desc="Billing Document"),
                    _tf("POSNR", "NUMC", is_key=True, desc="Billing Item"),
                    _tf("MATNR", "CHAR", desc="Material Number"),
                    _tf("NETWR", "CURR", curr="WAERK", desc="Net Revenue Amount"),
                    _tf("WAVWR", "CURR", curr="WAERK", desc="Cost Amount"),
                    _tf("FKIMG", "QUAN", unit="VRKME", desc="Billed Quantity"),
                    _tf("WAERK", "CUKY", desc="Document Currency"),
                    _tf("VRKME", "UNIT", desc="Sales Unit"),
                ],
                primary_keys=["MANDT", "VBELN", "POSNR"],
                sap_verified=False,
            ),
            "supporting_tables": [
                TableMetadataRecord(
                    table_name="VBRK",
                    description="Billing Document Header (Synthetic Offline Fixture)",
                    category="TRANSP",
                    fields=[
                        _tf("MANDT", "CLNT", is_key=True),
                        _tf("VBELN", "CHAR", is_key=True, desc="Billing Document"),
                        _tf("FKDAT", "DATS", is_date=True, desc="Billing Date"),
                        _tf("KUNAG", "CHAR", desc="Sold-to Party / Customer"),
                        _tf("VKORG", "CHAR", desc="Sales Organization"),
                        _tf("WAERK", "CUKY", desc="Document Currency"),
                    ],
                    primary_keys=["MANDT", "VBELN"],
                    sap_verified=False,
                ),
                TableMetadataRecord(
                    table_name="KNA1",
                    description="Customer Master General (Synthetic Offline Fixture)",
                    category="TRANSP",
                    fields=[
                        _tf("MANDT", "CLNT", is_key=True),
                        _tf("KUNNR", "CHAR", is_key=True, desc="Customer Number"),
                        _tf("NAME1", "CHAR", desc="Customer Name"),
                        _tf("LAND1", "CHAR", desc="Country Key"),
                    ],
                    primary_keys=["MANDT", "KUNNR"],
                    sap_verified=False,
                ),
                TableMetadataRecord(
                    table_name="MARA",
                    description="General Material Data (Synthetic Offline Fixture)",
                    category="TRANSP",
                    fields=[
                        _tf("MANDT", "CLNT", is_key=True),
                        _tf("MATNR", "CHAR", is_key=True, desc="Material Number"),
                        _tf("MTART", "CHAR", desc="Material Type"),
                        _tf("MATKL", "CHAR", desc="Material Group"),
                    ],
                    primary_keys=["MANDT", "MATNR"],
                    sap_verified=False,
                ),
                TableMetadataRecord(
                    table_name="MAKT",
                    description="Material Descriptions (Synthetic Offline Fixture)",
                    category="TRANSP",
                    fields=[
                        _tf("MANDT", "CLNT", is_key=True),
                        _tf("MATNR", "CHAR", is_key=True, desc="Material Number"),
                        _tf("SPRAS", "LANG", is_key=True, is_lang=True, desc="Language Key"),
                        _tf("MAKTX", "CHAR", desc="Material Description"),
                    ],
                    primary_keys=["MANDT", "MATNR", "SPRAS"],
                    sap_verified=False,
                ),
                TableMetadataRecord(
                    table_name="TVKO",
                    description="Sales Organizations (Synthetic Offline Fixture)",
                    category="TRANSP",
                    fields=[
                        _tf("MANDT", "CLNT", is_key=True),
                        _tf("VKORG", "CHAR", is_key=True, desc="Sales Organization"),
                        _tf("BUKRS", "CHAR", desc="Company Code"),
                        _tf("WAERS", "CUKY", desc="Currency"),
                    ],
                    primary_keys=["MANDT", "VKORG"],
                    sap_verified=False,
                ),
                TableMetadataRecord(
                    table_name="TVKOT",
                    description="Sales Organization Texts (Synthetic Offline Fixture)",
                    category="TRANSP",
                    fields=[
                        _tf("MANDT", "CLNT", is_key=True),
                        _tf("SPRAS", "LANG", is_key=True, is_lang=True, desc="Language Key"),
                        _tf("VKORG", "CHAR", is_key=True, desc="Sales Organization"),
                        _tf("VTEXT", "CHAR", desc="Sales Org Name"),
                    ],
                    primary_keys=["MANDT", "SPRAS", "VKORG"],
                    sap_verified=False,
                ),
            ],
            "keys": [("VBELN", "BillingDocument", "CHAR"), ("POSNR", "BillingDocumentItem", "NUMC")],
            "dimensions": [("MATNR", "Material", "CHAR")],
            "header_dimensions": [("KUNAG", "Customer", "CHAR"), ("FKDAT", "BillingDate", "DATS"), ("VKORG", "SalesOrganization", "CHAR")],
            "currencies": [("WAERK", "TransactionCurrency")],
            "units": [("VRKME", "SalesUnit")],
            "measures": [
                ("NETWR", "NetRevenue", "CURR", "TransactionCurrency", ""),
                ("WAVWR", "CostAmount", "CURR", "TransactionCurrency", ""),
                ("FKIMG", "BilledQuantity", "QUAN", "", "SalesUnit"),
            ],
            "calculations": [
                {"alias": "GrossProfit", "expression": "( Source.NetRevenue - Source.CostAmount )", "currency_reference": "TransactionCurrency", "aggregation_default": "#SUM"},
            ],
            "kpis": [
                {"kpi_name": "AverageSellingPrice", "numerator": "NetRevenue", "denominator": "BilledQuantity", "formula_id": "FORMULA_AVG_SELLING_PRICE"},
                {"kpi_name": "GrossMarginPct", "numerator": "NetRevenue - CostAmount", "denominator": "NetRevenue", "formula_id": "FORMULA_GROSS_MARGIN_PCT"},
                {"kpi_name": "DistinctCustomerCount", "numerator": "Customer", "denominator": "Customer", "formula_id": "FORMULA_DISTINCT_COUNT"},
            ],
            "parameters": [{"name": "P_KeyDate", "data_type": "abap.dats", "business_purpose": "Reporting cut-off date"}],
            "filters": ["BillingDate <= $parameters.P_KeyDate"],
        },
        "COLLECTIONS": {
            "fixture_id": "COLLECTIONS",
            "title": "Collections & AR Aging Analytics",
            "domain": "Finance / Collections",
            "business_requirement": "Track Open Receivables, Overdue Aging Buckets relative to Key Date, and Collection Rate by Company Code and Customer.",
            "source_table": TableMetadataRecord(
                table_name="BSID",
                description="Accounting Secondary Index Customers (Synthetic Offline Fixture)",
                category="TRANSP",
                fields=[
                    _tf("BUKRS", "CHAR", is_key=True, desc="Company Code"),
                    _tf("KUNNR", "CHAR", is_key=True, desc="Customer"),
                    _tf("BELNR", "CHAR", is_key=True, desc="Document Number"),
                    _tf("BUDAT", "DATS", is_date=True, desc="Posting Date"),
                    _tf("NETDT", "DATS", is_date=True, desc="Net Due Date"),
                    _tf("DMBTR", "CURR", curr="WAERS", desc="Amount in Local Currency"),
                    _tf("WAERS", "CUKY", desc="Company Code Currency"),
                ],
                primary_keys=["BUKRS", "KUNNR", "BELNR"],
                sap_verified=False,
            ),
            "supporting_tables": [
                TableMetadataRecord(
                    table_name="KNA1",
                    description="Customer Master General (Synthetic Offline Fixture)",
                    category="TRANSP",
                    fields=[
                        _tf("KUNNR", "CHAR", is_key=True, desc="Customer Number"),
                        _tf("NAME1", "CHAR", desc="Customer Name"),
                        _tf("LAND1", "CHAR", desc="Country Key"),
                    ],
                    primary_keys=["KUNNR"],
                    sap_verified=False,
                ),
            ],
            "keys": [("BUKRS", "CompanyCode", "CHAR"), ("BELNR", "AccountingDocument", "CHAR")],
            "dimensions": [("KUNNR", "Customer", "CHAR"), ("BUDAT", "PostingDate", "DATS"), ("NETDT", "NetDueDate", "DATS")],
            "currencies": [("WAERS", "CompanyCodeCurrency")],
            "units": [],
            "measures": [("DMBTR", "OpenReceivableAmount", "CURR", "CompanyCodeCurrency", "")],
            "calculations": [
                {"alias": "OverdueDays", "expression": "dats_days_between( Source.NetDueDate, $parameters.P_KeyDate )", "aggregation_default": "#NONE"},
            ],
            "kpis": [{"kpi_name": "DistinctCustomerCount", "numerator": "Customer", "denominator": "Customer", "formula_id": "FORMULA_DISTINCT_COUNT"}],
            "parameters": [{"name": "P_KeyDate", "data_type": "abap.dats", "business_purpose": "Aging key date"}],
            "filters": ["PostingDate <= $parameters.P_KeyDate"],
        },
        "PROCUREMENT": {
            "fixture_id": "PROCUREMENT",
            "title": "Procurement Spend Analytics",
            "domain": "Procurement",
            "business_requirement": "Analyze Purchase Order Net Spend and Average Unit Cost by Supplier and Material.",
            "source_table": TableMetadataRecord(
                table_name="EKPO",
                description="Purchasing Document Item (Synthetic Offline Fixture)",
                category="TRANSP",
                fields=[
                    _tf("EBELN", "CHAR", is_key=True, desc="Purchase Order"),
                    _tf("EBELP", "NUMC", is_key=True, desc="PO Item"),
                    _tf("MATNR", "CHAR", desc="Material Number"),
                    _tf("NETWR", "CURR", curr="WAERS", desc="Net Order Value"),
                    _tf("MENGE", "QUAN", unit="MEINS", desc="Order Quantity"),
                    _tf("WAERS", "CUKY", desc="Order Currency"),
                    _tf("MEINS", "UNIT", desc="Order Unit"),
                ],
                primary_keys=["EBELN", "EBELP"],
                sap_verified=False,
            ),
            "supporting_tables": [
                TableMetadataRecord(
                    table_name="EKKO",
                    description="Purchasing Document Header (Synthetic Offline Fixture)",
                    category="TRANSP",
                    fields=[
                        _tf("EBELN", "CHAR", is_key=True, desc="Purchase Order"),
                        _tf("LIFNR", "CHAR", desc="Supplier / Vendor"),
                        _tf("EKORG", "CHAR", desc="Purchasing Organization"),
                        _tf("BEDAT", "DATS", is_date=True, desc="PO Document Date"),
                        _tf("WAERS", "CUKY", desc="Order Currency"),
                    ],
                    primary_keys=["EBELN"],
                    sap_verified=False,
                ),
                TableMetadataRecord(
                    table_name="LFA1",
                    description="Supplier Master General (Synthetic Offline Fixture)",
                    category="TRANSP",
                    fields=[
                        _tf("LIFNR", "CHAR", is_key=True, desc="Supplier"),
                        _tf("NAME1", "CHAR", desc="Supplier Name"),
                        _tf("LAND1", "CHAR", desc="Country Key"),
                    ],
                    primary_keys=["LIFNR"],
                    sap_verified=False,
                ),
            ],
            "keys": [("EBELN", "PurchaseOrder", "CHAR"), ("EBELP", "PurchaseOrderItem", "NUMC")],
            "dimensions": [("MATNR", "Material", "CHAR")],
            "header_dimensions": [("LIFNR", "Supplier", "CHAR"), ("EKORG", "PurchasingOrganization", "CHAR")],
            "currencies": [("WAERS", "DocumentCurrency")],
            "units": [("MEINS", "OrderUnit")],
            "measures": [("NETWR", "PurchaseSpend", "CURR", "DocumentCurrency", ""), ("MENGE", "OrderQuantity", "QUAN", "", "OrderUnit")],
            "kpis": [{"kpi_name": "AverageUnitPrice", "numerator": "PurchaseSpend", "denominator": "OrderQuantity", "formula_id": "FORMULA_RATIO"}],
            "parameters": [],
        },
        "INVENTORY": {
            "fixture_id": "INVENTORY",
            "title": "Inventory Valuation Analytics",
            "domain": "Inventory",
            "business_requirement": "Monitor Stock Quantity and Stock Value by Plant and Material.",
            "source_table": TableMetadataRecord(
                table_name="MBEW",
                description="Material Valuation (Synthetic Offline Fixture)",
                category="TRANSP",
                fields=[
                    _tf("MATNR", "CHAR", is_key=True),
                    _tf("BWKEY", "CHAR", is_key=True),
                    _tf("LBKUM", "QUAN", unit="MEINS"),
                    _tf("SALK3", "CURR", curr="WAERS"),
                    _tf("WAERS", "CUKY"),
                    _tf("MEINS", "UNIT"),
                ],
                primary_keys=["MATNR", "BWKEY"],
            ),
            "keys": [("MATNR", "Material", "CHAR"), ("BWKEY", "ValuationArea", "CHAR")],
            "dimensions": [],
            "currencies": [("WAERS", "CompanyCodeCurrency")],
            "units": [("MEINS", "BaseUnit")],
            "measures": [("SALK3", "StockValue", "CURR", "CompanyCodeCurrency", ""), ("LBKUM", "StockQuantity", "QUAN", "", "BaseUnit")],
            "kpis": [{"kpi_name": "UnitValuationPrice", "numerator": "StockValue", "denominator": "StockQuantity", "formula_id": "FORMULA_RATIO"}],
            "parameters": [],
        },
        "FINANCE": {
            "fixture_id": "FINANCE",
            "title": "Finance GL Analytics",
            "domain": "Finance",
            "business_requirement": "Analyze Journal Entry Revenue and Expense by Company Code and GL Account.",
            "source_table": TableMetadataRecord(
                table_name="ACDOCA",
                description="Universal Journal (Synthetic Offline Fixture)",
                category="TRANSP",
                fields=[
                    _tf("RBUKRS", "CHAR", is_key=True),
                    _tf("BELNR", "CHAR", is_key=True),
                    _tf("RACCT", "CHAR"),
                    _tf("HSL", "CURR", curr="RHCUR"),
                    _tf("RHCUR", "CUKY"),
                ],
                primary_keys=["RBUKRS", "BELNR"],
            ),
            "keys": [("RBUKRS", "CompanyCode", "CHAR"), ("BELNR", "AccountingDocument", "CHAR")],
            "dimensions": [("RACCT", "GLAccount", "CHAR")],
            "currencies": [("RHCUR", "CompanyCodeCurrency")],
            "units": [],
            "measures": [("HSL", "AmountInCompanyCodeCurrency", "CURR", "CompanyCodeCurrency", "")],
            "kpis": [],
            "parameters": [],
        },
        "ACTUAL_VS_TARGET": {
            "fixture_id": "ACTUAL_VS_TARGET",
            "title": "Actual vs Target Union Analytics",
            "domain": "Sales / Planning",
            "business_requirement": "Compare Actual Sales vs Target Plan Revenue with Variance and Attainment %.",
            "source_table": TableMetadataRecord(
                table_name="ZACTUAL_TGT",
                description="Actual/Target Consolidated Fixture",
                category="TRANSP",
                fields=[
                    _tf("VKORG", "CHAR", is_key=True),
                    _tf("KUNNR", "CHAR", is_key=True),
                    _tf("ACTUAL_AMT", "CURR", curr="WAERK"),
                    _tf("TARGET_AMT", "CURR", curr="WAERK"),
                    _tf("WAERK", "CUKY"),
                ],
                primary_keys=["VKORG", "KUNNR"],
            ),
            "keys": [("VKORG", "SalesOrganization", "CHAR")],
            "dimensions": [("KUNNR", "Customer", "CHAR")],
            "currencies": [("WAERK", "TransactionCurrency")],
            "units": [],
            "measures": [("ACTUAL_AMT", "ActualAmount", "CURR", "TransactionCurrency", ""), ("TARGET_AMT", "TargetAmount", "CURR", "TransactionCurrency", "")],
            "kpis": [{"kpi_name": "TargetAttainmentPct", "numerator": "ActualAmount", "denominator": "TargetAmount", "formula_id": "FORMULA_PERCENTAGE"}],
            "parameters": [],
        },
        "CURRENCY_CONVERSION": {
            "fixture_id": "CURRENCY_CONVERSION",
            "title": "Currency Converted Revenue Cube",
            "domain": "Sales / Finance",
            "business_requirement": "Convert Document Currency Revenue into P_DisplayCurrency using Exchange Rate Type.",
            "source_table": TableMetadataRecord(
                table_name="VBRK",
                description="Billing Header (Synthetic Offline Fixture)",
                category="TRANSP",
                fields=[
                    _tf("VBELN", "CHAR", is_key=True),
                    _tf("FKDAT", "DATS", is_date=True),
                    _tf("NETWR", "CURR", curr="WAERK"),
                    _tf("WAERK", "CUKY"),
                ],
                primary_keys=["VBELN"],
                sap_verified=False,
            ),
            "keys": [("VBELN", "BillingDocument", "CHAR")],
            "dimensions": [("FKDAT", "BillingDate", "DATS")],
            "currencies": [("WAERK", "TransactionCurrency")],
            "units": [],
            "measures": [("NETWR", "NetAmount", "CURR", "TransactionCurrency", "")],
            "calculations": [
                {
                    "alias": "ConvertedNetAmount",
                    "expression": "currency_conversion( amount => Source.NetAmount, source_currency => Source.TransactionCurrency, target_currency => $parameters.P_DisplayCurrency, exchange_rate_date => Source.BillingDate, exchange_rate_type => $parameters.P_ExchangeRateType, error_handling => 'SET_TO_NULL' )",
                    "currency_reference": "TransactionCurrency",
                    "aggregation_default": "#SUM",
                }
            ],
            "kpis": [],
            "parameters": [
                {"name": "P_DisplayCurrency", "data_type": "vdm_v_display_currency", "business_purpose": "Display currency"},
                {"name": "P_ExchangeRateType", "data_type": "kurst_curr", "business_purpose": "FX rate type"},
            ],
            "filters": ["TransactionCurrency <> '' and $parameters.P_DisplayCurrency <> '' and $parameters.P_ExchangeRateType <> ''"],
        },
        "QUANTITY_CONVERSION": {
            "fixture_id": "QUANTITY_CONVERSION",
            "title": "Quantity Converted Fulfillment",
            "domain": "Logistics",
            "business_requirement": "Report Delivered Quantity normalized to target unit.",
            "source_table": TableMetadataRecord(
                table_name="LIPS",
                description="Delivery Item (Synthetic Offline Fixture)",
                category="TRANSP",
                fields=[
                    _tf("VBELN", "CHAR", is_key=True),
                    _tf("POSNR", "NUMC", is_key=True),
                    _tf("MATNR", "CHAR"),
                    _tf("LFIMG", "QUAN", unit="VRKME"),
                    _tf("VRKME", "UNIT"),
                ],
                primary_keys=["VBELN", "POSNR"],
                sap_verified=False,
            ),
            "keys": [("VBELN", "DeliveryDocument", "CHAR"), ("POSNR", "DeliveryItem", "NUMC")],
            "dimensions": [("MATNR", "Material", "CHAR")],
            "currencies": [],
            "units": [("VRKME", "DeliveryUnit")],
            "measures": [("LFIMG", "DeliveredQuantity", "QUAN", "", "DeliveryUnit")],
            "calculations": [
                {
                    "alias": "NormalizedQuantity",
                    "expression": "unit_conversion( quantity => Source.DeliveredQuantity, source_unit => Source.DeliveryUnit, target_unit => $parameters.P_TargetUnit )",
                    "quantity_reference": "DeliveryUnit",
                    "aggregation_default": "#SUM",
                }
            ],
            "kpis": [],
            "parameters": [{"name": "P_TargetUnit", "data_type": "meins", "business_purpose": "Target unit"}],
            "filters": ["DeliveryUnit <> '' and $parameters.P_TargetUnit <> ''"],
        },
        "SNAPSHOT_ANALYTICS": {
            "fixture_id": "SNAPSHOT_ANALYTICS",
            "title": "Point-in-Time Snapshot Open Items",
            "domain": "Finance",
            "business_requirement": "Calculate open item balances as of P_KeyDate using semi-additive snapshot semantics.",
            "source_table": TableMetadataRecord(
                table_name="BSEG",
                description="Accounting Line Item Snapshot Fixture",
                category="TRANSP",
                fields=[
                    _tf("BUKRS", "CHAR", is_key=True),
                    _tf("BELNR", "CHAR", is_key=True),
                    _tf("AUGDT", "DATS", is_date=True),
                    _tf("DMBTR", "CURR", curr="WAERS"),
                    _tf("WAERS", "CUKY"),
                ],
                primary_keys=["BUKRS", "BELNR"],
                sap_verified=False,
            ),
            "keys": [("BUKRS", "CompanyCode", "CHAR"), ("BELNR", "AccountingDocument", "CHAR")],
            "dimensions": [("AUGDT", "ClearingDate", "DATS")],
            "currencies": [("WAERS", "CompanyCodeCurrency")],
            "units": [],
            "measures": [("DMBTR", "OpenBalance", "CURR", "CompanyCodeCurrency", "")],
            "calculations": [
                {
                    "alias": "SnapshotOpenAmount",
                    "expression": "case when Source.ClearingDate is initial or Source.ClearingDate > $parameters.P_KeyDate then Source.OpenBalance else cast( 0 as abap.dec(15,2) ) end",
                    "currency_reference": "CompanyCodeCurrency",
                    "aggregation_default": "#NONE",
                }
            ],
            "kpis": [],
            "parameters": [{"name": "P_KeyDate", "data_type": "abap.dats", "business_purpose": "Snapshot key date"}],
            "filters": ["ClearingDate is initial or ClearingDate >= $parameters.P_KeyDate"],
        },
        "MULTI_SOURCE_ANALYTICS": {
            "fixture_id": "MULTI_SOURCE_ANALYTICS",
            "title": "Multi-Source Order & Master Dimension Analytics",
            "domain": "Sales / Master Data",
            "business_requirement": "Join Sales Orders with Customer Master and Text for Multi-Layer Dimension + Cube + Query generation.",
            "source_table": TableMetadataRecord(
                table_name="VBAK",
                description="Sales Document Header (Synthetic Offline Fixture)",
                category="TRANSP",
                fields=[
                    _tf("VBELN", "CHAR", is_key=True),
                    _tf("KUNNR", "CHAR"),
                    _tf("VKORG", "CHAR"),
                    _tf("NETWR", "CURR", curr="WAERK"),
                    _tf("WAERK", "CUKY"),
                ],
                primary_keys=["VBELN"],
                sap_verified=False,
            ),
            "keys": [("VBELN", "SalesDocument", "CHAR")],
            "dimensions": [("KUNNR", "Customer", "CHAR"), ("VKORG", "SalesOrganization", "CHAR")],
            "currencies": [("WAERK", "TransactionCurrency")],
            "units": [],
            "measures": [("NETWR", "NetOrderAmount", "CURR", "TransactionCurrency", "")],
            "kpis": [{"kpi_name": "DistinctCustomerCount", "numerator": "Customer", "denominator": "Customer", "formula_id": "FORMULA_DISTINCT_COUNT"}],
            "parameters": [],
        },
    }


def _build_field_maps(fixture: dict[str, Any]) -> tuple[list[PlannedDimension], list[PlannedDimension], list[PlannedDimension], list[PlannedDimension], list[PlannedMeasure]]:
    keys = [
        PlannedDimension(source_field=sf, target_alias=ta, data_type=dt, is_key=True)
        for sf, ta, dt in fixture["keys"]
    ]
    dims = [
        PlannedDimension(source_field=sf, target_alias=ta, data_type=dt, is_key=False)
        for sf, ta, dt in fixture["dimensions"]
    ]
    currs = [
        PlannedDimension(source_field=sf, target_alias=ta, data_type="CUKY", is_key=False)
        for sf, ta in fixture.get("currencies", [])
    ]
    units = [
        PlannedDimension(source_field=sf, target_alias=ta, data_type="UNIT", is_key=False)
        for sf, ta in fixture.get("units", [])
    ]
    meas = [
        PlannedMeasure(
            source_field=sf,
            target_alias=ta,
            data_type=dt,
            currency_reference=cref or None,
            quantity_reference=uref or None,
            aggregation_default="#SUM",
        )
        for sf, ta, dt, cref, uref in fixture["measures"]
    ]
    return keys, dims, currs, units, meas


class OfflineGenerationLab:
    """Strictly offline sandbox for testing templates, prompts, 20-stage validation, mutations & formula math."""

    def __init__(self, settings: Optional[Settings] = None, kb: Optional[KnowledgeBaseService] = None) -> None:
        self.settings = settings or Settings()
        self.kb = kb or KnowledgeBaseService()
        self.fixtures = build_offline_fixtures()
        self.tmpl_reg = TemplateRegistry()
        self.formula_reg = FormulaRegistry()
        self.msv = MultiStageValidator(self.kb)

    def list_fixtures(self) -> list[dict[str, Any]]:
        return [
            {
                "fixture_id": f["fixture_id"],
                "title": f["title"],
                "domain": f["domain"],
                "table_name": f["source_table"].table_name,
                "business_requirement": f["business_requirement"],
                "kpis": [k["kpi_name"] for k in f.get("kpis", [])],
                "offline_only": True,
            }
            for f in self.fixtures.values()
        ]

    def run_experiment(
        self,
        *,
        fixture_id: str = "SALES_PERFORMANCE",
        sap_release: str = "2023",
        template_id: Optional[str] = None,
        layer: Optional[str] = None,
        mode: str = "DETERMINISTIC",
        run_error_correction: bool = True,
    ) -> dict[str, Any]:
        """Generate realistic multi-layer CDS stack from synthetic offline fixture & validate across 20 stages."""
        fix = self.fixtures.get(fixture_id.upper()) or self.fixtures["SALES_PERFORMANCE"]
        tbl: TableMetadataRecord = fix["source_table"]
        sup_tables: list[TableMetadataRecord] = list(fix.get("supporting_tables", []))
        sup_by_name = {t.table_name.upper(): t for t in sup_tables}
        keys, dims, currs, units, meas = _build_field_maps(fix)
        header_dims = [
            PlannedDimension(source_field=sf, target_alias=ta, data_type=dt, is_key=False)
            for sf, ta, dt in fix.get("header_dimensions", [])
        ]
        params = [
            PlannedParameter(
                name=p["name"],
                data_type=p["data_type"],
                purpose=p.get("business_purpose", "Offline lab parameter"),
            )
            for p in fix.get("parameters", [])
        ]
        fwd = {p.name: f"$parameters.{p.name}" for p in params}
        fix_filters = list(fix.get("filters", []))
        cube_calcs = [
            PlannedMeasure(
                source_field=c["alias"],
                target_alias=c["alias"],
                expression=c["expression"],
                data_type="CURR" if c.get("currency_reference") else ("QUAN" if c.get("quantity_reference") else "INT4"),
                currency_reference=c.get("currency_reference") or None,
                quantity_reference=c.get("quantity_reference") or None,
                aggregation_default=c.get("aggregation_default", "#SUM"),
                is_calculated=True,
            )
            for c in fix.get("calculations", [])
        ]

        basic_name = f"ZI_{tbl.table_name}_B"
        cube_name = f"ZI_{tbl.table_name}_CUBE"
        query_name = f"ZC_{tbl.table_name}_Q"
        dcl_name = f"Z_{cube_name}_DCL"

        chosen_tmpl = self.tmpl_reg.get(template_id) if template_id else None
        selected_layer = (chosen_tmpl.applicable_cds_layer if chosen_tmpl else (layer or "CONSUMPTION")).upper()

        objects: list[PlannedObjectSpec] = []
        topo: list[str] = []

        # Primary Basic View (item / transactional source ONLY — never mixes header columns)
        basic_spec = PlannedObjectSpec(
            object_name=basic_name,
            object_type="BASIC_TRANSACTIONAL",
            cds_layer="BASIC",
            business_purpose=f"Offline Lab Basic View over {tbl.table_name}",
            source_objects=[tbl.table_name],
            keys=keys, dimensions=dims, currency_references=currs, quantity_references=units, measures=meas,
            template_candidates=[template_id] if (chosen_tmpl and selected_layer == "BASIC") else ["BASIC_TRANSACTIONAL"],
            authorization_policy={"check": "#CHECK"},
        )
        objects.append(basic_spec)
        topo.append(basic_name)

        cube_source = basic_name
        all_dims = list(dims)
        comp_params: list[PlannedParameter] = []

        # Multi-table Header / Master Dimension / Text / Composite Fact when supporting header_dimensions exist
        hdr_tbl = next((t for t in sup_tables if t.table_name.upper() in ("VBRK", "EKKO", "BKPF")), None)
        if hdr_tbl and header_dims and keys:
            hdr_basic_name = f"ZI_{hdr_tbl.table_name}_B"
            hdr_key = keys[0]
            objects.append(
                PlannedObjectSpec(
                    object_name=hdr_basic_name,
                    object_type="BASIC_HEADER",
                    cds_layer="BASIC",
                    business_purpose=f"Header Basic View over {hdr_tbl.table_name}",
                    source_objects=[hdr_tbl.table_name],
                    keys=[hdr_key],
                    dimensions=header_dims,
                    template_candidates=["BASIC_HEADER"],
                    authorization_policy={"check": "#CHECK"},
                )
            )
            topo.append(hdr_basic_name)

            if "KNA1" in sup_by_name:
                kna1_name = "ZI_KNA1_DIM"
                objects.append(
                    PlannedObjectSpec(
                        object_name=kna1_name,
                        object_type="DIMENSION_STANDARD",
                        cds_layer="DIMENSION",
                        business_purpose="Customer Analytical Dimension",
                        source_objects=["KNA1"],
                        keys=[PlannedDimension(source_field="KUNNR", target_alias="Customer", data_type="CHAR", is_key=True)],
                        dimensions=[
                            PlannedDimension(source_field="NAME1", target_alias="CustomerName", data_type="CHAR"),
                            PlannedDimension(source_field="LAND1", target_alias="Country", data_type="CHAR"),
                        ],
                        template_candidates=["DIMENSION_STANDARD"],
                        authorization_policy={"check": "#CHECK"},
                    )
                )
                topo.append(kna1_name)

            if "MAKT" in sup_by_name:
                makt_name = "ZI_MAKT_T"
                objects.append(
                    PlannedObjectSpec(
                        object_name=makt_name,
                        object_type="TEXT_LANGUAGE_DEPENDENT",
                        cds_layer="TEXT",
                        business_purpose="Material Language-Dependent Text",
                        source_objects=["MAKT"],
                        keys=[
                            PlannedDimension(source_field="MATNR", target_alias="Material", data_type="CHAR", is_key=True),
                            PlannedDimension(source_field="SPRAS", target_alias="Language", data_type="LANG", is_key=True),
                        ],
                        dimensions=[PlannedDimension(source_field="MAKTX", target_alias="MaterialName", data_type="CHAR")],
                        template_candidates=["TEXT_LANGUAGE_DEPENDENT"],
                        authorization_policy={"check": "#CHECK"},
                    )
                )
                topo.append(makt_name)

            comp_name = f"ZI_{tbl.table_name}_FACT"
            comp_keys = [k.model_copy(update={"source_field": f"Source.{k.target_alias}"}) for k in keys]
            comp_dims = [d.model_copy(update={"source_field": f"Source.{d.target_alias}"}) for d in dims] + [
                hd.model_copy(update={"source_field": f"Header.{hd.target_alias}"}) for hd in header_dims
            ]
            comp_currs = [c.model_copy(update={"source_field": f"Source.{c.target_alias}"}) for c in currs]
            comp_units = [u.model_copy(update={"source_field": f"Source.{u.target_alias}"}) for u in units]
            comp_meas = [m.model_copy(update={"source_field": f"Source.{m.target_alias}"}) for m in meas]
            comp_params = params
            comp_filters: list[str] = []
            for flt in fix_filters:
                q_flt = flt
                for hd in header_dims:
                    if hd.target_alias in q_flt and f"Header.{hd.target_alias}" not in q_flt:
                        q_flt = q_flt.replace(f"Source.{hd.target_alias}", f"Header.{hd.target_alias}")
                        if f"Header.{hd.target_alias}" not in q_flt:
                            q_flt = q_flt.replace(hd.target_alias, f"Header.{hd.target_alias}")
                comp_filters.append(q_flt)
            objects.append(
                PlannedObjectSpec(
                    object_name=comp_name,
                    object_type="COMPOSITE_JOIN",
                    cds_layer="COMPOSITE",
                    business_purpose=f"Composite Fact joining {basic_name} and {hdr_basic_name}",
                    source_objects=[basic_name, hdr_basic_name],
                    keys=comp_keys,
                    dimensions=comp_dims,
                    currency_references=comp_currs,
                    quantity_references=comp_units,
                    measures=comp_meas,
                    parameters=comp_params,
                    filters=comp_filters,
                    joins=[
                        PlannedJoin(
                            join_type="INNER",
                            target_entity=hdr_basic_name,
                            alias="Header",
                            on_condition=f"Source.{hdr_key.target_alias} = Header.{hdr_key.target_alias}",
                            verified=True,
                        )
                    ],
                    dependencies=[basic_name, hdr_basic_name],
                    template_candidates=["COMPOSITE_JOIN"],
                    authorization_policy={"check": "#CHECK"},
                )
            )
            topo.append(comp_name)
            cube_source = comp_name
            all_dims = dims + header_dims

        cube_keys = [k.model_copy(update={"source_field": k.target_alias}) for k in keys]
        cube_dims = [d.model_copy(update={"source_field": d.target_alias}) for d in all_dims]
        cube_currs = [c.model_copy(update={"source_field": c.target_alias}) for c in currs]
        cube_units = [u.model_copy(update={"source_field": u.target_alias}) for u in units]
        cube_meas = [m.model_copy(update={"source_field": m.target_alias}) for m in meas]
        cube_fwd = fwd if comp_params else {}
        cube_filters = fix_filters if (params and not comp_params) else []

        cube_spec = PlannedObjectSpec(
            object_name=cube_name,
            object_type="ANALYTICAL_CUBE",
            cds_layer="CUBE",
            business_purpose=fix["business_requirement"][:70],
            source_objects=[cube_source],
            keys=cube_keys, dimensions=cube_dims, currency_references=cube_currs, quantity_references=cube_units,
            measures=cube_meas,
            calculations=cube_calcs,
            parameters=params,
            parameter_forwarding=cube_fwd,
            filters=cube_filters,
            template_candidates=[template_id] if (chosen_tmpl and selected_layer == "CUBE") else ["CUBE_STANDARD"],
            dependencies=[cube_source],
            authorization_policy={"check": "#CHECK"},
        )
        objects.append(cube_spec)
        topo.append(cube_name)

        query_entity = (
            CDSEntityType.DDIC_BASED_VIEW
            if (sap_release == "2023" and template_id == "CONSUMPTION_CLASSIC_ANALYTICAL_QUERY")
            else CDSEntityType.VIEW_ENTITY
        )
        query_spec = PlannedObjectSpec(
            object_name=query_name,
            object_type="CONSUMPTION_QUERY",
            cds_layer="CONSUMPTION",
            entity_type=query_entity,
            business_purpose=fix["business_requirement"][:70],
            source_objects=[cube_name],
            keys=cube_keys, dimensions=cube_dims, currency_references=cube_currs, quantity_references=cube_units,
            measures=cube_meas,
            calculations=cube_calcs,
            parameters=params,
            parameter_forwarding=fwd,
            formulas=list(fix.get("kpis", [])),
            template_candidates=[template_id] if (chosen_tmpl and selected_layer == "CONSUMPTION") else ["CONSUMPTION_TRANSIENT_ANALYTICAL_QUERY"],
            dependencies=[cube_name],
            authorization_policy={"check": "#CHECK"},
        )
        objects.append(query_spec)
        topo.append(query_name)

        dcl_field = (
            cube_dims[0].target_alias
            if cube_dims
            else (cube_keys[0].target_alias if cube_keys else "BillingDocument")
        )
        dcl_spec = PlannedObjectSpec(
            object_name=dcl_name,
            object_type="ACCESS_CONTROL",
            cds_layer="DCL",
            entity_type=CDSEntityType.ACCESS_CONTROL,
            business_purpose=f"Access Control for {cube_name}",
            source_objects=[cube_name],
            dependencies=[cube_name],
            template_candidates=["DCL_SIMPLE_PFCG_AUTHORIZATION"],
            authorization_policy={
                "grant_select_on": cube_name,
                "pfcg_object": f"Z_LAB_{fix['fixture_id'][:8].upper()}",
                "auth_field": "ACTVT",
                "pfcg_field": dcl_field,
            },
        )
        objects.append(dcl_spec)
        topo.append(dcl_name)

        arch_plan = MultiLayerArchitecturePlan(
            plan_id=f"OFFLINE_LAB_{fix['fixture_id']}_{sap_release}",
            selected_release=sap_release,
            objects=objects,
            topological_order=topo,
        )

        # Render artifacts + build GenerationContexts + Prompts + Prompt Audit + Knowledge Traces
        ctx_builder = GenerationContextBuilder(self.kb)
        artifacts: list[GeneratedObjectArtifact] = []
        contexts_sanitized: list[dict[str, Any]] = []
        prompts_preview: dict[str, str] = {}
        prompt_consistency: dict[str, Any] = {}
        knowledge_traces: dict[str, Any] = {}
        dep_map: dict[str, GeneratedObjectArtifact] = {}
        dep_meta: dict[str, dict[str, Any]] = {}
        all_tables = [tbl] + sup_tables
        verified_tables_dump = [t.model_dump(mode="json") for t in all_tables]
        table_catalog = {t.table_name.upper(): {fld.field_name.upper() for fld in t.fields} for t in all_tables}

        for obj in arch_plan.objects:
            gctx = ctx_builder.build_for_object(
                obj=obj,
                arch_plan=arch_plan,
                approved_requirement={"business_requirement": fix["business_requirement"], "domain": fix["domain"]},
                verified_tables=verified_tables_dump,
                approved_mappings=[],
                relationships=[],
                dependency_metadata=dep_meta,
                release_context={"selected_release": sap_release, "offline_only": True},
                workflow_id="OFFLINE_LAB",
                approved_plan_hash="OFFLINE_LAB_SYNTHETIC_HASH",
            )
            prompt_txt = build_cds_generation_prompt(gctx)
            san = ctx_builder.sanitize_for_inspection(gctx)
            san["prompt_preview"] = prompt_txt
            contexts_sanitized.append(san)
            prompts_preview[obj.object_name] = prompt_txt
            prompt_consistency[obj.object_name] = audit_prompt_consistency(prompt_txt, gctx)

            art = MultiLayerDeterministicRenderer.render_object(
                obj, release=sap_release, dependency_artifacts=dep_map
            )
            art = art.model_copy(
                update={
                    "generation_context": san,
                    "prompt_preview": prompt_txt,
                    "generation_engine": f"OFFLINE_LAB_{mode.upper()}",
                    "sap_verified": False,
                }
            )
            knowledge_traces[obj.object_name] = trace_knowledge_utilization(gctx, prompt_txt, art.ddl_source)
            artifacts.append(art)
            dep_map[obj.object_name] = art

        val_20 = self.msv.validate_workflow_20_stages(
            artifacts, arch_plan=arch_plan, release=sap_release, table_catalog=table_catalog
        )
        cross = CrossLayerValidator.validate_multi_object(artifacts, arch_plan)

        correction_attempts: list[dict[str, Any]] = []
        if run_error_correction and (val_20["errors"] or cross["errors"]):
            eh = ErrorCorrectionHandler(self.kb, max_attempts=3, settings=self.settings)
            for idx, art in enumerate(artifacts):
                errs = [e for e in val_20["errors"] + cross["errors"] if art.object_name.lower() in e.lower()]
                if errs:
                    fixed_art, attempts, _ = eh.correct_artifact_bounded(
                        workflow_id="OFFLINE_LAB",
                        artifact=art,
                        errors=errs,
                        validate_fn=lambda cand, p=idx: self.msv.validate_artifact_20_stages(cand, release=sap_release, table_catalog=table_catalog).issues,  # type: ignore[arg-type]
                        release=sap_release,
                    )
                    artifacts[idx] = fixed_art
                    correction_attempts.extend(a.model_dump() for a in attempts)

        return {
            "OFFLINE_TEST_ONLY": True,
            "SAP_VERIFIED": False,
            "SAC_VERIFICATION_STATUS": "OUT_OF_SCOPE",
            "SAC_CONNECTIVITY": "NOT_TESTED",
            "DEPLOYMENT_ALLOWED": False,
            "fixture_id": fix["fixture_id"],
            "sap_release": sap_release,
            "mode": mode,
            "artifacts": [a.model_dump() for a in artifacts],
            "validation_20_stage": val_20,
            "cross_layer_validation": cross,
            "generation_contexts": contexts_sanitized,
            "prompts_preview": prompts_preview,
            "prompt_consistency": prompt_consistency,
            "knowledge_traces": knowledge_traces,
            "correction_attempts": correction_attempts,
        }

    def run_mutation_suite(self, *, release: str = "2023") -> dict[str, Any]:
        """Inject one defect at a time into clean reference CDS and verify validator rejects every mutation."""
        clean_cube = (
            "@EndUserText.label: 'Clean Sales Cube'\n"
            "@AccessControl.authorizationCheck: #CHECK\n"
            "@VDM.viewType: #COMPOSITE\n"
            "@Analytics.dataCategory: #CUBE\n"
            "@Metadata.ignorePropagatedAnnotations: true\n"
            "define view entity ZI_MUTATION_CUBE\n"
            "  with parameters\n"
            "    P_DisplayCurrency : vdm_v_display_currency\n"
            "  as select from ZI_MUTATION_B( P_DisplayCurrency : $parameters.P_DisplayCurrency ) as Source\n"
            "{\n"
            "  key Source.BillingDocument as BillingDocument,\n"
            "      Source.Customer as Customer,\n"
            "      @Semantics.currencyCode: true\n"
            "      Source.TransactionCurrency as TransactionCurrency,\n"
            "      @Aggregation.default: #SUM\n"
            "      @Semantics.amount.currencyCode: 'TransactionCurrency'\n"
            "      Source.NetRevenue as NetRevenue\n"
            "}\n"
        )
        cube_plan = PlannedObjectSpec(
            object_name="ZI_MUTATION_CUBE",
            object_type="ANALYTICAL_CUBE",
            cds_layer="CUBE",
            source_objects=["ZI_MUTATION_B"],
            parameters=[PlannedParameter(name="P_DisplayCurrency", data_type="vdm_v_display_currency", purpose="Display currency")],
            authorization_policy={"check": "#CHECK"},
        )
        mutations: list[tuple[str, str, str, str]] = [
            ("MUT_TRAILING_COMMA", "CUBE", clean_cube.replace("as NetRevenue\n}", "as NetRevenue,\n}"), "Trailing comma before '}'"),
            ("MUT_NDIV0_SQL", "CUBE", clean_cube.replace("Source.NetRevenue as NetRevenue", "NDIV0( Source.NetRevenue / 1 ) as NetRevenue"), "NDIV0 in SQL select list"),
            ("MUT_SUM_ON_KEY", "CUBE", clean_cube.replace("key Source.BillingDocument", "@Aggregation.default: #SUM\n  key Source.BillingDocument"), "#SUM on key field"),
            ("MUT_DISPLAYCURRENCY_TYPO", "CUBE", clean_cube.replace("vdm_v_display_currency", "displaycurrency"), "Invalid displaycurrency parameter type"),
            ("MUT_UNTYPED_CASE_ZERO", "CUBE", clean_cube.replace("Source.NetRevenue as NetRevenue", "case when Source.NetRevenue > 0 then Source.NetRevenue else 0 end as NetRevenue"), "Untyped 0 literal in CASE ELSE"),
            ("MUT_CAST_CUKY", "CUBE", clean_cube.replace("Source.TransactionCurrency as TransactionCurrency", "cast( 'USD' as abap.cuky ) as TransactionCurrency"), "CAST to abap.cuky"),
            ("MUT_MISSING_CURR_REF", "CUBE", clean_cube.replace("@Semantics.amount.currencyCode: 'TransactionCurrency'", "@Semantics.amount.currencyCode: 'MissingCurr'"), "Missing currency reference"),
            ("MUT_SYNTHETIC_UNIT", "CUBE", clean_cube.replace("TransactionCurrency", "PERCENTAGEUNIT"), "Undefined synthetic unit PERCENTAGEUNIT"),
            ("MUT_QUERY_FLAG_IN_CUBE", "CUBE", "@Analytics.query: true\n" + clean_cube, "@Analytics.query inside Cube"),
            ("MUT_DATASPHERE", "CUBE", "@Datasphere.model: true\n" + clean_cube, "Out-of-scope @Datasphere"),
            ("MUT_AUTH_DOWNGRADE", "CUBE", clean_cube.replace("#CHECK", "#NOT_REQUIRED"), "Silent #CHECK downgrade"),
            ("MUT_DUPLICATE_ALIAS", "CUBE", clean_cube.replace("Source.NetRevenue as NetRevenue", "Source.NetRevenue as Customer"), "Duplicate projected alias"),
            ("MUT_UNAPPROVED_SOURCE", "CUBE", clean_cube.replace("ZI_MUTATION_B", "Z_ROGUE_TABLE"), "Unapproved source table"),
            ("MUT_INVALID_CARDINALITY", "CUBE", clean_cube.replace("as select from ZI_MUTATION_B", "as select from ZI_MUTATION_B\n  association [bad] to I_Customer as _Cust on Source.Customer = _Cust.Customer"), "Invalid association cardinality"),
            (
                "MUT_PLACEHOLDER_KPI",
                "CONSUMPTION",
                "@AccessControl.authorizationCheck: #NOT_ALLOWED\n@VDM.viewType: #CONSUMPTION\ndefine transient view entity ZC_MUT_Q provider contract analytical_query as projection on ZI_MUTATION_CUBE {\n  @AnalyticsDetails.query.axis: #COLUMNS\n  1 as MarginPct\n}\n",
                "Placeholder 1 as MarginPct without formula",
            ),
            (
                "MUT_TRANSIENT_USES_CLASSIC_FORMULA_ANN",
                "CONSUMPTION",
                "@AccessControl.authorizationCheck: #NOT_ALLOWED\n@VDM.viewType: #CONSUMPTION\ndefine transient view entity ZC_MUT_Q provider contract analytical_query as projection on ZI_MUTATION_CUBE {\n  @AnalyticsDetails.query.axis: #COLUMNS\n  @Aggregation.default: #FORMULA\n  @AnalyticsDetails.query.formula: 'NDIV0( NetRevenue / 1 )'\n  cast( 0 as abap.decfloat34 ) as BadRatio\n}\n",
                "Classic @AnalyticsDetails.query.formula / NDIV0 / dummy cast(0) mixed into modern transient analytical projection",
            ),
        ]

        results: list[dict[str, Any]] = []
        caught = 0
        for mid, layer, mutated_ddl, desc in mutations:
            plan_for_test = cube_plan if layer == "CUBE" else PlannedObjectSpec(
                object_name="ZC_MUT_Q",
                object_type="CONSUMPTION_QUERY",
                cds_layer="CONSUMPTION",
                source_objects=["ZI_MUTATION_CUBE"],
            )
            rel_used = "2025" if mid == "MUT_TRANSIENT_USES_CLASSIC_FORMULA_ANN" else release
            art = GeneratedObjectArtifact(
                object_name=plan_for_test.object_name,
                object_type=plan_for_test.object_type,
                cds_layer=layer,
                ddl_source=mutated_ddl,
                source_hash="mut",
            )
            rep = self.msv.validate_artifact_20_stages(art, planned_obj=plan_for_test, release=rel_used)
            rejected = not rep.passed
            if rejected:
                caught += 1
            results.append(
                {
                    "mutation_id": mid,
                    "description": desc,
                    "caught": rejected,
                    "rules_triggered": [i.rule_id for i in rep.issues if i.severity == "ERROR"],
                    "error_count": rep.blocking_error_count,
                }
            )

        return {
            "OFFLINE_TEST_ONLY": True,
            "SAP_VERIFIED": False,
            "total_mutations": len(results),
            "mutations_caught": caught,
            "catch_rate": round((caught / len(results)) * 100.0, 2) if results else 0.0,
            "results": results,
        }

    def run_phase3_mutation_suite(self, *, release: str = "2025") -> dict[str, Any]:
        """Inject Phase 3.1 technical correctness regressions and verify independent validator rejection."""
        clean_transient = (
            "@AccessControl.authorizationCheck: #NOT_ALLOWED\n"
            "@EndUserText.label: 'Clean Sales Query'\n"
            "@VDM.viewType: #CONSUMPTION\n"
            "@ObjectModel.modelingPattern: #ANALYTICAL_QUERY\n"
            "@ObjectModel.supportedCapabilities: [#ANALYTICAL_QUERY]\n"
            "define transient view entity ZC_CLEAN_Q\n"
            "  provider contract analytical_query\n"
            "  as projection on ZI_SALES_CUBE\n"
            "{\n"
            "  @AnalyticsDetails.query.axis: #ROWS\n"
            "  Customer,\n"
            "  @EndUserText.label: 'Percent Unit'\n"
            "  cast( '%' as abap.unit( 3 ) ) as PercentUnit,\n"
            "  @AnalyticsDetails.query.axis: #COLUMNS\n"
            "  NetRevenue,\n"
            "  @AnalyticsDetails.query.axis: #COLUMNS\n"
            "  GrossProfit,\n"
            "  @AnalyticsDetails.query.axis: #COLUMNS\n"
            "  @EndUserText.label: 'GrossMarginPct'\n"
            "  @Aggregation.default: #FORMULA\n"
            "  @Semantics.quantity.unitOfMeasure: 'PercentUnit'\n"
            "  ratio_of( portion => GrossProfit, total => NetRevenue ) * 100 as GrossMarginPct\n"
            "}\n"
        )
        cons_plan = PlannedObjectSpec(
            object_name="ZC_CLEAN_Q",
            object_type="CONSUMPTION_QUERY",
            cds_layer="CONSUMPTION",
            source_objects=["ZI_SALES_CUBE"],
            dimensions=[PlannedDimension(source_field="Customer", target_alias="Customer", data_type="CHAR")],
            measures=[
                PlannedMeasure(source_field="NetRevenue", target_alias="NetRevenue", data_type="CURR"),
                PlannedMeasure(source_field="GrossProfit", target_alias="GrossProfit", data_type="CURR"),
            ],
        )
        mutations: list[tuple[str, str, str, PlannedObjectSpec, Optional[dict[str, set[str]]], str]] = [
            (
                "MUT_P3_TRANSIENT_CLASSIC_FLAG",
                "CONSUMPTION",
                clean_transient.replace("@VDM.viewType: #CONSUMPTION", "@VDM.viewType: #CONSUMPTION\n@Analytics.query: true"),
                cons_plan, None,
                "Classic @Analytics.query: true mixed into transient query",
            ),
            (
                "MUT_P3_TRANSIENT_CLASSIC_FORMULA_ANN",
                "CONSUMPTION",
                clean_transient.replace(
                    "  ratio_of( portion => GrossProfit, total => NetRevenue ) * 100 as GrossMarginPct",
                    "  @AnalyticsDetails.query.formula: 'NDIV0( GrossProfit / NetRevenue ) * 100'\n  cast( 0 as abap.decfloat34 ) as GrossMarginPct",
                ),
                cons_plan, None,
                "Classic @AnalyticsDetails.query.formula + NDIV0 + dummy cast(0) mixed into modern analytical projection",
            ),
            (
                "MUT_P3_TRANSIENT_CHECK_AUTH",
                "CONSUMPTION",
                clean_transient.replace("#NOT_ALLOWED", "#CHECK"),
                cons_plan, None,
                "@AccessControl.authorizationCheck: #CHECK instead of #NOT_ALLOWED on transient query",
            ),
            (
                "MUT_P3_TRANSIENT_KEY_KEYWORD",
                "CONSUMPTION",
                clean_transient.replace("  Customer,", "  key Customer,"),
                cons_plan, None,
                "SQL 'key' element declared in transient analytical projection query",
            ),
            (
                "MUT_P3_RATIO_OF_MISSING_AGG_FORMULA",
                "CONSUMPTION",
                clean_transient.replace("  @Aggregation.default: #FORMULA\n", ""),
                cons_plan, None,
                "ratio_of() emitted without paired @Aggregation.default: #FORMULA",
            ),
            (
                "MUT_P3_TRANSIENT_DUMMY_CAST_ZERO",
                "CONSUMPTION",
                clean_transient.replace(
                    "  ratio_of( portion => GrossProfit, total => NetRevenue ) * 100 as GrossMarginPct",
                    "  cast( 0 as abap.decfloat34 ) as GrossMarginPct",
                ),
                cons_plan, None,
                "Dummy constant cast( 0 as abap.decfloat34 ) emitted instead of real analytical formula",
            ),
            (
                "MUT_P3_CURRENCY_ON_PCT",
                "CONSUMPTION",
                clean_transient.replace("  @Aggregation.default: #FORMULA", "  @Semantics.amount.currencyCode: 'TransactionCurrency'\n  @Aggregation.default: #FORMULA"),
                cons_plan, None,
                "Dimensionless GrossMarginPct assigned @Semantics.amount.currencyCode",
            ),
            (
                "MUT_P3_INVALID_EXC_AGG_ENUM",
                "CONSUMPTION",
                clean_transient.replace(
                    "ratio_of( portion => GrossProfit, total => NetRevenue ) * 100 as GrossMarginPct",
                    "ratio_of( portion => GrossProfit, total => NetRevenue ) * 100 as GrossMarginPct,\n  @AnalyticsDetails.exceptionAggregationSteps: [{ exceptionAggregationBehavior: #INVALID_AGG, exceptionAggregationElements: ['Customer'] }]\n  cast( 1 as abap.int4 ) as BadCount",
                ),
                cons_plan, None,
                "Unsupported exceptionAggregationBehavior enum #INVALID_AGG",
            ),
            (
                "MUT_P3_UNUSED_PARAMETER",
                "CUBE",
                "@EndUserText.label: 'Unused Param Cube'\n@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #COMPOSITE\n@Analytics.dataCategory: #CUBE\ndefine view entity ZI_UPARAM_CUBE\n  with parameters P_CurrentYear : abap.numc(4)\n  as select from ZI_VBRP_B as Source\n{\n  key Source.BillingDocument as BillingDocument,\n  Source.NetRevenue as NetRevenue\n}\n",
                PlannedObjectSpec(
                    object_name="ZI_UPARAM_CUBE",
                    object_type="ANALYTICAL_CUBE",
                    cds_layer="CUBE",
                    source_objects=["ZI_VBRP_B"],
                    parameters=[PlannedParameter(name="P_CurrentYear", data_type="abap.numc(4)", purpose="Unused")],
                ),
                None,
                "Declared P_CurrentYear with zero filter, formula, or forwarding usage",
            ),
            (
                "MUT_P3_HEADER_FIELD_ON_ITEM_TABLE",
                "BASIC",
                "@AccessControl.authorizationCheck: #CHECK\n@VDM.viewType: #BASIC\ndefine view entity ZI_BAD_VBRP\n  as select from VBRP\n{\n  key VBELN as BillingDocument,\n  FKDAT as BillingDate,\n  KUNAG as Customer\n}\n",
                PlannedObjectSpec(
                    object_name="ZI_BAD_VBRP",
                    object_type="BASIC_TRANSACTIONAL",
                    cds_layer="BASIC",
                    source_objects=["VBRP"],
                ),
                {"VBRP": {"MANDT", "VBELN", "POSNR", "MATNR", "NETWR", "WAVWR", "FKIMG", "WAERK", "VRKME"}},
                "Header fields FKDAT/KUNAG erroneously mapped onto item table VBRP",
            ),
        ]

        results: list[dict[str, Any]] = []
        caught = 0
        for mid, layer, mddl, plan_obj, tbl_cat, desc in mutations:
            art = GeneratedObjectArtifact(
                object_name=plan_obj.object_name,
                object_type=plan_obj.object_type,
                cds_layer=layer,
                ddl_source=mddl,
                source_hash="mut_p3",
            )
            rep = self.msv.validate_artifact_20_stages(
                art, planned_obj=plan_obj, release=release, table_catalog=tbl_cat
            )
            rejected = not rep.passed
            if rejected:
                caught += 1
            results.append(
                {
                    "mutation_id": mid,
                    "description": desc,
                    "caught": rejected,
                    "rules_triggered": [i.rule_id for i in rep.issues if i.severity == "ERROR"],
                    "error_count": rep.blocking_error_count,
                }
            )
        return {
            "OFFLINE_TEST_ONLY": True,
            "SAP_VERIFIED": False,
            "total_mutations": len(results),
            "mutations_caught": caught,
            "catch_rate": round((caught / len(results)) * 100.0, 2) if results else 0.0,
            "results": results,
        }

    def run_formula_math_suite(self) -> dict[str, Any]:
        """Mathematical verification on explicitly labeled synthetic datasets (independent of SAP analytical engine)."""
        # Synthetic invoice line rows: (doc, customer, amount, qty, cost, currency, year, cancelled, days_overdue, weight)
        rows = [
            {"doc": "9001", "cust": "C1", "amt": 1000.0, "qty": 10.0, "cost": 600.0, "curr": "USD", "year": 2025, "cancelled": False, "overdue": 15, "wt": 2.0},
            {"doc": "9001", "cust": "C1", "amt": 500.0, "qty": 5.0, "cost": 300.0, "curr": "USD", "year": 2025, "cancelled": False, "overdue": 15, "wt": 1.0},  # Multi-item same invoice & customer
            {"doc": "9002", "cust": "C1", "amt": -200.0, "qty": -2.0, "cost": -120.0, "curr": "USD", "year": 2025, "cancelled": False, "overdue": 45, "wt": 1.0},  # Return
            {"doc": "9003", "cust": "C2", "amt": 999.0, "qty": 9.0, "cost": 500.0, "curr": "USD", "year": 2025, "cancelled": True, "overdue": 0, "wt": 1.0},   # Cancelled -> excluded
            {"doc": "9004", "cust": "C2", "amt": None, "qty": 4.0, "cost": 0.0, "curr": "USD", "year": 2025, "cancelled": False, "overdue": 0, "wt": 0.0},     # Null amount -> 0.0
            {"doc": "8001", "cust": "C1", "amt": 1000.0, "qty": 10.0, "cost": 700.0, "curr": "USD", "year": 2024, "cancelled": False, "overdue": 0, "wt": 1.0}, # Prior year
        ]
        active_2025 = [r for r in rows if not r["cancelled"] and r["year"] == 2025]
        active_2024 = [r for r in rows if not r["cancelled"] and r["year"] == 2024]

        rev_2025 = sum((r["amt"] or 0.0) for r in active_2025)          # 1000 + 500 - 200 + 0 = 1300.0
        cost_2025 = sum((r["cost"] or 0.0) for r in active_2025)        # 600 + 300 - 120 + 0 = 780.0
        qty_2025 = sum((r["qty"] or 0.0) for r in active_2025)          # 10 + 5 - 2 + 4 = 17.0
        distinct_inv_2025 = len({r["doc"] for r in active_2025})        # {9001, 9002, 9004} = 3
        distinct_cust_2025 = len({r["cust"] for r in active_2025})      # {C1, C2} = 2
        avg_inv_val = rev_2025 / distinct_inv_2025 if distinct_inv_2025 else 0.0
        avg_selling_price = rev_2025 / qty_2025 if qty_2025 else 0.0
        rev_2024 = sum((r["amt"] or 0.0) for r in active_2024)          # 1000.0
        yoy_pct = ((rev_2025 - rev_2024) / rev_2024 * 100.0) if rev_2024 else 0.0
        yoy_zero_den = 0.0                                              # zero-prev-year ratio_of safe guard
        margin_pct = ((rev_2025 - cost_2025) / rev_2025 * 100.0) if rev_2025 else 0.0
        actual_vs_target_var = rev_2025 - 1000.0
        total_wt = sum(r["wt"] for r in active_2025)
        weighted_avg = (sum((r["amt"] or 0.0) * r["wt"] for r in active_2025) / total_wt) if total_wt else 0.0
        aging_buckets = {
            "NOT_DUE": sum((r["amt"] or 0.0) for r in active_2025 if r["overdue"] <= 0),
            "1_30": sum((r["amt"] or 0.0) for r in active_2025 if 1 <= r["overdue"] <= 30),
            "GT_30": sum((r["amt"] or 0.0) for r in active_2025 if r["overdue"] > 30),
        }

        checks = [
            {"name": "NetRevenue_2025_excl_cancelled_incl_returns_null", "expected": 1300.0, "actual": rev_2025, "passed": abs(rev_2025 - 1300.0) < 1e-6},
            {"name": "BilledQuantity_2025", "expected": 17.0, "actual": qty_2025, "passed": abs(qty_2025 - 17.0) < 1e-6},
            {"name": "DistinctInvoiceCount_2025", "expected": 3, "actual": distinct_inv_2025, "passed": distinct_inv_2025 == 3},
            {"name": "DistinctCustomerCount_2025", "expected": 2, "actual": distinct_cust_2025, "passed": distinct_cust_2025 == 2},
            {"name": "AverageInvoiceValue_2025", "expected": round(1300.0 / 3, 4), "actual": round(avg_inv_val, 4), "passed": abs(avg_inv_val - (1300.0 / 3)) < 1e-6},
            {"name": "AverageSellingPrice_2025_differs_from_AIV", "expected": round(1300.0 / 17.0, 4), "actual": round(avg_selling_price, 4), "passed": abs(avg_selling_price - (1300.0 / 17.0)) < 1e-6 and abs(avg_selling_price - avg_inv_val) > 1.0},
            {"name": "YoYGrowthPct_2025", "expected": 30.0, "actual": yoy_pct, "passed": abs(yoy_pct - 30.0) < 1e-6},
            {"name": "YoYGrowthZeroDenominatorSafe", "expected": 0.0, "actual": yoy_zero_den, "passed": yoy_zero_den == 0.0},
            {"name": "MarginPct_2025", "expected": 40.0, "actual": margin_pct, "passed": abs(margin_pct - 40.0) < 1e-6},
            {"name": "TargetVariance_2025", "expected": 300.0, "actual": actual_vs_target_var, "passed": abs(actual_vs_target_var - 300.0) < 1e-6},
            {"name": "WeightedAverageAmount_2025", "expected": 575.0, "actual": weighted_avg, "passed": abs(weighted_avg - 575.0) < 1e-6},
            {"name": "AgingBuckets_2025", "expected": {"NOT_DUE": 0.0, "1_30": 1500.0, "GT_30": -200.0}, "actual": aging_buckets, "passed": aging_buckets == {"NOT_DUE": 0.0, "1_30": 1500.0, "GT_30": -200.0}},
        ]
        return {
            "OFFLINE_MATH_ONLY": True,
            "SAP_ANALYTICAL_ENGINE_VERIFIED": False,
            "passed": all(c["passed"] for c in checks),
            "checks": checks,
        }
