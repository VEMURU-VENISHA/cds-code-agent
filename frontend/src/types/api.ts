export type CheckStatus = "PASS" | "FAIL" | "WARNING" | "NOT_RUN" | "BLOCKED";

export interface SAPStatusSummary {
  sap_connector_enabled: boolean;
  sap_connector_type: string;
  sap_system_id: string;
  sap_application_server: string;
  sap_instance_number: string;
  sap_hostname?: string;
  sap_http_port?: number;
  sap_https_port?: number;
  sap_base_url: string | null;
  sap_client: string | null;
  sap_username_configured: boolean;
  sap_password_configured: boolean;
  sap_language: string;
  sap_release: string;
  sap_verify_ssl: boolean;
  sap_live_read_only: boolean;
  sap_package: string | null;
  sap_transport_request: string | null;
  gemini_configured: boolean;
  gemini_status?: string;
  gemini_metadata_authorized?: boolean;
  allow_gemini_metadata?: boolean;
  analysis_mode?: string;
  gemini_model: string;
  candidate_ports: Record<string, number>;
  missing_connection_fields: string[];
  missing_sap_fields?: string[];
  missing_gemini_fields?: string[];
  env_file_status?: {
    project_env_exists?: boolean;
    env_file_exists?: boolean;
    project_env_path?: string;
    active_env_path?: string | null;
    example_env_exists?: boolean;
    example_env_path?: string;
    env_example_path?: string;
    cwd?: string;
  };
  configuration_instructions?: string[];
}

export interface GeminiConnectionResult {
  connected: boolean;
  status: string;
  model: string;
  missing_variables: string[];
  message: string;
  settings?: Record<string, unknown>;
}

export interface SAPConnectionResult {
  connected: boolean;
  status: CheckStatus;
  connection_category?: string;
  system_id: string;
  client: string | null;
  application_server: string;
  hostname?: string;
  base_url: string | null;
  read_only: boolean;
  verify_ssl?: boolean;
  sap_release: string;
  release_details?: {
    sap_basis_release?: string;
    sap_basis_support_package?: string;
    s4core_version?: string;
    s4core_support_package?: string;
    abap_platform_release?: string;
    product_versions?: string[];
    detected_automatically?: boolean;
  };
  last_verified: string | null;
  discovered_services_count: number;
  adt_services_available?: Record<string, boolean>;
  message: string;
}

export interface SourceSuitabilityReport {
  cds_name: string;
  ddls_name: string;
  vdm_type: string;
  analytical_category: string;
  classification: string;
  status: CheckStatus;
  suitable_for_cube_generation: boolean;
  business_domain?: string;
  domain_compatibility?: string;
  reuse_classification?: string;
  api_release_state?: string;
  overall_recommendation?: string;
  analytical_anomalies?: string[];
  covered_requirement_fields?: string[];
  missing_requirement_fields?: string[];
  override_applied: boolean;
  key_count: number;
  transactional_measure_count: number;
  sap_verified_type_count: number;
  unknown_type_count: number;
  reasons: string[];
  warnings: string[];
}

export interface CDSAnnotation {
  name: string;
  value: unknown;
  raw: string;
  scope: string;
}

export interface CDSFieldMetadata {
  technical_name: string;
  projected_alias: string;
  source_entity: string;
  source_field: string;
  expression_category?: string;
  ddic_data_element: string;
  domain?: string;
  abap_data_type: string;
  type_verification?: string;
  is_key: boolean;
  currency_reference: string | null;
  quantity_unit_reference: string | null;
  foreign_key_association: string | null;
  aggregation_behavior: string;
  semantic_classes: string[];
  source_verified: boolean;
  provenance_source?: string;
  field_existence_verification?: string;
  analytical_role?: string;
}

export interface CDSParameterMetadata {
  name: string;
  data_type: string;
  default_value: string | null;
}

export interface CDSAssociationMetadata {
  name: string;
  target_entity: string;
  cardinality: string;
  on_condition: string;
  is_exposed: boolean;
}

