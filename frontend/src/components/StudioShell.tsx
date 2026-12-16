import React, { useEffect, useRef, useState } from "react";
import type {
  GeminiConnectionResult,
  SAPConnectionResult,
  SAPStatusSummary,
  WorkflowSessionResponse,
} from "../types/api";
import type { ScreenDef } from "./VerticalWorkflowStepper";
import {
  VISIBLE_STAGES,
  deriveVisibleStageStatus,
  getVisibleStageForScreen,
  resolveTargetScreenForVisibleStage,
} from "../config/workflowStages";

export type StudioNavView = "workflow" | "explorer" | "inspector" | "lab" | "connection";

interface StudioShellProps {
  activeView: StudioNavView;
  onSelectView: (view: StudioNavView) => void;
  sapStatus: SAPStatusSummary | null;
  sapConnTest: SAPConnectionResult | null;
  geminiConnTest: GeminiConnectionResult | null;
  sapRelease: "2023" | "2025";
  workflowName?: string;
  screens: ScreenDef[];
  workflow: WorkflowSessionResponse | null;
  activeScreen: number;
  onSelectScreen: (id: number) => void;
  onNewWorkflow: () => void;
  children: React.ReactNode;
}

const VIEW_TITLES: Record<StudioNavView, string> = {
  workflow: "Active Workflow",
  explorer: "Knowledge & Templates",
  inspector: "Generation Context Inspector",
  lab: "Offline Test Lab",
  connection: "Connection Details",
};

const STEP_STATUS: Record<string, { dot: string; color: string; label: string }> = {
  SUCCESS: { dot: "✓", color: "#22C55E", label: "Completed" },
  SUCCESS_WITH_WARNINGS: { dot: "!", color: "#F59E0B", label: "Completed with warnings" },
  RUNNING: { dot: "◌", color: "#60A5FA", label: "Running" },
  PENDING: { dot: "○", color: "#94A3B8", label: "Pending" },
  BLOCKED: { dot: "✕", color: "#EF4444", label: "Blocked" },
  FAILED: { dot: "✕", color: "#EF4444", label: "Failed" },
  WAITING_FOR_REQUIREMENT_APPROVAL: { dot: "◷", color: "#F59E0B", label: "Awaiting approval" },
  WAITING_FOR_DEPLOYMENT_APPROVAL: { dot: "◷", color: "#F59E0B", label: "Awaiting approval" },
  SKIPPED: { dot: "–", color: "#94A3B8", label: "Skipped" },
};

