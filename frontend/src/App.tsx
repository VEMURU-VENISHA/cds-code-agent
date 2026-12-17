import React, { useEffect, useState } from "react";
import { apiClient } from "./api/client";
import { GeneratedArtifactsViewer } from "./components/GeneratedArtifactsViewer";
import { GenerationContextInspector } from "./components/GenerationContextInspector";
import { KnowledgeExplorer } from "./components/KnowledgeExplorer";
import { OfflineTestLab } from "./components/OfflineTestLab";
import { PlanReviewScreen } from "./components/PlanReviewScreen";
import { StatusBadge } from "./components/StatusBadge";
import { StudioShell } from "./components/StudioShell";
import { TableListInput } from "./components/TableListInput";
import { formatLocalTimestamp } from "./utils/formatTimestamp";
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
  const [mainView, setMainView] = useState<"workflow" | "explorer" | "inspector" | "lab" | "connection">("workflow");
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
  const [readinessCheckedAt, setReadinessCheckedAt] = useState<string | null>(null);

  const refreshPreflight = async (rel: "2023" | "2025" = sapRelease, reqLlm: boolean = requireLlm) => {
    try {
      const pf = await apiClient.preflightWorkflow(rel, reqLlm, true);
      setPreflight(pf);
      setSapStatus(pf.settings_summary);
      setSapConnTest(pf.sap_connection);
      setReadinessCheckedAt(new Date().toISOString());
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
    const pkg = (deployPackage || (workflow.context?.deployment_journal as any)?.package || "").trim();
    const tr = (deployTransport || (workflow.context?.deployment_journal as any)?.transport_request || "").trim();
    if (!pkg || !tr) {
      setError("Package and transport_request are required for deployment approval.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const data = await apiClient.approveAndDeploy(workflow.workflow_id, pkg, tr, "ARCHITECT");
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
    <StudioShell
      activeView={mainView}
      onSelectView={setMainView}
      sapStatus={sapStatus}
      sapConnTest={sapConnTest}
      geminiConnTest={geminiConnTest}
      sapRelease={sapRelease}
      workflowName={workflow?.workflow_id}
      screens={SCREENS}
      workflow={workflow}
      activeScreen={activeScreen}
      onSelectScreen={(id) => {
        setMainView("workflow");
        setActiveScreen(id);
      }}
      onNewWorkflow={() => {
        localStorage.removeItem(WORKFLOW_STORAGE_KEY);
        setWorkflow(null);
        setActiveScreen(1);
        setMainView("workflow");
      }}
    >
      {mainView === "explorer" && <KnowledgeExplorer />}
      {mainView === "inspector" && <GenerationContextInspector activeWorkflowId={workflow?.workflow_id} />}
      {mainView === "lab" && <OfflineTestLab />}
      {mainView === "connection" && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Connection Details</h2>
          <div className="grid-2">
            <div>
              <strong>SAP System:</strong> {sapStatus?.sap_system_id || "S3D"} (Client {sapStatus?.sap_client || "100"})<br />
              <strong>Selected Release:</strong> S/4HANA {sapRelease}<br />
              <strong>Detected Release:</strong> {sapConnTest?.sap_release || "Unknown"}<br />
              <strong>SAP Status:</strong> {sapConnTest?.connected ? "Connected" : "Disconnected"}
            </div>
            <div>
              <strong>Gemini Model:</strong> {sapStatus?.gemini_model || "N/A"}<br />
              <strong>Gemini Status:</strong> {geminiConnTest ? (geminiConnTest.connected ? "Ready" : "Unavailable") : (sapStatus?.gemini_status || "Unknown")}<br />
              <strong>Safety Mode:</strong> {sapStatus?.sap_live_read_only === false ? "WRITE ENABLED" : "READ-ONLY SAFE"}
            </div>
          </div>
          <div style={{ marginTop: 12, display: "flex", gap: 8 }}>
            <button type="button" className="btn-primary" disabled={testingConn} onClick={() => void refreshPreflight()}>
              {testingConn ? "Testing..." : "Test Connection"}
            </button>
          </div>
        </div>
      )}

      {mainView === "workflow" && (
        <>

      {error && <div className="alert-error" style={{ marginBottom: 14 }}>{error}</div>}

      {activeScreen !== 1 && failedStages.map((fs) => (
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

      {/* SCREEN 1: Business Requirement */}
      {activeScreen === 1 && (
        <div
          className="card"
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 12,
            padding: "16px 20px",
          }}
        >

          <div style={{ maxWidth: 300 }}>
            <label style={{ fontSize: 14, fontWeight: 500 }}>SAP S/4HANA Version</label>
            <select
              value={sapRelease}
              onChange={(e) => setSapRelease(e.target.value as "2023" | "2025")}
              style={{ fontSize: 14, height: 36 }}
            >
              <option value="2023">SAP S/4HANA 2023 (SAP_BASIS 758)</option>
              <option value="2025">SAP S/4HANA 2025 (SAP_BASIS 816)</option>
            </select>
          </div>

          <div style={{ display: "flex", flexDirection: "column", flexShrink: 0 }}>
            <label style={{ fontSize: 14, fontWeight: 500 }}>Natural-Language Business Requirement</label>
            <textarea
              value={businessRequirement}
              onChange={(e) => setBusinessRequirement(e.target.value)}
              style={{ height: 150, minHeight: 120, fontSize: 14, overflowY: "auto", resize: "vertical" }}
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
          <p style={{ color: "#475467", fontSize: 13 }}>
            Target: <strong>{sapStatus?.sap_system_id || "S3D"}</strong> (Client {sapStatus?.sap_client || "100"}) | Read-Only: <strong>{String(sapStatus?.sap_live_read_only ?? true)}</strong> | Release Compatible: <strong>{String(releaseCtx?.live_deployment_allowed ?? false)}</strong> | Generated Objects: <strong>{artifacts.length}</strong>
          </p>
          <div style={{ padding: "10px 12px", background: "#F8FAFC", border: "1px solid #E2E8F0", borderRadius: 6, marginBottom: 12, fontSize: 13 }}>
            <div style={{ fontWeight: 600, marginBottom: 4 }}>Current Deployment Readiness</div>
            <div>
              SAP: <strong>{sapConnTest?.connected ? "Connected" : "Disconnected"}</strong> |
              Write Mode: <strong>{sapStatus?.sap_live_read_only === false ? "Write Enabled" : "Read-Only Safe"}</strong> |
              Release Compatible: <strong>{String((preflight?.release_context as any)?.release_compatible ?? (releaseCtx as any)?.release_compatible ?? "UNKNOWN")}</strong> |
              Deployment Allowed: <strong>{String(preflight?.release_context?.live_deployment_allowed ?? releaseCtx?.live_deployment_allowed ?? false)}</strong> |
              Validation: <strong>{ctx.static_validation?.passed && ctx.cross_layer_validation?.passed ? "PASS" : "NOT_VERIFIED"}</strong>
              {readinessCheckedAt && <> | Checked: <strong>{formatLocalTimestamp(readinessCheckedAt)}</strong></>}
            </div>
          </div>
          <div className="grid-2">
            <div>
              <label>SAP Target Package</label>
              <input value={deployPackage || depJournal?.package || ""} onChange={(e) => setDeployPackage(e.target.value.toUpperCase())} placeholder="e.g. ZCDS_ANALYTICS" />
            </div>
            <div>
              <label>Transport Request</label>
              <input value={deployTransport || depJournal?.transport_request || ""} onChange={(e) => setDeployTransport(e.target.value.toUpperCase())} placeholder="e.g. S3DK900123" />
            </div>
          </div>
          <div style={{ marginTop: 14, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <button
              type="button"
              className="btn-primary"
              disabled={busy || !(deployPackage || depJournal?.package) || !(deployTransport || depJournal?.transport_request) || !artifacts.length}
              onClick={handleDeployApprove}
            >
              Approve Deployment &amp; Execute ADT Lifecycle
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={testingConn || busy}
              onClick={() => void refreshPreflight()}
            >
              {testingConn ? "Refreshing..." : "Refresh Deployment Readiness"}
            </button>
            {depJournal && (
              <span style={{ fontSize: 12, color: "#64748B" }}>
                Last Deployment Attempt: <strong>{depJournal.overall_status || "—"}</strong> ({formatLocalTimestamp(depJournal.updated_at || depJournal.created_at || depJournal.timestamp)})
              </span>
            )}
          </div>

          {artifacts.length > 0 && (
            <div style={{ marginTop: 16, overflowX: "auto" }}>
              <table>
                <thead>
                  <tr>
                    <th>CDS Object</th>
                    <th>Layer</th>
                    <th>Creation</th>
                    <th>Source Upload</th>
                    <th>SAP Syntax</th>
                    <th>Activation</th>
                    <th>Source Verification</th>
                  </tr>
                </thead>
                <tbody>
                  {artifacts.map((art) => {
                    const journalRows = Array.isArray(depJournal?.objects)
                      ? depJournal.objects
                      : Array.isArray(depJournal?.entries)
                        ? depJournal.entries
                        : [];
                    const entry = journalRows.find(
                      (e: any) => String(e.object_name || "").toUpperCase() === String(art.object_name || "").toUpperCase()
                    ) || null;
                    const fallbackSt = entry?.dependency_status || entry?.status || "PENDING";
                    return (
                      <tr key={art.object_name}>
                        <td><code>{art.object_name}</code></td>
                        <td>{art.cds_layer}</td>
                        <td><StatusBadge status={entry?.creation_status || fallbackSt} /></td>
                        <td><StatusBadge status={entry?.source_upload_status || entry?.upload_status || fallbackSt} /></td>
                        <td><StatusBadge status={entry?.syntax_check_status || fallbackSt} /></td>
                        <td><StatusBadge status={entry?.activation_status || fallbackSt} /></td>
                        <td><StatusBadge status={entry?.source_verification_status || (art.sap_verified ? "VERIFIED" : fallbackSt)} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {depJournal && (
            <details style={{ marginTop: 12 }}>
              <summary style={{ cursor: "pointer", fontSize: 13, fontWeight: 500 }}>Technical Details (ADT Journal)</summary>
              <pre style={{ background: "#f8fafc", padding: 10, borderRadius: 8, overflowX: "auto", fontSize: 12, marginTop: 8 }}>
                {JSON.stringify(depJournal, null, 2)}
              </pre>
            </details>
          )}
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
    </StudioShell>
  );
}
