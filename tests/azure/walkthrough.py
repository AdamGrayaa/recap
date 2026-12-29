"""Uses the running app like a student would: upload, read, search, practise, delete.

Start tests/azure/compose.yml first. Event Grid has no stand-in, so this script delivers its event by hand.
"""

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from azure.cosmos import CosmosClient, PartitionKey
from azure.core.exceptions import ResourceExistsError
from azure.storage.blob import BlobServiceClient

SITE = "http://127.0.0.1:8090"
STORAGE = "DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;"
COSMOS_KEY = "C2y6yDjf5/R+ob0N8A7Cgv30VRDJIWEHLM+4QDU5DE2nQ9nDuVTqobD4b8mGGyPMbIZnqyMsEcaGQy67XIw/Jw=="
SAMPLE = Path(__file__).parent.parent.parent / "samples" / "introduction-to-cloud-computing.pdf"
cookie = ""


def call(method, path, body=None, headers=None):
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    request = urllib.request.Request(SITE + path, data, {"Cookie": cookie, **(headers or {})}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read()


def wait(what, check, seconds=90):
    end = time.monotonic() + seconds
    while True:
        try:
            if check():
                print(f"ok  {what}")
                return
            problem = "not yet"
        except Exception as error:
            problem = repr(error)
        if time.monotonic() > end:
            raise SystemExit(f"FAILED  {what}: {problem}")
        time.sleep(1)


def expect(what, truth, detail=""):
    if not truth:
        raise SystemExit(f"FAILED  {what} {detail}")
    print(f"ok  {what}")


def set_up_database():
    client = CosmosClient("http://127.0.0.1:8081", COSMOS_KEY)
    paths = ["/kind/?", "/lecture/?", "/due/?", "/words/[]/?"]  # the same as in infra/main.tf
    policy = {"indexingMode": "consistent", "includedPaths": [{"path": path} for path in paths], "excludedPaths": [{"path": "/*"}]}
    client.create_database_if_not_exists("recap").create_container_if_not_exists("items", PartitionKey("/space"), indexing_policy=policy)
    return True


def set_up_storage():
    try:
        BlobServiceClient.from_connection_string(STORAGE).create_container("lectures")
    except ResourceExistsError:
        pass
    return True


def deliver(lecture):
    event = {
        "id": f"test-{lecture}",
        "topic": "/test",
        "subject": f"/blobServices/default/containers/lectures/blobs/{lecture}.pdf",
        "eventType": "Microsoft.Storage.BlobCreated",
        "eventTime": "2027-01-01T00:00:00Z",
        "dataVersion": "1",
        "metadataVersion": "1",
        "data": {"api": "PutBlob"},
    }
    headers = {"Content-Type": "application/json", "aeg-event-type": "Notification", "aeg-sas-key": "local-test-only"}
    return call("POST", "/runtime/webhooks/EventGrid?functionName=read_lecture&code=local-test-only", json.dumps([event]).encode(), headers)[0]


wait("the database is up", set_up_database)
wait("the storage is up", set_up_storage)
wait("the app is up", lambda: call("GET", "/api/health")[0] == 200)

status, headers, body = call("GET", "/")
expect("the home page opens", status == 200 and b"<title>Recap" in body and "Content-Security-Policy" in headers, status)
expect("the font has its type", call("GET", "/fonts/young-serif-latin-400-normal.woff2")[1]["Content-Type"] == "font/woff2")
expect("code is not served", call("GET", "/../function_app.py")[0] == 404 and call("GET", "/host.json")[0] == 404)
expect("visitors see the examples", len(json.loads(call("GET", "/api/lectures")[2])["lectures"]) == 2)
expect("visitors can't upload", call("POST", "/api/lectures?name=x.pdf", SAMPLE.read_bytes())[0] == 401)
expect("a wrong code is refused", call("POST", "/api/session", {"code": "nope"})[0] == 401)

status, headers, _ = call("POST", "/api/session", {"code": "TEST"})
expect("the right code signs in", status == 200, status)
cookie = headers["Set-Cookie"].split(";")[0]

status, _, body = call("POST", "/api/lectures?name=week%201.pdf", SAMPLE.read_bytes(), {"Content-Type": "application/pdf"})
lecture = json.loads(body)
expect("a PDF is accepted", status == 202 and lecture["status"] == "waiting", (status, body[:200]))
key = lecture["id"]
items = CosmosClient("http://127.0.0.1:8081", COSMOS_KEY).get_database_client("recap").get_container_client("items")
record = items.read_item(key, "me")
items.upsert_item(record | {"status": "reading", "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
expect("an event is refused while another copy is reading, so it comes back", deliver(key) >= 500)
items.upsert_item(record)
expect("the event is accepted", deliver(key) in (200, 202))
wait("the lecture is read", lambda: json.loads(call("GET", f"/api/lectures/{key}")[2])["status"] == "ready")
expect("a second event does no harm", deliver(key) in (200, 202))

lecture = json.loads(call("GET", f"/api/lectures/{key}")[2])
expect("it has notes, terms and questions", len(lecture["sections"]) > 8 and len(lecture["glossary"]) > 10 and lecture["cards"] > 20)
expect("no internal fields leak", not [name for name in lecture if name.startswith("_") or name == "space"], list(lecture))
results = json.loads(call("GET", "/api/search?q=storing%20files")[2])["results"]
expect("search finds the right page first", results and results[0]["page"] == 7, results[:1])
expect("search copes with strange input", call("GET", "/api/search?q=%27%20OR%201%3D1%20--")[0] == 200)

cards = json.loads(call("GET", "/api/practice")[2])["cards"]
expect("ten questions are dealt", len(cards) == 10, len(cards))
before = json.loads(call("GET", "/api/lectures")[2])["due"]
expect("an answer is saved", json.loads(call("POST", f"/api/cards/{cards[0]['id']}", {"correct": True})[2])["step"] == 1)
expect("the question rests", json.loads(call("GET", "/api/lectures")[2])["due"] == before - 1)
expect("a question can be removed", call("DELETE", f"/api/cards/{cards[1]['id']}")[0] == 204)
expect("the PDF opens", call("GET", f"/api/lectures/{key}/file")[2][:5] == b"%PDF-")
expect("it can be renamed", json.loads(call("PATCH", f"/api/lectures/{key}", {"title": "Week 1"})[2])["title"] == "Week 1")
expect("it can be deleted", call("DELETE", f"/api/lectures/{key}")[0] == 204)
expect("nothing is left", json.loads(call("GET", "/api/lectures")[2]) == {"lectures": [], "due": 0, "owner": True})
expect("a broken PDF is explained", (json.loads(call("POST", "/api/lectures?name=x.pdf", b"%PDF-1.7 broken")[2]).get("status")) == "waiting")
print("All good.")
