"""Common enums and shared status models."""

from enum import Enum


class VerificationStatus(str, Enum):
    """Verification provenance status for knowledge rules and metadata."""

    SAP_VERIFIED = "SAP_VERIFIED"
    DOCUMENTATION_VERIFIED = "DOCUMENTATION_VERIFIED"
    REFERENCE_VERIFIED = "REFERENCE_VERIFIED"
    PROPOSED = "PROPOSED"
    UNSUPPORTED = "UNSUPPORTED"
    UNKNOWN = "UNKNOWN"


class TypeVerificationState(str, Enum):
    """Granular verification state for field ABAP/DDIC properties."""

    SAP_VERIFIED = "SAP_VERIFIED"
    SOURCE_PARSED = "SOURCE_PARSED"
    SEMANTIC_INFERRED = "SEMANTIC_INFERRED"
    UNKNOWN = "UNKNOWN"
    CONFLICTING = "CONFLICTING"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class AnalyticalRole(str, Enum):
    """Canonical analytical role assigned by the multi-evidence FieldClassifier."""

    KEY = "KEY"
    DIMENSION = "DIMENSION"
    TIME_DIMENSION = "TIME_DIMENSION"
    MEASURE = "MEASURE"
    CALCULATED_MEASURE = "CALCULATED_MEASURE"
    CURRENCY_CODE = "CURRENCY_CODE"
    UNIT_OF_MEASURE = "UNIT_OF_MEASURE"
    TEXT = "TEXT"
    ASSOCIATION = "ASSOCIATION"
    TECHNICAL_FIELD = "TECHNICAL_FIELD"
    UNKNOWN = "UNKNOWN"


class CheckStatus(str, Enum):
    """Real execution status for validators, SAP checks, and UI steps."""

    PASS = "PASS"
    FAIL = "FAIL"
    WARNING = "WARNING"
    NOT_RUN = "NOT_RUN"
    BLOCKED = "BLOCKED"


class MappingType(str, Enum):
    """How a required business field maps to SAP source metadata."""

    DIRECT = "DIRECT"
    ALIAS_MAPPING = "ALIAS_MAPPING"
    DERIVED = "DERIVED"
    ASSOCIATION = "ASSOCIATION"
    JOIN_REQUIRED = "JOIN_REQUIRED"
    ADDITIONAL_SOURCE_REQUIRED = "ADDITIONAL_SOURCE_REQUIRED"
    UNRESOLVED = "UNRESOLVED"


class FieldSemanticClass(str, Enum):
    """Semantic classification of fields in the verified symbol table."""

    KEY = "KEY"
    IDENTIFIER = "IDENTIFIER"
    DIMENSION = "DIMENSION"
    TEXT = "TEXT"
    MONETARY_AMOUNT = "MONETARY_AMOUNT"
    QUANTITY = "QUANTITY"
    CURRENCY_CODE = "CURRENCY_CODE"
    UNIT_OF_MEASURE = "UNIT_OF_MEASURE"
    DATE = "DATE"
    TIME = "TIME"
    CALENDAR_DIMENSION = "CALENDAR_DIMENSION"
    FISCAL_DIMENSION = "FISCAL_DIMENSION"
    ADDITIVE_MEASURE = "ADDITIVE_MEASURE"
    SEMI_ADDITIVE_MEASURE = "SEMI_ADDITIVE_MEASURE"
    NON_ADDITIVE_MEASURE = "NON_ADDITIVE_MEASURE"
    CALCULATED_MEASURE = "CALCULATED_MEASURE"
    TECHNICAL_FIELD = "TECHNICAL_FIELD"
    AUTHORIZATION_FIELD = "AUTHORIZATION_FIELD"


class AggregationBehavior(str, Enum):
    """Measure aggregation behavior classification."""

    ADDITIVE = "ADDITIVE"
    SEMI_ADDITIVE = "SEMI_ADDITIVE"
    NON_ADDITIVE = "NON_ADDITIVE"
    DISTINCT_COUNT = "DISTINCT_COUNT"
    FORMULA = "FORMULA"
    NONE = "NONE"


class CDSLayer(str, Enum):
    """VDM / ABAP CDS modeling layers."""

    COMMON = "COMMON"
    BASIC = "BASIC"
    TEXT = "TEXT"
    DIMENSION = "DIMENSION"
    COMPOSITE = "COMPOSITE"
    CUBE = "CUBE"
    CONSUMPTION = "CONSUMPTION"
    DCL = "DCL"


class CDSEntityType(str, Enum):
    """ABAP CDS entity constructs."""

    VIEW_ENTITY = "VIEW_ENTITY"
    DDIC_BASED_VIEW = "DDIC_BASED_VIEW"
    PROJECTION_VIEW = "PROJECTION_VIEW"
    CUSTOM_ENTITY = "CUSTOM_ENTITY"
    UNKNOWN = "UNKNOWN"
