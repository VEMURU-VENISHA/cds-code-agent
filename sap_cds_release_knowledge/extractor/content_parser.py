"""HTML content parser for SAP Help Portal & ABAP Keyword Documentation."""

import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin


class _SAPDocHTMLParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.in_title = False
        self.in_heading = False
        self.in_code = False
        self.in_script_or_style = False
        self.in_td_th = False
        self.title_parts: list[str] = []
        self.headings: list[str] = []
        self.code_blocks: list[str] = []
        self.text_parts: list[str] = []
        self.links: list[str] = []
        self.tables: list[list[list[str]]] = []
        self._cur_table: list[list[str]] = []
        self._cur_row: list[str] = []
        self._cur_cell: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_dict = dict(attrs)
        if tag == "title":
            self.in_title = True
        elif tag in ("h1", "h2", "h3", "h4"):
            self.in_heading = True
        elif tag in ("pre", "code"):
            self.in_code = True
        elif tag in ("script", "style", "noscript"):
            self.in_script_or_style = True
        elif tag == "a" and attr_dict.get("href"):
            href = attr_dict["href"]
            if href and not href.startswith(("#", "javascript:", "mailto:")):
                self.links.append(urljoin(self.base_url, href))
        elif tag == "table":
            self._cur_table = []
        elif tag == "tr":
            self._cur_row = []
        elif tag in ("td", "th"):
            self.in_td_th = True
            self._cur_cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        elif tag in ("h1", "h2", "h3", "h4"):
            self.in_heading = False
        elif tag in ("pre", "code"):
            self.in_code = False
        elif tag in ("script", "style", "noscript"):
            self.in_script_or_style = False
        elif tag in ("td", "th"):
            self.in_td_th = False
            self._cur_row.append("".join(self._cur_cell).strip())
        elif tag == "tr" and self._cur_row:
            self._cur_table.append(self._cur_row)
            self._cur_row = []
        elif tag == "table" and self._cur_table:
            self.tables.append(self._cur_table)
            self._cur_table = []

    def handle_data(self, data: str) -> None:
        if self.in_script_or_style:
            return
        if self.in_title:
            self.title_parts.append(data.strip())
        if self.in_heading and data.strip():
            self.headings.append(data.strip())
        if self.in_code and data.strip():
            self.code_blocks.append(data.strip())
        if self.in_td_th:
            self._cur_cell.append(data)
        if data.strip():
            self.text_parts.append(data.strip())


def parse_html_page(html: str, base_url: str) -> dict[str, Any]:
    parser = _SAPDocHTMLParser(base_url)
    parser.feed(html or "")
    text = re.sub(r"\s+", " ", " ".join(parser.text_parts)).strip()
    title = " ".join(parser.title_parts).strip()
    is_js_shell = (
        len(text) < 250
        and ("javascript" in (html or "").lower() or "<app-root" in (html or "").lower() or "loading" in text.lower())
    )
    return {
        "title": title,
        "text": text,
        "text_length": len(text),
        "headings": parser.headings[:50],
        "tables": parser.tables[:20],
        "code_examples": parser.code_blocks[:20],
        "child_links": list(dict.fromkeys(parser.links)),
        "is_js_shell": is_js_shell,
    }
