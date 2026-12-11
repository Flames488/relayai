from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

_SENSITIVE_PATTERN = re.compile(
    r"(bearer\s+[a-z0-9\-._~+/]+=*|xai-[a-z0-9\-_]+|gsk_[a-z0-9\-_]+|re_[a-z0-9\-_]+|\d{8,}:[a-z0-9_\-]{20,})",
    re.IGNORECASE,
)


def redact_sensitive(text: str) -> str:
    return _SENSITIVE_PATTERN.sub("[REDACTED]", text)


class JsonFormatter(logging.Formatter):
    """Structured UTC JSON log formatter with basic secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive(record.getMessage()),
        }
        for key in ("request_id", "method", "path", "status_code", "event"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = redact_sensitive(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root.handlers = [handler]