export interface CDSViewMetadata {
  sap_system_id: string;
  sap_client: string;
  cds_name: string;
  ddls_name: string;
  entity_type: string;
  package: string;
  activation_status: string;
  verification_status: string;
  source_hash: string;
  ddl_source: string;
  header_annotations: CDSAnnotation[];
  vdm_type: string;
  analytical_category: string;
  authorization_behavior: string;
  primary_source: string;
  source_dependencies: string[];
  parameters: CDSParameterMetadata[];
  fields: CDSFieldMetadata[];
  associations: CDSAssociationMetadata[];
  metadata_warnings: string[];
}

export interface StructuredRequirement {
  business_domain: string;
  business_objective: string;
  required_output: string[];
  required_fields: string[];
  dimensions: string[];
  measures: string[];
  monetary_measures: string[];
  quantity_measures: string[];
  calculated_measures: string[];
  kpis: string[];
  required_formulas: string[];
  runtime_parameters: string[];
  currency_conversion_required: boolean;
  target_currency: string | null;
  required_data_grain: string;
  ambiguities: string[];
  missing_fields: string[];
  analysis_engine: string;
  fallback_reason?: string | null;
}

export interface FieldMappingItem {
  required_business_field: string;
  role: string;
  actual_source_field: string | null;
  source_cds: string | null;
  data_type: string;
  mapping_type: string;
  aggregation_behavior: string;
  currency_reference: string | null;
  quantity_reference: string | null;
  verification_status: string;
  missing_dependency: string | null;
  resolution: string;
}

export interface GapAnalysisResult {
  basic_view_name: string;
  can_generate_from_basic_view_alone: boolean;
  recommended_architecture: string;
  detected_grain: string;
  mappings: FieldMappingItem[];
  unresolved_mandatory_fields: string[];
  additional_sources_needed: string[];
  deferred_consumption_kpis: string[];
  blockers: string[];
  warnings: string[];
}

export interface PlannedAnnotation {
  name: string;
  value: unknown;
  scope: string;
  target_field: string | null;
  reason: string;
  rule_id: string;
  mandatory: boolean;
  verification_status: string;
}

export interface PlannedParameter {
  name: string;
  data_type: string;
  purpose: string;
  default_value: string | null;
  source_mapping: string | null;
  verification_status: string;
}

export interface CubeGenerationPlan {
  plan_id: string;
  target_system: string;
  source_view: string;
  target_entity_type: string;
  target_layer: string;
  cube_name: string;
  business_requirement: string;
  grain: string;
  template_name: string;
  header_annotations: PlannedAnnotation[];
  parameters: PlannedParameter[];
  parameter_mappings: Record<string, string>;
  keys: Array<{ target_alias: string; source_field: string; data_type: string }>;
  dimensions: Array<{ target_alias: string; source_field: string; data_type: string; foreign_key_association?: string | null }>;
  currency_references?: Array<{ target_alias: string; source_field: string; data_type: string }>;
  quantity_references?: Array<{ target_alias: string; source_field: string; data_type: string }>;
  measures: Array<{
    target_alias: string;
    source_field: string | null;
    aggregation_behavior?: string;
    aggregation_default: string;
    currency_reference: string | null;
    quantity_reference: string | null;
    annotations: PlannedAnnotation[];
  }>;
  calculations: Array<{
    target_alias: string;
    expression: string | null;
    aggregation_default: string;
    currency_reference: string | null;
    annotations: PlannedAnnotation[];
  }>;
  associations: Array<{ name: string; target_entity: string; cardinality: string; expose: boolean; verified_target?: boolean }>;
  dependencies: string[];
  authorization_plan: Record<string, unknown>;
  deferred_consumption_kpis: string[];
  unresolved_requirements: string[];
  closure_warnings?: string[];
  approved: boolean;
}

export interface ValidatorResult {
  validator: string;
  status: CheckStatus;
  errors: string[];
  warnings: string[];
  evidence: string[];
  suggested_correction: string[];
  blocking: boolean;
}

export interface ValidationReport {
  plan_id: string;
  cube_name: string;
  overall_status: CheckStatus;
  blocking_failures: number;
  warnings_count: number;
  results: ValidatorResult[];
  can_proceed_to_generation: boolean;
  can_proceed_to_sap_check: boolean;
}

export interface GeneratedCubeArtifact {
  plan_id: string;
  cube_name: string;
  template_used: string;
  ddl_code: string;
  source_hash: string;
  explanation: string;
  field_lineage: Array<{ target_field: string; source: string; role: string }>;
  dependencies: string[];
}

