"""Automated tests for sap_cds_annotation_knowledge/validate_local.py."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from validate_local import validate


def test_validator_detects_false_verification_and_duplicate_ids(tmp_path: Path) -> None:
    (tmp_path / "sources").mkdir()
    (tmp_path / "s4hana_2023").mkdir()
    (tmp_path / "s4hana_2025").mkdir()
    (tmp_path / "sources" / "annotation_evidence.json").write_text("[]", encoding="utf-8")
    (tmp_path / "s4hana_2023" / "all_annotations.json").write_text(
        json.dumps([
            {"annotation_id": "a1", "annotation_name": "@A.one", "documentation_verified": True, "source_evidence_ids": []},
            {"annotation_id": "a1", "annotation_name": "@A.two", "documentation_verified": False},
        ]),
        encoding="utf-8",
    )
    (tmp_path / "s4hana_2025" / "all_annotations.json").write_text("[]", encoding="utf-8")
    rc = validate(tmp_path)
    assert rc == 1
