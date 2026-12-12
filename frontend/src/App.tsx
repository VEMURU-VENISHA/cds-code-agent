import React, { useEffect, useState } from "react";
import { CdsHighlighter } from "./components/CdsHighlighter";
import { StatusBadge } from "./components/StatusBadge";
import type { SAPStatusSummary } from "./types/api";

const WORKFLOW_STORAGE_KEY = "intelligent_cds_agent_workflow_id";

interface LayerArtifact {
  cube_name: string;
  template_used: string;
  ddl_code: string;
  source_hash: string;
  explanation: string;
  dependencies?: string[];
}

interface WorkflowStage {
  stage_id: string;
  stage_label: string;
  status: string;
  blocking_errors?: string[];
  warnings?: string[];
  duration_ms?: number;
}

interface CandidateEvaluation {
  source: string;
  suitable: boolean;
  status: string;
  domain_compatibility?: string;
  stage_b_status?: string;
  classification?: string;
  reasons?: string[];
  warnings?: string[];
  reason?: string;
}

interface WorkflowResponse {
  workflow_id: string;
  current_stage: string;
  overall_status: string;
  stage_order?: string[];
  stages?: Record<string, WorkflowStage>;
  context?: {
    basic_artifact?: LayerArtifact;
    artifact?: LayerArtifact;
    consumption_artifact?: LayerArtifact;
    requirement?: Record<string, unknown>;
    knowledge_decision_report?: Record<string, unknown>;
    candidate_evaluations?: CandidateEvaluation[];
    cross_layer_validation?: {
      passed: boolean;
      errors: string[];
      warnings: string[];
      activation_order: string[];
    };
  };
}

