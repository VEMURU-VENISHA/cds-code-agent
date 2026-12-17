import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import type { ContextInspectorResponse } from "../types/api";

interface Props {
  activeWorkflowId?: string | null;
}

export function GenerationContextInspector({ activeWorkflowId }: Props) {
  const [workflowIdInput, setWorkflowIdInput] = useState(activeWorkflowId || "");
  const [data, setData] = useState<ContextInspectorResponse | null>(null);
  const [selectedObj, setSelectedObj] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (activeWorkflowId) {
      setWorkflowIdInput(activeWorkflowId);
      loadInspector(activeWorkflowId);
    }
  }, [activeWorkflowId]);

  const loadInspector = async (wfId: string) => {
    if (!wfId.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.getContextInspector(wfId.trim());
      setData(res);
      if (res.objects.length > 0) setSelectedObj(res.objects[0].object_name);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  };

  const downloadSanitized = () => {
    if (!data) return;
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${data.workflow_id}_sanitized_generation_context.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const obj = data?.objects.find((o) => o.object_name === selectedObj) || data?.objects[0];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="card" style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
        <div>
          <h2 style={{ margin: 0 }}>Generation Context Inspector</h2>
          <div style={{ fontSize: 12, color: "#64748b", marginTop: 4 }}>
            Inspect template selection reasons, knowledge IDs supplied, sanitized prompts, 20-stage validation &amp; cross-layer lineage.
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <input
            type="text"
            value={workflowIdInput}
            onChange={(e) => setWorkflowIdInput(e.target.value)}
            placeholder="Workflow ID (e.g. wf-...)"
          />
          <button type="button" className="btn-primary" onClick={() => loadInspector(workflowIdInput)}>
            Inspect
          </button>
          {data && (
            <button type="button" className="btn-secondary" onClick={downloadSanitized}>
              Download Sanitized JSON
            </button>
          )}
        </div>
      </div>

      {error && <div className="card" style={{ borderColor: "#ef4444", color: "#b91c1c" }}>{error}</div>}
      {loading && <div className="card">Loading generation context...</div>}

      {data && data.objects.length === 0 && (
        <div className="card">
          No CDS artifacts generated yet for workflow <code>{data.workflow_id}</code>. Approve the plan first.
        </div>
      )}

      {data && obj && (
        <div className="grid-2" style={{ alignItems: "start" }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div className="card">
              <h3 style={{ marginTop: 0 }}>Generated Objects ({data.objects.length})</h3>
              {data.objects.map((o) => (
                <div
                  key={o.object_name}
                  onClick={() => setSelectedObj(o.object_name)}
                  style={{
                    cursor: "pointer",
                    padding: 8,
                    marginBottom: 6,
                    borderRadius: 6,
                    border: obj.object_name === o.object_name ? "2px solid #2563eb" : "1px solid #cbd5e1",
                  }}
                >
                  <div><strong><code>{o.object_name}</code></strong></div>
                  <div style={{ fontSize: 11, color: "#475569" }}>
                    {o.cds_layer} | {o.generation_engine} | SAP Verified: {String(o.sap_verified)}
                  </div>
                </div>
              ))}
            </div>

            <div className="card" style={{ fontSize: 13 }}>
              <h3 style={{ marginTop: 0 }}>20-Stage &amp; Lineage Summary</h3>
              <div><strong>20-Stage Passed:</strong> {String(data.validation_20_stage?.passed ?? false)}</div>
              <div><strong>Verification Label:</strong> {data.validation_20_stage?.verification_label || "OFFLINE_VALIDATED"}</div>
              <div><strong>Correction Attempts:</strong> {data.error_correction_attempts.length}</div>
              <div><strong>Field Lineage Edges:</strong> {data.field_lineage.length}</div>
              <div><strong>KPI Lineage Entries:</strong> {data.kpi_lineage.length}</div>
            </div>
          </div>

          <div className="card">
            <h3 style={{ marginTop: 0 }}><code>{obj.object_name}</code> ({obj.cds_layer})</h3>
            <div style={{ fontSize: 12, marginBottom: 8 }}>
              <div><strong>Templates:</strong> <code>{(obj.template_ids_used || []).join(", ") || "N/A"}</code></div>
              <div><strong>Knowledge IDs Supplied:</strong> <code>{(obj.generation_context?.knowledge_ids_supplied || obj.knowledge_rules_used || []).join(", ") || "None"}</code></div>
            </div>
            <strong>Sanitized Generation Context</strong>
            <pre style={{ background: "#0f172a", color: "#e2e8f0", padding: 10, borderRadius: 6, overflow: "auto", maxHeight: 240, fontSize: 11 }}>
              {JSON.stringify(obj.generation_context, null, 2)}
            </pre>
            {obj.prompt_preview && (
              <>
                <strong>Sanitized Prompt Preview (Sections A-O)</strong>
                <pre style={{ background: "#0f172a", color: "#a5f3fc", padding: 10, borderRadius: 6, overflow: "auto", maxHeight: 240, fontSize: 11 }}>
                  {obj.prompt_preview}
                </pre>
              </>
            )}
            <strong>Generated DDL / DCL Source</strong>
            <pre style={{ background: "#0f172a", color: "#86efac", padding: 10, borderRadius: 6, overflow: "auto", maxHeight: 240, fontSize: 11 }}>
              {obj.ddl_source}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
