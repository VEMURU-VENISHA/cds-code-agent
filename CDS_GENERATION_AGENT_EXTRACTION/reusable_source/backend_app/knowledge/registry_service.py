"""Unified Knowledge Base service aggregating all technical registries."""

from app.knowledge.annotations_registry import get_annotation_rules
from app.knowledge.architecture_governance_rules import get_architecture_governance_rules
from app.knowledge.currency_quantity_aggregation_registry import get_currency_quantity_aggregation_rules
from app.knowledge.datatypes_casts_registry import (
    ABAP_DATA_TYPES,
    CAST_MATRIX,
    get_datatype_and_cast_rules,
    is_cast_compatible,
)
from app.knowledge.errors_registry import get_known_errors
from app.knowledge.formulas_registry import get_formula_definitions
from app.knowledge.functions_expressions_registry import (
    CDS_FUNCTION_SIGNATURES,
    get_function_and_expression_rules,
)
from app.knowledge.parameters_registry import get_parameter_rules
from app.knowledge.schema import FormulaDefinition, KnownErrorEntry, KnowledgeRule


class KnowledgeBaseService:
    """Central rule lookup for planners, validators, generators, and error classifiers."""

    def __init__(self) -> None:
        self.rules: list[KnowledgeRule] = (
            get_annotation_rules()
            + get_parameter_rules()
            + get_datatype_and_cast_rules()
            + get_function_and_expression_rules()
            + get_currency_quantity_aggregation_rules()
            + get_architecture_governance_rules()
        )
        self.rules_by_id: dict[str, KnowledgeRule] = {r.rule_id: r for r in self.rules}
        self.formulas: list[FormulaDefinition] = get_formula_definitions()
        self.formulas_by_id: dict[str, FormulaDefinition] = {f.formula_id: f for f in self.formulas}
        self.known_errors: list[KnownErrorEntry] = get_known_errors()
        self.data_types = ABAP_DATA_TYPES
        self.cast_matrix = CAST_MATRIX
        self.function_signatures = CDS_FUNCTION_SIGNATURES

    def get_rule(self, rule_id: str) -> KnowledgeRule | None:
        return self.rules_by_id.get(rule_id)

    def get_rules_by_registry(self, registry: str) -> list[KnowledgeRule]:
        return [r for r in self.rules if r.registry == registry]

    def match_error(self, message: str) -> KnownErrorEntry | None:
        low = message.lower()
        for entry in self.known_errors:
            for pattern in entry.message_patterns:
                if pattern.lower() in low:
                    return entry
        return None

    def is_cast_allowed(self, source_type: str, target_type: str) -> bool:
        return is_cast_compatible(source_type, target_type)

    def summary(self) -> dict[str, int]:
        return {
            "total_rules": len(self.rules),
            "annotation_rules": len(self.get_rules_by_registry("annotations")),
            "parameter_rules": len(self.get_rules_by_registry("parameters")),
            "formulas": len(self.formulas),
            "known_errors": len(self.known_errors),
            "functions": len(self.function_signatures),
            "data_types": len(self.data_types),
        }
