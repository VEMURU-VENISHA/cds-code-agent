import React, { useEffect, useState } from "react";
import type { WorkflowSessionResponse } from "../types/api";

export interface ScreenDef {
  id: number;
  label: string;
  stage: string;
}

interface PhaseGroup {
  id: number;
  title: string;
  screenIds: number[];
}

const PHASES: PhaseGroup[] = [
  { id: 1, title: "Phase 1 — Requirement Analysis", screenIds: [1, 2, 3] },
  { id: 2, title: "Phase 2 — Source Discovery", screenIds: [4, 5] },
  { id: 3, title: "Phase 3 — Data Modeling", screenIds: [6, 7, 8] },
  { id: 4, title: "Phase 4 — Architecture Planning", screenIds: [9, 10] },
  { id: 5, title: "Phase 5 — Knowledge Retrieval", screenIds: [11] },
  { id: 6, title: "Phase 6 — Code Generation", screenIds: [12, 13] },
  { id: 7, title: "Phase 7 — Validation", screenIds: [14] },
  { id: 8, title: "Phase 8 — Deployment", screenIds: [15, 16, 17, 18] },
];

const STATUS_LABELS: Record<string, { label: string; color: string; dot: string }> = {
  SUCCESS: { label: "Completed", color: "#16A34A", dot: "✓" },
  SUCCESS_WITH_WARNINGS: { label: "Warnings", color: "#D97706", dot: "!" },
  RUNNING: { label: "Running", color: "#2563EB", dot: "◌" },
  PENDING: { label: "Pending", color: "#64748B", dot: "○" },
  BLOCKED: { label: "Blocked", color: "#DC2626", dot: "■" },
  FAILED: { label: "Failed", color: "#DC2626", dot: "✕" },
  WAITING_FOR_REQUIREMENT_APPROVAL: { label: "Awaiting approval", color: "#D97706", dot: "◷" },
  WAITING_FOR_DEPLOYMENT_APPROVAL: { label: "Awaiting approval", color: "#D97706", dot: "◷" },
  SKIPPED: { label: "Skipped", color: "#64748B", dot: "–" },
};

interface VerticalWorkflowStepperProps {
  screens: ScreenDef[];
  workflow: WorkflowSessionResponse | null;
  activeScreen: number;
  onSelectScreen: (id: number) => void;
}

export const VerticalWorkflowStepper: React.FC<VerticalWorkflowStepperProps> = ({
  screens,
  workflow,
  activeScreen,
  onSelectScreen,
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [expandedPhases, setExpandedPhases] = useState<Record<number, boolean>>({ 1: true });

  const byId = Object.fromEntries(screens.map((s) => [s.id, s]));

  useEffect(() => {
    const activePhase = PHASES.find((p) => p.screenIds.includes(activeScreen));
    if (activePhase) {
      setExpandedPhases((prev) => ({ ...prev, [activePhase.id]: true }));
    }
  }, [activeScreen]);

  const stages = workflow?.stages || {};
  const completedCount = screens.filter((s) => {
    const st = stages[s.stage]?.status;
    return st === "SUCCESS" || st === "SUCCESS_WITH_WARNINGS";
  }).length;
  const pct = Math.round((completedCount / screens.length) * 100);

  if (collapsed) {
    return (
      <aside className="studio-wf-panel collapsed">
        <button
          type="button"
          className="studio-icon-btn"
          onClick={() => setCollapsed(false)}
          title="Expand workflow steps"
        >
          →
        </button>
      </aside>
    );
  }

  return (
    <aside className="studio-wf-panel">
      <div className="studio-wf-header">
        <div>
          <div style={{ fontSize: 12, fontWeight: 700 }}>Workflow Steps</div>
          <div style={{ fontSize: 11, color: "var(--studio-text-secondary)" }}>
            {completedCount}/{screens.length} completed ({pct}%)
          </div>
        </div>
        <button
          type="button"
          className="studio-icon-btn"
          onClick={() => setCollapsed(true)}
          title="Collapse workflow steps"
        >
          ←
        </button>
      </div>

      <div className="studio-wf-progress">
        <div className="studio-wf-progress-bar" style={{ width: `${pct}%` }} />
      </div>

      <div className="studio-wf-phases">
        {PHASES.map((phase) => {
          const isOpen = Boolean(expandedPhases[phase.id]);
          const doneInPhase = phase.screenIds.filter((id) => {
            const st = stages[byId[id]?.stage]?.status;
            return st === "SUCCESS" || st === "SUCCESS_WITH_WARNINGS";
          }).length;
          return (
            <div key={phase.id} className="studio-wf-phase">
              <button
                type="button"
                className="studio-wf-phase-btn"
                onClick={() => setExpandedPhases((p) => ({ ...p, [phase.id]: !isOpen }))}
              >
                <span>{phase.title}</span>
                <span style={{ fontSize: 11, color: "var(--studio-text-secondary)" }}>
                  {doneInPhase}/{phase.screenIds.length} {isOpen ? "▾" : "▸"}
                </span>
              </button>
              {isOpen && (
                <div className="studio-wf-steps">
                  {phase.screenIds.map((id) => {
                    const scr = byId[id];
                    if (!scr) return null;
                    const st = stages[scr.stage]?.status || "PENDING";
                    const meta = STATUS_LABELS[st] || STATUS_LABELS.PENDING;
                    const isActive = activeScreen === id;
                    return (
                      <button
                        key={id}
                        type="button"
                        className={`studio-wf-step ${isActive ? "active" : ""}`}
                        onClick={() => onSelectScreen(id)}
                      >
                        <span style={{ color: meta.color, fontWeight: 700, width: 14, textAlign: "center" }}>
                          {meta.dot}
                        </span>
                        <span style={{ flex: 1, textAlign: "left" }}>{scr.label}</span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </aside>
  );
};
