"""Structured logging with automatic redaction of credentials and tokens."""

import logging
import re
from typing import Iterable


class SecretRedactionFilter(logging.Filter):
    """Logging filter that masks SAP credentials, API keys, cookies, and CSRF tokens."""

    _KEY_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
        re.compile(r"(?i)(password|sap_password|api_key|gemini_api_key|x-csrf-token|authorization|cookie|set-cookie)\s*[:=]\s*([^\s,;]+)"),
        re.compile(r"(?i)(Basic|Bearer)\s+[A-Za-z0-9+/=._-]+"),
    )

    def __init__(self, explicit_secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._explicit_secrets = [s for s in explicit_secrets if s and len(s) >= 3]

    def redact_text(self, text: str) -> str:
        """Mask known secret values and sensitive header/key-value patterns."""
        masked = text
        for secret in self._explicit_secrets:
            if secret in masked:
                masked = masked.replace(secret, "***REDACTED***")
        for pattern in self._KEY_VALUE_PATTERNS:
            if "Basic|Bearer" in pattern.pattern:
                masked = pattern.sub(r"\1 ***REDACTED***", masked)
            else:
                masked = pattern.sub(r"\1=***REDACTED***", masked)
        return masked

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self.redact_text(str(record.msg))
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    self.redact_text(str(a)) if isinstance(a, str) else a
                    for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: self.redact_text(str(v)) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def configure_logging(explicit_secrets: Iterable[str] = ()) -> logging.Logger:
    """Configure root logger with secret redaction filter."""
    root = logging.getLogger("cds_cube_agent")
    if not root.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        )
        handler.setFormatter(formatter)
        root.addHandler(handler)
    root.setLevel(logging.INFO)

    redactor = SecretRedactionFilter(explicit_secrets=explicit_secrets)
    for handler in root.handlers:
        handler.filters = [f for f in handler.filters if not isinstance(f, SecretRedactionFilter)]
        handler.addFilter(redactor)
    return root
