import type {
  ApprovalRecord,
  CreationActivationResult,
  CubeGenerationPlan,
  GapAnalysisResult,
  GeminiConnectionResult,
  GeneratedCubeArtifact,
  SAPConnectionResult,
  SAPStatusSummary,
  SAPSyntaxCheckResult,
  SourceSuitabilityReport,
  StructuredRequirement,
  TableInputParseResult,
  ValidationReport,
  WorkflowPreflightResult,
  WorkflowSessionResponse,
} from "../types/api";

async function requestJson<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`HTTP ${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

export const apiClient = {
  getSapStatus: () => requestJson<SAPStatusSummary>("/api/sap/status"),
  reloadSapConfig: () =>
    requestJson<{ reloaded: boolean; settings: SAPStatusSummary }>("/api/sap/reload-config", { method: "POST" }),
  testSapConnection: () =>
    requestJson<SAPConnectionResult>("/api/sap/test-connection", { method: "POST" }),
  testGeminiConnection: () =>
    requestJson<GeminiConnectionResult>("/api/gemini/test", { method: "POST" }),
  preflightWorkflow: (sapRelease: string, requireLlm?: boolean, reloadConfig = true) =>
    requestJson<WorkflowPreflightResult>("/api/workflow/preflight", {
      method: "POST",
      body: JSON.stringify({ sap_release: sapRelease, require_llm: requireLlm, reload_config: reloadConfig }),
    }),
  parseTables: (raw: string) =>
    requestJson<TableInputParseResult>("/api/tables/parse", {
      method: "POST",
      body: JSON.stringify({ raw }),
    }),
  uploadTablesFile: (filename: string, contentBase64: string) =>
    requestJson<TableInputParseResult>("/api/tables/upload", {
      method: "POST",
      body: JSON.stringify({ filename, content_base64: contentBase64 }),
    }),
  startWorkflow: (payload: {
    sap_release: string;
    business_requirement: string;
    available_tables?: string[];
    available_tables_raw?: string;
    basic_view_name?: string;
    desired_cube_name?: string;
    execution_mode?: string;
    require_llm?: boolean;
  }) =>
    requestJson<WorkflowSessionResponse>("/api/workflow/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getWorkflow: (workflowId: string) =>
    requestJson<WorkflowSessionResponse>(`/api/workflow/${encodeURIComponent(workflowId)}`),
  listWorkflowHistory: () =>
    requestJson<{ sessions: Array<Record<string, unknown>> }>("/api/workflow/history/list"),
  editPlan: (workflowId: string, edits: Record<string, unknown>) =>
    requestJson<WorkflowSessionResponse>(`/api/workflow/${encodeURIComponent(workflowId)}/plan/edit`, {
      method: "POST",
      body: JSON.stringify(edits),
    }),
  approvePlan: (workflowId: string, approvedBy = "ARCHITECT") =>
    requestJson<WorkflowSessionResponse>(`/api/workflow/${encodeURIComponent(workflowId)}/plan/approve`, {
      method: "POST",
      body: JSON.stringify({ approved_by: approvedBy }),
    }),
  rejectPlan: (workflowId: string) =>
    requestJson<WorkflowSessionResponse>(`/api/workflow/${encodeURIComponent(workflowId)}/plan/reject`, {
      method: "POST",
    }),
  approveAndDeploy: (workflowId: string, packageName: string, transportRequest: string, approvedBy = "ARCHITECT") =>
    requestJson<WorkflowSessionResponse>(`/api/workflow/${encodeURIComponent(workflowId)}/deploy/approve`, {
      method: "POST",
      body: JSON.stringify({ package: packageName, transport_request: transportRequest, approved_by: approvedBy }),
    }),
  retryWorkflow: (workflowId: string, stageId?: string) =>
    requestJson<WorkflowSessionResponse>(`/api/workflow/${encodeURIComponent(workflowId)}/retry`, {
      method: "POST",
      body: JSON.stringify(stageId ? { stage_id: stageId } : {}),
    }),
  resumeWorkflow: (workflowId: string, reloadConfig = true) =>
    requestJson<WorkflowSessionResponse>(`/api/workflow/${encodeURIComponent(workflowId)}/resume`, {
      method: "POST",
      body: JSON.stringify({ reload_config: reloadConfig }),
    }),
  pauseWorkflow: (workflowId: string) =>
    requestJson<WorkflowSessionResponse>(`/api/workflow/${encodeURIComponent(workflowId)}/pause`, {
      method: "POST",
    }),
  cancelWorkflow: (workflowId: string) =>
    requestJson<WorkflowSessionResponse>(`/api/workflow/${encodeURIComponent(workflowId)}/cancel`, {
      method: "POST",
    }),
  downloadWorkflowBundle: (workflowId: string) =>
    requestJson<Record<string, unknown>>(`/api/workflow/${encodeURIComponent(workflowId)}/download`),
  findCandidates: (query = "I_*", limit = 15) =>
    requestJson<{ candidates: Array<Record<string, unknown>> }>(
      `/api/cds/candidates?query=${encodeURIComponent(query)}&limit=${limit}`
    ),
  getCdsMetadata: (name: string, forceRefresh = false) =>
    requestJson<{
      metadata: Record<string, unknown>;
      symbol_table: Record<string, unknown>;
      suitability: SourceSuitabilityReport;
    }>(`/api/cds/${encodeURIComponent(name)}/metadata?force_refresh=${forceRefresh}`),
  parseDdl: (cdsName: string, ddlSource: string) =>
    requestJson<{
      metadata: Record<string, unknown>;
      symbol_table: Record<string, unknown>;
      suitability: SourceSuitabilityReport;
    }>("/api/cds/parse-ddl", {
      method: "POST",
      body: JSON.stringify({ cds_name: cdsName, ddl_source: ddlSource }),
    }),
  checkSuitability: (basicView: Record<string, unknown>, allowOverride: boolean, justification: string) =>
    requestJson<SourceSuitabilityReport>("/api/cds/suitability", {
      method: "POST",
      body: JSON.stringify({
        basic_view: basicView,
        allow_reviewed_override: allowOverride,
        override_justification: justification,
      }),
    }),
  analyzeRequirement: (payload: {
    basic_view_name: string;
    business_requirement: string;
    basic_view?: Record<string, unknown>;
    override_json?: Record<string, unknown>;
  }) =>
    requestJson<{
      basic_view: Record<string, unknown>;
      symbol_table: Record<string, unknown>;
      requirement: StructuredRequirement;
      gap_analysis: GapAnalysisResult;
    }>("/api/requirements/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  buildPlan: (basicView: Record<string, unknown>, requirement: StructuredRequirement, cubeName?: string) =>
    requestJson<{
      plan: CubeGenerationPlan;
      gap_analysis: GapAnalysisResult;
      validation_report: ValidationReport;
    }>("/api/cube/plan", {
      method: "POST",
      body: JSON.stringify({ basic_view: basicView, requirement, cube_name: cubeName }),
    }),
  approveCubePlan: (plan: CubeGenerationPlan) =>
    requestJson<CubeGenerationPlan>("/api/cube/plan/approve", {
      method: "POST",
      body: JSON.stringify({ plan, approved_by: "ARCHITECT" }),
    }),
  generateCube: (basicView: Record<string, unknown>, requirement: StructuredRequirement, plan: CubeGenerationPlan) =>
    requestJson<{
      artifact: GeneratedCubeArtifact;
      validation_report: ValidationReport;
      sap_syntax_check: SAPSyntaxCheckResult;
    }>("/api/cube/generate", {
      method: "POST",
      body: JSON.stringify({ basic_view: basicView, requirement, plan }),
    }),
  runSapCheck: (cubeName: string) =>
    requestJson<SAPSyntaxCheckResult>("/api/cube/sap-check", {
      method: "POST",
      body: JSON.stringify({ cube_name: cubeName }),
    }),
  createApproval: (payload: {
    plan_id: string;
    target_system: string;
    target_client: string;
    cube_name: string;
    package: string;
    transport_request: string;
    source_hash: string;
    ddl_code: string;
    operation: "CREATE_AND_ACTIVATE" | "CREATE";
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
  previewCube: (cubeName: string, rowCount = 50) =>
    requestJson<Record<string, unknown>>(`/api/cube/${encodeURIComponent(cubeName)}/preview`, {
      method: "POST",
      body: JSON.stringify({ row_count: rowCount }),
    }),
  runFunctionalTests: (cubeName: string, plan: CubeGenerationPlan) =>
    requestJson<Record<string, unknown>>(`/api/cube/${encodeURIComponent(cubeName)}/functional-tests`, {
      method: "POST",
      body: JSON.stringify({ plan }),
    }),
  getKnowledgeExplorer: (release: string, layer?: string, objectType?: string) => {
    const qs = new URLSearchParams({ release });
    if (layer && layer !== "ALL") qs.set("layer", layer);
    if (objectType && objectType !== "ALL") qs.set("object_type", objectType);
    return requestJson<import("../types/api").KnowledgeExplorerResponse>(`/api/knowledge/explorer?${qs.toString()}`);
  },
  getKnowledgeCoverage: (release?: string) =>
    requestJson<Record<string, any>>(`/api/knowledge/coverage${release ? `?release=${encodeURIComponent(release)}` : ""}`),
  getContextInspector: (workflowId: string) =>
    requestJson<import("../types/api").ContextInspectorResponse>(`/api/workflow/${encodeURIComponent(workflowId)}/context-inspector`),
  listOfflineLabFixtures: () =>
    requestJson<{ OFFLINE_TEST_ONLY: boolean; DEPLOYMENT_ALLOWED: boolean; fixtures: import("../types/api").OfflineLabFixture[] }>("/api/offline-lab/fixtures"),
  runOfflineLab: (payload: { fixture_id: string; sap_release: string; template_id?: string; mode: string }) =>
    requestJson<Record<string, any>>("/api/offline-lab/run", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  runOfflineLabMutations: (sap_release: string) =>
    requestJson<Record<string, any>>("/api/offline-lab/mutate", {
      method: "POST",
      body: JSON.stringify({ sap_release }),
    }),
  runOfflineLabMath: () =>
    requestJson<Record<string, any>>("/api/offline-lab/formula-math-test", {
      method: "POST",
    }),
};
