"""Local edge release HTTP server."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .publication.service import dispatch


class Receiver(BaseHTTPRequestHandler):
    def write(self, outcome) -> None:
        status, document = outcome
        payload = json.dumps(document, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        self.write(dispatch(self.server.commission, "GET", urlparse(self.path).path, None))

    def do_POST(self) -> None:
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 8 * 1024 * 1024:
                self.write((413, {"error": "request outside size bounds"}))
                return
            document = json.loads(self.rfile.read(size))
        except (ValueError, UnicodeError):
            self.write((400, {"error": "malformed request"}))
            return
        self.write(dispatch(self.server.commission, "POST", urlparse(self.path).path, document))


def listen(commission, address: str, port: int) -> None:
    with ThreadingHTTPServer((address, port), Receiver) as server:
        server.commission = commission
        server.serve_forever()