export default function App() {
  const [sapStatus, setSapStatus] = useState<SAPStatusSummary | null>(null);
  const [problemStatement, setProblemStatement] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [workflow, setWorkflow] = useState<WorkflowResponse | null>(null);
  const [cdsTab, setCdsTab] = useState<"basic" | "cube" | "consumption">("basic");

  useEffect(() => {
    fetch("/api/sap/status")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => data && setSapStatus(data))
      .catch(() => {});

    const savedId = localStorage.getItem(WORKFLOW_STORAGE_KEY);
    if (savedId) {
      fetch(`/api/workflow/${savedId}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => data && setWorkflow(data))
        .catch(() => localStorage.removeItem(WORKFLOW_STORAGE_KEY));
    }
  }, []);

  const handleGenerate = async () => {
    if (!problemStatement.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const resp = await fetch("/api/workflow/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          business_requirement: problemStatement.trim(),
        }),
      });
      if (!resp.ok) {
        throw new Error(`Workflow failed (${resp.status}): ${await resp.text()}`);
      }
      const data: WorkflowResponse = await resp.json();
      setWorkflow(data);
      if (data.workflow_id) {
        localStorage.setItem(WORKFLOW_STORAGE_KEY, data.workflow_id);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const downloadText = (filename: string, content: string) => {
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleDownloadAll = () => {
    const ctx = workflow?.context;
    if (!ctx) return;
    const parts = [ctx.basic_artifact, ctx.artifact, ctx.consumption_artifact]
      .filter((a): a is LayerArtifact => Boolean(a?.ddl_code))
      .map((a) => `/* === ${a.cube_name} === */\n${a.ddl_code}`);
    if (parts.length > 0) {
      downloadText("cds_architecture_bundle.ddls.asddls", parts.join("\n\n"));
    }
  };

  const activeArtifact: LayerArtifact | undefined =
    cdsTab === "basic"
      ? workflow?.context?.basic_artifact
      : cdsTab === "cube"
        ? workflow?.context?.artifact
        : workflow?.context?.consumption_artifact;

  const candidateEvaluations: CandidateEvaluation[] = Array.isArray(
    workflow?.context?.candidate_evaluations
  )
    ? workflow.context.candidate_evaluations
    : [];

  const isReadOnly = sapStatus?.sap_live_read_only !== false;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <h1 style={{ margin: 0, fontSize: "20px" }}>Intelligent SAP CDS Agent</h1>
          <div style={{ fontSize: "13px", color: "#cbd5e1", marginTop: "4px" }}>
            System: {sapStatus?.sap_system_id || "S3D"} (Client {sapStatus?.sap_client || "?"}) |{" "}
            Read-Only: {isReadOnly ? "ENABLED" : "WRITE ENABLED"}
          </div>
        </div>
        <StatusBadge status={sapStatus ? "PASS" : "NOT_RUN"} />
      </header>

      {error && <div className="alert-error">{error}</div>}

      <div className="card" style={{ padding: "16px", marginBottom: "14px" }}>
        <h2 style={{ marginTop: 0, fontSize: "16px" }}>Business Problem Statement</h2>
        <textarea
          value={problemStatement}
          onChange={(e) => setProblemStatement(e.target.value)}
          rows={4}
          style={{ width: "100%", padding: "10px", marginBottom: "12px" }}
          placeholder="Describe your analytical reporting requirement in plain business language..."
        />
        <button
          type="button"
          onClick={handleGenerate}
          disabled={busy || !problemStatement.trim()}
        >
          {busy ? "Generating CDS Views..." : "Generate CDS Views"}
        </button>
      </div>

      {workflow && (
        <div className="card" style={{ padding: "16px", marginBottom: "14px" }}>
          <div style={{ display: "flex", gap: "12px", alignItems: "center", marginBottom: "12px" }}>
            <strong>Workflow Status:</strong>
            <StatusBadge status={workflow.overall_status} />
            <span style={{ fontSize: "12px", color: "#64748b" }}>
              Current Stage: {workflow.current_stage}
            </span>
          </div>

          {workflow.stage_order && workflow.stages && (
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", marginBottom: "14px" }}>
              {workflow.stage_order.map((sid) => {
                const st = workflow.stages?.[sid];
                return (
                  <div key={sid} style={{ fontSize: "12px", padding: "4px 8px", border: "1px solid #e2e8f0", borderRadius: "4px" }}>
                    <span>{st?.stage_label || sid}: </span>
                    <StatusBadge status={st?.status || "PENDING"} />
                  </div>
                );
              })}
            </div>
          )}

          {workflow.stages &&
            Object.values(workflow.stages).some(
              (st) => (st.blocking_errors && st.blocking_errors.length > 0) || st.status === "BLOCKED" || st.status === "FAILED"
            ) && (
              <div className="alert-error" style={{ marginBottom: "12px" }}>
                <strong>Workflow Blocked / Failed:</strong>
                {Object.values(workflow.stages)
                  .filter((st) => st.status === "BLOCKED" || st.status === "FAILED" || (st.blocking_errors && st.blocking_errors.length > 0))
                  .map((st) => (
                    <div key={st.stage_id} style={{ marginTop: "6px", fontSize: "13px" }}>
                      <strong>{st.stage_label || st.stage_id}:</strong>{" "}
                      {(st.blocking_errors || []).join("; ") || st.status}
                    </div>
                  ))}
              </div>
            )}

          {workflow.context && (
            <div>
              <div style={{ display: "flex", gap: "8px", marginBottom: "10px", alignItems: "center" }}>
                {(["basic", "cube", "consumption"] as const).map((tab) => (
                  <button
                    key={tab}
                    type="button"
                    onClick={() => setCdsTab(tab)}
                    style={{ fontWeight: cdsTab === tab ? "bold" : "normal" }}
                  >
                    {tab === "basic" ? "Basic CDS" : tab === "cube" ? "Cube CDS" : "Consumption CDS"}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={handleDownloadAll}
                  disabled={!workflow.context.basic_artifact && !workflow.context.artifact && !workflow.context.consumption_artifact}
                  style={{ marginLeft: "auto" }}
                >
                  Download All CDS Views
                </button>
              </div>

              {activeArtifact ? (
                <div>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "6px" }}>
                    <div>
                      <strong>{activeArtifact.cube_name}</strong>
                      {activeArtifact.dependencies && activeArtifact.dependencies.length > 0 && (
                        <span style={{ fontSize: "12px", color: "#64748b", marginLeft: "10px" }}>
                          Sources: {activeArtifact.dependencies.join(", ")}
                        </span>
                      )}
                    </div>
                    <div style={{ display: "flex", gap: "8px" }}>
                      <button type="button" onClick={() => navigator.clipboard?.writeText(activeArtifact.ddl_code)}>
                        Copy Code
                      </button>
                      <button
                        type="button"
                        onClick={() => downloadText(`${activeArtifact.cube_name}.ddls.asddls`, activeArtifact.ddl_code)}
                      >
                        Download Code
                      </button>
                    </div>
                  </div>
                  <CdsHighlighter
                    code={activeArtifact.ddl_code}
                    filename={activeArtifact.cube_name}
                  />
                </div>
              ) : (
                <div style={{ fontSize: "12px", color: "#64748b" }}>
                  No artifact generated for this layer.
                </div>
              )}

              {workflow.context.cross_layer_validation && (
                <details style={{ marginTop: "12px" }}>
                  <summary style={{ cursor: "pointer", fontWeight: "bold" }}>
                    Cross-Layer Validation ({workflow.context.cross_layer_validation.passed ? "PASS" : "FAIL"})
                  </summary>
                  <pre style={{ fontSize: "12px" }}>
                    {JSON.stringify(workflow.context.cross_layer_validation, null, 2)}
                  </pre>
                </details>
              )}

              {workflow.context.knowledge_decision_report && (
                <details style={{ marginTop: "8px" }}>
                  <summary style={{ cursor: "pointer", fontWeight: "bold" }}>
                    Knowledge Decisions
                  </summary>
                  <pre style={{ fontSize: "12px" }}>
                    {JSON.stringify(workflow.context.knowledge_decision_report, null, 2)}
                  </pre>
                </details>
              )}

              {candidateEvaluations.length > 0 && (
                <details style={{ marginTop: "8px" }}>
                  <summary style={{ cursor: "pointer", fontWeight: "bold" }}>
                    Evaluated SAP Candidates ({candidateEvaluations.length})
                  </summary>
                  <pre style={{ fontSize: "12px" }}>
                    {JSON.stringify(candidateEvaluations, null, 2)}
                  </pre>
                </details>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
