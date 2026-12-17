import React, { useState } from "react";
import { CdsHighlighter } from "./CdsHighlighter";
import { StatusBadge } from "./StatusBadge";
import type { GeneratedObjectArtifact } from "../types/api";

interface GeneratedArtifactsViewerProps {
  artifacts: GeneratedObjectArtifact[];
  staticValidation?: Record<string, any>;
  crossLayerValidation?: Record<string, any>;
  errorAttempts?: Array<Record<string, any>>;
  onDownloadBundle: () => void;
}

export const GeneratedArtifactsViewer: React.FC<GeneratedArtifactsViewerProps> = ({
  artifacts,
  staticValidation,
  crossLayerValidation,
  errorAttempts,
  onDownloadBundle,
}) => {
  const [selectedIdx, setSelectedIdx] = useState(0);
  const current = artifacts[selectedIdx] || artifacts[0];

  if (!artifacts.length || !current) {
    return (
      <div className="card">
        <h3>Generated CDS & DCL Objects</h3>
        <p style={{ color: "#475467" }}>No code has been generated yet. Approve the generation plan first.</p>
      </div>
    );
  }

  const perObjStatic = staticValidation?.per_object?.[current.object_name];

  return (
    <div className="card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
        <div>
          <h3 style={{ margin: 0 }}>Generated Multi-Layer CDS & DCL Objects ({artifacts.length})</h3>
          <div style={{ fontSize: 12, color: "#475467", marginTop: 4 }}>
            Activation Order: {(crossLayerValidation?.activation_order || artifacts.map((a) => a.object_name)).join(" → ")}
          </div>
        </div>
        <button type="button" className="btn-secondary" onClick={onDownloadBundle}>
          Download Complete Package & Reports (JSON)
        </button>
      </div>

      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 12, marginBottom: 12 }}>
        {artifacts.map((art, idx) => (
          <button
            key={art.object_name}
            type="button"
            className={idx === selectedIdx ? "btn-primary" : "btn-secondary"}
            onClick={() => setSelectedIdx(idx)}
          >
            {art.cds_layer}: {art.object_name}
          </button>
        ))}
      </div>

      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", marginBottom: 12, fontSize: 13 }}>
        <span><strong>Type:</strong> {current.object_type}</span>
        <span><strong>Engine:</strong> {current.generation_engine}</span>
        <span><strong>Templates:</strong> {current.template_ids_used.join(", ") || "—"}</span>
        <span><strong>Parameters:</strong> {current.parameters.join(", ") || "None"}</span>
        <span><strong>Static:</strong> <StatusBadge status={perObjStatic?.status || (staticValidation?.passed ? "PASS" : "NOT_RUN")} /></span>
        <span><strong>Cross-Layer:</strong> <StatusBadge status={crossLayerValidation?.passed ? "PASS" : "FAIL"} /></span>
      </div>

      <CdsHighlighter code={current.ddl_source} filename={current.object_name} />

      {current.warnings.length > 0 && (
        <div className="alert-info" style={{ marginTop: 10 }}>
          <strong>Warnings:</strong> {current.warnings.join(" | ")}
        </div>
      )}

      {errorAttempts && errorAttempts.length > 0 && (
        <details style={{ marginTop: 12 }}>
          <summary style={{ cursor: "pointer", fontWeight: 600 }}>
            Bounded Error Correction History ({errorAttempts.length} attempt(s))
          </summary>
          <pre style={{ fontSize: 12, background: "#f8fafc", padding: 10, borderRadius: 8, overflowX: "auto" }}>
            {JSON.stringify(errorAttempts, null, 2)}
          </pre>
        </details>
      )}
    </div>
  );
};
