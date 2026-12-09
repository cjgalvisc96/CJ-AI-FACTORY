"""Pilot service the factory delivers to: a tiny stdlib HTTP app, so CI needs no dependencies."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FEATURES = Path(__file__).with_name("features.json")
VERSION = os.environ.get("APP_VERSION", "dev")
ENVIRONMENT = os.environ.get("APP_ENVIRONMENT", "local")


def features() -> list[dict[str, str]]:
    return json.loads(FEATURES.read_text())


def page() -> str:
    items = "".join(f"<li><b>{f['title']}</b> <code>{f['id']}</code></li>" for f in features())
    return (
        "<!doctype html><title>demo-app</title>"
        "<body style='font-family:system-ui;max-width:720px;margin:48px auto'>"
        f"<h1>demo-app <small style='color:#888'>{ENVIRONMENT}</small></h1>"
        f"<p>Version <code>{VERSION}</code></p><h2>Delivered by the factory</h2><ul>{items}</ul></body>"
    )


def respond(path: str) -> tuple[int, str, str]:
    if path == "/healthz":
        return 200, "application/json", json.dumps({"status": "ok", "version": VERSION})
    if path == "/features":
        return 200, "application/json", json.dumps(features())
    if path == "/":
        return 200, "text/html; charset=utf-8", page()
    return 404, "application/json", json.dumps({"error": "not found"})


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - name fixed by http.server
        status, content_type, body = respond(self.path.split("?")[0])
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *_: object) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()  # noqa: S104