export interface SAPSyntaxCheckResult {
  status: CheckStatus;
  http_status: number | null;
  object_name: string;
  diagnostics: Array<{
    severity: string;
    message: string;
    line: number | null;
    matched_error_id: string | null;
    suggested_fix: string | null;
  }>;
  requires_inactive_object: boolean;
  message: string;
}

export interface ApprovalRecord {
  approval_id: string;
  plan_id: string;
  target_system: string;
  target_client: string;
  cube_name: string;
  package: string;
  transport_request: string;
  source_hash: string;
  operation: string;
  approved_by: string;
  approved_at: string;
}

export interface CreationActivationResult {
  cube_name: string;
  ddls_name: string;
  sap_system_id: string;
  sap_client: string;
  package: string;
  transport_request: string;
  adt_uri: string | null;
  creation_status: CheckStatus;
  lock_status: CheckStatus;
  upload_status: CheckStatus;
  syntax_check_status: CheckStatus;
  activation_status: CheckStatus;
  source_verification_status: CheckStatus;
  unlock_status: CheckStatus;
  readback_source: string | null;
  expected_source_hash: string | null;
  readback_source_hash: string | null;
  inactive_object_left_behind: boolean;
  message: string;
  eclipse_instructions: string[];
  diagnostics: Array<{ severity: string; message: string; line: number | null }>;
}

export interface TableInputParseResult {
  raw_count: number;
  valid_tables: string[];
  invalid_tables: string[];
  duplicates_removed: string[];
}

export interface ReleaseContext {
  selected_release: "2023" | "2025";
  detected_release: string;
  sap_system_id: string;
  sap_client: string;
  sap_basis: string;
  s4core: string;
  support_package: string;
  compatibility_status: string;
  live_deployment_allowed: boolean;
  mismatch_reason?: string | null;
  evidence: string[];
  verified_at: string;
}

export interface TableFieldMetadata {
  field_name: string;
  description: string;
  is_key: boolean;
  abap_data_type: string;
  data_element: string;
  domain: string;
  provenance: string;
}

export interface TableMetadataRecord {
  table_name: string;
  description: string;
  retrieval_status: "VERIFIED" | "NOT_FOUND" | "INCOMPLETE" | "FAILED" | "CACHED";
  verification_status: string;
  primary_keys: string[];
  fields: TableFieldMetadata[];
  existing_reusable_cds_views: string[];
  error_message?: string | null;
}

export interface BatchTableExtractionResult {
  submitted_count: number;
  verified_count: number;
  not_found_count: number;
  incomplete_count: number;
  failed_count: number;
  tables: TableMetadataRecord[];
}

export interface TableSelectionItem {
  table_name: string;
  business_purpose: string;
  classification: string;
  relevance: string;
  required_business_fields_available: string[];
  kpis_supported: string[];
  dimensions_supported: string[];
  decision: string;
  selection_reason: string;
  rejection_reason?: string | null;
  confidence: number;
  proposed_usage: string;
  reusable_cds_views: string[];
}

export interface TableSelectionResult {
  selected_tables: string[];
  rejected_tables: string[];
  conditional_tables: string[];
  unresolved_tables: string[];
  items: TableSelectionItem[];
  missing_business_info: string[];
  requires_scope_expansion_approval: boolean;
  warnings: string[];
}

export interface RelationshipEdge {
  source_table: string;
  target_table: string;
  source_fields: string[];
  target_fields: string[];
  join_conditions: string[];
  join_type: string;
  association_name: string;
  proposed_cardinality: string;
  grain_impact: string;
  duplicate_record_risk: string;
}

export interface RelationshipGraphResult {
  nodes: string[];
  edges: RelationshipEdge[];
  disconnected_tables: string[];
  circular_dependencies: string[][];
  risks: Array<{ risk_type: string; severity: string; description: string; affected_tables: string[] }>;
  has_blocking_risks: boolean;
}

export interface PlannedObjectSpec {
  object_name: string;
  object_type: string;
  cds_layer: string;
  business_purpose: string;
  source_objects: string[];
  dependencies: string[];
  template_candidates: string[];
}

