"""Playwright browser fallback supporting installed Edge, Chrome, bundled Chromium, and custom executable."""

import os
from pathlib import Path
from typing import Any, Optional


def discover_browser_executables() -> dict[str, Optional[str]]:
    local_app = os.getenv("LOCALAPPDATA", "")
    edge_candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    chrome_candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    if local_app:
        edge_candidates.append(str(Path(local_app) / "Microsoft" / "Edge" / "Application" / "msedge.exe"))
        chrome_candidates.append(str(Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe"))

    return {
        "msedge": next((p for p in edge_candidates if Path(p).is_file()), None),
        "chrome": next((p for p in chrome_candidates if Path(p).is_file()), None),
    }


class BrowserFetcher:
    def __init__(
        self,
        timeout_ms: int = 60000,
        headless: bool = True,
        preferred_browser: str = "auto",
        fallback_order: Optional[list[str]] = None,
        executable_path: Optional[str] = None,
    ) -> None:
        self.timeout_ms = timeout_ms
        self.headless = headless
        self.preferred_browser = preferred_browser
        self.fallback_order = fallback_order or ["msedge", "chrome", "chromium"]
        self.executable_path = executable_path

    def _launch_order(self) -> list[str]:
        if self.preferred_browser and self.preferred_browser != "auto":
            return [self.preferred_browser]
        order = list(self.fallback_order)
        if self.executable_path and "executable" not in order:
            order.append("executable")
        return order

    def _launch_browser(self, p: Any, target: str) -> Any:
        if target == "msedge":
            return p.chromium.launch(channel="msedge", headless=self.headless)
        if target == "chrome":
            return p.chromium.launch(channel="chrome", headless=self.headless)
        if target == "chromium":
            return p.chromium.launch(headless=self.headless)
        if target == "executable":
            if not self.executable_path or not Path(self.executable_path).is_file():
                raise FileNotFoundError(f"Configured browser executable not found: {self.executable_path}")
            return p.chromium.launch(executable_path=self.executable_path, headless=self.headless)
        raise ValueError(f"Unsupported browser target: {target}")

    def check_browsers(self) -> dict[str, Any]:
        found = discover_browser_executables()
        report: dict[str, Any] = {
            "playwright_installed": False,
            "executables": found,
            "headless": self.headless,
            "launch_results": {},
            "selected_browser": None,
        }
        try:
            from playwright.sync_api import sync_playwright
            report["playwright_installed"] = True
        except ImportError as exc:
            report["error"] = f"PLAYWRIGHT_NOT_INSTALLED: {exc}"
            return report

        with sync_playwright() as p:
            for target in self._launch_order():
                try:
                    b = self._launch_browser(p, target)
                    b.close()
                    report["launch_results"][target] = "OK"
                    if report["selected_browser"] is None:
                        report["selected_browser"] = target
                except Exception as exc:
                    report["launch_results"][target] = f"FAILED: {type(exc).__name__}: {exc}"
        return report

    def fetch(self, url: str) -> dict[str, Any]:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            return {
                "url": url,
                "final_url": url,
                "ok": False,
                "selected_browser": None,
                "text": "",
                "html": "",
                "frame_count": 0,
                "frame_links": [],
                "error": f"PLAYWRIGHT_NOT_INSTALLED: {exc}",
            }

        launch_errors: list[str] = []
        with sync_playwright() as p:
            browser = None
            selected_browser = None
            for target in self._launch_order():
                try:
                    browser = self._launch_browser(p, target)
                    selected_browser = target
                    break
                except Exception as exc:
                    launch_errors.append(f"{target}: {type(exc).__name__}: {exc}")

            if browser is None:
                return {
                    "url": url,
                    "final_url": url,
                    "ok": False,
                    "selected_browser": None,
                    "text": "",
                    "html": "",
                    "frame_count": 0,
                    "frame_links": [],
                    "error": "NO_BROWSER_AVAILABLE: " + " | ".join(launch_errors),
                }

            try:
                context = browser.new_context()
                page = context.new_page()
                resp = page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
                try:
                    page.wait_for_load_state("networkidle", timeout=min(10000, self.timeout_ms))
                except Exception:
                    pass
                page.wait_for_timeout(1500)
                status = resp.status if resp else None
                final_url = page.url
                html = page.content()
                frame_texts: list[str] = []
                frame_links: list[str] = []
                for fr in page.frames:
                    try:
                        t = fr.inner_text("body")
                        if t and t.strip():
                            frame_texts.append(t.strip())
                        hrefs = fr.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
                        for h in hrefs or []:
                            if isinstance(h, str) and h.startswith("http") and h not in frame_links:
                                frame_links.append(h)
                    except Exception:
                        continue
                frame_count = len(page.frames)
                context.close()
                browser.close()
                combined_text = "\n".join(frame_texts).strip()
                return {
                    "url": url,
                    "final_url": final_url,
                    "status_code": status,
                    "ok": bool(combined_text),
                    "selected_browser": selected_browser,
                    "text": combined_text,
                    "html": html,
                    "frame_count": frame_count,
                    "frame_links": frame_links,
                    "error": None if combined_text else "EMPTY_RENDERED_CONTENT",
                }
            except Exception as exc:
                try:
                    browser.close()
                except Exception:
                    pass
                return {
                    "url": url,
                    "final_url": url,
                    "status_code": None,
                    "ok": False,
                    "selected_browser": selected_browser,
                    "text": "",
                    "html": "",
                    "frame_count": 0,
                    "frame_links": [],
                    "error": f"{type(exc).__name__}: {exc}",
                }
