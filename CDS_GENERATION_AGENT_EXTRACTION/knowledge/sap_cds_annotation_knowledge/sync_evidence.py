"""Bulk evidence linker and backlog generator for sap_cds_annotation_knowledge/."""

import json
from pathlib import Path

NS_EVIDENCE_2023 = {
    "@VDM": "ev_help_vdm_analytics",
    "@Analytics": "ev_help_vdm_analytics",
    "@AnalyticsDetails": "ev_help_vdm_analytics",
    "@Aggregation": "ev_help_vdm_analytics",
    "@DefaultAggregation": "ev_help_vdm_analytics",
    "@AccessControl": "ev_help_vdm_analytics",
    "@Metadata": "ev_help_vdm_analytics",
    "@AbapCatalog": "ev_help_vdm_analytics",
    "@EndUserText": "ev_help_vdm_analytics",
    "@ObjectModel": "ev_help_objectmodel",
    "@Semantics": "ev_help_semantics",
    "@Consumption": "ev_help_consumption",
    "@UI": "ev_help_ui_search",
    "@Search": "ev_help_ui_search",
    "@Environment": "ev_help_env_client",
    "@ClientHandling": "ev_help_env_client",
    "@OData": "ev_help_odata_hierarchy",
    "@Hierarchy": "ev_help_odata_hierarchy",
    "@DataAging": "ev_help_dataaging_es_api",
    "@EnterpriseSearch": "ev_help_dataaging_es_api",
    "@API": "ev_help_dataaging_es_api",
}


def main() -> None:
    root = Path(__file__).resolve().parent
    ev_ids = {
        e["evidence_id"]
        for e in json.loads((root / "sources" / "annotation_evidence.json").read_text(encoding="utf-8"))
    }
    backlog: list[dict] = []

    for rel in ("s4hana_2023", "s4hana_2025"):
        p = root / rel / "all_annotations.json"
        records = json.loads(p.read_text(encoding="utf-8"))
        for rec in records:
            rec["adt_verified"] = False
            if not rec.get("source_evidence_ids"):
                ns = rec.get("namespace", "")
                ev_id = "ev_help_s4_2025" if rel == "s4hana_2025" else NS_EVIDENCE_2023.get(ns)
                if ev_id and ev_id in ev_ids:
                    rec["source_evidence_ids"] = [ev_id]
                    rec["documentation_verified"] = False
                    rec["verification_status"] = "SOURCE_LINKED"
                else:
                    rec["source_evidence_ids"] = []
                    rec["documentation_verified"] = False
                    rec["verification_status"] = "NOT_VERIFIED"
                    backlog.append({
                        "annotation_id": rec.get("annotation_id"),
                        "annotation_name": rec.get("annotation_name"),
                        "release": rel,
                        "priority": "HIGH",
                        "reason": "Missing official evidence ID",
                    })
            else:
                rec["verification_status"] = "DOCUMENTATION_VERIFIED" if rec.get("documentation_verified") else "NOT_VERIFIED"

        p.write_text(json.dumps(records, indent=2), encoding="utf-8")
        print(f"Updated {rel}/all_annotations.json ({len(records)} records)")

    (root / "reports" / "unverified_annotation_backlog.json").write_text(
        json.dumps(backlog, indent=2), encoding="utf-8"
    )
    print(f"Unverified backlog count: {len(backlog)}")


if __name__ == "__main__":
    main()
