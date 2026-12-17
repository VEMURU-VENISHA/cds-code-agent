"""Pydantic models for CDS View DDL source, extracted metadata, and symbol tables."""

from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.models.common import (
    AggregationBehavior,
    AnalyticalRole,
    CDSEntityType,
    FieldSemanticClass,
    TypeVerificationState,
    VerificationStatus,
)


class CDSAnnotation(BaseModel):
    """Parsed CDS header or element annotation."""

    name: str
    value: Any = None
    raw: str = ""
    scope: str = "HEADER"  # HEADER | FIELD | PARAMETER


class CDSParameterMetadata(BaseModel):
    """Extracted CDS input parameter metadata."""

    name: str
    data_type: str = "UNKNOWN"
    length: Optional[int] = None
    default_value: Optional[str] = None
    derivation: Optional[str] = None
    hidden: bool = False
    annotations: list[CDSAnnotation] = Field(default_factory=list)
    source_parameter_dependencies: list[str] = Field(default_factory=list)
    used_in_expressions: list[str] = Field(default_factory=list)


class CDSJoinMetadata(BaseModel):
    """Extracted JOIN clause metadata."""

    join_type: str = "INNER"
    target_entity: str
    alias: Optional[str] = None
    on_condition: str = ""


class CDSAssociationMetadata(BaseModel):
    """Extracted CDS association metadata."""

    name: str
    source_entity: str = ""
    target_entity: str
    cardinality: str = ""
    on_condition: str = ""
    source_fields: list[str] = Field(default_factory=list)
    target_fields: list[str] = Field(default_factory=list)
    is_exposed: bool = False
    target_exists: Optional[bool] = None
    target_key_fields: list[str] = Field(default_factory=list)
    target_analytical_category: str = "UNKNOWN"


class CDSFieldMetadata(BaseModel):
    """Extracted field metadata from CDS DDL and SAP DDIC/ADT metadata."""

    technical_name: str
    projected_alias: str
    source_entity: str = ""
    source_field: str = ""
    source_expression: Optional[str] = None
    expression_category: str = "DIRECT"  # DIRECT|RENAMED|ASSOCIATION_PATH|CALCULATED|CASE_EXPRESSION|CAST_EXPRESSION|FUNCTION_RESULT|PARAMETER_DEPENDENT
    ddic_data_element: str = "UNKNOWN"
    domain: str = "UNKNOWN"
    abap_data_type: str = "UNKNOWN"
    type_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    field_existence_verification: TypeVerificationState = TypeVerificationState.SOURCE_PARSED
    data_element_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    domain_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    length_scale_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    precision_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    scale_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    currency_semantics_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    quantity_semantics_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    key_status_verification: TypeVerificationState = TypeVerificationState.SOURCE_PARSED
    association_target_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    length: Optional[int] = None
    precision: Optional[int] = None
    decimal_places: Optional[int] = None
    is_key: bool = False
    annotations: list[CDSAnnotation] = Field(default_factory=list)
    currency_reference: Optional[str] = None
    quantity_unit_reference: Optional[str] = None
    text_reference: Optional[str] = None
    foreign_key_association: Optional[str] = None
    existing_calculation: Optional[str] = None
    aggregation_behavior: AggregationBehavior = AggregationBehavior.NONE
    semantic_classes: list[FieldSemanticClass] = Field(default_factory=list)
    source_verified: bool = False
    provenance_source: str = "DDL_PARSE"
    source_lineage: str = ""
    raw_evidence_ref: Optional[str] = None
    property_sources: dict[str, str] = Field(default_factory=dict)
    property_verifications: dict[str, TypeVerificationState] = Field(default_factory=dict)


class CDSViewMetadata(BaseModel):
    """Complete structured metadata for an on-demand retrieved CDS View."""

    sap_system_id: str = "S3D"
    sap_client: str = ""
    cds_name: str
    ddls_name: str
    source_uri: Optional[str] = None
    entity_type: CDSEntityType = CDSEntityType.UNKNOWN
    package: str = "UNKNOWN"
    activation_status: str = "UNKNOWN"
    verification_status: VerificationStatus = VerificationStatus.UNKNOWN
    sap_release: str = "UNKNOWN"
    source_hash: str = ""
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    ddl_source: str = ""
    header_annotations: list[CDSAnnotation] = Field(default_factory=list)
    vdm_type: str = "UNKNOWN"
    is_private_vdm: bool = False
    api_release_state: str = "UNKNOWN"
    supported_capabilities: list[str] = Field(default_factory=list)
    modeling_pattern: str = "UNKNOWN"
    analytical_category: str = "UNKNOWN"
    authorization_behavior: str = "UNKNOWN"
    primary_source: str = "UNKNOWN"
    source_dependencies: list[str] = Field(default_factory=list)
    parameters: list[CDSParameterMetadata] = Field(default_factory=list)
    fields: list[CDSFieldMetadata] = Field(default_factory=list)
    associations: list[CDSAssociationMetadata] = Field(default_factory=list)
    joins: list[CDSJoinMetadata] = Field(default_factory=list)
    where_clause: Optional[str] = None
    group_by_fields: list[str] = Field(default_factory=list)
    metadata_warnings: list[str] = Field(default_factory=list)


class SymbolTableEntry(BaseModel):
    """Verified symbol table entry derived from SAP metadata."""

    field_name: str
    source_entity: str
    source_field: str
    source_expression: Optional[str] = None
    expression_category: str = "DIRECT"
    ddic_data_element: str = "UNKNOWN"
    domain: str = "UNKNOWN"
    data_type: str = "UNKNOWN"
    type_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    field_existence_verification: TypeVerificationState = TypeVerificationState.SOURCE_PARSED
    data_element_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    domain_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    length_scale_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    currency_semantics_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    quantity_semantics_verification: TypeVerificationState = TypeVerificationState.UNKNOWN
    key_status_verification: TypeVerificationState = TypeVerificationState.SOURCE_PARSED
    length: Optional[int] = None
    decimals: Optional[int] = None
    is_key: bool = False
    analytical_role: AnalyticalRole = AnalyticalRole.UNKNOWN
    measure_subtype: str = "NOT_APPLICABLE"
    semantic_classes: list[FieldSemanticClass] = Field(default_factory=list)
    currency_reference: Optional[str] = None
    quantity_reference: Optional[str] = None
    text_reference: Optional[str] = None
    foreign_key_association: Optional[str] = None
    aggregation_behavior: AggregationBehavior = AggregationBehavior.NONE
    source_verified: bool = False
    provenance_source: str = "DDL_PARSE"
    source_lineage: str = ""
    property_sources: dict[str, str] = Field(default_factory=dict)
    property_verifications: dict[str, TypeVerificationState] = Field(default_factory=dict)
    classification_evidence: list[str] = Field(default_factory=list)
    classification_conflicts: list[str] = Field(default_factory=list)
    needs_review: bool = False


class FieldSymbolTable(BaseModel):
    """Verified symbol table for a source CDS view and its resolved dependencies."""

    sap_system_id: str = "S3D"
    primary_view: str
    entries: dict[str, SymbolTableEntry] = Field(default_factory=dict)
    parameters: dict[str, CDSParameterMetadata] = Field(default_factory=dict)
    associations: dict[str, CDSAssociationMetadata] = Field(default_factory=dict)
    currency_fields: list[str] = Field(default_factory=list)
    unit_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
