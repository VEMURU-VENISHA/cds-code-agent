import React, { useMemo, useState } from "react";
import { apiClient } from "../api/client";

const SAP_TABLE_RE = /^[A-Z][A-Z0-9_/]{1,29}$/;

export function parseTableTokensClient(raw: string): {
  valid: string[];
  invalid: string[];
  duplicatesRemoved: number;
} {
  const tokens = raw
    .split(/[\s,;|\t\r\n]+/)
    .map((t) => t.trim().toUpperCase())
    .filter(Boolean);
  const valid: string[] = [];
  const invalid: string[] = [];
  const seen = new Set<string>();
  let dupCount = 0;

  for (const tok of tokens) {
    if (!SAP_TABLE_RE.test(tok)) {
      if (!invalid.includes(tok)) invalid.push(tok);
      continue;
    }
    if (seen.has(tok)) {
      dupCount += 1;
      continue;
    }
    seen.add(tok);
    valid.push(tok);
  }
  return { valid, invalid, duplicatesRemoved: dupCount };
}

interface TableListInputProps {
  tables: string[];
  onChange: (nextTables: string[]) => void;
}

export const TableListInput: React.FC<TableListInputProps> = ({ tables, onChange }) => {
  const [rawText, setRawText] = useState(tables.join("\n"));
  const [addInput, setAddInput] = useState("");
  const [uploadError, setUploadError] = useState<string | null>(null);

  const parsed = useMemo(() => parseTableTokensClient(rawText), [rawText]);

  const handleTextChange = (val: string) => {
    setRawText(val);
    const p = parseTableTokensClient(val);
    onChange(p.valid);
  };

  const handleAddSingle = () => {
    const clean = addInput.trim().toUpperCase();
    if (!clean) return;
    const merged = Array.from(new Set([...tables, ...parseTableTokensClient(clean).valid]));
    onChange(merged);
    setRawText(merged.join("\n"));
    setAddInput("");
  };

  const handleRemove = (name: string) => {
    const next = tables.filter((t) => t !== name);
    onChange(next);
    setRawText(next.join("\n"));
  };

  const handleFileUpload = async (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    setUploadError(null);
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let bin = "";
      for (let i = 0; i < bytes.length; i += 1) {
        bin += String.fromCharCode(bytes[i]);
      }
      const b64 = btoa(bin);
      const res = await apiClient.uploadTablesFile(file.name, b64);
      const merged = Array.from(new Set([...tables, ...res.valid_tables]));
      onChange(merged);
      setRawText(merged.join("\n"));
    } catch (e) {
      setUploadError((e as Error).message);
    }
  };

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
        <label style={{ marginBottom: 0 }}>
          Available SAP Tables ({tables.length} valid{parsed.duplicatesRemoved > 0 ? `, ${parsed.duplicatesRemoved} duplicates removed` : ""})
        </label>
        <label style={{ marginBottom: 0, fontSize: 12, fontWeight: 500, cursor: "pointer", color: "#1d4ed8" }}>
          Upload CSV / TXT / XLSX
          <input
            type="file"
            accept=".csv,.txt,.xlsx"
            onChange={handleFileUpload}
            style={{ display: "none" }}
          />
        </label>
      </div>
      <textarea
        value={rawText}
        onChange={(e) => handleTextChange(e.target.value)}
        placeholder="Paste SAP table names (comma, newline, space, or Excel column paste), e.g. VBRK, VBRP, KNA1, MARA, MAKT, T001..."
        style={{ minHeight: 110, fontFamily: "Consolas, monospace" }}
      />
      <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
        <input
          value={addInput}
          onChange={(e) => setAddInput(e.target.value)}
          placeholder="Add single SAP table (e.g. VBAP)"
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              handleAddSingle();
            }
          }}
        />
        <button type="button" className="btn-secondary" onClick={handleAddSingle}>
          Add Table
        </button>
      </div>
      {parsed.invalid.length > 0 && (
        <div className="alert-error" style={{ marginTop: 8 }}>
          Invalid SAP table name(s): {parsed.invalid.join(", ")}
        </div>
      )}
      {uploadError && (
        <div className="alert-error" style={{ marginTop: 8 }}>
          File upload failed: {uploadError}
        </div>
      )}
      {tables.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 10 }}>
          {tables.map((t) => (
            <span
              key={t}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
                background: "#eff6ff",
                color: "#1e40af",
                border: "1px solid #bfdbfe",
                borderRadius: 999,
                padding: "2px 10px",
                fontSize: 12,
                fontWeight: 600,
              }}
            >
              {t}
              <button
                type="button"
                onClick={() => handleRemove(t)}
                style={{
                  border: "none",
                  background: "transparent",
                  cursor: "pointer",
                  color: "#1e40af",
                  fontWeight: 700,
                  padding: 0,
                }}
                aria-label={`Remove ${t}`}
              >
                ×
              </button>
            </span>
          ))}
        </div>
      )}
    </div>
  );
};
