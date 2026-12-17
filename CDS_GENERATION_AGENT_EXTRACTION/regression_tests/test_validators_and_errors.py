"""Unit tests for all 23 pre-generation validators, static validation, and error KB."""

from app.analysis.field_classifier import FieldClassifier
from app.analysis.gap_analyzer import GapAnalyzer
from app.analysis.requirement_analyzer import RequirementAnalyzer
from app.config.settings import Settings
from app.extraction.ddl_parser import DDLParser
from app.generators.static_validator import StaticDDLValidator
from app.generators.template_renderer import CubeTemplateRenderer
from app.knowledge.registry_service import KnowledgeBaseService
from app.models.common import CheckStatus
from app.planning.architecture_planner import ArchitecturePlanner
from app.validators import ValidationContext, ValidationEngine

VALID_DDL = """
@VDM.viewType: #BASIC
@AccessControl.authorizationCheck: #CHECK
define view entity I_BillingItemBasic
  as select from vbrp
{
  key vbeln as BillingDocument,
  key posnr as BillingDocumentItem,
      kunrg as Customer,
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
      fkimg as BillingQuantity
}
"""


def _build_ctx():
    settings = Settings(gemini_api_key="", sap_system_id="S3D")
    kb = KnowledgeBaseService()
    meta = DDLParser.parse(VALID_DDL, cds_name_hint="I_BillingItemBasic")
    sym = FieldClassifier.build_symbol_table(meta)
    req = RequirementAnalyzer(settings).analyze(
        meta, "Show net amount, cost amount, gross profit and billing quantity by customer and billing date"
    )
    gap = GapAnalyzer.analyze(meta, sym, req)
    plan = ArchitecturePlanner(kb).build_plan(meta, sym, req, gap)
    return ValidationContext(settings, kb, meta, sym, req, gap, plan)


def test_all_23_validators_and_static_validator_pass_on_clean_plan() -> None:
    ctx = _build_ctx()
    engine = ValidationEngine()
    assert len(engine.pre_validators) == 23

    artifact = CubeTemplateRenderer().render(ctx.plan)
    report = engine.run_full(ctx, artifact.ddl_code)
    assert report.blocking_failures == 0
    assert report.can_proceed_to_generation is True
    assert report.can_proceed_to_sap_check is True


def test_validators_block_ndiv0_percentageunit_cast_cuky_and_untyped_zero() -> None:
    ctx = _build_ctx()
    ctx.plan.calculations[0].expression = "ndiv0( NetAmount / CostAmount )"
    ctx.plan.calculations[0].currency_reference = "CALCULATEDCURRENCYUNIT"
    report = ValidationEngine().run_pre_generation(ctx)
    by_name = {r.validator: r for r in report.results}

    assert by_name["FunctionValidator"].status == CheckStatus.FAIL
    assert by_name["CalculatedUnitValidator"].status == CheckStatus.FAIL
    assert report.can_proceed_to_generation is False

    # Cast from CUKY & untyped 0 in CASE
    ctx2 = _build_ctx()
    ctx2.plan.calculations[0].expression = "case when NetAmount > 0 then cast( TransactionCurrency as abap.char(5) ) else 0 end"
    rep2 = ValidationEngine().run_pre_generation(ctx2)
    by_name2 = {r.validator: r for r in rep2.results}
    assert by_name2["CastValidator"].status == CheckStatus.FAIL
    assert by_name2["LiteralValidator"].status == CheckStatus.FAIL


def test_static_validator_catches_trailing_comma_and_ndiv0() -> None:
    ctx = _build_ctx()
    bad_ddl = """
    @VDM.viewType: #COMPOSITE
    @Analytics.dataCategory: #CUBE
    define view entity ZI_BILLINGITEMBASIC_CUBE
      as select from I_BillingItemBasic
    {
      key BillingDocument,
      ndiv0( NetAmount / CostAmount ) as BadRatio,
    }
    """
    res = StaticDDLValidator(ctx.kb).validate(bad_ddl, ctx.plan)
    assert res.status == CheckStatus.FAIL
    assert any("Trailing comma" in e for e in res.errors)
    assert any("NDIV0" in e for e in res.errors)