export const StudioShell: React.FC<StudioShellProps> = ({
  activeView,
  onSelectView,
  sapStatus,
  sapConnTest,
  geminiConnTest,
  sapRelease,
  workflowName,
  screens,
  workflow,
  activeScreen,
  onSelectScreen,
  onNewWorkflow,
  children,
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const toolsRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    document.documentElement.removeAttribute("data-theme");
  }, []);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (toolsRef.current && !toolsRef.current.contains(e.target as Node)) {
        setToolsOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const sapConnected = Boolean(sapConnTest?.connected);
  const geminiReady = geminiConnTest ? Boolean(geminiConnTest.connected) : sapStatus?.gemini_status === "READY";
  const readOnly = sapStatus?.sap_live_read_only !== false;

  const completedCount = VISIBLE_STAGES.filter((vs) => {
    const st = deriveVisibleStageStatus(vs, workflow);
    return st === "SUCCESS" || st === "SUCCESS_WITH_WARNINGS";
  }).length;
  const pct = Math.round((completedCount / VISIBLE_STAGES.length) * 100);
  const activeVisibleId = getVisibleStageForScreen(activeScreen)?.id;

  return (
    <div className="studio-shell">
      <aside className={`studio-sidebar ${collapsed ? "collapsed" : ""}`}>
        <div className="studio-brand">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#60A5FA" strokeWidth="2">
            <ellipse cx="12" cy="5" rx="9" ry="3" />
            <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" />
            <path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3" />
          </svg>
          {!collapsed && (
            <div>
              <div className="studio-brand-title">CDS Intelligence Studio</div>
              <div className="studio-brand-sub">SAP S/4HANA Design &amp; Gen</div>
            </div>
          )}
        </div>

        <div className="studio-nav-section">
          {!collapsed && <div className="studio-nav-label">Workspace</div>}
          <button
            type="button"
            className="studio-nav-btn"
            onClick={onNewWorkflow}
            title="New Workflow"
          >
            <span>+</span>
            {!collapsed && <span>New Workflow</span>}
          </button>
        </div>

        <div className="studio-nav-section" style={{ flex: 1, overflowY: "auto" }}>
          {!collapsed && (
            <>
              <div className="studio-nav-label" style={{ display: "flex", justifyContent: "space-between" }}>
                <span>Workflow Steps</span>
                <span>{pct}%</span>
              </div>
              <div className="studio-wf-progress" style={{ margin: "0 8px 8px" }}>
                <div className="studio-wf-progress-bar" style={{ width: `${pct}%` }} />
              </div>
            </>
          )}
          {VISIBLE_STAGES.map((vs) => {
            const st = deriveVisibleStageStatus(vs, workflow);
            const meta = STEP_STATUS[st] || STEP_STATUS.PENDING;
            const isSelected = activeView === "workflow" && activeVisibleId === vs.id;
            return (
              <button
                key={vs.id}
                type="button"
                className={`studio-sidebar-step ${isSelected ? "active" : ""}`}
                onClick={() => onSelectScreen(resolveTargetScreenForVisibleStage(vs, workflow))}
                title={`${vs.label} (${meta.label})`}
              >
                <span style={{ color: meta.color, fontWeight: 700, width: 14, textAlign: "center", flexShrink: 0 }}>
                  {meta.dot}
                </span>
                {!collapsed && <span className="studio-sidebar-step-label">{vs.label}</span>}
              </button>
            );
          })}
        </div>

        <div style={{ padding: "10px", borderTop: "1px solid #1E293B" }}>
          <button
            type="button"
            className="studio-nav-btn"
            onClick={() => setCollapsed((c) => !c)}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            <span>{collapsed ? "»" : "«"}</span>
            {!collapsed && <span>Collapse Sidebar</span>}
          </button>
        </div>
      </aside>

      <div className="studio-main">
        <header className="studio-header">
          <div className="studio-header-left">
            <h1 className="studio-header-title">{VIEW_TITLES[activeView]}</h1>
            {workflowName && <span className="studio-pill">{workflowName}</span>}
          </div>

          <div className="studio-header-pills">
            <span className={`studio-pill ${sapConnected ? "ok" : "err"}`}>
              {sapConnected ? "SAP Connected" : "SAP Disconnected"}
            </span>
            <span className="studio-pill">S/4HANA {sapRelease}</span>
            <span className={`studio-pill ${geminiReady ? "ok" : "warn"}`}>
              Gemini {geminiConnTest ? (geminiReady ? "Ready" : "Unavailable") : (geminiReady ? "Ready" : "Not Tested")}
            </span>
            <span className={`studio-pill ${readOnly ? "ok" : "err"}`}>
              {readOnly ? "Read-Only" : "Write Enabled"}
            </span>
            <div ref={toolsRef} style={{ position: "relative" }}>
              <button
                type="button"
                className="studio-icon-btn"
                onClick={() => setToolsOpen((o) => !o)}
              >
                Tools ▾
              </button>
              {toolsOpen && (
                <div className="studio-tools-menu">
                  <button
                    type="button"
                    className={`studio-tools-item ${activeView === "explorer" ? "active" : ""}`}
                    onClick={() => {
                      onSelectView("explorer");
                      setToolsOpen(false);
                    }}
                  >
                    Knowledge &amp; Templates
                  </button>
                  <button
                    type="button"
                    className={`studio-tools-item ${activeView === "inspector" ? "active" : ""}`}
                    onClick={() => {
                      onSelectView("inspector");
                      setToolsOpen(false);
                    }}
                  >
                    Generation Context Inspector
                  </button>
                  <button
                    type="button"
                    className={`studio-tools-item ${activeView === "lab" ? "active" : ""}`}
                    onClick={() => {
                      onSelectView("lab");
                      setToolsOpen(false);
                    }}
                  >
                    Offline Test Lab
                  </button>
                  <button
                    type="button"
                    className={`studio-tools-item ${activeView === "connection" ? "active" : ""}`}
                    onClick={() => {
                      onSelectView("connection");
                      setToolsOpen(false);
                    }}
                  >
                    Connection Details
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="studio-content">{children}</main>
      </div>
    </div>
  );
};
