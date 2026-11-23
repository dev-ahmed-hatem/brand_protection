"""Structured JSON logging (Architecture §11).

Observability is deliberately minimal: structured logs, an error tracker and
uptime checks. What makes the logs usable is that every line carries the
correlation id bound to the request or task, so one user action can be
followed across the web tier and the workers.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from .context import current_principal

#: LogRecord attributes that are not payload, so everything else a caller
#: attaches via `extra=` can be emitted without listing it here.
_RESERVED = frozenset(
    {
        "args", "asctime", "created", "exc_info", "exc_text", "filename",
        "funcName", "levelname", "levelno", "lineno", "module", "msecs",
        "message", "msg", "name", "pathname", "process", "processName",
        "relativeCreated", "stack_info", "taskName", "thread", "threadName",
    }
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        principal = current_principal()

        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }

        if principal.correlation_id:
            payload["correlation_id"] = principal.correlation_id
        if principal.tenant_id:
            payload["tenant_id"] = principal.tenant_id
        if principal.actor_id:
            payload["actor"] = principal.actor_label
            payload["actor_type"] = principal.actor_type

        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value

        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str, ensure_ascii=False)
