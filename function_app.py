"""The two functions Azure runs. Everything they do lives in recap/."""

import logging
import os
from functools import cache

import azure.functions as func

from recap.files import BlobFiles
from recap.library import CosmosLibrary
from recap.study import Study
from recap.web import Request, Web

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

# The Azure libraries log every request they make, which would drown the app's own messages.
logging.getLogger("azure").setLevel(logging.WARNING)
logging.getLogger("pdfminer").setLevel(logging.ERROR)


@cache
def study() -> Study:
    """Opens the storage and the database once, then keeps the connections for the next request."""
    from azure.cosmos import CosmosClient
    from azure.identity import ManagedIdentityCredential
    from azure.storage.blob import BlobServiceClient

    # On Azure the app proves who it is with its managed identity. Keys are only for the emulators in the tests.
    identity = None if os.getenv("COSMOS_KEY") else ManagedIdentityCredential(client_id=os.environ["AZURE_CLIENT_ID"])
    if storage := os.getenv("STORAGE_CONNECTION"):
        blobs = BlobServiceClient.from_connection_string(storage)
    else:
        blobs = BlobServiceClient(os.environ["STORAGE_URL"], identity)
    cosmos = CosmosClient(os.environ["COSMOS_URL"], os.getenv("COSMOS_KEY") or identity)
    items = cosmos.get_database_client("recap").get_container_client("items")
    return Study(CosmosLibrary(items), BlobFiles(blobs.get_container_client("lectures")))


web = Web(study, os.getenv("CODE_HASH", ""), secure=os.getenv("INSECURE_COOKIE") != "yes")


@app.function_name("website")
@app.route("{*path}", trigger_arg_name="request", methods=["GET", "HEAD", "POST", "PATCH", "DELETE"])
def website(request: func.HttpRequest) -> func.HttpResponse:
    """Every web request: the pages of the site and its API."""
    answer = web.handle(
        Request(
            method=request.method,
            path="/" + request.route_params.get("path", ""),
            query=dict(request.params),
            headers={name.lower(): value for name, value in request.headers.items()},
            body=request.get_body(),
        )
    )
    kind = answer.headers.pop("Content-Type", None)
    return func.HttpResponse(answer.body, status_code=answer.status, headers=answer.headers, mimetype=kind)


@app.function_name("read_lecture")
@app.event_grid_trigger("event")
def read_lecture(event: func.EventGridEvent) -> None:
    """Event Grid calls this when a PDF lands in storage. An error here makes it try again later."""
    name = event.subject.rsplit("/", 1)[-1]
    study().read(name.removesuffix(".pdf"))
