"""Independent SAP ADT deployment diagnostic script (Read-Only Preflight & Authorized Creation Test)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.config.settings import Settings
from app.connectors.adt_connector import SAPADTConnector


def _build_test_ddl_source(obj_name: str) -> str:
    return f"""@AccessControl.authorizationCheck: #CHECK
@EndUserText.label: 'ADT Connector Test'
@VDM.viewType: #BASIC
define view entity {obj_name}
  as select from vbrk
{{
  key vbeln as BillingDocument,
      fkdat as BillingDate,
      vkorg as SalesOrganization
}}
"""


def _step(name: str, status: str, duration_ms: int, details: dict[str, Any]) -> dict[str, Any]:
    print(f"[{status}] {name} ({duration_ms} ms)")
    return {
        "operation": name,
        "status": status,
        "duration_ms": duration_ms,
        "details": details,
    }


def run_preflight(connector: SAPADTConnector, settings: Settings, package: str, obj_name: str) -> dict[str, Any]:
    steps: list[dict[str, Any]] = []

    t0 = time.monotonic()
    conn = connector.test_connection()
    steps.append(_step("sap_connectivity", "SUCCESS" if conn.get("connected") else "FAILED", int((time.monotonic() - t0) * 1000), {
        "system_id": conn.get("system_id") or settings.sap_system_id,
        "client": settings.sap_client,
        "detected_release": conn.get("sap_release") or "UNKNOWN",
        "sap_basis": conn.get("sap_basis_release"),
        "s4core": conn.get("s4core_version"),
        "read_only": settings.sap_live_read_only,
        "message": conn.get("message"),
    }))

    t1 = time.monotonic()
    exists = False
    search_err = None
    try:
        hits = connector.search_cds(query=obj_name, max_results=25)
        exists = any(str(h.get("name", "")).upper() == obj_name.upper() for h in hits)
    except Exception as exc:
        search_err = f"{type(exc).__name__}: {exc}"
    steps.append(_step("object_existence_check", "FAILED" if search_err else "SUCCESS", int((time.monotonic() - t1) * 1000), {
        "object_name": obj_name,
        "package": package,
        "exists": exists,
        "error": search_err,
    }))

    overall = "FAILED" if (not conn.get("connected") or search_err) else "SUCCESS"
    return {
        "mode": "preflight",
        "status": overall,
        "sap_system": settings.sap_system_id,
        "sap_client": settings.sap_client,
        "read_only": settings.sap_live_read_only,
        "steps": steps,
    }


def run_create(connector: SAPADTConnector, settings: Settings, package: str, transport: str, obj_name: str) -> dict[str, Any]:
    if settings.sap_live_read_only:
        return {
            "mode": "create",
            "status": "BLOCKED",
            "reason": "SAP_LIVE_READ_ONLY=true; write operations are blocked.",
            "steps": [],
        }

    report = run_preflight(connector, settings, package, obj_name)
    report["mode"] = "create"
    steps = report["steps"]
    exists_step = next((s for s in steps if s["operation"] == "object_existence_check"), None)
    if exists_step and (exists_step["status"] == "FAILED" or exists_step["details"].get("exists")):
        report["status"] = "BLOCKED"
        report["reason"] = f"Object {obj_name} already exists or search failed; refusing overwrite."
        return report

    lock_handle: str | None = None
    try:
        t0 = time.monotonic()
        shell_res = connector.create_ddls_shell(
            ddls_name=obj_name,
            description="ADT Connector Test View",
            package_name=package,
            transport_request=transport or None,
            explicit_approval=True,
        )
        steps.append(_step("create_ddls_shell", "SUCCESS", int((time.monotonic() - t0) * 1000), shell_res))

        t1 = time.monotonic()
        lock_handle = connector.lock_ddls_object(ddls_name=obj_name, explicit_approval=True)
        steps.append(_step("lock_ddls_object", "SUCCESS", int((time.monotonic() - t1) * 1000), {"locked": bool(lock_handle)}))

        t2 = time.monotonic()
        etag = connector.get_ddl_source_etag(ddls_name=obj_name)
        up_res = connector.upload_ddl_source(
            ddls_name=obj_name,
            ddl_source=_build_test_ddl_source(obj_name),
            lock_handle=lock_handle,
            etag=etag,
            transport_request=transport or None,
            explicit_approval=True,
        )
        steps.append(_step("upload_ddl_source", "SUCCESS", int((time.monotonic() - t2) * 1000), up_res))

        connector.client.unlock_ddls(obj_name, lock_handle)
        steps.append(_step("unlock_ddls", "SUCCESS", 0, {"unlocked": True}))
        lock_handle = None

        t3 = time.monotonic()
        syn_res = connector.run_syntax_check(ddls_name=obj_name)
        syn_errs = [d.message for d in syn_res.get("diagnostics", []) if d.severity == "ERROR"]
        steps.append(_step("run_syntax_check", "FAILED" if syn_errs else "SUCCESS", int((time.monotonic() - t3) * 1000), {
            "status_code": syn_res.get("status_code"),
            "errors": syn_errs,
        }))
        if syn_errs:
            report["status"] = "FAILED"
            return report

        t4 = time.monotonic()
        act_res = connector.activate_ddls_object(ddls_name=obj_name, explicit_approval=True)
        act_errs = [d.message for d in act_res.get("diagnostics", []) if d.severity == "ERROR"]
        steps.append(_step("activate_ddls_object", "FAILED" if act_errs else "SUCCESS", int((time.monotonic() - t4) * 1000), {
            "status_code": act_res.get("status_code"),
            "errors": act_errs,
        }))
        report["status"] = "FAILED" if act_errs else "SUCCESS"
    except Exception as exc:
        steps.append(_step("adt_lifecycle_error", "FAILED", 0, {"error": f"{type(exc).__name__}: {exc}"}))
        report["status"] = "FAILED"
    finally:
        if lock_handle:
            try:
                connector.client.unlock_ddls(obj_name, lock_handle)
                steps.append(_step("unlock_ddls", "SUCCESS", 0, {"unlocked": True}))
            except Exception as uexc:
                steps.append(_step("unlock_ddls", "FAILED", 0, {"error": f"{type(uexc).__name__}: {uexc}"}))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Independent SAP ADT deployment diagnostic")
    parser.add_argument("--mode", choices=["preflight", "create", "resume", "delete"], default="preflight")
    parser.add_argument("--package", default="ZR_TEST")
    parser.add_argument("--transport", default="")
    parser.add_argument("--object-name", default="ZI_ADT_CONNECTOR_TEST")
    parser.add_argument("--confirm-write", action="store_true")
    args = parser.parse_args()

    settings = Settings()
    connector = SAPADTConnector(settings)

    if args.mode in ("create", "resume", "delete"):
        if not args.confirm_write:
            print(f"BLOCKED: --confirm-write is required for --mode {args.mode}")
            sys.exit(2)
        if args.mode == "delete":
            if args.object_name.upper() != "ZI_ADT_CONNECTOR_TEST":
                print("BLOCKED: --mode delete is restricted to ZI_ADT_CONNECTOR_TEST")
                sys.exit(2)
            report = run_preflight(connector, settings, args.package.upper(), args.object_name.upper())
            report["mode"] = "delete"
            out_name = "adt_deployment_delete.json"
            if settings.sap_live_read_only:
                report["status"] = "BLOCKED"
                report["reason"] = "SAP_LIVE_READ_ONLY=true; write operations are blocked."
            else:
                try:
                    path = f"/sap/bc/adt/ddic/ddl/sources/{args.object_name.strip().lower()}"
                    params = {"corrNr": args.transport.upper()} if args.transport else {}
                    connector.client._request("DELETE", path, params=params)
                    report["steps"].append(_step("delete_ddls_object", "SUCCESS", 0, {"deleted": args.object_name.upper()}))
                    report["status"] = "SUCCESS"
                except Exception as exc:
                    report["steps"].append(_step("delete_ddls_object", "FAILED", 0, {"error": f"{type(exc).__name__}: {exc}"}))
                    report["status"] = "FAILED"
        elif args.mode == "resume":
            report = run_preflight(connector, settings, args.package.upper(), args.object_name.upper())
            report["mode"] = "resume"
            out_name = "adt_deployment_resume.json"
            if settings.sap_live_read_only:
                report["status"] = "BLOCKED"
                report["reason"] = "SAP_LIVE_READ_ONLY=true; write operations are blocked."
            else:
                lock_handle = None
                try:
                    t1 = time.monotonic()
                    lock_handle = connector.lock_ddls_object(ddls_name=args.object_name.upper(), explicit_approval=True)
                    report["steps"].append(_step("lock_ddls_object", "SUCCESS", int((time.monotonic() - t1) * 1000), {"locked": bool(lock_handle)}))
                    etag = connector.get_ddl_source_etag(ddls_name=args.object_name.upper())
                    up_res = connector.upload_ddl_source(
                        ddls_name=args.object_name.upper(),
                        ddl_source=_build_test_ddl_source(args.object_name.strip().upper()),
                        lock_handle=lock_handle,
                        etag=etag,
                        transport_request=args.transport.upper() or None,
                        explicit_approval=True,
                    )
                    report["steps"].append(_step("upload_ddl_source", "SUCCESS", 0, up_res))
                    connector.client.unlock_ddls(args.object_name.upper(), lock_handle)
                    report["steps"].append(_step("unlock_ddls", "SUCCESS", 0, {"unlocked": True}))
                    lock_handle = None
                    syn_res = connector.run_syntax_check(ddls_name=args.object_name.upper())
                    syn_errs = [d.message for d in syn_res.get("diagnostics", []) if d.severity == "ERROR"]
                    report["steps"].append(_step("run_syntax_check", "FAILED" if syn_errs else "SUCCESS", 0, {
                        "status_code": syn_res.get("status_code"),
                        "errors": syn_errs,
                        "raw": str(syn_res.get("raw") or "")[:1500],
                    }))
                    if not syn_errs:
                        act_res = connector.activate_ddls_object(ddls_name=args.object_name.upper(), explicit_approval=True)
                        act_errs = [d.message for d in act_res.get("diagnostics", []) if d.severity == "ERROR"]
                        report["steps"].append(_step("activate_ddls_object", "FAILED" if act_errs else "SUCCESS", 0, {"errors": act_errs}))
                        report["status"] = "FAILED" if act_errs else "SUCCESS"
                    else:
                        report["status"] = "FAILED"
                except Exception as exc:
                    report["steps"].append(_step("adt_lifecycle_error", "FAILED", 0, {"error": f"{type(exc).__name__}: {exc}"}))
                    report["status"] = "FAILED"
                finally:
                    if lock_handle:
                        connector.client.unlock_ddls(args.object_name.upper(), lock_handle)
        else:
            report = run_create(connector, settings, args.package.upper(), args.transport.upper(), args.object_name.upper())
            out_name = "adt_deployment_create.json"
    else:
        report = run_preflight(connector, settings, args.package.upper(), args.object_name.upper())
        out_name = "adt_deployment_preflight.json"

    out_dir = ROOT / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / out_name
    out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Wrote {out_file} (status={report.get('status')})")
    if report.get("status") != "SUCCESS":
        sys.exit(1)


if __name__ == "__main__":
    main()
