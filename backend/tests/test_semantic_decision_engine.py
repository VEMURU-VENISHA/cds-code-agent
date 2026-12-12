"""Tests for SemanticDecisionEngine and consolidated knowledge retrieval in WorkflowOrchestrator."""

from app.knowledge.semantic_decision_engine import SemanticDecisionEngine


def test_semantic_decision_engine_retrieves_rules_and_handles_unknown() -> None:
    sde = SemanticDecisionEngine()
    assert sde.loader.source_mode == "CONSOLIDATED"

    d1 = sde.decide_operation("Amount / Quantity", release="2023")
    assert d1["compatibility_status"] == "CONDITIONALLY_SUPPORTED"
    assert d1["result_data_type"] == "DECFLOAT34"
    assert "GET_NUMERIC_VALUE" in d1["required_functions"]

    d2 = sde.decide_operation("Amount / Amount (%)", release="2025")
    assert d2["compatibility_status"] == "SUPPORTED"
    assert "ANALYTICAL_PROJECTION" in d2["applicable_cds_layers"]

    d_unk = sde.decide_operation("NonexistentOperation", release="2023")
    assert d_unk["compatibility_status"] == "UNKNOWN"


def test_semantic_decision_engine_retrieve_for_requirement() -> None:
    sde = SemanticDecisionEngine()
    trace = sde.retrieve_for_requirement(
        release="2023",
        layer="CUBE",
        measures=["NetAmount"],
        kpis=["GrossMarginPercentage"],
    )
    assert trace["source_mode"] == "CONSOLIDATED"
    assert len(trace["annotation_ids"]) > 0
    assert len(trace["semantic_decisions"]) == 2


def test_evaluate_calculation_blocks_unsupported_cast_and_ndiv0() -> None:
    sde = SemanticDecisionEngine()

    cast_dec = sde.evaluate_calculation(
        operation="CAST",
        left_type="CURR",
        right_type="DECFLOAT34",
        release="2023",
        layer="CUBE",
    )
    assert cast_dec["compatibility_status"] == "BLOCKED"
    assert "CURR_TO_DECFLOAT_AMOUNT" in cast_dec["required_functions"]
    assert cast_dec["blocking_reason"] is not None

    ndiv_dec = sde.evaluate_calculation(
        operation="NDIV0",
        left_type="CURR",
        right_type="CURR",
        release="2023",
        layer="ABAP_CDS_SELECT_LIST",
    )
    assert ndiv_dec["compatibility_status"] == "UNSUPPORTED"
    assert ndiv_dec["implementation_layer"] == "CONSUMPTION_QUERY"
    assert ndiv_dec["blocking_reason"] is not None

    amt_qty = sde.evaluate_calculation(
        operation="Amount / Quantity",
        left_type="CURR",
        right_type="QUAN",
        release="2023",
        layer="CUBE",
    )
    assert amt_qty["compatibility_status"] == "CONDITIONALLY_SUPPORTED"
    assert "GET_NUMERIC_VALUE" in amt_qty["required_functions"]
