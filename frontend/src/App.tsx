import React, { useEffect, useState } from "react";
import { apiClient } from "./api/client";
import { GeneratedArtifactsViewer } from "./components/GeneratedArtifactsViewer";
import { GenerationContextInspector } from "./components/GenerationContextInspector";
import { KnowledgeExplorer } from "./components/KnowledgeExplorer";
import { OfflineTestLab } from "./components/OfflineTestLab";
import { PlanReviewScreen } from "./components/PlanReviewScreen";
import { StatusBadge } from "./components/StatusBadge";
import { TableListInput } from "./components/TableListInput";
import type {
  BatchTableExtractionResult,
  GeminiConnectionResult,
  MultiLayerArchitecturePlan,
  RelationshipGraphResult,
  ReleaseContext,
  SAPConnectionResult,
  SAPStatusSummary,
  TableSelectionResult,
  WorkflowPreflightResult,
  WorkflowSessionResponse,
} from "./types/api";

const WORKFLOW_STORAGE_KEY = "intelligent_cds_agent_workflow_id";

const SCREENS = [
  { id: 1, label: "1. Input & Tables", stage: "input_received" },
  { id: 2, label: "2. SAP & Release", stage: "release_verification" },
  { id: 3, label: "3. LLM Requirement", stage: "requirement_analysis" },
  { id: 4, label: "4. Table Metadata", stage: "table_metadata_extraction" },
  { id: 5, label: "5. Table Selection", stage: "table_selection" },
  { id: 6, label: "6. Field Mapping", stage: "field_mapping" },
  { id: 7, label: "7. Relationships", stage: "relationship_discovery" },
  { id: 8, label: "8. KPI & Params", stage: "parameter_planning" },
  { id: 9, label: "9. Architecture", stage: "architecture_planning" },
  { id: 10, label: "10. Plan Approval", stage: "waiting_for_requirement_approval" },
  { id: 11, label: "11. Knowledge & Templates", stage: "template_selection" },
  { id: 12, label: "12. Code Gen Progress", stage: "llm_generation" },
  { id: 13, label: "13. Generated Code", stage: "final_code_review" },
  { id: 14, label: "14. Validations", stage: "cross_layer_validation" },
  { id: 15, label: "15. Deploy Approval", stage: "waiting_for_deployment_approval" },
  { id: 16, label: "16. SAP Activation", stage: "sap_activation" },
  { id: 17, label: "17. Structural & Math Checks", stage: "functional_validation" },
  { id: 18, label: "18. Final Output & Summary", stage: "completed" },
];

