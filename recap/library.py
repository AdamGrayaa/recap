"""Where lectures, pages and cards are kept.

Two versions with the same methods: one in memory for the example lectures, tests and
running on a laptop, and one in Azure Cosmos DB for the real thing.
"""

import copy
from collections.abc import Iterable
from typing import Protocol

from .search import query_words


class Library(Protocol):
    def lectures(self) -> list[dict]: ...
    def lecture(self, lecture: str) -> dict | None: ...
    def save_lecture(self, record: dict) -> None: ...
    def fill(self, record: dict, pages: list[dict], cards: list[dict]) -> None: ...
    def delete(self, lecture: str) -> None: ...
    def matching_pages(self, query: str) -> list[dict]: ...
    def cards(self, lecture: str | None = None, due: str | None = None, limit: int = 500) -> list[dict]: ...
    def count_due(self, now: str) -> int: ...
    def card(self, card: str) -> dict | None: ...
    def save_card(self, record: dict) -> None: ...
    def delete_card(self, card: str) -> None: ...


# The list of lectures doesn't need the notes, which are most of the record.
SUMMARY = ("id", "title", "status", "added", "started", "attempts", "problem", "pages", "words", "cards", "terms", "language", "file")


class MemoryLibrary:
    def __init__(self):
        self.records: dict[str, dict] = {}

    def _all(self, kind: str) -> list[dict]:
        return [copy.deepcopy(record) for record in self.records.values() if record["kind"] == kind]

    def _get(self, key: str) -> dict | None:
        return copy.deepcopy(self.records.get(key))

    def lectures(self) -> list[dict]:
        found = [{key: record[key] for key in SUMMARY if key in record} for record in self._all("lecture")]
        return sorted(found, key=lambda record: record["added"], reverse=True)

    def lecture(self, lecture: str) -> dict | None:
        return self._get(lecture)

    def save_lecture(self, record: dict) -> None:
        self.records[record["id"]] = copy.deepcopy(record)

    def fill(self, record: dict, pages: list[dict], cards: list[dict]) -> None:
        self._clear(record["id"], keep={item["id"] for item in pages + cards})
        for item in [*pages, *cards, record]:
            self.records[item["id"]] = copy.deepcopy(item)

    def delete(self, lecture: str) -> None:
        self._clear(lecture)
        self.records.pop(lecture, None)

    def _clear(self, lecture: str, keep: Iterable[str] = ()) -> None:
        for key in [key for key, record in self.records.items() if record.get("lecture") == lecture and key not in keep]:
            del self.records[key]

    def matching_pages(self, query: str) -> list[dict]:
        wanted = set(query_words(query))
        return [page for page in self._all("page") if wanted & set(page["words"])]

    def cards(self, lecture: str | None = None, due: str | None = None, limit: int = 500) -> list[dict]:
        found = [
            card
            for card in self._all("card")
            if (lecture is None or card["lecture"] == lecture) and (due is None or card["due"] <= due)
        ]
        return sorted(found, key=lambda card: card["due"])[:limit]

    def count_due(self, now: str) -> int:
        return sum(card["due"] <= now for card in self._all("card"))

    def card(self, card: str) -> dict | None:
        found = self._get(card)
        return found if found and found["kind"] == "card" else None

    def save_card(self, record: dict) -> None:
        self.records[record["id"]] = copy.deepcopy(record)

    def delete_card(self, card: str) -> None:
        self.records.pop(card, None)


class CosmosLibrary:
    """Everything of one student shares a partition key, so every question is answered by one partition."""

    def __init__(self, container, space: str = "me"):
        self.container, self.space = container, space

    def _query(self, query: str, limit: int | None = None, **values) -> list[dict]:
        parameters = [{"name": f"@{name}", "value": value} for name, value in values.items()]
        return list(self.container.query_items(query, parameters=parameters, partition_key=self.space, max_item_count=limit))

    def _get(self, key: str) -> dict | None:
        from azure.cosmos.exceptions import CosmosResourceNotFoundError

        try:
            return _without_system_fields(self.container.read_item(key, partition_key=self.space))
        except CosmosResourceNotFoundError:
            return None

    def _batch(self, operations: list[tuple]) -> None:
        """Many small writes in one request. Cosmos takes at most 100 operations or 2 MB at a time."""
        for start in range(0, len(operations), 25):
            self.container.execute_item_batch(operations[start : start + 25], partition_key=self.space)

    def lectures(self) -> list[dict]:
        fields = ", ".join(f"c.{name}" for name in SUMMARY)
        found = self._query(f"SELECT {fields} FROM c WHERE c.kind = 'lecture'")
        return sorted(found, key=lambda record: record["added"], reverse=True)

    def lecture(self, lecture: str) -> dict | None:
        return self._get(lecture)

    def save_lecture(self, record: dict) -> None:
        self.container.upsert_item({**record, "space": self.space})

    def fill(self, record: dict, pages: list[dict], cards: list[dict]) -> None:
        self._clear(record["id"], keep={item["id"] for item in pages + cards})
        self._batch([("upsert", ({**item, "space": self.space},)) for item in pages + cards])
        self.save_lecture(record)  # last, so a lecture is never "ready" while half of it is missing

    def delete(self, lecture: str) -> None:
        self._clear(lecture)
        if self._get(lecture):
            self.container.delete_item(lecture, partition_key=self.space)

    def _clear(self, lecture: str, keep: Iterable[str] = ()) -> None:
        found = self._query("SELECT VALUE c.id FROM c WHERE c.lecture = @lecture", lecture=lecture)
        self._batch([("delete", (key,)) for key in found if key not in keep])

    def matching_pages(self, query: str) -> list[dict]:
        wanted = query_words(query)
        if not wanted:
            return []
        test = " OR ".join(f"ARRAY_CONTAINS(c.words, @w{number})" for number in range(len(wanted)))
        return self._query(
            f"SELECT c.lecture, c.page, c.text, c.counts, c.length FROM c WHERE c.kind = 'page' AND ({test})",
            **{f"w{number}": word for number, word in enumerate(wanted)},
        )

    def cards(self, lecture: str | None = None, due: str | None = None, limit: int = 500) -> list[dict]:
        test, values = "c.kind = 'card'", {}
        if lecture:
            test, values["lecture"] = test + " AND c.lecture = @lecture", lecture
        if due:
            test, values["due"] = test + " AND c.due <= @due", due
        found = self._query(f"SELECT TOP {int(limit)} * FROM c WHERE {test} ORDER BY c.due", **values)
        return [_without_system_fields(card) for card in found]

    def count_due(self, now: str) -> int:
        return self._query("SELECT VALUE COUNT(1) FROM c WHERE c.kind = 'card' AND c.due <= @now", now=now)[0]

    def card(self, card: str) -> dict | None:
        found = self._get(card)
        return found if found and found["kind"] == "card" else None

    def save_card(self, record: dict) -> None:
        self.container.upsert_item({**record, "space": self.space})

    def delete_card(self, card: str) -> None:
        from azure.cosmos.exceptions import CosmosResourceNotFoundError

        try:
            self.container.delete_item(card, partition_key=self.space)
        except CosmosResourceNotFoundError:
            pass  # already gone


def _without_system_fields(record: dict) -> dict:
    return {key: value for key, value in record.items() if not key.startswith("_") and key != "space"}
