import React, { useState } from "react";
import { StatusBadge } from "./StatusBadge";
import type {
  MultiLayerArchitecturePlan,
  RelationshipGraphResult,
  TableSelectionResult,
} from "../types/api";

interface PlanReviewScreenProps {
  workflowId: string;
  businessRequirement: string;
  requirement: Record<string, any>;
  tableSelection?: TableSelectionResult;
  gap?: Record<string, any>;
  relationships?: RelationshipGraphResult;
  archPlan?: MultiLayerArchitecturePlan;
  planVersion: number;
  planApproved: boolean;
  approvalHash?: string | null;
  busy: boolean;
  onEditAndRegenerate: (edits: Record<string, unknown>) => Promise<void>;
  onApprove: () => Promise<void>;
  onReject: () => Promise<void>;
}

export const PlanReviewScreen: React.FC<PlanReviewScreenProps> = ({
  businessRequirement,
  requirement,
  tableSelection,
  gap,
  relationships,
  archPlan,
  planVersion,
  planApproved,
  approvalHash,
  busy,
  onEditAndRegenerate,
  onApprove,
  onReject,
}) => {
  const [editedReq, setEditedReq] = useState(businessRequirement);
  const [selectedTables, setSelectedTables] = useState<string[]>(tableSelection?.selected_tables || []);
  const [nameOverrides, setNameOverrides] = useState<Record<string, string>>({});

  const toggleTable = (tname: string) => {
    setSelectedTables((prev) =>
      prev.includes(tname) ? prev.filter((x) => x !== tname) : [...prev, tname]
    );
  };

  return (
    <div className="card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
        <div>
          <h2 style={{ margin: 0 }}>Mandatory Plan Review & Approval (Version {planVersion})</h2>
          <p style={{ margin: "4px 0 0", color: "#475467", fontSize: 13 }}>
            CDS code generation is blocked until this architecture plan is explicitly approved. Modifying any field invalidates prior approval.
          </p>
        </div>
        <StatusBadge status={planApproved ? "PASS" : "WAITING_FOR_REQUIREMENT_APPROVAL"} />
      </div>

      {approvalHash && (
        <div className="alert-info" style={{ marginTop: 12 }}>
          Approved Snapshot Hash: <code>{approvalHash}</code>
        </div>
      )}

      <div className="grid-2" style={{ marginTop: 16 }}>
        <div>
          <label>Editable Business Requirement</label>
          <textarea value={editedReq} onChange={(e) => setEditedReq(e.target.value)} />
        </div>
        <div>
          <label>Assumptions & Clarifications</label>
          <div style={{ fontSize: 13, background: "#f8fafc", padding: 10, borderRadius: 8, border: "1px solid #e4e7ec" }}>
            <div><strong>Domain:</strong> {String(requirement.business_domain || "General")}</div>
            <div><strong>Grain:</strong> {String(gap?.detected_grain || requirement.required_data_grain || "UNKNOWN")}</div>
            <div><strong>Assumptions:</strong> {(requirement.business_assumptions || []).join(" | ") || "None"}</div>
            <div><strong>Clarifications:</strong> {(requirement.clarification_questions || []).join(" | ") || "None"}</div>
          </div>
        </div>
      </div>

      {tableSelection && (
        <div style={{ marginTop: 16 }}>
          <h3 style={{ marginBottom: 8 }}>Table Selection (Toggle to include/exclude)</h3>
          <table>
            <thead>
              <tr>
                <th>Use</th>
                <th>Table</th>
                <th>Role</th>
                <th>Decision</th>
                <th>Fields</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {tableSelection.items.map((item) => {
                const checked = selectedTables.includes(item.table_name);
                return (
                  <tr key={item.table_name}>
                    <td>
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleTable(item.table_name)}
                        style={{ width: "auto" }}
                      />
                    </td>
                    <td><strong>{item.table_name}</strong></td>
                    <td>{item.classification}</td>
                    <td><StatusBadge status={item.decision} /></td>
                    <td>{item.required_business_fields_available.join(", ") || "—"}</td>
                    <td>{item.selection_reason || item.rejection_reason}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {archPlan && (
        <div style={{ marginTop: 16 }}>
          <h3 style={{ marginBottom: 8 }}>Proposed CDS / DCL Objects (Topological Order)</h3>
          <table>
            <thead>
              <tr>
                <th>Order</th>
                <th>Proposed Name</th>
                <th>Layer / Type</th>
                <th>Sources</th>
                <th>Templates</th>
              </tr>
            </thead>
            <tbody>
              {archPlan.objects.map((obj, idx) => (
                <tr key={obj.object_name}>
                  <td>{idx + 1}</td>
                  <td>
                    <input
                      value={nameOverrides[obj.object_name] ?? obj.object_name}
                      onChange={(e) =>
                        setNameOverrides((prev) => ({ ...prev, [obj.object_name]: e.target.value.toUpperCase() }))
                      }
                      style={{ fontFamily: "Consolas, monospace", fontSize: 13 }}
                    />
                  </td>
                  <td>{obj.cds_layer} ({obj.object_type})</td>
                  <td>{obj.source_objects.join(", ")}</td>
                  <td>{obj.template_candidates.join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {relationships && relationships.edges.length > 0 && (
        <div style={{ marginTop: 14, fontSize: 13 }}>
          <strong>Discovered Joins/Associations:</strong>{" "}
          {relationships.edges.map((e) => `${e.source_table} → ${e.target_table} [${e.proposed_cardinality}]`).join(" ; ")}
        </div>
      )}

      <div style={{ display: "flex", gap: 10, marginTop: 18, flexWrap: "wrap" }}>
        <button
          type="button"
          className="btn-secondary"
          disabled={busy}
          onClick={() =>
            onEditAndRegenerate({
              business_requirement: editedReq,
              selected_tables: selectedTables,
              object_name_overrides: nameOverrides,
              regenerate_architecture: true,
            })
          }
        >
          Apply Edits & Re-Plan
        </button>
        <button type="button" className="btn-primary" disabled={busy} onClick={onApprove}>
          {busy ? "Generating..." : "Approve Plan & Generate CDS Code"}
        </button>
        <button type="button" className="btn-danger" disabled={busy} onClick={onReject}>
          Reject / Pause
        </button>
      </div>
    </div>
  );
};