export default function App() {
  const [mainView, setMainView] = useState<"workflow" | "explorer" | "inspector" | "lab">("workflow");
  const [sapStatus, setSapStatus] = useState<SAPStatusSummary | null>(null);
  const [sapConnTest, setSapConnTest] = useState<SAPConnectionResult | null>(null);
  const [geminiConnTest, setGeminiConnTest] = useState<GeminiConnectionResult | null>(null);
  const [preflight, setPreflight] = useState<WorkflowPreflightResult | null>(null);
  const [testingConn, setTestingConn] = useState(false);
  const [sapRelease, setSapRelease] = useState<"2023" | "2025">("2023");
  const [requireLlm, setRequireLlm] = useState(true);
  const [businessRequirement, setBusinessRequirement] = useState("");
  const [availableTables, setAvailableTables] = useState<string[]>([]);
  const [optionalBasicView, setOptionalBasicView] = useState("");
  const [activeScreen, setActiveScreen] = useState<number>(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [workflow, setWorkflow] = useState<WorkflowSessionResponse | null>(null);
  const [deployPackage, setDeployPackage] = useState("");
  const [deployTransport, setDeployTransport] = useState("");

  const refreshPreflight = async (rel: "2023" | "2025" = sapRelease, reqLlm: boolean = requireLlm) => {
    try {
      const pf = await apiClient.preflightWorkflow(rel, reqLlm, true);
      setPreflight(pf);
      setSapStatus(pf.settings_summary);
      setSapConnTest(pf.sap_connection);
      if (pf.settings_summary.sap_package) setDeployPackage(pf.settings_summary.sap_package);
      if (pf.settings_summary.sap_transport_request) setDeployTransport(pf.settings_summary.sap_transport_request);
    } catch {
      // keep existing status
    }
  };

  useEffect(() => {
    apiClient.getSapStatus().then((data) => {
      setSapStatus(data);
      if (data.sap_package) setDeployPackage(data.sap_package);
      if (data.sap_transport_request) setDeployTransport(data.sap_transport_request);
    }).catch(() => {});
    refreshPreflight("2023", true).catch(() => {});

    const savedId = localStorage.getItem(WORKFLOW_STORAGE_KEY);
    if (savedId) {
      apiClient.getWorkflow(savedId).then((data) => {
        setWorkflow(data);
        setSapRelease(data.sap_release || "2023");
        setBusinessRequirement(data.business_requirement || "");
        setAvailableTables(data.available_tables || []);
        if (typeof data.require_llm === "boolean") setRequireLlm(data.require_llm);
        if (data.current_stage === "sap_connection") {
          setActiveScreen(2);
        } else {
          const match = SCREENS.find((s) => s.stage === data.current_stage);
          if (match) setActiveScreen(match.id);
        }
      }).catch(() => localStorage.removeItem(WORKFLOW_STORAGE_KEY));
    }
  }, []);

  const handleTestConnections = async () => {
    setTestingConn(true);
    setError(null);
    try {
      const reloaded = await apiClient.reloadSapConfig();
      setSapStatus(reloaded.settings);
      const [sapRes, gemRes, pfRes] = await Promise.all([
        apiClient.testSapConnection(),
        apiClient.testGeminiConnection(),
        apiClient.preflightWorkflow(sapRelease, requireLlm, false),
      ]);
      setSapConnTest(sapRes);
      setGeminiConnTest(gemRes);
      setPreflight(pfRes);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setTestingConn(false);
    }
  };

  const handleWorkflowAction = async (action: "pause" | "resume" | "cancel") => {
    if (!workflow?.workflow_id || busy) return;
    setBusy(true);
    setError(null);
    try {
      const resp = await fetch(`/api/workflow/${workflow.workflow_id}/${action}`, {
        method: "POST",
      });
      if (!resp.ok) {
        throw new Error(`Workflow ${action} failed (${resp.status}): ${await resp.text()}`);
      }
      const data: WorkflowSessionResponse = await resp.json();
      syncWorkflow(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const syncWorkflow = (data: WorkflowSessionResponse) => {
    setWorkflow(data);
    localStorage.setItem(WORKFLOW_STORAGE_KEY, data.workflow_id);
    if (data.overall_status === "WAITING_FOR_REQUIREMENT_APPROVAL") {
      setActiveScreen(10);
    } else if (data.overall_status === "WAITING_FOR_DEPLOYMENT_APPROVAL") {
      setActiveScreen(13);
    } else if (data.overall_status === "VERIFICATION_PENDING" || data.overall_status === "COMPLETED") {
      setActiveScreen(18);
    } else if (data.current_stage === "sap_connection") {
      setActiveScreen(2);
    } else {
      const m = SCREENS.find((s) => s.stage === data.current_stage);
      if (m) setActiveScreen(m.id);
    }
  };

  const handleStart = async () => {
    if (!businessRequirement.trim()) {
      setError("Enter a business requirement.");
      return;
    }
    if (availableTables.length === 0 && !optionalBasicView.trim()) {
      setError("Provide at least one available SAP table name (or an optional Basic CDS View).");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const pf = await apiClient.preflightWorkflow(sapRelease, requireLlm, true);
      setPreflight(pf);
      setSapStatus(pf.settings_summary);
      setSapConnTest(pf.sap_connection);

      const data = await apiClient.startWorkflow({
        sap_release: sapRelease,
        business_requirement: businessRequirement.trim(),
        available_tables: availableTables,
        basic_view_name: optionalBasicView.trim(),
        execution_mode: "LIVE",
        require_llm: requireLlm,
      });
      syncWorkflow(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleResumeBlocked = async () => {
    if (!workflow) return;
    setBusy(true);
    setError(null);
    try {
      const data = await apiClient.resumeWorkflow(workflow.workflow_id, true);
      syncWorkflow(data);
      await refreshPreflight(data.sap_release || sapRelease, typeof data.require_llm === "boolean" ? data.require_llm : requireLlm);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleEditPlan = async (edits: Record<string, unknown>) => {
    if (!workflow) return;
    setBusy(true);
    setError(null);
    try {
      const data = await apiClient.editPlan(workflow.workflow_id, edits);
      syncWorkflow(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleApprovePlan = async () => {
    if (!workflow) return;
    setBusy(true);
    setError(null);
    try {
      const data = await apiClient.approvePlan(workflow.workflow_id, "ARCHITECT");
      syncWorkflow(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleRejectPlan = async () => {
    if (!workflow) return;
    setBusy(true);
    try {
      const data = await apiClient.rejectPlan(workflow.workflow_id);
      syncWorkflow(data);
    } finally {
      setBusy(false);
    }
  };

  const handleDeployApprove = async () => {
    if (!workflow) return;
    setBusy(true);
    setError(null);
    try {
      const data = await apiClient.approveAndDeploy(workflow.workflow_id, deployPackage, deployTransport, "ARCHITECT");
      syncWorkflow(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleRetry = async (stageId?: string) => {
    if (!workflow) return;
    setBusy(true);
    setError(null);
    try {
      const data = await apiClient.retryWorkflow(workflow.workflow_id, stageId);
      syncWorkflow(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleDownloadBundle = async () => {
    if (!workflow) return;
    const bundle = await apiClient.downloadWorkflowBundle(workflow.workflow_id);
    const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${workflow.workflow_id}_cds_package.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const ctx = workflow?.context || {};
  const releaseCtx = ctx.release_context as ReleaseContext | undefined;
  const reqData = (ctx.requirement || {}) as Record<string, any>;
  const tableBatch = ctx.table_metadata as BatchTableExtractionResult | undefined;
  const tableSel = ctx.table_selection as TableSelectionResult | undefined;
  const gapData = ctx.gap as Record<string, any> | undefined;
  const relGraph = ctx.relationships as RelationshipGraphResult | undefined;
  const archPlan = ctx.arch_plan as MultiLayerArchitecturePlan | undefined;
  const artifacts = (ctx.generated_artifacts || []) as any[];
  const finalSummary = (ctx.final_output_summary || {}) as Record<string, any>;
  const depJournal = ctx.deployment_journal as Record<string, any> | undefined;
  const funcTests = ctx.functional_tests as Record<string, any> | undefined;

  const failedStages = Object.values(workflow?.stages || {}).filter(
    (s) => s.status === "BLOCKED" || s.status === "FAILED"
  );

  return (
    <div className="app-shell">
      <div className="topbar">
        <div>
          <h1 style={{ margin: 0, fontSize: 20 }}>
            SAP S/4HANA Intelligent Analytical CDS Generation Agent
          </h1>
          <div style={{ fontSize: 13, color: "#cbd5e1", marginTop: 4 }}>
            Target: <strong>{sapStatus?.sap_system_id || "S3D"}</strong> | Client{" "}
            <strong>{sapStatus?.sap_client || "UNSET"}</strong> | Release Target{" "}
            <strong>S/4HANA {workflow?.sap_release || sapRelease}</strong> | Mode:{" "}
            <strong>{sapStatus?.sap_live_read_only === false ? "WRITE ENABLED" : "READ-ONLY SAFE"}</strong>
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          {workflow && <StatusBadge status={workflow.overall_status} />}
          {workflow && (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                localStorage.removeItem(WORKFLOW_STORAGE_KEY);
                setWorkflow(null);
                setActiveScreen(1);
              }}
            >
              New Workflow
            </button>
          )}
        </div>
      </div>

      {/* Primary Workspace Switcher */}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "12px 0" }}>
        {[
          { id: "workflow" as const, label: "Workflow Agent" },
          { id: "explorer" as const, label: "Knowledge & Template Explorer" },
          { id: "inspector" as const, label: "Generation Context Inspector" },
          { id: "lab" as const, label: "Offline Test Lab" },
        ].map((nav) => (
          <button
            key={nav.id}
            type="button"
            className={mainView === nav.id ? "btn-primary" : "btn-secondary"}
            onClick={() => setMainView(nav.id)}
          >
            {nav.label}
          </button>
        ))}
      </div>

      {mainView === "explorer" && <KnowledgeExplorer />}
      {mainView === "inspector" && <GenerationContextInspector activeWorkflowId={workflow?.workflow_id} />}
      {mainView === "lab" && <OfflineTestLab />}

      {mainView === "workflow" && (
        <>
      {/* 19-Screen Workflow Stepper */}
      <div className="stepper">
        {SCREENS.map((scr) => {
          const st = workflow?.stages?.[scr.stage];
          const isCurrent = workflow?.current_stage === scr.stage;
          return (
            <button
              key={scr.id}
              type="button"
              className={`step-pill ${activeScreen === scr.id ? "active" : ""}`}
              onClick={() => setActiveScreen(scr.id)}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 4 }}>
                <span>{scr.label}</span>
                {isCurrent && <span style={{ fontSize: 10, color: "#1d4ed8" }}>●</span>}
              </div>
              {st && (
                <div style={{ marginTop: 4 }}>
                  <StatusBadge status={st.status} />
                </div>
              )}
            </button>
          );
        })}
      </div>

      {/* Connection & Preflight Status Card */}
      <div className="card" style={{ marginBottom: 14, padding: "12px 16px" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
          <div style={{ display: "flex", gap: 14, flexWrap: "wrap", alignItems: "center", fontSize: 13 }}>
            <span><strong>SAP System:</strong> {sapStatus?.sap_system_id || "S3D"}</span>
            <span><strong>Client:</strong> {sapStatus?.sap_client || "UNSET"}</span>
            <span><strong>Selected Release:</strong> S/4HANA {sapRelease}</span>
            <span>
              <strong>Detected Release:</strong>{" "}
              {preflight?.release_context?.detected_release || sapConnTest?.sap_release || releaseCtx?.detected_release || "NOT_DETECTED"}
            </span>
            <span>
              <strong>SAP Status:</strong>{" "}
              <StatusBadge status={sapConnTest?.connected ? "PASS" : (sapConnTest?.status || (sapStatus?.missing_connection_fields?.length ? "BLOCKED" : "NOT_RUN"))} />
            </span>
            <span>
              <strong>Gemini Status:</strong>{" "}
              <StatusBadge status={geminiConnTest?.connected ? "PASS" : (sapStatus?.gemini_status === "READY" ? "READY" : (sapStatus?.gemini_status || "NOT_RUN"))} />{" "}
              ({sapStatus?.gemini_model || "gemini-2.5-flash"})
            </span>
            <span>
              <strong>LLM Mode:</strong>{" "}
              {requireLlm ? "LIVE GEMINI REQUIRED" : "DETERMINISTIC FALLBACK ALLOWED"}
            </span>
            <span>
              <strong>Safety:</strong> {sapStatus?.sap_live_read_only === false ? "WRITE ENABLED" : "READ-ONLY SAFE"}
            </span>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn-secondary" disabled={testingConn || busy} onClick={handleTestConnections}>
              {testingConn ? "Testing SAP & Gemini..." : "Test Connection"}
            </button>
            {workflow && (workflow.overall_status === "BLOCKED" || failedStages.length > 0) && (
              <button type="button" className="btn-primary" disabled={busy || testingConn} onClick={handleResumeBlocked}>
                Reload .env &amp; Resume Workflow
              </button>
            )}
          </div>
        </div>

        {((sapStatus?.missing_sap_fields && sapStatus.missing_sap_fields.length > 0) ||
          (sapStatus?.missing_gemini_fields && sapStatus.missing_gemini_fields.length > 0) ||
          (sapConnTest && !sapConnTest.connected) ||
          (geminiConnTest && !geminiConnTest.connected)) && (
          <div style={{ marginTop: 10, padding: "8px 10px", background: "#fffbeb", border: "1px solid #f59e0b", borderRadius: 6, fontSize: 12 }}>
            {sapStatus?.missing_sap_fields && sapStatus.missing_sap_fields.length > 0 && (
              <div><strong>Missing SAP Config:</strong> {sapStatus.missing_sap_fields.join(", ")}</div>
            )}
            {sapStatus?.missing_gemini_fields && sapStatus.missing_gemini_fields.length > 0 && (
              <div><strong>Missing Gemini Config:</strong> {sapStatus.missing_gemini_fields.join(", ")}</div>
            )}
            {sapConnTest && !sapConnTest.connected && (
              <div><strong>SAP S3D:</strong> {sapConnTest.message}</div>
            )}
            {geminiConnTest && !geminiConnTest.connected && (
              <div><strong>Gemini:</strong> {geminiConnTest.message}</div>
            )}
            {sapStatus?.env_file_status && (
              <div>
                <strong>.env File:</strong>{" "}
                {sapStatus.env_file_status.env_file_exists
                  ? `Loaded from ${sapStatus.env_file_status.active_env_path || sapStatus.env_file_status.project_env_path}`
                  : `NOT FOUND (expected at ${sapStatus.env_file_status.project_env_path})`}
              </div>
            )}
            {sapStatus?.configuration_instructions && sapStatus.configuration_instructions.length > 0 && (
              <ul style={{ margin: "6px 0 0 18px", padding: 0 }}>
                {sapStatus.configuration_instructions.map((ins, i) => (
                  <li key={i}>{ins}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>

      {error && <div className="alert-error" style={{ marginBottom: 14 }}>{error}</div>}

      {failedStages.map((fs) => (
        <div key={fs.stage_id} className="alert-error" style={{ marginBottom: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
            <strong>{fs.stage_label} ({fs.status})</strong>
            <div style={{ display: "flex", gap: 8 }}>
              <button type="button" className="btn-primary" disabled={busy} onClick={handleResumeBlocked}>
                Reload .env &amp; Resume
              </button>
              <button type="button" className="btn-secondary" disabled={busy} onClick={() => handleRetry(fs.stage_id)}>
                Retry Stage
              </button>
            </div>
          </div>
          <div>{(fs.blocking_errors || []).join(" | ")}</div>
        </div>
      ))}

      {/* SCREEN 1: SAP Version, Business Requirement & Available SAP Tables */}
      {activeScreen === 1 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>1. SAP Release, Business Requirement &amp; Available SAP Tables</h2>
          <div className="grid-2">
            <div>
              <label>SAP S/4HANA Version</label>
              <select
                value={sapRelease}
                onChange={(e) => setSapRelease(e.target.value as "2023" | "2025")}
              >
                <option value="2023">SAP S/4HANA 2023 (SAP_BASIS 758)</option>
                <option value="2025">SAP S/4HANA 2025 (SAP_BASIS 816)</option>
              </select>
            </div>
            <div>
              <label>Optional Existing Basic CDS View (Advanced / Backward Compatibility)</label>
              <input
                value={optionalBasicView}
                onChange={(e) => setOptionalBasicView(e.target.value.toUpperCase())}
                placeholder="Leave blank to generate from SAP tables"
              />
            </div>
          </div>

          <div style={{ marginTop: 12 }}>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 8, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={requireLlm}
                onChange={(e) => setRequireLlm(e.target.checked)}
                style={{ width: "auto" }}
              />
              <span>Require Live Gemini LLM for requirement analysis &amp; CDS code generation (block silent deterministic fallback)</span>
            </label>
          </div>

          <div style={{ marginTop: 14 }}>
            <label>Natural-Language Business Requirement</label>
            <textarea
              value={businessRequirement}
              onChange={(e) => setBusinessRequirement(e.target.value)}
              style={{ minHeight: 130 }}
              placeholder="Describe business objectives, KPIs, calculations (YoY, margins, aging, distinct counts), dimensions, currency conversion, filters, parameters, and authorization needs..."
            />
          </div>

          <div style={{ marginTop: 14 }}>
            <TableListInput tables={availableTables} onChange={setAvailableTables} />
          </div>

          <div style={{ marginTop: 16, display: "flex", gap: 10 }}>
            <button type="button" className="btn-primary" disabled={busy} onClick={handleStart}>
              {busy ? "Analyzing & Planning..." : "Start Requirement Analysis"}
            </button>
          </div>
        </div>
      )}

      {/* SCREEN 2: SAP Connection & Release Verification */}
      {activeScreen === 2 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>2. SAP S3D Connection &amp; Release Compatibility</h2>
          {ctx.sap_connection && (
            <div style={{ marginBottom: 14, padding: 10, borderRadius: 6, background: ctx.sap_connection.connected ? "#ecfdf3" : "#fef2f2", border: `1px solid ${ctx.sap_connection.connected ? "#10b981" : "#ef4444"}` }}>
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
                <StatusBadge status={ctx.sap_connection.connected ? "PASS" : (ctx.sap_connection.status || "BLOCKED")} />
                <span><strong>System:</strong> {ctx.sap_connection.system_id || "S3D"}</span>
                <span><strong>Client:</strong> {ctx.sap_connection.client || "UNSET"}</span>
                <span><strong>Message:</strong> {ctx.sap_connection.message}</span>
              </div>
              {Array.isArray(ctx.sap_connection.missing_variables) && ctx.sap_connection.missing_variables.length > 0 && (
                <div style={{ marginTop: 6 }}>
                  <strong>Missing Variables:</strong> {ctx.sap_connection.missing_variables.join(", ")}
                </div>
              )}
              {workflow?.overall_status === "BLOCKED" && (
                <div style={{ marginTop: 10 }}>
                  <button type="button" className="btn-primary" disabled={busy} onClick={handleResumeBlocked}>
                    Reload .env &amp; Resume From SAP Connection
                  </button>
                </div>
              )}
            </div>
          )}
          {releaseCtx ? (
            <div>
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 12 }}>
                <StatusBadge status={releaseCtx.compatibility_status} />
                <span><strong>Selected:</strong> S/4HANA {releaseCtx.selected_release}</span>
                <span><strong>Detected:</strong> {releaseCtx.detected_release}</span>
                <span><strong>SAP_BASIS:</strong> {releaseCtx.sap_basis || "—"}</span>
                <span><strong>S4CORE:</strong> {releaseCtx.s4core || "—"}</span>
                <span><strong>Live Deployment Allowed:</strong> {String(releaseCtx.live_deployment_allowed)}</span>
              </div>
              {releaseCtx.mismatch_reason && <div className="alert-info">{releaseCtx.mismatch_reason}</div>}
              <ul>{releaseCtx.evidence.map((ev, i) => <li key={i}>{ev}</li>)}</ul>
            </div>
          ) : <p>Verify SAP S3D connection in `.env` and resume workflow to populate release details.</p>}
        </div>
      )}

      {/* SCREEN 3: LLM Business Requirement Analysis */}
      {activeScreen === 3 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>3. LLM Business Requirement Analysis</h2>
          <div style={{ marginBottom: 12, display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <StatusBadge status={String(reqData.analysis_engine || "").startsWith("GEMINI:") ? "PASS" : "WARNING"} />
            <strong>Engine:</strong> <span>{String(reqData.analysis_engine || "—")}</span>
            <span>
              <strong>Mode Used:</strong>{" "}
              {String(reqData.analysis_engine || "").startsWith("GEMINI:")
                ? "Actual Gemini LLM"
                : "Deterministic Fallback (Not Live Gemini)"}
            </span>
            {reqData.fallback_reason && <span style={{ color: "#b54708" }}>({reqData.fallback_reason})</span>}
          </div>
          <div className="grid-2">
            <div>
              <strong>Domain:</strong> {String(reqData.business_domain || "—")}<br />
              <strong>Dimensions:</strong> {(reqData.dimensions || []).join(", ") || "—"}<br />
              <strong>Measures:</strong> {(reqData.measures || []).join(", ") || "—"}<br />
              <strong>Calculated Measures:</strong> {(reqData.calculated_measures || []).join(", ") || "—"}
            </div>
            <div>
              <strong>KPIs:</strong> {(reqData.kpis || []).join(", ") || "—"}<br />
              <strong>Currency Conversion:</strong> {String(Boolean(reqData.currency_conversion_required))}<br />
              <strong>Assumptions:</strong> {(reqData.business_assumptions || []).join(" | ") || "None"}
            </div>
          </div>
        </div>
      )}

      {/* SCREEN 4: Table Metadata Extraction Progress */}
      {activeScreen === 4 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>4. Batch SAP Table Metadata Extraction</h2>
          {tableBatch ? (
            <>
              <div style={{ display: "flex", gap: 14, flexWrap: "wrap", marginBottom: 12 }}>
                <span><strong>Submitted:</strong> {tableBatch.submitted_count}</span>
                <span><strong>Verified:</strong> {tableBatch.verified_count}</span>
                <span><strong>Incomplete:</strong> {tableBatch.incomplete_count}</span>
                <span><strong>Not Found:</strong> {tableBatch.not_found_count}</span>
                <span><strong>Failed:</strong> {tableBatch.failed_count}</span>
              </div>
              <table>
                <thead>
                  <tr><th>Table</th><th>Status</th><th>Keys</th><th>Fields</th><th>Reusable CDS</th><th>Details</th></tr>
                </thead>
                <tbody>
                  {tableBatch.tables.map((t) => (
                    <tr key={t.table_name}>
                      <td><strong>{t.table_name}</strong></td>
                      <td><StatusBadge status={t.retrieval_status} /></td>
                      <td>{t.primary_keys.join(", ") || "—"}</td>
                      <td>{t.fields.length}</td>
                      <td>{t.existing_reusable_cds_views.join(", ") || "—"}</td>
                      <td>{t.error_message || t.description}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : <p>No table extraction executed yet.</p>}
        </div>
      )}

      {/* SCREEN 5: Selected & Rejected Tables */}
      {activeScreen === 5 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>5. Intelligent Table Selection</h2>
          {tableSel ? (
            <table>
              <thead>
                <tr><th>Table</th><th>Classification</th><th>Decision</th><th>Fields</th><th>Reason</th></tr>
              </thead>
              <tbody>
                {tableSel.items.map((item) => (
                  <tr key={item.table_name}>
                    <td><strong>{item.table_name}</strong></td>
                    <td>{item.classification}</td>
                    <td><StatusBadge status={item.decision} /></td>
                    <td>{item.required_business_fields_available.join(", ") || "—"}</td>
                    <td>{item.selection_reason || item.rejection_reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p>Table selection not executed yet.</p>}
        </div>
      )}

      {/* SCREEN 6: Field Mapping & Coverage */}
      {activeScreen === 6 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>6. Multi-Table Field Mapping & Coverage</h2>
          {gapData ? (
            <>
              <div style={{ display: "flex", gap: 16, flexWrap: "wrap", marginBottom: 12 }}>
                <span><strong>Field Coverage:</strong> {Math.round((gapData.field_coverage || 0) * 100)}%</span>
                <span><strong>KPI Coverage:</strong> {Math.round((gapData.kpi_coverage || 0) * 100)}%</span>
                <span><strong>Dimension Coverage:</strong> {Math.round((gapData.dimension_coverage || 0) * 100)}%</span>
                <span><strong>Unresolved:</strong> {gapData.unresolved_fields_count || 0}</span>
              </div>
              <table>
                <thead>
                  <tr><th>Business Concept</th><th>Role</th><th>Source Table</th><th>SAP Field</th><th>Type</th><th>Status</th></tr>
                </thead>
                <tbody>
                  {(gapData.mappings || []).map((m: any, i: number) => (
                    <tr key={i}>
                      <td>{m.required_business_field}</td>
                      <td>{m.role}</td>
                      <td>{m.source_table || m.source_cds || "—"}</td>
                      <td>{m.actual_source_field || "—"}</td>
                      <td>{m.data_type}</td>
                      <td><StatusBadge status={m.verification_status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : <p>Field mapping not executed yet.</p>}
        </div>
      )}

      {/* SCREEN 7: Relationship Diagram & Join Conditions */}
      {activeScreen === 7 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>7. Relationship Discovery & Join Graph</h2>
          {relGraph ? (
            <>
              <table>
                <thead>
                  <tr><th>Source</th><th>Target</th><th>Cardinality</th><th>Join Type</th><th>Conditions</th><th>Grain Impact</th></tr>
                </thead>
                <tbody>
                  {relGraph.edges.map((e, i) => (
                    <tr key={i}>
                      <td>{e.source_table}</td>
                      <td>{e.target_table}</td>
                      <td>{e.proposed_cardinality}</td>
                      <td>{e.join_type}</td>
                      <td><code>{e.join_conditions.join(" AND ")}</code></td>
                      <td>{e.grain_impact}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {relGraph.risks.length > 0 && (
                <div style={{ marginTop: 12 }}>
                  <strong>Risks:</strong>
                  <ul>{relGraph.risks.map((r, i) => <li key={i}>[{r.severity}] {r.description}</li>)}</ul>
                </div>
              )}
            </>
          ) : <p>Relationship discovery not executed yet.</p>}
        </div>
      )}

      {/* SCREEN 8: KPI & Parameter Planning */}
      {activeScreen === 8 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>8. KPI & Parameter Planning</h2>
          <h4>KPI Definitions</h4>
          <pre style={{ background: "#f8fafc", padding: 10, borderRadius: 8, overflowX: "auto", fontSize: 12 }}>
            {JSON.stringify(reqData.kpi_definitions || [], null, 2)}
          </pre>
          <h4>Planned Parameters</h4>
          <pre style={{ background: "#f8fafc", padding: 10, borderRadius: 8, overflowX: "auto", fontSize: 12 }}>
            {JSON.stringify(ctx.planned_parameters || [], null, 2)}
          </pre>
        </div>
      )}

      {/* SCREEN 9: CDS Architecture */}
      {activeScreen === 9 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>9. Multi-Layer CDS Architecture & Topological Order</h2>
          {archPlan ? (
            <>
              <div style={{ marginBottom: 10 }}><strong>Topological Build Order:</strong> {archPlan.topological_order.join(" → ")}</div>
              <table>
                <thead><tr><th>Object</th><th>Layer</th><th>Type</th><th>Sources</th><th>Templates</th></tr></thead>
                <tbody>
                  {archPlan.objects.map((o) => (
                    <tr key={o.object_name}>
                      <td><strong>{o.object_name}</strong></td>
                      <td>{o.cds_layer}</td>
                      <td>{o.object_type}</td>
                      <td>{o.source_objects.join(", ")}</td>
                      <td>{o.template_candidates.join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : <p>Architecture planning not executed yet.</p>}
        </div>
      )}

      {/* SCREEN 10: Mandatory Editable Plan Approval */}
      {activeScreen === 10 && workflow && (
        <PlanReviewScreen
          workflowId={workflow.workflow_id}
          businessRequirement={workflow.business_requirement}
          requirement={reqData}
          tableSelection={tableSel}
          gap={gapData}
          relationships={relGraph}
          archPlan={archPlan}
          planVersion={workflow.plan_version}
          planApproved={workflow.plan_approved}
          approvalHash={workflow.approval_hash}
          busy={busy}
          onEditAndRegenerate={handleEditPlan}
          onApprove={handleApprovePlan}
          onReject={handleRejectPlan}
        />
      )}

      {/* SCREEN 11 & 12: Knowledge/Template & Code Generation Progress */}
      {(activeScreen === 11 || activeScreen === 12) && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>
            {activeScreen === 11 ? "11. Release-Specific Knowledge & Template Selection" : "12. Code Generation Progress"}
          </h2>
          <pre style={{ background: "#f8fafc", padding: 10, borderRadius: 8, overflowX: "auto", fontSize: 12 }}>
            {JSON.stringify(
              activeScreen === 11
                ? { knowledge: ctx.retrieved_knowledge_summary, templates: ctx.selected_templates }
                : { generated_objects: artifacts.map((a) => ({ name: a.object_name, layer: a.cds_layer, engine: a.generation_engine })) },
              null,
              2
            )}
          </pre>
        </div>
      )}

      {/* SCREEN 13: Generated Code Viewer */}
      {activeScreen === 13 && (
        <GeneratedArtifactsViewer
          artifacts={artifacts}
          staticValidation={ctx.static_validation}
          crossLayerValidation={ctx.cross_layer_validation}
          errorAttempts={ctx.error_correction_attempts}
          onDownloadBundle={handleDownloadBundle}
        />
      )}

      {/* SCREEN 14: Validation Results */}
      {activeScreen === 14 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>14. Static & Cross-Layer Validation Results</h2>
          <div style={{ display: "flex", gap: 14, marginBottom: 12 }}>
            <span><strong>Static Validation:</strong> <StatusBadge status={ctx.static_validation?.passed ? "PASS" : "FAIL"} /></span>
            <span><strong>Cross-Layer Validation:</strong> <StatusBadge status={ctx.cross_layer_validation?.passed ? "PASS" : "FAIL"} /></span>
          </div>
          <pre style={{ background: "#f8fafc", padding: 10, borderRadius: 8, overflowX: "auto", fontSize: 12 }}>
            {JSON.stringify({ static: ctx.static_validation, cross_layer: ctx.cross_layer_validation }, null, 2)}
          </pre>
        </div>
      )}

      {/* SCREEN 15: Mandatory Deployment Approval */}
      {activeScreen === 15 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>15. SAP Deployment Approval (S3D)</h2>
          <p style={{ color: "#475467", fontSize: 13 }}>
            Target: <strong>{sapStatus?.sap_system_id || "S3D"}</strong> | Read-Only: <strong>{String(sapStatus?.sap_live_read_only ?? true)}</strong> | Release Compatible: <strong>{String(releaseCtx?.live_deployment_allowed ?? false)}</strong>
          </p>
          <div className="grid-2">
            <div>
              <label>SAP Target Package</label>
              <input value={deployPackage} onChange={(e) => setDeployPackage(e.target.value.toUpperCase())} placeholder="e.g. ZCDS_ANALYTICS" />
            </div>
            <div>
              <label>Transport Request</label>
              <input value={deployTransport} onChange={(e) => setDeployTransport(e.target.value.toUpperCase())} placeholder="e.g. S3DK900123" />
            </div>
          </div>
          <button
            type="button"
            className="btn-primary"
            style={{ marginTop: 14 }}
            disabled={busy || !deployPackage || !deployTransport || !artifacts.length}
            onClick={handleDeployApprove}
          >
            Approve Deployment & Execute ADT Lifecycle
          </button>
        </div>
      )}

      {/* SCREEN 16: SAP Activation Progress */}
      {activeScreen === 16 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>16. SAP ADT Creation & Activation Journal</h2>
          {depJournal ? (
            <pre style={{ background: "#f8fafc", padding: 10, borderRadius: 8, overflowX: "auto", fontSize: 12 }}>
              {JSON.stringify(depJournal, null, 2)}
            </pre>
          ) : <p>Deployment has not run yet.</p>}
        </div>
      )}

      {/* SCREEN 17: Functional Test Results */}
      {activeScreen === 17 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>17. KPI Functional Test Suite</h2>
          {funcTests ? (
            <table>
              <thead><tr><th>Test ID</th><th>Name</th><th>Status</th><th>Details</th></tr></thead>
              <tbody>
                {(funcTests.cases || []).map((c: any) => (
                  <tr key={c.test_id}>
                    <td><code>{c.test_id}</code></td>
                    <td>{c.name}</td>
                    <td><StatusBadge status={c.status} /></td>
                    <td>{c.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p>Functional tests not run yet.</p>}
        </div>
      )}

      {/* SCREEN 18: Final Summary & Activated CDS Output */}
      {activeScreen === 18 && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>18. Final Activated CDS Output & Summary</h2>
          {workflow ? (
            <div>
              <p><strong>Workflow ID:</strong> <code>{workflow.workflow_id}</code> | <strong>Release:</strong> S/4HANA {workflow.sap_release}</p>
              <p><strong>Tables Submitted:</strong> {workflow.available_tables.length} | <strong>Selected:</strong> {tableSel?.selected_tables.join(", ") || "—"}</p>
              <p><strong>Generated Objects:</strong> {artifacts.map((a) => `${a.object_name} (${a.cds_layer})`).join(", ") || "None yet"}</p>
              <div className="grid-2" style={{ marginTop: 12 }}>
                <div>
                  <div>Static & Cross-Layer Validation: <StatusBadge status={ctx.static_validation?.passed && ctx.cross_layer_validation?.passed ? "PASS" : "NOT_RUN"} /></div>
                  <div>SAP Activation Status: <StatusBadge status={finalSummary.sap_activation_status || (depJournal?.overall_status === "DEPLOYED" ? "SAP_ACTIVATED" : "SAP_ACTIVATION_PENDING")} /></div>
                  <div>Activated Source Read-Back: <StatusBadge status={finalSummary.activated_source_verification_status || "PENDING"} /></div>
                </div>
                <div>
                  <div>Intended SAC Data Source (Live InA): <strong><code>{finalSummary.intended_sac_data_source || artifacts.find((a) => a.cds_layer === "CONSUMPTION")?.object_name || "—"}</code></strong></div>
                  <div>SAC Connectivity / Discovery: <StatusBadge status={finalSummary.sac_status || "OUT_OF_SCOPE"} /> <span style={{ fontSize: 12, color: "#64748b" }}>(Not tested by agent)</span></div>
                  <div>Exposure Mechanism: <strong>{finalSummary.analytical_query_design || "DESIGNED_FOR_DIRECT_SAC_LIVE_INA"}</strong></div>
                </div>
              </div>
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 16 }}>
                <button type="button" className="btn-primary" onClick={() => setActiveScreen(13)}>Inspect Generated Code</button>
                <button type="button" className="btn-secondary" onClick={handleDownloadBundle}>Download Complete Package</button>
              </div>
            </div>
          ) : <p>Start a workflow on Screen 1 to view the final summary.</p>}
        </div>
      )}
        </>
      )}

      {workflow && (
        <div className="card" style={{ marginTop: 14, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <button
            type="button"
            className="btn-secondary"
            disabled={busy || activeScreen <= 1}
            onClick={() => setActiveScreen((s) => Math.max(1, s - 1))}
          >
            Previous Step
          </button>
          <button
            type="button"
            className="btn-primary"
            disabled={busy || activeScreen >= 18}
            onClick={() => {
              if (workflow.overall_status === "BLOCKED" || workflow.overall_status === "FAILED") {
                void handleWorkflowAction("resume");
                return;
              }
              setActiveScreen((s) => Math.min(18, s + 1));
              void handleWorkflowAction("resume");
            }}
          >
            Next Step
          </button>
          <button
            type="button"
            className="btn-secondary"
            disabled={busy}
            onClick={() => void handleWorkflowAction("resume")}
          >
            Retry Stage / Resume
          </button>
          <button
            type="button"
            className="btn-secondary"
            disabled={busy}
            onClick={() => void handleWorkflowAction("pause")}
          >
            Pause Workflow
          </button>
          <button
            type="button"
            className="btn-secondary"
            disabled={busy}
            onClick={() => void handleWorkflowAction("cancel")}
          >
            Cancel Workflow
          </button>
        </div>
      )}
    </div>
  );
}
