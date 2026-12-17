"""Read-only SAP ADT DDIC diagnostic tool for inspecting live table metadata & source links."""

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from app.config.settings import Settings
from app.connectors.adt_connector import SAPADTConnector


def diagnose_table(name: str) -> dict[str, Any]:
    settings = Settings()
    assert settings.sap_live_read_only, "SAP_LIVE_READ_ONLY must be true"
    connector = SAPADTConnector(settings)
    obj = name.strip().upper()

    probes = [
        ("repository_search", lambda: connector.client.search_repository(query=obj, object_type="TABL/DT", max_results=5)),
        ("ddic_table_meta", lambda: connector.session_manager.request("GET", f"/sap/bc/adt/ddic/tables/{obj.lower()}", headers={"Accept": "application/xml, */*"})),
        ("ddic_table_source", lambda: connector.session_manager.request("GET", f"/sap/bc/adt/ddic/tables/{obj.lower()}/source/main", headers={"Accept": "text/plain, */*"})),
        ("ddic_data_element", lambda: connector.session_manager.request("GET", f"/sap/bc/adt/ddic/dataelements/{obj.lower()}", headers={"Accept": "application/xml, application/vnd.sap.adt.dataelements.v2+xml, */*"})),
    ]

    results: list[dict[str, Any]] = []
    for op_name, fn in probes:
        entry: dict[str, Any] = {"operation": op_name}
        try:
            res = fn()
            if isinstance(res, list):
                entry["status"] = "OK"
                entry["count"] = len(res)
                entry["items"] = res[:3]
            else:
                text = getattr(res, "text", "") or ""
                headers = dict(getattr(res, "headers", {}) or {})
                entry["http_status"] = getattr(res, "status_code", None)
                entry["content_type"] = headers.get("Content-Type") or headers.get("content-type")
                entry["size"] = len(text)
                if text.strip().startswith("<"):
                    try:
                        root = ET.fromstring(text)
                        entry["xml_root"] = root.tag
                        entry["xml_elements"] = sorted({e.tag.split("}")[-1] for e in root.iter()})[:30]
                        entry["links"] = [
                            {"rel": e.attrib.get("rel"), "href": e.attrib.get("href"), "type": e.attrib.get("type")}
                            for e in root.iter()
                            if e.tag.split("}")[-1].lower() == "link"
                        ][:20]
                    except Exception as exc:
                        entry["xml_parse_error"] = str(exc)
                else:
                    entry["text_preview"] = text[:600]
        except Exception as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"
        results.append(entry)

    report = {"table": obj, "system_id": settings.sap_system_id, "probes": results}
    out_dir = Path("data/reports")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"ddic_diagnostic_{obj.lower()}.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "VBRK"
    print(json.dumps(diagnose_table(target), indent=2))
