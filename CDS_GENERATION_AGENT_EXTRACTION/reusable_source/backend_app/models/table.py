"""Pydantic models for SAP table metadata extraction, selection, and relationship discovery."""

from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.models.common import (
    TableDecision,
    TableRoleClassification,
    TypeVerificationState,
    VerificationStatus,
)


class TableInputParseResult(BaseModel):
    """Normalized user-supplied SAP table list."""

    raw_count: int = 0
    valid_tables: list[str] = Field(default_factory=list)
    invalid_tables: list[str] = Field(default_factory=list)
    duplicates_removed: list[str] = Field(default_factory=list)


class TableFieldMetadata(BaseModel):
    """Verified DDIC field metadata for an SAP table."""

    field_name: str
    description: str = ""
    is_key: bool = False
    is_foreign_key: bool = False
    check_table: Optional[str] = None
    foreign_key_table: Optional[str] = None
    foreign_key_field: Optional[str] = None
    data_element: str = "UNKNOWN"
    domain: str = "UNKNOWN"
    abap_data_type: str = "UNKNOWN"
    length: Optional[int] = None
    decimal_precision: Optional[int] = None
    currency_ref_table: Optional[str] = None
    currency_ref_field: Optional[str] = None
    quantity_ref_table: Optional[str] = None
    quantity_ref_field: Optional[str] = None
    is_language: bool = False
    is_date: bool = False
    is_status: bool = False
    is_business_id: bool = False
    provenance: TypeVerificationState = TypeVerificationState.UNKNOWN
    source_evidence: list[str] = Field(default_factory=list)


class TableMetadataRecord(BaseModel):
    """Complete DDIC & CDS metadata snapshot for a single SAP table."""

    table_name: str
    description: str = ""
    table_category: str = "UNKNOWN"
    delivery_class: str = "UNKNOWN"
    client_dependent: Optional[bool] = None
    fields: list[TableFieldMetadata] = Field(default_factory=list)
    primary_keys: list[str] = Field(default_factory=list)
    foreign_keys: list[dict[str, Any]] = Field(default_factory=list)
    check_tables: list[str] = Field(default_factory=list)
    existing_cds_dependencies: list[str] = Field(default_factory=list)
    existing_reusable_cds_views: list[str] = Field(default_factory=list)
    relevant_associations: list[dict[str, Any]] = Field(default_factory=list)
    relationship_evidence: list[str] = Field(default_factory=list)
    release_availability: str = "UNKNOWN"
    retrieval_status: Literal["VERIFIED", "NOT_FOUND", "INCOMPLETE", "FAILED", "CACHED"] = "FAILED"
    verification_status: VerificationStatus = VerificationStatus.UNKNOWN
    error_message: Optional[str] = None
    source_evidence: list[str] = Field(default_factory=list)
    sap_system_id: str = "S3D"
    sap_client: str = ""
    sap_release: str = "2023"
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class BatchTableExtractionResult(BaseModel):
    """Summary and records for batch SAP table metadata extraction."""

    submitted_count: int = 0
    verified_count: int = 0
    not_found_count: int = 0
    incomplete_count: int = 0
    failed_count: int = 0
    tables: list[TableMetadataRecord] = Field(default_factory=list)
    progress_events: list[dict[str, Any]] = Field(default_factory=list)


class TableSelectionItem(BaseModel):
    """Selection/rejection assessment for a single user-supplied SAP table."""

    table_name: str
    business_purpose: str = ""
    classification: TableRoleClassification = TableRoleClassification.UNNECESSARY
    relevance: Literal["HIGH", "MEDIUM", "LOW", "NONE"] = "NONE"
    required_business_fields_available: list[str] = Field(default_factory=list)
    kpis_supported: list[str] = Field(default_factory=list)
    dimensions_supported: list[str] = Field(default_factory=list)
    relationship_dependencies: list[str] = Field(default_factory=list)
    decision: TableDecision = TableDecision.EXCLUDE
    selection_reason: str = ""
    rejection_reason: Optional[str] = None
    evidence: list[str] = Field(default_factory=list)
    verification_status: VerificationStatus = VerificationStatus.UNKNOWN
    confidence: float = 0.0
    proposed_usage: str = ""
    reusable_cds_views: list[str] = Field(default_factory=list)


class TableSelectionResult(BaseModel):
    """Complete output of TableSelectionAnalyzer."""

    selected_tables: list[str] = Field(default_factory=list)
    rejected_tables: list[str] = Field(default_factory=list)
    conditional_tables: list[str] = Field(default_factory=list)
    unresolved_tables: list[str] = Field(default_factory=list)
    items: list[TableSelectionItem] = Field(default_factory=list)
    missing_business_info: list[str] = Field(default_factory=list)
    recommended_external_sources: list[dict[str, str]] = Field(default_factory=list)
    requires_scope_expansion_approval: bool = False
    analysis_engine: str = "DETERMINISTIC"
    warnings: list[str] = Field(default_factory=list)


class RelationshipEdge(BaseModel):
    """Discovered join/association relationship between two SAP tables or CDS views."""

    source_table: str
    target_table: str
    source_fields: list[str] = Field(default_factory=list)
    target_fields: list[str] = Field(default_factory=list)
    join_conditions: list[str] = Field(default_factory=list)
    join_type: Literal["LEFT OUTER", "INNER", "ASSOCIATION"] = "LEFT OUTER"
    association_name: str = ""
    proposed_cardinality: str = "0..1"
    cardinality_evidence: str = ""
    client_handling: str = "AUTOMATIC_SESSION_CLIENT"
    language_handling: Optional[str] = None
    optionality: Literal["OPTIONAL", "MANDATORY"] = "OPTIONAL"
    null_handling: str = "PRESERVE_LEFT_ROWS"
    grain_impact: Literal["PRESERVED", "MAY_MULTIPLY", "REDUCED", "UNKNOWN"] = "PRESERVED"
    duplicate_record_risk: Literal["NONE", "LOW", "MEDIUM", "HIGH", "UNKNOWN"] = "LOW"
    relationship_evidence: list[str] = Field(default_factory=list)
    verification_status: VerificationStatus = VerificationStatus.UNKNOWN
    verified_uniqueness_via_sap: bool = False


class RelationshipRisk(BaseModel):
    """Risk or structural issue detected in the relationship graph."""

    risk_type: str
    severity: Literal["ERROR", "WARNING", "INFO"] = "WARNING"
    affected_tables: list[str] = Field(default_factory=list)
    description: str
    recommendation: str = ""


class RelationshipGraphResult(BaseModel):
    """Complete relationship graph, risks, and join plan."""

    nodes: list[str] = Field(default_factory=list)
    edges: list[RelationshipEdge] = Field(default_factory=list)
    disconnected_tables: list[str] = Field(default_factory=list)
    circular_dependencies: list[list[str]] = Field(default_factory=list)
    ambiguous_paths: list[dict[str, Any]] = Field(default_factory=list)
    risks: list[RelationshipRisk] = Field(default_factory=list)
    has_blocking_risks: bool = False
    sap_uniqueness_checks_run: bool = False
