import React from "react";
import type { CheckStatus } from "../types/api";

const COLORS: Record<string, { bg: string; fg: string; border: string }> = {
  PASS: { bg: "#e8f7ee", fg: "#146c35", border: "#9bd7b2" },
  GENERATED: { bg: "#e8f7ee", fg: "#146c35", border: "#9bd7b2" },
  READY: { bg: "#e8f7ee", fg: "#146c35", border: "#9bd7b2" },
  COMPATIBLE: { bg: "#e8f7ee", fg: "#146c35", border: "#9bd7b2" },
  FAIL: { bg: "#fdecec", fg: "#b42318", border: "#f5b5b0" },
  DOMAIN_MISMATCH: { bg: "#fdecec", fg: "#b42318", border: "#f5b5b0" },
  WARNING: { bg: "#fff8e6", fg: "#9a6700", border: "#f2cf7e" },
  GENERATED_WITH_WARNINGS: { bg: "#fff8e6", fg: "#9a6700", border: "#f2cf7e" },
  REVIEW_REQUIRED: { bg: "#fff8e6", fg: "#9a6700", border: "#f2cf7e" },
  NOT_READY_WARNINGS: { bg: "#fff8e6", fg: "#9a6700", border: "#f2cf7e" },
  PARTIAL: { bg: "#fff8e6", fg: "#9a6700", border: "#f2cf7e" },
  NOT_RUN: { bg: "#f2f4f7", fg: "#475467", border: "#d0d5dd" },
  BLOCKED: { bg: "#f9eefb", fg: "#69278c", border: "#d6a9e3" },
  BLOCKED_READ_ONLY: { bg: "#f9eefb", fg: "#69278c", border: "#d6a9e3" },
};

export const StatusBadge: React.FC<{ status: CheckStatus | string }> = ({ status }) => {
  const style = COLORS[status] || COLORS.NOT_RUN;
  return (
    <span
      style={{
        display: "inline-block",
        padding: "2px 8px",
        borderRadius: "999px",
        fontSize: "12px",
        fontWeight: 600,
        backgroundColor: style.bg,
        color: style.fg,
        border: `1px solid ${style.border}`,
      }}
    >
      {status}
    </span>
  );
};