def test_error_knowledge_base_matches_all_10_historical_errors() -> None:
    kb = KnowledgeBaseService()
    messages = [
        "Function NDIV0 is unknown",
        "GET_NUMERIC_VALUE parameter type invalid",
        "Missing Semantics.quantity.unitOfMeasure",
        "Wrong data type DISPLAYCURRENCY",
        "CAST source type CUKY not supported",
        "PERCENTAGEUNIT not found",
        "CALCULATEDCURRENCYUNIT not found",
        "Calculated Unit reference only once",
        "Please use a typed literal instead of 0",
        "Then statement in measure rel. case expr. must be a valid formula or 1",
    ]
    for msg in messages:
        assert kb.match_error(msg) is not None, f"Error KB did not match: {msg}"


def test_cast_validator_regression_valid_nested_invalid_and_unknown_types() -> None:
    # 1. Valid CAST and valid nested CAST (CURR -> DEC -> DECFLOAT34)
    ctx_ok = _build_ctx()
    ctx_ok.plan.calculations[0].expression = "cast( cast( NetAmount as abap.dec(15,2) ) as abap.decfloat34 )"
    rep_ok = ValidationEngine().run_pre_generation(ctx_ok)
    by_name_ok = {r.validator: r for r in rep_ok.results}
    assert by_name_ok["CastValidator"].status == CheckStatus.PASS

    # 2. Invalid nested CAST starting from CUKY
    ctx_bad_nested = _build_ctx()
    ctx_bad_nested.plan.calculations[0].expression = "cast( cast( TransactionCurrency as abap.char(5) ) as abap.sstring(10) )"
    rep_bad_nested = ValidationEngine().run_pre_generation(ctx_bad_nested)
    assert {r.validator: r for r in rep_bad_nested.results}["CastValidator"].status == CheckStatus.FAIL

    # 3. Invalid UNIT -> INT4 cast
    ctx_unit = _build_ctx()
    ctx_unit.plan.calculations[0].expression = "cast( BillingQuantityUnit as abap.int4 )"
    rep_unit = ValidationEngine().run_pre_generation(ctx_unit)
    assert {r.validator: r for r in rep_unit.results}["CastValidator"].status == CheckStatus.FAIL

    # 4. Unknown DDIC source type (Customer) must NOT silently PASS; returns WARNING
    ctx_unk = _build_ctx()
    ctx_unk.plan.calculations[0].expression = "cast( Customer as abap.char(10) )"
    rep_unk = ValidationEngine().run_pre_generation(ctx_unk)
    assert {r.validator: r for r in rep_unk.results}["CastValidator"].status == CheckStatus.WARNING

    # 5. Nonexistent operand fails CastValidator
    ctx_missing = _build_ctx()
    ctx_missing.plan.calculations[0].expression = "cast( GhostField as abap.char(10) )"
    rep_missing = ValidationEngine().run_pre_generation(ctx_missing)
    assert {r.validator: r for r in rep_missing.results}["CastValidator"].status == CheckStatus.FAIL


def test_function_and_expression_validators_block_get_numeric_cuky_and_mixed_case() -> None:
    ctx = _build_ctx()
    ctx.plan.calculations[0].expression = "get_numeric_value( TransactionCurrency )"
    rep = ValidationEngine().run_pre_generation(ctx)
    assert {r.validator: r for r in rep.results}["FunctionValidator"].status == CheckStatus.FAIL

    ctx2 = _build_ctx()
    ctx2.plan.calculations[0].expression = "case when NetAmount > 0 then 'ABC' else NetAmount end"
    rep2 = ValidationEngine().run_pre_generation(ctx2)
    assert {r.validator: r for r in rep2.results}["ExpressionValidator"].status == CheckStatus.FAIL


def test_naming_validator_blocks_case_insensitive_duplicate_aliases() -> None:
    ctx = _build_ctx()
    # Inject a case-insensitive duplicate alias manually into plan
    ctx.plan.dimensions.append(ctx.plan.dimensions[0].model_copy(update={"target_alias": ctx.plan.dimensions[0].target_alias.lower()}))
    rep = ValidationEngine().run_pre_generation(ctx)
    assert {r.validator: r for r in rep.results}["NamingValidator"].status == CheckStatus.FAIL
    assert rep.can_proceed_to_generation is False


