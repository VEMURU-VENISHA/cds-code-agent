"""CLI entry point for the standalone SAP CDS documentation extraction pipeline."""

import argparse
import json
import sys
from pathlib import Path

from content_parser import parse_html_page
from evidence_validator import validate_knowledge_tree
from knowledge_merger import merge_records
from llm_extractor import extract_with_gemini
from page_fetcher import PageFetcher
from progress_manager import ProgressManager
from release_comparator import compare_releases
from source_discovery import filter_cds_child_urls


def _diagnose_url(fetcher: PageFetcher, url: str) -> dict:
    res = fetcher.fetch(url)
    parsed = parse_html_page(res.get("text", ""), res.get("final_url", url))
    all_links = list(dict.fromkeys(parsed["child_links"] + res.get("frame_links", [])))
    cds_links = filter_cds_child_urls(all_links, max_urls=50)
    diag = {
        "url": url,
        "final_url": res.get("final_url"),
        "retrieval_method": res.get("retrieval_method"),
        "status_code": res.get("status_code"),
        "title": parsed["title"],
        "static_text_length": res.get("static_text_length", 0),
        "rendered_text_length": res.get("rendered_text_length", parsed["text_length"]),
        "frame_count": res.get("frame_count", 0),
        "total_links": len(all_links),
        "relevant_cds_links": len(cds_links),
        "heading_count": len(parsed["headings"]),
        "table_count": len(parsed["tables"]),
        "code_block_count": len(parsed["code_examples"]),
        "failure_reason": res.get("error"),
    }
    print(json.dumps(diag, indent=2))
    return diag


def main() -> None:
    parser = argparse.ArgumentParser(description="SAP CDS Release-Aware Knowledge Extractor")
    parser.add_argument("--release", choices=["2023", "2025"], help="Target SAP S/4HANA release")
    parser.add_argument("--all", action="store_true", help="Run discovery, extraction, merge, validation, and comparison")
    parser.add_argument("--resume", action="store_true", help="Resume incomplete batches")
    parser.add_argument("--dry-run", action="store_true", help="Discover and parse without writing knowledge files")
    parser.add_argument("--diagnose-sources", action="store_true", help="Diagnose configured release index URLs without calling Gemini")
    parser.add_argument("--check-browser", action="store_true", help="Check Playwright and installed Edge/Chrome/Chromium availability")
    parser.add_argument("--browser", default="auto", choices=["auto", "msedge", "chrome", "chromium", "executable"], help="Browser to use for JS rendering")
    parser.add_argument("--test-url", help="Diagnose a single official SAP documentation URL without calling Gemini")
    parser.add_argument("--headful", action="store_true", help="Run Playwright Chromium in visible mode")
    parser.add_argument("--category", default="annotations", help="Category (annotations, functions, casting)")
    parser.add_argument("--validate", action="store_true", help="Validate extracted JSON and evidence")
    parser.add_argument("--report", action="store_true", help="Generate comparison and validation summary")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    cfg = json.loads((root / "extractor" / "config.json").read_text(encoding="utf-8"))
    progress = ProgressManager(root / "reports" / "extraction_progress.json")
    browser_cfg = cfg.get("browser", {})
    preferred = args.browser if args.browser != "auto" else browser_cfg.get("preferred_browser", "auto")
    headless = False if args.headful else browser_cfg.get("headless", True)

    if args.check_browser:
        from browser_fetcher import BrowserFetcher
        bf = BrowserFetcher(
            timeout_ms=browser_cfg.get("page_timeout_ms", 60000),
            headless=headless,
            preferred_browser=preferred,
            fallback_order=browser_cfg.get("fallback_order", ["msedge", "chrome", "chromium"]),
            executable_path=browser_cfg.get("executable_path"),
        )
        print(json.dumps(bf.check_browsers(), indent=2))
        return

    fetcher = PageFetcher(
        timeout=cfg.get("request_timeout_seconds", 30),
        rate_limit_seconds=cfg.get("rate_limit_seconds", 1.0),
        user_agent=cfg.get("user_agent", "SAP-CDS-Knowledge-Extractor/1.0"),
        use_browser_fallback=browser_cfg.get("enabled", True),
        headless=headless,
        preferred_browser=preferred,
        fallback_order=browser_cfg.get("fallback_order", ["msedge", "chrome", "chromium"]),
        executable_path=browser_cfg.get("executable_path"),
    )

    if args.test_url:
        _diagnose_url(fetcher, args.test_url)
        return

    if args.diagnose_sources:
        for rel in ("2023", "2025"):
            print(f"=== Diagnosing Release {rel} ===")
            _diagnose_url(fetcher, cfg["releases"][rel]["index_url"])
        return

    if args.release or args.all or args.resume or args.dry_run:
        targets = ["2023", "2025"] if (args.all or not args.release) else [args.release]
        total_child_urls = 0
        total_extracted = 0
        for rel in targets:
            url = cfg["releases"][rel]["index_url"]
            print(f"[{rel}] Fetching index: {url}")
            idx_res = fetcher.fetch(url)
            if not idx_res["ok"]:
                print(f"[{rel}] Index fetch failed: {idx_res['error']}")
                continue
            parsed = parse_html_page(idx_res["text"], idx_res["final_url"])
            all_links = list(dict.fromkeys(parsed["child_links"] + idx_res.get("frame_links", [])))
            print(
                f"[{rel}] method={idx_res.get('retrieval_method')} | Title='{parsed['title']}' | "
                f"rendered_len={idx_res.get('rendered_text_length', parsed['text_length'])} | links={len(all_links)}"
            )
            child_urls = filter_cds_child_urls(all_links, max_urls=15)
            total_child_urls += len(child_urls)
            print(f"[{rel}] Discovered {len(child_urls)} CDS child URLs")

            if args.dry_run:
                continue

            for cu in child_urls:
                page = fetcher.fetch(cu)
                if not page["ok"]:
                    continue
                p_doc = parse_html_page(page["text"], page["final_url"])
                doc_text = page.get("rendered_text") or p_doc["text"]
                if len(doc_text) < 150:
                    continue
                ext = extract_with_gemini(doc_text, cu, rel, args.category)
                if ext["ok"] and ext["records"]:
                    target_file = root / f"s4hana_{rel}" / f"all_{args.category}.json"
                    m = merge_records(target_file, ext["records"])
                    total_extracted += m["added"]
                    print(f"[{rel}] Merged {m['added']} new records from {cu}")
                elif ext["error"]:
                    print(f"[{rel}] LLM extraction skipped/failed ({ext['error']})")
                    break

            progress.update_batch(f"extract_{rel}_{args.category}", "COMPLETED" if total_extracted > 0 else "PARTIALLY_COMPLETED")

        if not args.dry_run and total_child_urls == 0:
            print("FAIL-FAST: 0 child CDS documentation URLs discovered.")
            sys.exit(2)

    if args.validate or args.all:
        res = validate_knowledge_tree(root)
        (root / "validation" / "validation_results.json").parent.mkdir(parents=True, exist_ok=True)
        (root / "validation" / "validation_results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        print("Validation:", json.dumps(res))

    if args.report or args.all:
        cmp_res = compare_releases(root)
        print("Comparison:", json.dumps({"common_annotations": cmp_res["common_annotations"], "not_extracted_in_2025": cmp_res["not_extracted_in_2025"]}))


if __name__ == "__main__":
    main()
