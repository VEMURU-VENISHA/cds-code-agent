"""Unit tests for FieldClassifier and FieldSymbolTable."""

from app.analysis.field_classifier import FieldClassifier
from app.extraction.ddl_parser import DDLParser
from app.models.common import AggregationBehavior, FieldSemanticClass


def test_numeric_ids_and_years_not_classified_as_additive_measures() -> None:
    ddl = """
    @VDM.viewType: #BASIC
    define view entity ZI_SalesBase
      as select from vbrp
    {
      key vbeln as BillingDocument,
      kunnr as CustomerNumber,
      gjahr as FiscalYear,
      @Semantics.currencyCode: true
      waerk as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      netwr as NetAmount
    }
    """
    meta = DDLParser.parse(ddl)
    sym = FieldClassifier.build_symbol_table(meta)

    assert sym.entries["BillingDocument"].aggregation_behavior == AggregationBehavior.NONE
    assert sym.entries["CustomerNumber"].aggregation_behavior == AggregationBehavior.NONE
    assert sym.entries["FiscalYear"].aggregation_behavior == AggregationBehavior.NONE
    assert FieldSemanticClass.FISCAL_DIMENSION in sym.entries["FiscalYear"].semantic_classes
    assert FieldSemanticClass.CALENDAR_DIMENSION not in sym.entries["FiscalYear"].semantic_classes

    # Verify distinction between fiscal and calendar dimensions across period fields
    extra_ddl = """
    @VDM.viewType: #BASIC
    define view entity ZI_TimeDimTest
      as select from vbrk
    {
      key vbeln as BillingDocument,
      gjahr as FiscalYear,
      poper as FiscalPeriod,
      calyear as CalendarYear,
      calmonth as CalendarMonth
    }
    """
    extra_sym = FieldClassifier.build_symbol_table(DDLParser.parse(extra_ddl))
    for fname, expected_cls in (
        ("FiscalYear", FieldSemanticClass.FISCAL_DIMENSION),
        ("FiscalPeriod", FieldSemanticClass.FISCAL_DIMENSION),
        ("CalendarYear", FieldSemanticClass.CALENDAR_DIMENSION),
        ("CalendarMonth", FieldSemanticClass.CALENDAR_DIMENSION),
    ):
        assert extra_sym.entries[fname].aggregation_behavior == AggregationBehavior.NONE
        assert expected_cls in extra_sym.entries[fname].semantic_classes

    assert sym.entries["NetAmount"].aggregation_behavior == AggregationBehavior.ADDITIVE
    assert FieldSemanticClass.MONETARY_AMOUNT in sym.entries["NetAmount"].semantic_classes
    assert "TransactionCurrency" in sym.currency_fields
