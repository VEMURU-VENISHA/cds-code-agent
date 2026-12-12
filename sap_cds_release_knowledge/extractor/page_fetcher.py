"""Authorized HTTP page fetcher with automatic Playwright browser fallback for JS shells."""

import hashlib
import time
from typing import Any

import requests

from browser_fetcher import BrowserFetcher
from content_parser import parse_html_page


class PageFetcher:
    def __init__(
        self,
        timeout: int = 30,
        rate_limit_seconds: float = 1.0,
        user_agent: str = "SAP-CDS-Knowledge-Extractor/1.0",
        use_browser_fallback: bool = True,
        headless: bool = True,
        preferred_browser: str = "auto",
        fallback_order: list[str] | None = None,
        executable_path: str | None = None,
    ) -> None:
        self.timeout = timeout
        self.rate_limit_seconds = rate_limit_seconds
        self.use_browser_fallback = use_browser_fallback
        self.headless = headless
        self.preferred_browser = preferred_browser
        self.fallback_order = fallback_order or ["msedge", "chrome", "chromium"]
        self.executable_path = executable_path
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent})

    def fetch(self, url: str) -> dict[str, Any]:
        time.sleep(self.rate_limit_seconds)
        try:
            resp = self.session.get(url, timeout=self.timeout, allow_redirects=True)
            content_hash = hashlib.sha256(resp.content).hexdigest() if resp.content else None
            http_text = resp.text if resp.ok else ""
            parsed = parse_html_page(http_text, resp.url) if resp.ok else {"text_length": 0, "is_js_shell": False, "child_links": []}
            static_len = parsed["text_length"]

            if resp.ok and self.use_browser_fallback and (parsed["is_js_shell"] or static_len < 150 or not parsed["child_links"]):
                bf = BrowserFetcher(
                    timeout_ms=self.timeout * 1000,
                    headless=self.headless,
                    preferred_browser=self.preferred_browser,
                    fallback_order=self.fallback_order,
                    executable_path=self.executable_path,
                ).fetch(url)
                if bf["ok"]:
                    return {
                        "url": url,
                        "final_url": bf["final_url"],
                        "status_code": bf.get("status_code") or resp.status_code,
                        "ok": True,
                        "retrieval_method": f"playwright:{bf.get('selected_browser')}",
                        "selected_browser": bf.get("selected_browser"),
                        "content_hash": content_hash,
                        "static_text_length": static_len,
                        "rendered_text_length": len(bf["text"]),
                        "frame_count": bf["frame_count"],
                        "frame_links": bf["frame_links"],
                        "text": bf["html"] or bf["text"],
                        "rendered_text": bf["text"],
                        "error": None,
                    }
                return {
                    "url": url,
                    "final_url": resp.url,
                    "status_code": resp.status_code,
                    "ok": True,
                    "retrieval_method": "http_js_shell",
                    "content_hash": content_hash,
                    "static_text_length": static_len,
                    "rendered_text_length": 0,
                    "frame_count": 0,
                    "frame_links": [],
                    "text": http_text,
                    "rendered_text": "",
                    "error": bf["error"],
                }

            return {
                "url": url,
                "final_url": resp.url,
                "status_code": resp.status_code,
                "ok": resp.ok,
                "retrieval_method": "http",
                "content_hash": content_hash,
                "static_text_length": static_len,
                "rendered_text_length": static_len,
                "frame_count": 1,
                "frame_links": [],
                "text": http_text,
                "rendered_text": parsed.get("text", ""),
                "error": None if resp.ok else f"HTTP {resp.status_code}",
            }
        except Exception as exc:
            return {
                "url": url,
                "final_url": url,
                "status_code": None,
                "ok": False,
                "retrieval_method": "http",
                "content_hash": None,
                "static_text_length": 0,
                "rendered_text_length": 0,
                "frame_count": 0,
                "frame_links": [],
                "text": "",
                "rendered_text": "",
                "error": f"{type(exc).__name__}: {exc}",
            }
