"""iPhone notifications through ntfy (free, no account)."""
from __future__ import annotations

import logging
import urllib.request

log = logging.getLogger(__name__)


class Notifier:
    def __init__(self, server: str, topic: str, dry_run: bool = False):
        self.url = f"{server.rstrip('/')}/{topic}"
        self.dry_run = dry_run

    def send(self, title: str, message: str, priority: str = "default", tags: str = "") -> bool:
        if self.dry_run:
            log.info("NOTIFY [%s] %s: %s", priority, title, message)
            return True
        req = urllib.request.Request(self.url, data=message.encode("utf-8"), method="POST")
        # HTTP headers must be latin-1; keep titles plain ASCII.
        req.add_header("Title", title.encode("ascii", "ignore").decode())
        req.add_header("Priority", priority)
        if tags:
            req.add_header("Tags", tags)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return 200 <= resp.status < 300
        except OSError as e:
            # A failed notification must never stop booking; log it loudly.
            log.error("ntfy send failed: %s", e)
            return False
