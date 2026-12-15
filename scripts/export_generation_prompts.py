"""Offline export of initial CDS generation prompts for S/4HANA 2023 and 2025."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.generators.context_builder import GenerationContextBuilder
from app.generators.prompt_builders import build_cds_generation_prompt
from app.knowledge.unified_loader import UnifiedKnowledgeLoader
from app.models.planning import (
    MultiLayerArchitecturePlan,
    PlannedDimension,
    PlannedMeasure,
    PlannedObjectSpec,
)


def main() -> None:
    out_dir = ROOT / "docs" / "generation_prompt_samples"
    out_dir.mkdir(parents=True, exist_ok=True)

    loader = UnifiedKnowledgeLoader()
    builder = GenerationContextBuilder()

    layers = [
        ("BASIC", "VIEW_ENTITY", "VIEW_ENTITY", "Z_I_BillingBasic"),
        ("TEXT", "VIEW_ENTITY", "VIEW_ENTITY", "Z_I_MaterialText"),
        ("DIMENSION", "VIEW_ENTITY", "VIEW_ENTITY", "Z_I_CustomerDim"),
        ("COMPOSITE", "VIEW_ENTITY", "VIEW_ENTITY", "Z_I_BillingComposite"),
        ("CUBE", "VIEW_ENTITY", "VIEW_ENTITY", "Z_I_BillingCube"),
        ("CONSUMPTION", "PROJECTION_VIEW", "TRANSIENT_ANALYTICAL_QUERY", "Z_C_BillingQuery"),
    ]

    verified_tables = [
        {
            "table_name": "VBRK",
            "fields": [
                {"field_name": "VBELN", "abap_data_type": "CHAR", "is_key": True},
                {"field_name": "WAERK", "abap_data_type": "CUKY", "is_key": False},
            ],
        },
        {
            "table_name": "VBRP",
            "fields": [
                {"field_name": "VBELN", "abap_data_type": "CHAR", "is_key": True},
                {"field_name": "POSNR", "abap_data_type": "NUMC", "is_key": True},
                {"field_name": "NETWR", "abap_data_type": "CURR", "currency_ref_field": "WAERK"},
                {"field_name": "FKIMG", "abap_data_type": "QUAN", "quantity_ref_field": "VRKME"},
                {"field_name": "VRKME", "abap_data_type": "UNIT"},
            ],
        },
    ]

    manifest_entries: list[dict[str, object]] = []
    for release in ("2023", "2025"):
        for layer, entity_type, syntax_type, obj_name in layers:
            ann_ctx = loader.select_annotations_for_context(
                release=release,
                layer=layer,
                syntax_type=syntax_type,
                has_currency=(layer in ("BASIC", "COMPOSITE", "CUBE", "CONSUMPTION")),
                has_quantity=(layer in ("BASIC", "COMPOSITE", "CUBE", "CONSUMPTION")),
                has_text_assoc=(layer in ("DIMENSION", "BASIC")),
            )
            obj = PlannedObjectSpec(
                object_name=obj_name,
                cds_layer=layer,
                object_type="DDLS",
                entity_type=entity_type,
                source_objects=["VBRP" if layer != "TEXT" else "MAKT"],
                keys=[
                    PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True),
                ],
                dimensions=[
                    PlannedDimension(source_field="VBELN", target_alias="BillingDocument", data_type="CHAR", is_key=True),
                    PlannedDimension(source_field="KUNAG", target_alias="Customer", data_type="CHAR", is_key=False),
                ],
                measures=(
                    [
                        PlannedMeasure(
                            source_field="NETWR",
                            target_alias="NetAmount",
                            data_type="CURR",
                            currency_reference="WAERK",
                        )
                    ]
                    if layer in ("BASIC", "COMPOSITE", "CUBE", "CONSUMPTION")
                    else []
                ),
                dependencies=[],
            )
            plan = MultiLayerArchitecturePlan(
                plan_id=f"plan-export-{layer.lower()}-{release}",
                approved=True,
                selected_release=release,
                business_requirement="Billing performance analytical report",
                topological_order=[obj_name],
                objects=[obj],
            )
            gen_ctx = builder.build_for_object(
                obj=obj,
                arch_plan=plan,
                approved_requirement={"business_requirement": "Billing performance analytical report", "domain": "Sales"},
                verified_tables=verified_tables,
                approved_mappings=[],
                relationships=[],
                dependency_metadata={},
                release_context={"selected_release": release},
                object_contract={"selected_annotations": ann_ctx},
            )
            prompt = build_cds_generation_prompt(gen_ctx)
            out_file = out_dir / f"{layer.lower()}_{release}.txt"
            out_file.write_text(prompt, encoding="utf-8")
            prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            manifest_entries.append(
                {
                    "release": release,
                    "layer": layer,
                    "filename": out_file.name,
                    "prompt_sha256": prompt_hash,
                    "selected_template_ids": [t.get("template_id") for t in (gen_ctx.get("selected_templates") or [])],
                    "function_record_count": len(gen_ctx.get("filtered_functions") or []),
                    "cast_rule_count": len(gen_ctx.get("casting_rules") or []),
                    "structured_semantic_rule_count": len(gen_ctx.get("semantic_rules") or []),
                    "currency_binding_count": len(gen_ctx.get("currency_references") or []),
                    "quantity_binding_count": len(gen_ctx.get("quantity_references") or []),
                }
            )
            print(f"Exported {out_file.name} ({len(prompt)} chars, sha256={prompt_hash[:12]})")

    src_hashes = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (
            ROOT / "backend" / "app" / "generators" / "prompt_builders.py",
            ROOT / "backend" / "app" / "generators" / "context_builder.py",
            ROOT / "backend" / "app" / "knowledge" / "unified_loader.py",
        )
        if p.exists()
    }
    manifest = {
        "export_timestamp": datetime.now(timezone.utc).isoformat(),
        "source_implementation_hashes": src_hashes,
        "prompts": manifest_entries,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Exported manifest.json ({len(manifest_entries)} prompts)")


if __name__ == "__main__":
    main()
