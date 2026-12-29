"""Where the PDFs themselves are kept: Azure Blob Storage, or memory on a laptop and in tests."""

from typing import Protocol


class Files(Protocol):
    def save(self, name: str, data: bytes) -> None: ...
    def load(self, name: str) -> bytes | None: ...
    def delete(self, name: str) -> None: ...


class MemoryFiles:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    def save(self, name: str, data: bytes) -> None:
        self.files[name] = data

    def load(self, name: str) -> bytes | None:
        return self.files.get(name)

    def delete(self, name: str) -> None:
        self.files.pop(name, None)


class BlobFiles:
    def __init__(self, container):
        self.container = container

    def save(self, name: str, data: bytes) -> None:
        from azure.storage.blob import ContentSettings

        self.container.upload_blob(name, data, overwrite=True, content_settings=ContentSettings("application/pdf"))

    def load(self, name: str) -> bytes | None:
        from azure.core.exceptions import ResourceNotFoundError

        try:
            return self.container.download_blob(name).readall()
        except ResourceNotFoundError:
            return None

    def delete(self, name: str) -> None:
        from azure.core.exceptions import ResourceNotFoundError

        try:
            self.container.delete_blob(name)
        except ResourceNotFoundError:
            pass  # already gone
