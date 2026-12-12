import type {
  ApprovalRecord,
  CDSViewMetadata,
  CreationActivationResult,
  CubeGenerationPlan,
  GapAnalysisResult,
  GeneratedCubeArtifact,
  SAPConnectionResult,
  SAPStatusSummary,
  SAPSyntaxCheckResult,
  SourceSuitabilityReport,
  StructuredRequirement,
  ValidationReport,
} from "../types/api";

async function requestJson<T>(url: string, options?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options?.headers || {}) },
    ...options,
  });
  const data = await resp.json();
  if (!resp.ok) {
    const detail =
      typeof data?.detail === "string"
        ? data.detail
        : data?.detail?.message || JSON.stringify(data?.detail || data);
    throw new Error(detail || `HTTP ${resp.status}`);
  }
  return data as T;
}

export const apiClient = {
  getSapStatus: () => requestJson<SAPStatusSummary>("/api/sap/status"),
  testConnection: () =>
    requestJson<SAPConnectionResult>("/api/sap/test-connection", { method: "POST" }),
  findCandidateBasicViews: (pattern?: string) =>
    requestJson<{
      candidates: Array<{
        ddls_name: string;
        cds_name: string;
        package: string;
        vdm_type: string;
        analytical_category: string;
        classification: string;
        suitable: boolean;
        transactional_measure_count: number;
      }>;
    }>(`/api/cds/candidates${pattern ? `?pattern=${encodeURIComponent(pattern)}` : ""}`),
  getCdsMetadata: (name: string) =>
    requestJson<{ metadata: CDSViewMetadata; suitability?: SourceSuitabilityReport }>(
      `/api/cds/${encodeURIComponent(name)}/metadata`
    ),
  parseProvidedDdl: (cdsName: string, ddlSource: string) =>
    requestJson<{ metadata: CDSViewMetadata; suitability?: SourceSuitabilityReport }>(
      "/api/cds/parse-ddl",
      {
        method: "POST",
        body: JSON.stringify({ cds_name: cdsName, ddl_source: ddlSource }),
      }
    ),
  checkSuitability: (
    basicView: CDSViewMetadata,
    allowReviewedOverride: boolean,
    overrideJustification: string
  ) =>
    requestJson<SourceSuitabilityReport>("/api/cds/suitability", {
      method: "POST",
      body: JSON.stringify({
        basic_view: basicView,
        allow_reviewed_override: allowReviewedOverride,
        override_justification: overrideJustification || null,
      }),
    }),
  analyzeRequirement: (
    basicViewName: string,
    businessRequirement: string,
    basicView?: CDSViewMetadata,
    overrideJson?: StructuredRequirement
  ) =>
    requestJson<{
      requirement: StructuredRequirement;
      gap_analysis: GapAnalysisResult;
    }>("/api/requirements/analyze", {
      method: "POST",
      body: JSON.stringify({
        req: {
          basic_view_name: basicViewName,
          business_requirement: businessRequirement,
          override_json: overrideJson || null,
        },
        basic_view: basicView || null,
      }),
    }),
  buildPlan: (
    basicView: CDSViewMetadata,
    requirement: StructuredRequirement,
    cubeName?: string
  ) =>
    requestJson<{
      plan: CubeGenerationPlan;
      gap_analysis: GapAnalysisResult;
      validation_report: ValidationReport;
    }>("/api/cube/plan", {
      method: "POST",
      body: JSON.stringify({
        basic_view: basicView,
        requirement,
        cube_name: cubeName || null,
      }),
    }),
  approvePlan: (plan: CubeGenerationPlan) =>
    requestJson<CubeGenerationPlan>("/api/cube/plan/approve", {
      method: "POST",
      body: JSON.stringify({ plan, approved_by: "USER" }),
    }),
  generateCube: (
    basicView: CDSViewMetadata,
    requirement: StructuredRequirement,
    plan: CubeGenerationPlan
  ) =>
    requestJson<{
      artifact: GeneratedCubeArtifact;
      validation_report: ValidationReport;
      sap_syntax_check: { status: string; message: string };
    }>("/api/cube/generate", {
      method: "POST",
      body: JSON.stringify({ basic_view: basicView, requirement, plan }),
    }),
  runSapCheck: (cubeName: string) =>
    requestJson<SAPSyntaxCheckResult>("/api/cube/sap-check", {
      method: "POST",
      body: JSON.stringify({ cube_name: cubeName }),
    }),
  approveCreation: (payload: {
    plan_id: string;
    target_system: string;
    target_client: string;
    cube_name: string;
    package: string;
    transport_request: string;
    source_hash: string;
    ddl_code: string;
    operation: string;
  }) =>
    requestJson<ApprovalRecord>("/api/cube/creation/approve", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  activateCube: (payload: {
    approval_id: string;
    cube_name: string;
    description: string;
    package: string;
    transport_request: string;
    ddl_code: string;
  }) =>
    requestJson<CreationActivationResult>("/api/cube/activate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  startWorkflow: (payload: {
    basic_view_name: string;
    business_requirement: string;
    desired_cube_name?: string;
    offline_ddl?: string;
  }) =>
    requestJson<any>("/api/workflow/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getWorkflowStatus: (workflowId: string) =>
    requestJson<any>(`/api/workflow/${encodeURIComponent(workflowId)}`),
  pauseWorkflow: (workflowId: string) =>
    requestJson<any>(`/api/workflow/${encodeURIComponent(workflowId)}/pause`, { method: "POST" }),
  resumeWorkflow: (workflowId: string) =>
    requestJson<any>(`/api/workflow/${encodeURIComponent(workflowId)}/resume`, { method: "POST" }),
  cancelWorkflow: (workflowId: string) =>
    requestJson<any>(`/api/workflow/${encodeURIComponent(workflowId)}/cancel`, { method: "POST" }),
  previewCube: (cubeName: string) =>
    requestJson<Record<string, unknown>>(
      `/api/cube/${encodeURIComponent(cubeName)}/preview`,
      { method: "POST", body: JSON.stringify({ row_count: 50 }) }
    ),
  runFunctionalTests: (cubeName: string, plan?: CubeGenerationPlan) =>
    requestJson<{
      cube_name: string;
      sap_connected: boolean;
      cases: Array<{ test_id: string; name: string; status: string; detail: string }>;
      limitation: string;
    }>(`/api/cube/${encodeURIComponent(cubeName)}/functional-tests`, {
      method: "POST",
      body: JSON.stringify({ plan: plan || null }),
    }),
};
