"""Shared parts of the private model servers in this folder: loopback-only binding and silent JSON replies."""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler
from typing import Any

LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})


def require_loopback(host: str, what: str) -> None:
    """Exit unless the server binds to loopback: requests may hold patient data."""
    if host not in LOOPBACK:
        sys.exit(f"The {what} server must bind to loopback: requests may hold patient data.")


class JsonHandler(BaseHTTPRequestHandler):
    """Never logs requests (they may hold patient names) and replies with uncached JSON."""

    def log_message(self, format: str, *args: Any) -> None:
        return

    def reply(self, status: int, data: dict[str, Any]) -> None:
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def body(self, limit: int) -> bytes | None:
        """The request body, or None after replying 413 when it is empty or larger than ``limit``."""
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= limit:
            self.reply(413, {"error": "body too large"})
            return None
        return self.rfile.read(length)
