import React from "react";

const COLORS: Record<string, { bg: string; fg: string; border: string }> = {
  PASS: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  SUCCESS: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  COMPLETED: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  GENERATED: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  READY: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  COMPATIBLE: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  VERIFIED: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  DEPLOYED: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  CREATE_BASIC: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  REUSE_CDS: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  SUPPORTING_SOURCE: { bg: "#eff8ff", fg: "#175cd3", border: "#b2ddff" },
  FAIL: { bg: "#fef3f2", fg: "#b42318", border: "#fecdca" },
  FAILED: { bg: "#fef3f2", fg: "#b42318", border: "#fecdca" },
  NOT_FOUND: { bg: "#fef3f2", fg: "#b42318", border: "#fecdca" },
  DOMAIN_MISMATCH: { bg: "#fef3f2", fg: "#b42318", border: "#fecdca" },
  WARNING: { bg: "#fffaeb", fg: "#b54708", border: "#fedf89" },
  SUCCESS_WITH_WARNINGS: { bg: "#fffaeb", fg: "#b54708", border: "#fedf89" },
  OFFLINE_TARGET_ONLY: { bg: "#fffaeb", fg: "#b54708", border: "#fedf89" },
  RELEASE_MISMATCH: { bg: "#fef3f2", fg: "#b42318", border: "#fecdca" },
  INCOMPLETE: { bg: "#fffaeb", fg: "#b54708", border: "#fedf89" },
  CONDITIONAL: { bg: "#fffaeb", fg: "#b54708", border: "#fedf89" },
  PARTIALLY_DEPLOYED: { bg: "#fffaeb", fg: "#b54708", border: "#fedf89" },
  WAITING_FOR_REQUIREMENT_APPROVAL: { bg: "#fffaeb", fg: "#b54708", border: "#fedf89" },
  WAITING_FOR_DEPLOYMENT_APPROVAL: { bg: "#fffaeb", fg: "#b54708", border: "#fedf89" },
  WAITING_FOR_APPROVAL: { bg: "#fffaeb", fg: "#b54708", border: "#fedf89" },
  VERIFICATION_PENDING: { bg: "#f4f3ff", fg: "#5925dc", border: "#d9d6fe" },
  SAP_ACTIVATION_PENDING: { bg: "#fffaeb", fg: "#b54708", border: "#fedf89" },
  SAP_ACTIVATED: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  ACTIVATED_SOURCE_VERIFIED: { bg: "#ecfdf3", fg: "#067647", border: "#abefc6" },
  OUT_OF_SCOPE: { bg: "#f2f4f7", fg: "#475467", border: "#d0d5dd" },
  SAC_VERIFICATION_PENDING: { bg: "#f4f3ff", fg: "#5925dc", border: "#d9d6fe" },
  NOT_RUN: { bg: "#f2f4f7", fg: "#344054", border: "#d0d5dd" },
  PENDING: { bg: "#f2f4f7", fg: "#344054", border: "#d0d5dd" },
  SKIPPED: { bg: "#f2f4f7", fg: "#475467", border: "#d0d5dd" },
  EXCLUDE: { bg: "#f2f4f7", fg: "#475467", border: "#d0d5dd" },
  BLOCKED: { bg: "#f4f3ff", fg: "#5925dc", border: "#d9d6fe" },
  UNRESOLVED: { bg: "#fef3f2", fg: "#b42318", border: "#fecdca" },
  BLOCKED_READ_ONLY: { bg: "#f4f3ff", fg: "#5925dc", border: "#d9d6fe" },
};

export const StatusBadge: React.FC<{ status?: string | null }> = ({ status }) => {
  const key = (status || "NOT_RUN").toUpperCase();
  const c = COLORS[key] || COLORS.NOT_RUN;
  return (
    <span
      style={{
        display: "inline-block",
        padding: "2px 10px",
        borderRadius: 999,
        fontSize: 12,
        fontWeight: 600,
        backgroundColor: c.bg,
        color: c.fg,
        border: `1px solid ${c.border}`,
      }}
    >
      {key}
    </span>
  );
};
