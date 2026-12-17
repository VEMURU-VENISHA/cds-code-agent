import type { WorkflowSessionResponse } from "../types/api";

export interface VisibleStageDef {
  id: number;
  label: string;
  backendStages: string[];
  screenIds: number[];
  primaryScreenId: number;
}

export const VISIBLE_STAGES: VisibleStageDef[] = [
  {
    id: 1,
    label: "1. Business Requirement",
    backendStages: ["input_received"],
    screenIds: [1],
    primaryScreenId: 1,
  },
  {
    id: 2,
    label: "2. Requirement Analysis",
    backendStages: ["release_verification", "requirement_analysis"],
    screenIds: [2, 3],
    primaryScreenId: 3,
  },
  {
    id: 3,
    label: "3. CDS Architecture",
    backendStages: [
      "table_metadata_extraction",
      "table_selection",
      "field_mapping",
      "relationship_discovery",
      "parameter_planning",
      "architecture_planning",
    ],
    screenIds: [4, 5, 6, 7, 8, 9],
    primaryScreenId: 9,
  },
  {
    id: 4,
    label: "4. Architecture Approval",
    backendStages: ["waiting_for_requirement_approval"],
    screenIds: [10],
    primaryScreenId: 10,
  },
  {
    id: 5,
    label: "5. Generated CDS Code",
    backendStages: ["template_selection", "llm_generation", "final_code_review"],
    screenIds: [11, 12, 13],
    primaryScreenId: 13,
  },
  {
    id: 6,
    label: "6. Validation",
    backendStages: ["cross_layer_validation"],
    screenIds: [14],
    primaryScreenId: 14,
  },
  {
    id: 7,
    label: "7. SAP Deployment",
    backendStages: ["waiting_for_deployment_approval", "sap_activation"],
    screenIds: [15, 16],
    primaryScreenId: 15,
  },
  {
    id: 8,
    label: "8. Final Summary",
    backendStages: ["functional_validation", "completed"],
    screenIds: [17, 18],
    primaryScreenId: 18,
  },
];

export function deriveVisibleStageStatus(
  stageDef: VisibleStageDef,
  workflow: WorkflowSessionResponse | null
): string {
  if (!workflow?.stages) return "PENDING";
  const statuses = stageDef.backendStages.map((s) => workflow.stages[s]?.status || "PENDING");
  if (statuses.some((s) => s === "FAILED")) return "FAILED";
  if (statuses.some((s) => s === "BLOCKED")) return "BLOCKED";
  if (statuses.some((s) => s === "RUNNING")) return "RUNNING";
  if (statuses.some((s) => s === "WAITING_FOR_REQUIREMENT_APPROVAL")) {
    return "WAITING_FOR_REQUIREMENT_APPROVAL";
  }
  if (statuses.some((s) => s === "WAITING_FOR_DEPLOYMENT_APPROVAL")) {
    return "WAITING_FOR_DEPLOYMENT_APPROVAL";
  }
  if (stageDef.id === 7) {
    const actStatus = String(
      (workflow.context?.final_output_summary as Record<string, unknown> | undefined)?.sap_activation_status || ""
    ).toUpperCase();
    if (actStatus === "SAP_ACTIVATION_PENDING") {
      return "WAITING_FOR_DEPLOYMENT_APPROVAL";
    }
  }
  if (statuses.every((s) => s === "SUCCESS" || s === "SUCCESS_WITH_WARNINGS" || s === "SKIPPED")) {
    if (statuses.some((s) => s === "SUCCESS_WITH_WARNINGS")) return "SUCCESS_WITH_WARNINGS";
    if (statuses.some((s) => s === "SUCCESS")) return "SUCCESS";
    return "SKIPPED";
  }
  return "PENDING";
}

export function getVisibleStageForScreen(screenId: number): VisibleStageDef | undefined {
  return VISIBLE_STAGES.find((vs) => vs.screenIds.includes(screenId));
}

export function resolveTargetScreenForVisibleStage(
  stageDef: VisibleStageDef,
  workflow: WorkflowSessionResponse | null
): number {
  if (stageDef.id === 5) {
    return stageDef.primaryScreenId;
  }
  if (workflow?.stages) {
    for (let i = 0; i < stageDef.backendStages.length; i += 1) {
      const st = workflow.stages[stageDef.backendStages[i]]?.status;
      if (st === "FAILED" || st === "BLOCKED") {
        return stageDef.screenIds[i] ?? stageDef.primaryScreenId;
      }
    }
  }
  return stageDef.primaryScreenId;
}
