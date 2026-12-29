"""Runs Recap on your own computer, without Azure: python dev.py, then open http://localhost:8000

Uploads are kept in memory and disappear when you stop it. The access code is "test".
"""

import hashlib
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlsplit

from recap.files import MemoryFiles
from recap.library import MemoryLibrary
from recap.study import Study
from recap.web import Request, Web


class ReadingFiles(MemoryFiles):
    """Plays the part of Event Grid: a stored file starts the reading in the background."""

    def save(self, name, data):
        super().save(name, data)
        threading.Timer(1.5, study.read, [name.removesuffix(".pdf")]).start()


study = Study(MemoryLibrary(), ReadingFiles())
web = Web(lambda: study, hashlib.sha256(b"test").hexdigest(), secure=False)


class Handler(BaseHTTPRequestHandler):
    def answer(self):
        url = urlsplit(self.path)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        headers = {name.lower(): value for name, value in self.headers.items()}
        response = web.handle(Request(self.command, unquote(url.path), dict(parse_qsl(url.query)), headers, body))
        self.send_response(response.status)
        for name, value in response.headers.items():
            self.send_header(name, value)
        if response.status not in (204, 304):
            self.send_header("Content-Length", str(len(response.body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(response.body)

    do_GET = do_HEAD = do_POST = do_PATCH = do_DELETE = answer

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print(f"Recap is running at http://localhost:{port} (access code: test)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