def test_independent_validators_block_dimension_sum_missing_dimension_and_bad_cardinality() -> None:
    from app.models.planning import PlannedAnnotation, PlannedAssociation, PlannedJoin, PlannedMeasure

    # 1. Inject Customer into plan.measures with #SUM and remove it from dimensions -> both Aggregation & Requirement block!
    ctx = _build_ctx()
    ctx.plan.dimensions = [d for d in ctx.plan.dimensions if d.target_alias != "Customer"]
    ctx.plan.measures.append(
        PlannedMeasure(
            source_field="Customer",
            target_alias="Customer",
            data_type="CHAR",
            aggregation_default="#SUM",
            annotations=[
                PlannedAnnotation(
                    name="Aggregation.default",
                    value="#SUM",
                    scope="FIELD",
                    target_field="Customer",
                    reason="Injected defect",
                    rule_id="ANN_FIELD_AGGREGATION_DEFAULT",
                )
            ],
        )
    )
    rep = ValidationEngine().run_pre_generation(ctx)
    by_name = {r.validator: r for r in rep.results}
    assert by_name["AggregationValidator"].status == CheckStatus.FAIL
    assert by_name["RequirementValidator"].status == CheckStatus.FAIL
    assert rep.can_proceed_to_generation is False

    # 2. Invalid association cardinality & unverified 1:N join with additive measures
    ctx2 = _build_ctx()
    ctx2.plan.associations.append(
        PlannedAssociation(
            name="_BadCardinality",
            target_entity="I_Customer",
            cardinality="2..1",
            on_condition="$projection.Customer = _BadCardinality.Customer",
        )
    )
    ctx2.plan.joins.append(
        PlannedJoin(
            join_type="LEFT OUTER JOIN",
            target_entity="I_SalesDocItem",
            alias="_ItemJoin",
            on_condition="Source.BillingDocument = _ItemJoin.SalesDocument",
            verified=False,
        )
    )
    rep2 = ValidationEngine().run_pre_generation(ctx2)
    by_name2 = {r.validator: r for r in rep2.results}
    assert by_name2["AssociationValidator"].status == CheckStatus.FAIL
    assert by_name2["JoinValidator"].status == CheckStatus.FAIL

    # 3. Static DDL Validator catches #SUM on a categorical dimension even directly in raw DDL
    ctx3 = _build_ctx()
    bad_ddl = """
    @VDM.viewType: #COMPOSITE
    @Analytics.dataCategory: #CUBE
    define view entity ZI_BILLINGITEMBASIC_CUBE
      as select from I_BillingItemBasic as Source
    {
      key Source.BillingDocument as BillingDocument,
      @Aggregation.default: #SUM
      Source.SalesOrganization as SalesOrganization
    }
    """
    static_res = StaticDDLValidator(ctx3.kb).validate(bad_ddl, ctx3.plan)
    assert static_res.status == CheckStatus.FAIL
    assert any("SalesOrganization" in e for e in static_res.errors)


