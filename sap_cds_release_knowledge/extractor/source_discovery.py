"""Discover relevant child SAP CDS documentation URLs from index pages."""

from urllib.parse import urlparse


CDS_KEYWORDS = (
    "cds", "abapcds", "annotation", "function", "cast", "data_type", "datatype",
    "parameter", "analytics", "consumption", "aggregation", "association", "join",
    "projection", "entity", "accesscontrol", "dcl", "currency", "quantity",
)


def filter_cds_child_urls(links: list[str], max_urls: int = 40) -> list[str]:
    selected: list[str] = []
    for url in links:
        parsed = urlparse(url)
        if "help.sap.com" not in (parsed.netloc or "").lower():
            continue
        low = url.lower()
        if any(k in low for k in CDS_KEYWORDS) and url not in selected:
            selected.append(url)
        if len(selected) >= max_urls:
            break
    return selected
