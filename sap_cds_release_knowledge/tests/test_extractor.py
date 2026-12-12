"""Unit tests for the standalone SAP CDS documentation extraction pipeline."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "extractor"))

from content_parser import parse_html_page
from knowledge_merger import merge_records
from release_comparator import compare_releases
from source_discovery import filter_cds_child_urls


def test_parse_html_page_detects_js_shell_and_extracts_links() -> None:
    shell = "<html><head><title>SAP Help</title></head><body><app-root>Loading...</app-root><script></script></body></html>"
    res = parse_html_page(shell, "https://help.sap.com/s4hana_op_2025")
    assert res["is_js_shell"] is True

    real = "<html><head><title>ABAP CDS</title></head><body><h1>CDS Annotations</h1><a href='/doc/cds_annotations.html'>Annotations</a><table><tr><th>Name</th></tr><tr><td>@Analytics.dataCategory</td></tr></table></body></html>"
    res2 = parse_html_page(real, "https://help.sap.com/doc/abapdocu_758_index_htm/7.58/en-US/index.htm")
    assert res2["title"] == "ABAP CDS"
    assert len(res2["tables"]) == 1
    assert filter_cds_child_urls(res2["child_links"]) == ["https://help.sap.com/doc/cds_annotations.html"]


def test_knowledge_merger_deduplicates(tmp_path: Path) -> None:
    f = tmp_path / "all_annotations.json"
    m1 = merge_records(f, [{"id": "a1", "feature_name": "@A"}])
    assert m1 == {"added": 1, "skipped_duplicates": 0, "total": 1}
    m2 = merge_records(f, [{"id": "a1", "feature_name": "@A"}, {"id": "a2", "feature_name": "@B"}])
    assert m2 == {"added": 1, "skipped_duplicates": 1, "total": 2}


def test_release_comparator_marks_missing_as_not_extracted(tmp_path: Path) -> None:
    (tmp_path / "s4hana_2023").mkdir()
    (tmp_path / "s4hana_2025").mkdir()
    (tmp_path / "s4hana_2023" / "all_annotations.json").write_text(
        '[{"id": "1", "feature_name": "@AbapCatalog.preserveKey", "release_compatibility": {"2023": {"status": "DEPRECATED"}}}]',
        encoding="utf-8",
    )
    (tmp_path / "s4hana_2025" / "all_annotations.json").write_text("[]", encoding="utf-8")
    res = compare_releases(tmp_path)
    assert res["not_extracted_in_2025"] == ["@AbapCatalog.preserveKey"]


def test_page_fetcher_triggers_browser_fallback_on_js_shell(monkeypatch) -> None:
    from types import SimpleNamespace
    import page_fetcher

    fake_resp = SimpleNamespace(
        ok=True,
        status_code=200,
        url="https://help.sap.com/s4hana_op_2025",
        content=b"<html><app-root>Loading</app-root></html>",
        text="<html><head><title>SAP</title></head><body><app-root>Loading</app-root><script></script></body></html>",
    )
    monkeypatch.setattr("requests.Session.get", lambda *a, **kw: fake_resp)
    monkeypatch.setattr(
        page_fetcher.BrowserFetcher,
        "fetch",
        lambda self, url: {
            "url": url,
            "final_url": url,
            "status_code": 200,
            "ok": True,
            "text": "ABAP CDS View Entities documentation",
            "html": "<html><body><h1>ABAP CDS View Entities</h1></body></html>",
            "frame_count": 2,
            "frame_links": ["https://help.sap.com/doc/abap_cds_annotations.html"],
            "error": None,
        },
    )
    pf = page_fetcher.PageFetcher(rate_limit_seconds=0.0, use_browser_fallback=True)
    res = pf.fetch("https://help.sap.com/s4hana_op_2025")
    assert res["retrieval_method"].startswith("playwright")
    assert res["frame_count"] == 2
    assert "https://help.sap.com/doc/abap_cds_annotations.html" in res["frame_links"]


def test_browser_fetcher_launch_order_and_invalid_executable() -> None:
    from browser_fetcher import BrowserFetcher

    bf_auto = BrowserFetcher(preferred_browser="auto", fallback_order=["msedge", "chrome", "chromium"])
    assert bf_auto._launch_order() == ["msedge", "chrome", "chromium"]

    bf_edge = BrowserFetcher(preferred_browser="msedge")
    assert bf_edge._launch_order() == ["msedge"]

    bf_bad = BrowserFetcher(preferred_browser="executable", executable_path="C:/nonexistent/browser.exe")
    try:
        bf_bad._launch_browser(None, "executable")
        assert False, "Expected FileNotFoundError"
    except FileNotFoundError:
        pass
