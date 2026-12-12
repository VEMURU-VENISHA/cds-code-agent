# Browser Retrieval & Installed Browser Support Report

- **Root Cause:** `browser_fetcher.py` previously called `playwright.chromium.launch()`, which required Playwright's bundled Chromium download (blocked by `ECONNRESET`).
- **Fix Implemented:**
  - `browser_fetcher.py` now supports `channel="msedge"` (Microsoft Edge), `channel="chrome"` (Google Chrome), bundled `chromium`, and explicit `executable_path`, with automatic fallback in `["msedge", "chrome", "chromium"]` order.
  - `page.goto(..., wait_until="domcontentloaded")` is used instead of failing on `networkidle` timeouts.
  - Added `--check-browser` and `--browser <auto|msedge|chrome|chromium|executable>` to `run_extraction.py`.
- **Execution Status:** `NOT_RUN` (terminal execution is blocked in this environment).