def test_association_dependency_closure_all_patterns_and_business_logic_completeness() -> None:
    from unittest.mock import MagicMock
    from app.models.planning import PlannedAssociation, PlannedMeasure

    # 1. All 6 domain dimensions share / reference associations case-insensitively + underlying dependency resolution
    top_ddl = """
    @VDM.viewType: #BASIC
    define view entity I_OrderClosureTop
      as select from I_OrderClosureBase
      association [0..1] to I_Customer as _Customer on $projection.Customer = _Customer.Customer
      association [0..1] to I_Customer as _sharedcust on $projection.BillToCustomer = _sharedcust.Customer
    {
      key BillingDocument,
      @ObjectModel.foreignKey.association: '_Plant'
      Plant,
      @ObjectModel.foreignKey.association: '_CompanyCode'
      CompanyCode,
      @ObjectModel.foreignKey.association: '_CUSTOMER'
      Customer,
      @ObjectModel.foreignKey.association: '_sharedcust'
      BillToCustomer,
      @ObjectModel.foreignKey.association: '_Material'
      Material,
      @ObjectModel.foreignKey.association: '_SalesOrganization'
      SalesOrganization,
      @ObjectModel.foreignKey.association: '_OptionalMissing'
      OptionalCode,
      @Semantics.currencyCode: true
      TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      NetAmount,
      BillingDocumentIsCancelled
    }
    """
    base_ddl = """
    @VDM.viewType: #BASIC
    define view entity I_OrderClosureBase
      as select from vbrp
      association [0..1] to I_Plant as _Plant on $projection.Plant = _Plant.Plant
      association [0..1] to I_CompanyCode as _CompanyCode on $projection.CompanyCode = _CompanyCode.CompanyCode
      association [0..1] to I_Material as _Material on $projection.Material = _Material.Material
      association [0..1] to I_SalesOrganization as _SalesOrganization on $projection.SalesOrganization = _SalesOrganization.SalesOrganization
      association [0..1] to I_Supplier as _Supplier on $projection.Supplier = _Supplier.Supplier
    {
      key vbeln as BillingDocument,
      werks as Plant,
      bukrs as CompanyCode,
      kunnr as Customer,
      kunre as BillToCustomer,
      matnr as Material,
      vkorg as SalesOrganization,
      lifnr as Supplier,
      @Semantics.currencyCode: true
      waerk as TransactionCurrency,
      @Semantics.amount.currencyCode: 'TransactionCurrency'
      netwr as NetAmount,
      fksto as BillingDocumentIsCancelled,
      zzopt as OptionalCode
    }
    """
    settings = Settings(_env_file=None, gemini_api_key="", sap_system_id="S3D")
    kb = KnowledgeBaseService()
    meta = DDLParser.parse(top_ddl, cds_name_hint="I_ORDERCLOSURETOP")
    sym = FieldClassifier.build_symbol_table(meta)
    req = RequirementAnalyzer(settings).analyze(
        meta,
        "Analyze NetAmount by Plant, CompanyCode, Customer, BillToCustomer, Material, SalesOrganization, OptionalCode",
    )
    req.dimensions.extend(["OptionalCode", "BillToCustomer"])
    gap = GapAnalyzer.analyze(meta, sym, req)

    mock_conn = MagicMock()
    mock_conn.resolve_repository_object = MagicMock(return_value={"category": "CDS_DDL_SOURCE"})
    mock_conn.get_ddl_source = MagicMock(return_value={"source": base_ddl})
    mock_conn.check_object_exists = MagicMock(return_value=True)

    plan = ArchitecturePlanner(kb).build_plan(meta, sym, req, gap, connector=mock_conn)
    defined_assocs = {a.name.lower() for a in plan.associations}
    for exp in ("_plant", "_companycode", "_customer", "_sharedcust", "_material", "_salesorganization"):
        assert exp in defined_assocs
    assert len(defined_assocs) == len(plan.associations)  # Zero duplicates
    assert any("_OptionalMissing" in w for w in plan.closure_warnings)

    ctx = ValidationContext(settings, kb, meta, sym, req, gap, plan)
    rep = ValidationEngine().run_pre_generation(ctx)
    by_name = {r.validator: r for r in rep.results}
    assert by_name["AssociationValidator"].status == CheckStatus.WARNING
    assert rep.can_proceed_to_generation is True

    # Business logic completeness flags unfiltered BillingDocumentIsCancelled!
    biz = GapAnalyzer.evaluate_business_logic_completeness(meta, req, plan.conditions)
    assert biz["status"] == "REVIEW_REQUIRED"
    assert any("BillingDocumentIsCancelled" in w for w in biz["warnings"])

    # Mandatory unresolved association path blocks generation cleanly
    req2 = req.model_copy(update={"required_associations": ["_MandatoryMissing"]})
    plan2 = ArchitecturePlanner(kb).build_plan(meta, sym, req2, gap, connector=mock_conn)
    assert any("_MandatoryMissing" in u for u in plan2.unresolved_requirements)

    # Duplicate association alias injected into plan is caught independently by AssociationValidator
    ctx.plan.associations.append(
        PlannedAssociation(name="_PLANT", target_entity="I_Plant", cardinality="0..1", on_condition="$projection.Plant = _PLANT.Plant")
    )
    rep_dup = ValidationEngine().run_pre_generation(ctx)
    assert {r.validator: r for r in rep_dup.results}["AssociationValidator"].status == CheckStatus.FAIL

    # Unresolved association path in measure expression is blocked by AssociationValidator
    ctx.plan.associations.pop()
    ctx.plan.measures.append(
        PlannedMeasure(source_field=None, target_alias="PathVal", expression="Source._GhostAssoc.Amount", data_type="CURR")
    )
    rep_path = ValidationEngine().run_pre_generation(ctx)
    assert {r.validator: r for r in rep_path.results}["AssociationValidator"].status == CheckStatus.FAIL

