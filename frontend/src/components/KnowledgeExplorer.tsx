import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import type { KnowledgeExplorerResponse } from "../types/api";

type ExplorerTab =
  | "templates"
  | "annotations"
  | "formulas"
  | "parameters"
  | "functions"
  | "casts"
  | "object_types"
  | "errors"
  | "references"
  | "coverage";

export function KnowledgeExplorer() {
  const [release, setRelease] = useState<"2023" | "2025">("2023");
  const [layer, setLayer] = useState<string>("ALL");
  const [objectType, setObjectType] = useState<string>("ALL");
  const [search, setSearch] = useState<string>("");
  const [tab, setTab] = useState<ExplorerTab>("templates");
  const [data, setData] = useState<KnowledgeExplorerResponse | null>(null);
  const [coverage, setCoverage] = useState<Record<string, any> | null>(null);
  const [selectedTemplate, setSelectedTemplate] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all([
      apiClient.getKnowledgeExplorer(release, layer, objectType),
      apiClient.getKnowledgeCoverage(release),
    ])
      .then(([exp, cov]) => {
        if (!active) return;
        setData(exp);
        setCoverage(cov);
        if (exp.templates.length > 0) {
          setSelectedTemplate(exp.templates[0]);
        }
      })
      .catch((e) => active && setError(String(e)))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [release, layer, objectType]);

  const q = search.trim().toLowerCase();
  const filterItems = <T extends Record<string, any>>(items: T[] = []) =>
    !q ? items : items.filter((it) => JSON.stringify(it).toLowerCase().includes(q));

  const tabs: Array<{ id: ExplorerTab; label: string }> = [
    { id: "templates", label: `Templates (${data?.templates.length ?? 0})` },
    { id: "annotations", label: `Annotations (${data?.annotations.length ?? 0})` },
    { id: "formulas", label: `Formulas (${data?.formulas.length ?? 0})` },
    { id: "parameters", label: `Parameters (${data?.parameters.length ?? 0})` },
    { id: "functions", label: `Functions (${data?.functions.length ?? 0})` },
    { id: "casts", label: `Data Types & CAST (${data?.data_types.length ?? 0})` },
    { id: "object_types", label: `CDS Object Types (${data?.object_types.length ?? 0})` },
    { id: "errors", label: `Errors (${data?.errors.length ?? 0})` },
    { id: "references", label: `References (${data?.reference_examples.length ?? 0})` },
    { id: "coverage", label: "Coverage Report" },
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="card">
        <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
          <div>
            <h2 style={{ margin: 0 }}>SAP CDS Technical Knowledge &amp; Template Explorer</h2>
            <div style={{ fontSize: 12, color: "#64748b", marginTop: 4 }}>
              {data?.offline_notice || "Documentation-verified & offline-tested registry explorer."}
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <select value={release} onChange={(e) => setRelease(e.target.value as "2023" | "2025")}>
              <option value="2023">S/4HANA 2023</option>
              <option value="2025">S/4HANA 2025</option>
            </select>
            <select value={layer} onChange={(e) => setLayer(e.target.value)}>
              {["ALL", "BASIC", "TEXT", "DIMENSION", "COMPOSITE", "CUBE", "CONSUMPTION", "DCL"].map((l) => (
                <option key={l} value={l}>{l === "ALL" ? "All CDS Layers" : l}</option>
              ))}
            </select>
            <select value={objectType} onChange={(e) => setObjectType(e.target.value)}>
              {["ALL", "VIEW_ENTITY", "DDIC_BASED_VIEW", "PROJECTION_VIEW", "ACCESS_CONTROL"].map((ot) => (
                <option key={ot} value={ot}>{ot === "ALL" ? "All Object Types" : ot}</option>
              ))}
            </select>
            <input
              type="text"
              placeholder="Search knowledge..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
        </div>

        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 12 }}>
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              className={tab === t.id ? "btn-primary" : "btn-secondary"}
              onClick={() => setTab(t.id)}
              style={{ padding: "6px 10px", fontSize: 12 }}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {error && <div className="card" style={{ borderColor: "#ef4444", color: "#b91c1c" }}>{error}</div>}
      {loading && <div className="card">Loading technical knowledge registries...</div>}

      {!loading && data && tab === "templates" && (
        <div className="grid-2" style={{ alignItems: "start" }}>
          <div className="card" style={{ maxHeight: 620, overflowY: "auto" }}>
            <h3 style={{ marginTop: 0 }}>Templates ({filterItems(data.templates).length})</h3>
            {filterItems(data.templates).map((t) => (
              <div
                key={t.template_id}
                onClick={() => setSelectedTemplate(t)}
                style={{
                  cursor: "pointer",
                  padding: 10,
                  marginBottom: 8,
                  borderRadius: 6,
                  border: selectedTemplate?.template_id === t.template_id ? "2px solid #2563eb" : "1px solid #cbd5e1",
                  background: selectedTemplate?.template_id === t.template_id ? "#eff6ff" : "#fff",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 600 }}>
                  <code>{t.template_id}</code>
                  <span style={{ fontSize: 11, color: t.generation_ready ? "#15803d" : "#b45309" }}>
                    {t.generation_ready ? "GEN-READY" : "INCOMPLETE"}
                  </span>
                </div>
                <div style={{ fontSize: 13 }}>{t.name}</div>
                <div style={{ fontSize: 11, color: "#475569" }}>
                  Layer: {t.cds_layer} | Releases: {(t.supported_sap_releases || []).join(", ")} | Live: {t.activation_evidence || "NOT_YET_SAP_ACTIVATED"}
                </div>
              </div>
            ))}
          </div>

          <div className="card">
            {selectedTemplate ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <h3 style={{ margin: 0 }}><code>{selectedTemplate.template_id}</code></h3>
                  <span style={{ fontSize: 11, padding: "2px 8px", borderRadius: 4, background: "#fef3c7", color: "#92400e" }}>
                    {selectedTemplate.activation_evidence || "NOT_YET_SAP_ACTIVATED_OFFLINE_ONLY"}
                  </span>
                </div>
                <p style={{ margin: 0, fontSize: 13 }}>{selectedTemplate.description}</p>
                <div style={{ fontSize: 12 }}>
                  <div><strong>Mandatory Annotations:</strong> <code>{(selectedTemplate.mandatory_annotations || []).join(", ") || "None"}</code></div>
                  <div><strong>Forbidden Annotations:</strong> <code>{(selectedTemplate.forbidden_annotations || []).join(", ") || "None"}</code></div>
                  <div><strong>Required Inputs:</strong> {(selectedTemplate.required_inputs || []).join(", ")}</div>
                  <div><strong>Known Errors:</strong> <code>{(selectedTemplate.known_errors || []).join(", ") || "None"}</code></div>
                  <div><strong>Functional Tests:</strong> {(selectedTemplate.functional_test_cases || []).join(" | ") || "See offline suite"}</div>
                </div>
                <div>
                  <strong>Complete Code Skeleton</strong>
                  <pre style={{ background: "#0f172a", color: "#e2e8f0", padding: 12, borderRadius: 6, overflow: "auto", maxHeight: 280, fontSize: 12 }}>
                    {selectedTemplate.code_skeleton}
                  </pre>
                </div>
                {selectedTemplate.invalid_examples?.length > 0 && (
                  <div>
                    <strong style={{ color: "#b91c1c" }}>Known Invalid Anti-Pattern Examples</strong>
                    <pre style={{ background: "#fef2f2", color: "#991b1b", padding: 10, borderRadius: 6, overflow: "auto", fontSize: 12 }}>
                      {selectedTemplate.invalid_examples.join("\n")}
                    </pre>
                  </div>
                )}
              </div>
            ) : <p>Select a template to inspect its contract.</p>}
          </div>
        </div>
      )}

      {!loading && data && tab === "annotations" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Annotations ({data.annotations.length} rule contracts | {data.consolidated_annotation_count} consolidated JSON records)</h3>
          {filterItems(data.annotations).map((a) => (
            <div key={a.rule_id} style={{ padding: 10, borderBottom: "1px solid #e2e8f0" }}>
              <div><strong><code>{a.rule_id}</code></strong> ({a.verification_status} | Scope: {a.metadata?.scope || "FIELD"})</div>
              <div style={{ fontSize: 13 }}>{a.description}</div>
              {a.syntax_template && <div style={{ fontSize: 12, color: "#15803d" }}>Syntax: <code>{a.syntax_template}</code></div>}
              {a.validation_logic && <div style={{ fontSize: 12, color: "#475569" }}>Validation: {a.validation_logic}</div>}
            </div>
          ))}
        </div>
      )}

      {!loading && data && tab === "formulas" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Formulas ({data.formulas.length})</h3>
          {filterItems(data.formulas).map((f) => (
            <div key={f.formula_id} style={{ padding: 10, borderBottom: "1px solid #e2e8f0" }}>
              <div><strong><code>{f.formula_id}</code> — {f.name}</strong> (Layer: {f.applicable_layer} | Agg: {f.aggregation_behavior})</div>
              <div style={{ fontSize: 13 }}>{f.business_definition}</div>
              <div style={{ fontSize: 12, color: "#0369a1" }}>Syntax: <code>{f.supported_syntax}</code></div>
            </div>
          ))}
        </div>
      )}

      {!loading && data && tab === "parameters" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Parameters ({data.parameters.length})</h3>
          {filterItems(data.parameters).map((p) => (
            <div key={p.parameter_name} style={{ padding: 10, borderBottom: "1px solid #e2e8f0" }}>
              <div><strong><code>{p.parameter_name} : {p.ddic_type}</code></strong> ({p.category} | Releases: {(p.supported_releases || []).join(", ")})</div>
              <div style={{ fontSize: 13 }}>{p.business_purpose}</div>
              <div style={{ fontSize: 12, color: "#15803d" }}>Forwarding: <code>{p.forwarding_pattern}</code></div>
            </div>
          ))}
        </div>
      )}

      {!loading && data && tab === "functions" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>CDS Functions ({data.functions.length})</h3>
          {filterItems(data.functions).map((fn) => (
            <div key={fn.name} style={{ padding: 10, borderBottom: "1px solid #e2e8f0" }}>
              <div><strong><code>{fn.name}</code></strong> — Contexts: {(fn.allowed_contexts || []).join(", ")}</div>
              <div style={{ fontSize: 13 }}>{fn.notes}</div>
              <div style={{ fontSize: 12, color: "#475569" }}>Args: <code>{JSON.stringify(fn.arg_types || fn.args)}</code> -&gt; <code>{fn.return_type}</code></div>
            </div>
          ))}
        </div>
      )}

      {!loading && data && tab === "casts" && (
        <div className="grid-2">
          <div className="card">
            <h3 style={{ marginTop: 0 }}>ABAP Data Types ({data.data_types.length})</h3>
            {filterItems(data.data_types).map((dt) => (
              <div key={dt.type_name} style={{ padding: 8, borderBottom: "1px solid #e2e8f0", fontSize: 13 }}>
                <strong><code>{dt.type_name}</code></strong> ({dt.category}) — {dt.notes}
              </div>
            ))}
          </div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>CAST Compatibility Matrix</h3>
            {Object.entries(data.cast_matrix).map(([srcType, targets]) => (
              <div key={srcType} style={{ padding: 8, borderBottom: "1px solid #e2e8f0", fontSize: 13 }}>
                <code>{srcType}</code> -&gt; <code>{Array.isArray(targets) ? targets.join(", ") : String(targets)}</code>
              </div>
            ))}
          </div>
        </div>
      )}

      {!loading && data && tab === "object_types" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>12 CDS Object Types</h3>
          {filterItems(data.object_types).map((ot) => (
            <div key={ot.object_type} style={{ padding: 10, borderBottom: "1px solid #e2e8f0" }}>
              <div><strong><code>{ot.object_type}</code> ({ot.cds_layer})</strong> — 2023: {ot.release_support?.["2023"]} | 2025: {ot.release_support?.["2025"]}</div>
              <div style={{ fontSize: 12, color: "#0369a1" }}><code>{ot.supported_definition_syntax}</code></div>
              <div style={{ fontSize: 12, color: "#b91c1c" }}>Forbidden: {(ot.forbidden_annotations || []).join(", ")}</div>
            </div>
          ))}
        </div>
      )}

      {!loading && data && tab === "errors" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Known Activation Error Catalog ({data.errors.length})</h3>
          {filterItems(data.errors).map((e) => (
            <div key={e.error_id} style={{ padding: 10, borderBottom: "1px solid #e2e8f0" }}>
              <div><strong><code>{e.error_id}</code></strong> ({e.category} | AutoFix: {String(e.auto_fix_eligible)})</div>
              <div style={{ fontSize: 13 }}>{e.actual_message}</div>
              <div style={{ fontSize: 12, color: "#15803d" }}>Prevention: {e.prevention_rule}</div>
            </div>
          ))}
        </div>
      )}

      {!loading && data && tab === "references" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Reference Examples</h3>
          <div style={{ padding: 8, marginBottom: 10, background: "#fef3c7", borderRadius: 6, fontSize: 12 }}>
            External ZIP archives: Sales Performance-1.zip present={String(data.external_archives_present["Sales Performance-1.zip"])} | Collections_Spec_Package.zip present={String(data.external_archives_present["Collections_Spec_Package.zip"])}
          </div>
          {data.reference_examples.map((rf) => (
            <div key={rf.relative_path} style={{ marginBottom: 12 }}>
              <strong><code>{rf.relative_path}</code></strong> ({rf.size_bytes} bytes)
              <pre style={{ background: "#0f172a", color: "#e2e8f0", padding: 10, borderRadius: 6, overflow: "auto", maxHeight: 220, fontSize: 12 }}>{rf.preview}</pre>
            </div>
          ))}
        </div>
      )}

      {!loading && coverage && tab === "coverage" && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Knowledge &amp; Template Coverage Report</h3>
          <pre style={{ background: "#0f172a", color: "#e2e8f0", padding: 12, borderRadius: 6, overflow: "auto", maxHeight: 520, fontSize: 12 }}>
            {JSON.stringify(coverage, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
