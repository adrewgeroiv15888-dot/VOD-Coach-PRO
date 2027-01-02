"""Serve only the pinned standalone replay, without desktop API or profile."""
from __future__ import annotations

import hashlib
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

NAME = "Replay-Local.html"
SHA256 = "83f5ff7406bae4faf621f263c27c3624e6c5b00971cd040658d442713a3f9f9d"
SIZE = 8394180


def checked_page(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size != SIZE:
        raise ValueError("Missing standalone replay")
    page = path.read_bytes()
    if hashlib.sha256(page).hexdigest() != SHA256:
        raise ValueError("Wrong standalone replay build")
    return page


def serve(window):
    root = Path(sys._MEIPASS) / "offline" if getattr(sys, "frozen", False) else (
        Path(__file__).resolve().parents[1] / "tools/cs2-replay-viewer/local-import/dist"
    )
    page = checked_page(root / NAME)
    # Read the CSP only from verified bytes. The standalone build pins both inline blocks.
    policy = page.split(b'http-equiv="Content-Security-Policy" content="', 1)[1].split(b'"', 1)[0].decode("ascii")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def setup(self):
            self.request.settimeout(5)
            super().setup()

        def send_error(self, code, message=None, explain=None):
            # Do not reflect paths, methods, or other request data.
            self.send_response_only(code)
            self.send_header("Connection", "close")
            self.send_header("Content-Length", "0")
            self.end_headers()
            self.close_connection = True

        def do_GET(self):
            if self.headers.get_all("Host") != [authority]:
                return self.send_error(403)
            # BaseHTTPRequestHandler normalizes a leading double slash.
            if self.requestline.split()[1] != "/" + NAME:
                return self.send_error(404)
            if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Length", "0") != "0":
                return self.send_error(400)
            self.send_response_only(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.send_header("Content-Security-Policy", policy + "; frame-ancestors 'none'; object-src 'none'")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command == "GET":
                try:
                    self.wfile.write(page)
                except (ConnectionError, TimeoutError):
                    pass

        do_HEAD = do_GET

    class Loopback(ThreadingHTTPServer):
        allow_reuse_address = False
        allow_reuse_port = False

    with Loopback(("127.0.0.1", 0), Handler) as server:
        port = server.server_port
        authority = f"127.0.0.1:{port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            window(f"http://{authority}/{NAME}", port)
        finally:
            server.shutdown()
            thread.join()
