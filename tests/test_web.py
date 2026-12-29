"""Requests and answers, and who may do what."""

import hashlib
import json
from pathlib import Path

import pytest

from recap.files import MemoryFiles
from recap.library import MemoryLibrary
from recap.study import Study
from recap.web import ROOT, Request, Web

SAMPLE = (Path(__file__).parent.parent / "samples" / "databases.pdf").read_bytes()
CODE = "abcde-fghjk"


@pytest.fixture(scope="module")
def web():
    study = Study(MemoryLibrary(), MemoryFiles())
    return Web(lambda: study, hashlib.sha256(b"abcdefghjk").hexdigest())


def ask(web, method, path, body=b"", cookie="", **query):
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    response = web.handle(Request(method, path, query, {"cookie": cookie}, body))
    kind = response.headers.get("Content-Type", "")
    return response, json.loads(response.body) if kind.startswith("application/json") else None


@pytest.fixture(scope="module")
def cookie(web):
    response, _ = ask(web, "POST", "/api/session", {"code": " ABCDE FGHJK "})
    return response.headers["Set-Cookie"].split(";")[0]


def test_signing_in_and_out(web, cookie):
    response, _ = ask(web, "POST", "/api/session", {"code": CODE})
    assert {"HttpOnly", "SameSite=Strict", "Secure"} <= set(response.headers["Set-Cookie"].split("; "))
    assert ask(web, "GET", "/api/session", cookie=cookie)[1] == {"owner": True}
    assert ask(web, "POST", "/api/session", {"code": "wrong"})[0].status == 401
    assert "Max-Age=0" in ask(web, "DELETE", "/api/session")[0].headers["Set-Cookie"]


@pytest.mark.parametrize("body", [b"", b"[]", b"not json", b'{"code": null}', b'{"code": {"a": 1}}'])
def test_strange_sign_ins_are_refused(web, body):
    assert ask(web, "POST", "/api/session", body)[0].status in (400, 401)


def test_without_a_code_nobody_is_the_owner():
    web = Web(lambda: 1 / 0, "")
    assert ask(web, "POST", "/api/session", {"code": ""})[0].status == 401
    assert ask(web, "GET", "/api/lectures", cookie="recap=")[1]["owner"] is False


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/api/lectures"), ("DELETE", "/api/lectures/x"), ("PATCH", "/api/lectures/x"), ("POST", "/api/cards/x"), ("DELETE", "/api/cards/x")],
)
def test_visitors_can_change_nothing(web, method, path):
    assert ask(web, method, path)[0].status == 401
    assert ask(web, method, path, cookie="recap=guess")[0].status == 401


def test_visitors_never_see_the_owners_lectures(web, cookie):
    lecture = ask(web, "POST", "/api/lectures", b"%PDF-1.4 mine", cookie, name="private.pdf")[1]["id"]
    assert lecture not in [item["id"] for item in ask(web, "GET", "/api/lectures")[1]["lectures"]]
    assert ask(web, "GET", f"/api/lectures/{lecture}")[0].status == 404
    assert ask(web, "GET", f"/api/lectures/{lecture}/file")[0].status == 404
    ask(web, "DELETE", f"/api/lectures/{lecture}", cookie=cookie)


def test_visitors_can_use_the_examples_when_the_database_is_down():
    web = Web(lambda: 1 / 0, "0" * 64)
    lectures = ask(web, "GET", "/api/lectures")[1]["lectures"]
    assert len(lectures) == 2
    assert ask(web, "GET", "/api/search", q="database")[1]["results"]
    assert len(ask(web, "GET", "/api/practice", size="80")[1]["cards"]) > 50
    assert ask(web, "GET", f"/api/lectures/{lectures[0]['id']}/file")[0].body.startswith(b"%PDF-")


def test_errors_are_hidden_from_the_visitor():
    web = Web(lambda: 1 / 0, hashlib.sha256(b"abcdefghjk").hexdigest())
    response, data = ask(web, "GET", "/api/lectures", cookie="recap=abcdefghjk")
    assert response.status == 500 and "division" not in data["error"]


@pytest.mark.parametrize("path", ["/../function_app.py", "/../../etc/passwd", "/recap/web.py", "/fonts", "/nothing.html", "/fonts/LICENSE-atkinson.txt"])
def test_only_the_site_is_served(web, path):
    assert ask(web, "GET", path)[0].status == 404


def test_pages_have_their_type_safety_headers_and_a_tag(web):
    response, _ = ask(web, "GET", "/")
    assert response.headers["Content-Type"].startswith("text/html") and "default-src 'self'" in response.headers["Content-Security-Policy"]
    again = web.handle(Request("GET", "/", {}, {"if-none-match": response.headers["ETag"]}))
    assert again.status == 304 and again.body == b""


def test_the_page_only_uses_files_that_exist(web):
    import re

    html, css = (ROOT / "web/index.html").read_text(), (ROOT / "web/style.css").read_text()
    for path in re.findall(r'(?:href|src)="(/[^"#]+)"', html) + ["/" + url for url in re.findall(r"url\((fonts/[^)]+)\)", css)]:
        assert ask(web, "GET", path)[0].status == 200, path
    # The security policy blocks these, so they would silently not work.
    assert "<style" not in html and "style=" not in html and "onclick=" not in html


def test_odd_numbers_and_addresses(web, cookie):
    assert len(ask(web, "GET", "/api/practice", size="-5")[1]["cards"]) == 10
    assert ask(web, "GET", "/api/")[0].status == 404
    assert ask(web, "GET", "/api/lectures/a/b/c")[0].status == 404
    assert ask(web, "POST", "/api/lectures", b"no", cookie)[1]["error"].startswith("This file is not a PDF")
