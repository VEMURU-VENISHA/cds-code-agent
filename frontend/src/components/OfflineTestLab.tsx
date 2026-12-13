import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import type { OfflineLabFixture } from "../types/api";

export function OfflineTestLab() {
  const [fixtures, setFixtures] = useState<OfflineLabFixture[]>([]);
  const [fixtureId, setFixtureId] = useState("SALES_PERFORMANCE");
  const [release, setRelease] = useState<"2023" | "2025">("2023");
  const [mode, setMode] = useState("DETERMINISTIC");
  const [runResult, setRunResult] = useState<Record<string, any> | null>(null);
  const [mutationResult, setMutationResult] = useState<Record<string, any> | null>(null);
  const [mathResult, setMathResult] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiClient.listOfflineLabFixtures().then((r) => setFixtures(r.fixtures)).catch((e) => setError(String(e)));
  }, []);

  const executeRun = async () => {
    setLoading(true);
    setError(null);
    try {
      setRunResult(await apiClient.runOfflineLab({ fixture_id: fixtureId, sap_release: release, mode }));
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  };

  const executeMutations = async () => {
    setLoading(true);
    setError(null);
    try {
      setMutationResult(await apiClient.runOfflineLabMutations(release));
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  };

  const executeMath = async () => {
    setLoading(true);
    setError(null);
    try {
      setMathResult(await apiClient.runOfflineLabMath());
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="card" style={{ borderColor: "#f59e0b", background: "#fffbeb" }}>
        <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
          <div>
            <span style={{ background: "#f59e0b", color: "#0f172a", padding: "3px 8px", borderRadius: 4, fontWeight: 700, fontSize: 11 }}>
              OFFLINE TEST LAB — NO SAP S3D CONNECTION OR DEPLOYMENT
            </span>
            <h2 style={{ margin: "8px 0 4px 0" }}>Offline CDS Generation, 20-Stage Validation &amp; Mutation Sandbox</h2>
            <div style={{ fontSize: 12, color: "#475569" }}>
              Synthetic fixture sandbox strictly isolated from SAP S3D. Deployment is permanently blocked here.
            </div>
          </div>
          <code style={{ background: "#1e293b", color: "#fde047", padding: "4px 10px", borderRadius: 4, fontSize: 12 }}>
            DEPLOYMENT_ALLOWED: FALSE
          </code>
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 12 }}>
          <select value={release} onChange={(e) => setRelease(e.target.value as "2023" | "2025")}>
            <option value="2023">S/4HANA 2023</option>
            <option value="2025">S/4HANA 2025</option>
          </select>
          <select value={fixtureId} onChange={(e) => setFixtureId(e.target.value)}>
            {fixtures.map((f) => (
              <option key={f.fixture_id} value={f.fixture_id}>
                {f.title} ({f.table_name})
              </option>
            ))}
          </select>
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="DETERMINISTIC">Deterministic Rendering + Prompt Preview</option>
            <option value="PROMPT_PREVIEW">Prompt &amp; Context Preview Only</option>
            <option value="GEMINI_OFFLINE_FIXTURE">Gemini (Synthetic Fixture Mode)</option>
          </select>
          <button type="button" className="btn-primary" disabled={loading} onClick={executeRun}>
            Run Offline Experiment
          </button>
          <button type="button" className="btn-secondary" disabled={loading} onClick={executeMutations}>
            Run 16 Negative Mutations
          </button>
          <button type="button" className="btn-secondary" disabled={loading} onClick={executeMath}>
            Run Formula Math Suite
          </button>
        </div>
      </div>

      {error && <div className="card" style={{ borderColor: "#ef4444", color: "#b91c1c" }}>{error}</div>}

      {runResult && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>
            Fixture: {runResult.fixture_id} | Release: {runResult.sap_release} | 20-Stage Passed:{" "}
            {String(runResult.validation_20_stage?.passed)} | SAP_VERIFIED: {String(runResult.SAP_VERIFIED)}
          </h3>
          <div className="grid-2">
            {(runResult.artifacts || []).map((a: Record<string, any>) => (
              <div key={a.object_name} style={{ border: "1px solid #cbd5e1", borderRadius: 6, padding: 10 }}>
                <strong><code>{a.object_name}</code> ({a.cds_layer})</strong>
                <pre style={{ background: "#0f172a", color: "#86efac", padding: 10, borderRadius: 6, overflow: "auto", maxHeight: 220, fontSize: 11 }}>
                  {a.ddl_source}
                </pre>
              </div>
            ))}
          </div>
        </div>
      )}

      {mutationResult && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>
            Mutation Negative Suite — Caught {mutationResult.mutations_caught}/{mutationResult.total_mutations} ({mutationResult.catch_rate}%)
          </h3>
          <div className="grid-2">
            {(mutationResult.results || []).map((m: Record<string, any>) => (
              <div key={m.mutation_id} style={{ padding: 8, border: "1px solid #cbd5e1", borderRadius: 6, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <div>
                  <code>{m.mutation_id}</code> — {m.description}
                </div>
                <strong style={{ color: m.caught ? "#15803d" : "#b91c1c" }}>{m.caught ? "CAUGHT" : "MISSED"}</strong>
              </div>
            ))}
          </div>
        </div>
      )}

      {mathResult && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>
            Synthetic Mathematical Formula Verification — Passed: {String(mathResult.passed)} (Offline Math Only)
          </h3>
          <div className="grid-2">
            {(mathResult.checks || []).map((c: Record<string, any>) => (
              <div key={c.name} style={{ padding: 8, border: "1px solid #cbd5e1", borderRadius: 6, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <div>
                  <code>{c.name}</code>
                  <div style={{ fontSize: 11, color: "#475569" }}>Expected: {JSON.stringify(c.expected)} | Actual: {JSON.stringify(c.actual)}</div>
                </div>
                <strong style={{ color: c.passed ? "#15803d" : "#b91c1c" }}>{c.passed ? "PASS" : "FAIL"}</strong>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
