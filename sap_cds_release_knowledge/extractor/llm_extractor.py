"""Standalone Gemini LLM extractor for retrieved official SAP documentation."""

import json
import os
import re
from typing import Any


def extract_with_gemini(
    doc_text: str,
    source_url: str,
    release: str,
    category: str,
) -> dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    if not api_key:
        return {"ok": False, "error": "GEMINI_API_KEY_NOT_CONFIGURED", "records": []}
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        prompt = (
            f"Extract structured SAP ABAP CDS {category} records for S/4HANA {release} ONLY from the provided official documentation text.\n"
            f"Source URL: {source_url}\n"
            "Return JSON array of objects with keys: id, feature_name, feature_type, description, syntax, allowed_values, release_compatibility.\n"
            "If information is not in the text, use 'UNKNOWN'.\n\n"
            f"DOCUMENTATION_TEXT:\n{doc_text[:12000]}"
        )
        resp = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1),
        )
        raw = (getattr(resp, "text", None) or "").strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
        records = json.loads(raw)
        if not isinstance(records, list):
            records = []
        return {"ok": True, "error": None, "records": records}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "records": []}
