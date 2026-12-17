"""Tests for Module 1 TableKnowledgeRepository (atomic JSON storage & release isolation)."""

from pathlib import Path

from app.knowledge.table_knowledge_repository import TableKnowledgeRepository
from app.models.table import TableFieldMetadata, TableMetadataRecord


def test_table_knowledge_repository_save_load_and_isolation(tmp_path: Path) -> None:
    repo_2023 = TableKnowledgeRepository(
        base_dir=tmp_path, system_id="S3D", client="100", sap_release="2023"
    )
    rec = TableMetadataRecord(
        table_name="VBRK",
        description="Billing Document: Header Data",
        retrieval_status="VERIFIED",
        primary_keys=["VBELN"],
        fields=[
            TableFieldMetadata(
                field_name="VBELN",
                is_key=True,
                data_element="VBELN_VF",
                abap_data_type="CHAR",
                domain="VBELN",
                length=10,
            )
        ],
    )
    saved_path = repo_2023.save_table(rec)
    assert saved_path.exists()

    loaded = repo_2023.load_table("VBRK")
    assert loaded is not None
    assert loaded.table_name == "VBRK"
    assert loaded.primary_keys == ["VBELN"]
    assert loaded.fields[0].abap_data_type == "CHAR"

    # Release isolation: 2025 repo must not see 2023 record
    repo_2025 = TableKnowledgeRepository(
        base_dir=tmp_path, system_id="S3D", client="100", sap_release="2025"
    )
    assert repo_2025.load_table("VBRK") is None


def test_table_knowledge_repository_save_source_and_progress(tmp_path: Path) -> None:
    repo = TableKnowledgeRepository(
        base_dir=tmp_path, system_id="S3D", client="100", sap_release="2023"
    )
    src_path, checksum = repo.save_source("VBRK", "define table vbrk { key vbeln : vbeln_vf; }")
    assert src_path.exists()
    assert src_path.name == "VBRK.abap"
    assert len(checksum) == 64

    prog_path = repo.update_progress({"submitted_tables": ["VBRK"], "completed_count": 1})
    assert prog_path.exists()
    assert prog_path.name == "extraction_progress.json"


def test_verify_selected_fields_against_index() -> None:
    from app.analysis.gap_analyzer import GapAnalyzer

    tables = [
        TableMetadataRecord(
            table_name="VBRP",
            retrieval_status="VERIFIED",
            fields=[
                TableFieldMetadata(field_name="VBELN", is_key=True, abap_data_type="CHAR"),
                TableFieldMetadata(field_name="NETWR", abap_data_type="CURR"),
            ],
        )
    ]
    res = GapAnalyzer.verify_selected_fields_against_index(
        [("VBRP", "NETWR"), ("VBRP", "NONEXISTENT"), ("NO_SUCH_TBL", "VBELN")],
        tables,
    )
    assert res["passed"] is False
    assert len(res["verified"]) == 1
    assert res["verified"][0] == {"table": "VBRP", "field": "NETWR"}
    assert len(res["rejected"]) == 2