export interface MultiLayerArchitecturePlan {
  plan_id: string;
  plan_version: number;
  selected_release: string;
  objects: PlannedObjectSpec[];
  dependency_graph: Record<string, string[]>;
  topological_order: string[];
  parameter_forwarding_matrix: Array<Record<string, unknown>>;
  blocking_reasons: string[];
  warnings: string[];
  approved: boolean;
  approval_hash?: string | null;
}

export interface GeneratedObjectArtifact {
  object_name: string;
  object_type: string;
  cds_layer: string;
  ddl_source: string;
  source_hash: string;
  source_objects: string[];
  projected_fields: string[];
  parameters: string[];
  formulas: string[];
  annotations_used: string[];
  template_ids_used: string[];
  dependencies: string[];
  generation_decisions: string[];
  warnings: string[];
  generation_engine: string;
}

export interface SACVerificationResult {
  query_name: string;
  selected_release: string;
  cds_query_generated: boolean;
  static_analytical_validation_passed: boolean;
  sap_syntax_validation_passed: boolean;
  query_activated: boolean;
  analytical_engine_execution_verified: boolean;
  query_discoverability_verified: boolean;
  sac_connection_available: boolean;
  sac_query_retrieval_verified: boolean;
  sac_kpi_results_verified: boolean;
  overall_status: string;
  exposure_mechanism: string;
  odata_required: boolean;
  checks: Array<{ check: string; status: string; detail: string }>;
  manual_verification_steps: string[];
  blockers: string[];
  warnings: string[];
}

export interface WorkflowStage {
  stage_id: string;
  stage_label: string;
  status: string;
  can_continue?: boolean;
  requires_user_input?: boolean;
  requires_approval?: boolean;
  blocking_errors?: string[];
  warnings?: string[];
  output?: Record<string, unknown>;
  duration_ms?: number;
}

export interface WorkflowPreflightResult {
  ready: boolean;
  sap_ready: boolean;
  gemini_ready: boolean;
  require_llm: boolean;
  blocking_reasons: string[];
  missing_sap_fields: string[];
  missing_gemini_fields: string[];
  configuration_instructions: string[];
  sap_connection: SAPConnectionResult;
  release_context: Record<string, any>;
  settings_summary: SAPStatusSummary;
}

export interface WorkflowSessionResponse {
  workflow_id: string;
  sap_release: "2023" | "2025";
  basic_view_name: string;
  available_tables: string[];
  invalid_tables: string[];
  business_requirement: string;
  execution_mode?: string;
  require_llm?: boolean;
  current_stage: string;
  overall_status: string;
  stage_order: string[];
  stages: Record<string, WorkflowStage>;
  plan_version: number;
  plan_approved: boolean;
  approval_hash?: string | null;
  deployment_approved: boolean;
  context: Record<string, any>;
}

export interface KnowledgeExplorerResponse {
  release: string;
  layer_filter: string;
  object_type_filter: string;
  templates: Array<Record<string, any>>;
  annotations: Array<Record<string, any>>;
  consolidated_annotation_count: number;
  formulas: Array<Record<string, any>>;
  parameters: Array<Record<string, any>>;
  functions: Array<Record<string, any>>;
  data_types: Array<Record<string, any>>;
  cast_matrix: Record<string, any>;
  errors: Array<Record<string, any>>;
  object_types: Array<Record<string, any>>;
  reference_examples: Array<{ name: string; relative_path: string; size_bytes: number; preview: string }>;
  external_archives_present: Record<string, boolean>;
  offline_notice: string;
}

export interface ContextInspectorResponse {
  workflow_id: string;
  sap_release: string;
  approval_hash?: string | null;
  secrets_sanitized: boolean;
  objects: Array<{
    object_name: string;
    cds_layer: string;
    object_type: string;
    generation_engine: string;
    template_ids_used: string[];
    knowledge_rules_used: string[];
    sap_verified: boolean;
    ddl_source: string;
    prompt_preview: string;
    generation_context: Record<string, any>;
  }>;
  validation_20_stage: Record<string, any>;
  cross_layer_validation: Record<string, any>;
  field_lineage: Array<Record<string, any>>;
  kpi_lineage: Array<Record<string, any>>;
  error_correction_attempts: Array<Record<string, any>>;
}

export interface OfflineLabFixture {
  fixture_id: string;
  title: string;
  domain: string;
  table_name: string;
  business_requirement: string;
  kpis: string[];
  offline_only: boolean;
}

