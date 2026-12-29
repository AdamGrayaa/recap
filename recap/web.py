"""Answers web requests: the pages of the site and its API.

It knows nothing about Azure, so the same code runs in Azure Functions, on a laptop and in the tests.
"""

import hashlib
import hmac
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

from .files import MemoryFiles
from .library import MemoryLibrary
from .study import MAX_BYTES, Refused, Study

ROOT = Path(__file__).parent.parent
COOKIE = "recap"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".woff2": "font/woff2",
    ".webmanifest": "application/manifest+json",
}
SECURITY = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
}

log = logging.getLogger("recap")


@dataclass
class Request:
    method: str
    path: str
    query: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)  # names in lower case
    body: bytes = b""


@dataclass
class Response:
    status: int = 200
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)


class Problem(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Web:
    """`mine` opens the owner's lectures. It is only called for a signed-in visitor,
    so the examples keep working when the database is away."""

    def __init__(self, mine: Callable[[], Study], code_hash: str, secure: bool = True):
        self.mine, self.code_hash, self.secure = mine, code_hash.strip().lower(), secure

    @cached_property
    def examples(self) -> Study:
        """The example lectures, read from the PDFs in samples/ by the same code as any upload."""
        study = Study(MemoryLibrary(), MemoryFiles())
        for path in sorted((ROOT / "samples").glob("*.pdf")):
            study.read(study.add(path.name, path.read_bytes())["id"])
        return study

    def handle(self, request: Request) -> Response:
        try:
            response = self._api(request) if request.path.startswith("/api/") else _static(request)
        except Problem as problem:
            response = _json({"error": str(problem)}, problem.status)
        except Refused as refused:
            response = _json({"error": str(refused)}, 400)
        except Exception:
            log.exception("%s %s failed", request.method, re.sub(r"[\r\n]", "", request.path))
            response = _json({"error": "Something broke on our side. Try again in a minute."}, 500)
        response.headers = SECURITY | response.headers
        return response

    # Signing in. There is one owner and one long random code, so there are no accounts to manage.

    def _matches(self, code: str) -> bool:
        given = hashlib.sha256(re.sub(r"[\s-]", "", code).lower().encode()).hexdigest()
        return bool(self.code_hash) and hmac.compare_digest(given, self.code_hash)

    def _signed_in(self, request: Request) -> bool:
        try:
            cookie = SimpleCookie(request.headers.get("cookie", "")).get(COOKIE)
        except CookieError:
            return False
        return bool(cookie) and self._matches(cookie.value)

    def _cookie(self, value: str, seconds: int) -> dict[str, str]:
        # HttpOnly hides it from scripts. SameSite=Strict keeps it out of requests that other sites start.
        secure = "; Secure" if self.secure else ""
        return {"Set-Cookie": f"{COOKIE}={value}; Path=/; Max-Age={seconds}; HttpOnly; SameSite=Strict{secure}"}

    def _api(self, request: Request) -> Response:
        method, parts = request.method, request.path.removeprefix("/api/").strip("/").split("/")
        if parts == ["health"]:
            return _json({"ok": True})
        if parts == ["session"]:
            return self._session(request)

        owner = self._signed_in(request)
        if method != "GET" and not owner:
            raise Problem(401, "Sign in to change anything.")
        study = self.mine() if owner else self.examples

        match method, parts:
            case "GET", ["lectures"]:
                return _json({"lectures": study.lectures(), "due": study.due(), "owner": owner})
            case "POST", ["lectures"]:
                if len(request.body) > MAX_BYTES:
                    raise Problem(413, "This file is larger than 20 MB. Export it with smaller images and try again.")
                return _json(study.add(request.query.get("name", "lecture.pdf"), request.body), 202)
            case "GET", ["lectures", lecture]:
                return _json(_found(study.lecture(lecture)))
            case "PATCH", ["lectures", lecture]:
                return _json(_found(study.rename(lecture, str(_read_json(request).get("title", "")))))
            case "DELETE", ["lectures", lecture]:
                study.delete(lecture)
                return Response(204)
            case "GET", ["lectures", lecture, "file"]:
                data = study.file(lecture)
                if data is None:
                    raise Problem(404, "That file is gone.")
                headers = {"Content-Type": "application/pdf", "Content-Disposition": "inline", "Cache-Control": "private, max-age=3600"}
                return Response(200, data, headers)
            case "GET", ["search"]:
                query = request.query.get("q", "").strip()
                return _json({"results": study.search(query) if query else []})
            case "GET", ["practice"]:
                size = request.query.get("size", "10")
                size = min(int(size), 80) if size.isdecimal() else 10
                return _json({"cards": study.practice(request.query.get("lecture") or None, size)})
            case "POST", ["cards", card]:
                return _json(_found(study.answer(card, _read_json(request).get("correct") is True)))
            case "DELETE", ["cards", card]:
                study.drop_card(card)
                return Response(204)
        raise Problem(404, "There is nothing at this address.")

    def _session(self, request: Request) -> Response:
        if request.method == "GET":
            return _json({"owner": self._signed_in(request)})
        if request.method == "DELETE":
            return Response(204, headers=self._cookie("", 0))
        if request.method != "POST":
            raise Problem(405, "Use GET, POST or DELETE.")
        code = str(_read_json(request).get("code", ""))[:200]
        if not self._matches(code):
            raise Problem(401, "That code is not right. Check it and try again.")
        response = _json({"owner": True})
        response.headers |= self._cookie(re.sub(r"[\s-]", "", code).lower(), 60 * 60 * 24 * 90)
        return response


def _found(record: dict | None) -> dict:
    if record is None:
        raise Problem(404, "That is gone. It may have been deleted.")
    return record


def _read_json(request: Request) -> dict:
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise Problem(400, "That request could not be read.")
    return data


def _json(data: dict, status: int = 200) -> Response:
    body = json.dumps(data, ensure_ascii=False).encode()
    return Response(status, body, {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"})


def _static(request: Request) -> Response:
    if request.method not in ("GET", "HEAD"):
        raise Problem(405, "This address only shows pages.")
    folder = (ROOT / "web").resolve()
    path = (folder / (request.path.lstrip("/") or "index.html")).resolve()
    if not path.is_relative_to(folder) or path.suffix not in TYPES or not path.is_file():
        raise Problem(404, "There is no page at this address.")
    data = path.read_bytes()
    tag = f'"{hashlib.sha256(data).hexdigest()[:16]}"'
    # Fonts never change. Everything else is checked on each visit, so a new version shows up at once.
    cache = "public, max-age=31536000, immutable" if path.suffix == ".woff2" else "no-cache"
    headers = {"Content-Type": TYPES[path.suffix], "ETag": tag, "Cache-Control": cache}
    if request.headers.get("if-none-match") == tag:
        return Response(304, b"", headers)
    return Response(200, data, headers)
