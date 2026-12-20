"""Loopback-only incident log and short-lived failure probe for the Kind lab."""

import json
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

history = deque(maxlen=100)
marker = Path("/scratch/drill")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Only emit structured incident events.

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def do_GET(self):
        if self.path == "/probe":
            try:
                failing = time.time() - marker.stat().st_mtime < 120
            except FileNotFoundError:
                failing = False
            self.send_response(503 if failing else 200)
            self.end_headers()
            return
        if self.path == "/incidents":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(list(history)).encode())
            return
        self.send_error(404)

    def do_POST(self):
        if self.path != "/incidents":
            self.send_error(404)
            return
        try:
            length = int(self.headers["Content-Length"])
            if not 0 < length <= 65536:
                raise ValueError
            payload = json.loads(self.rfile.read(length))
            labels = payload["groupLabels"]
            event = dict(timestamp=time.time(), status=payload["status"],
                         alert=labels["alertname"], severity=labels["severity"])
            if event["status"] not in ("firing", "resolved"):
                raise ValueError
        except (ValueError, TypeError, KeyError):
            self.send_error(400)
            return
        history.append(event)
        print(json.dumps(event), flush=True)
        self.send_response(204)
        self.end_headers()


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 9080), Handler).serve_forever()
