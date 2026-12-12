import React from "react";

interface Props {
  code: string;
  filename: string;
}

const KEYWORDS =
  /\b(define|view|entity|with|parameters|as|select|from|join|inner|left|outer|association|to|on|key|where|and|or|case|when|then|else|end|cast|currency_conversion|unit_conversion|division|coalesce|sum|min|max|count)\b/gi;

export const CdsHighlighter: React.FC<Props> = ({ code, filename }) => {
  const handleCopy = () => {
    navigator.clipboard.writeText(code);
  };

  const handleExport = () => {
    const blob = new Blob([code], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${filename}.ddls.asddls`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const renderLine = (line: string, idx: number) => {
    const trimmed = line.trimStart();
    if (trimmed.startsWith("@")) {
      return (
        <div key={idx} style={{ color: "#93c5fd" }}>
          <span className="line-no">{idx + 1}</span>
          {line}
        </div>
      );
    }
    if (trimmed.startsWith("//")) {
      return (
        <div key={idx} style={{ color: "#9ca3af" }}>
          <span className="line-no">{idx + 1}</span>
          {line}
        </div>
      );
    }
    const parts = line.split(KEYWORDS);
    return (
      <div key={idx}>
        <span className="line-no">{idx + 1}</span>
        {parts.map((part, pIdx) =>
          KEYWORDS.test(part) ? (
            <span key={pIdx} style={{ color: "#f9a8d4", fontWeight: 600 }}>
              {part}
            </span>
          ) : (
            <span key={pIdx}>{part}</span>
          )
        )}
      </div>
    );
  };

  return (
    <div className="cds-editor-wrap">
      <div className="cds-editor-toolbar">
        <span>{filename}.ddls.asddls</span>
        <div style={{ display: "flex", gap: "8px" }}>
          <button type="button" className="btn-secondary" onClick={handleCopy}>
            Copy Code
          </button>
          <button type="button" className="btn-secondary" onClick={handleExport}>
            Export Code
          </button>
        </div>
      </div>
      <pre className="cds-code-block">{code.split("\n").map(renderLine)}</pre>
    </div>
  );
};
