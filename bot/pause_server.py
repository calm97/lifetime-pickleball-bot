"""Tiny Pause / Resume page. Only reachable at a long secret URL.

He saves http://SERVER_IP:PORT/<secret>/ to his iPhone home screen.
"""
from __future__ import annotations

import html
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class PauseState:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def is_paused(self) -> bool:
        with self._lock:
            if not self.path.exists():
                return False
            return bool(json.loads(self.path.read_text()).get("paused", False))

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            self.path.write_text(json.dumps({"paused": paused}))


PAGE = """<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes"><title>Pickleball bot</title>
<style>body{{font-family:-apple-system,sans-serif;text-align:center;padding:40px 20px;background:#111;color:#fff}}
.s{{font-size:28px;margin:20px 0 40px}}button{{font-size:24px;width:100%;padding:24px;border:0;border-radius:16px;margin:10px 0;color:#fff}}
.p{{background:#d33}}.r{{background:#2a2}}</style></head><body>
<div>Pickleball bot is</div><div class="s"><b>{status}</b></div>
<form method="post" action="pause"><button class="p">Pause</button></form>
<form method="post" action="resume"><button class="r">Resume</button></form>
</body></html>"""


def make_handler(secret: str, state: PauseState, on_change):
    base = f"/{secret}/"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the secret out of logs
            pass

        def _page(self):
            status = "PAUSED" if state.is_paused() else "RUNNING"
            body = PAGE.format(status=html.escape(status)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != base:
                self.send_error(404)
                return
            self._page()

        def do_POST(self):
            if self.path not in (base + "pause", base + "resume"):
                self.send_error(404)
                return
            paused = self.path.endswith("pause")
            state.set_paused(paused)
            on_change(paused)
            self.send_response(303)
            self.send_header("Location", base)
            self.end_headers()

    return Handler


def start(host: str, port: int, secret: str, state: PauseState, on_change) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(secret, state, on_change))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
