"""The work behind every button: add a lecture, read it, search, practise, delete."""

import hashlib
import logging
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from . import cards, notes, reader, review, search
from .files import Files
from .library import Library

MAX_BYTES = 20 * 1024 * 1024
MAX_LECTURES = 100
MAX_ATTEMPTS = 3
READING_LIMIT = timedelta(minutes=5)

log = logging.getLogger("recap")


class Refused(Exception):
    """Something the student can fix. The message is shown to them."""


class TryLater(Exception):
    """Reading didn't finish. Raising it makes Event Grid deliver the event again later."""


class Study:
    def __init__(self, library: Library, files: Files, clock=lambda: datetime.now(UTC)):
        self.library, self.files, self.clock = library, files, clock

    def _now(self) -> str:
        return _stamp(self.clock())

    # Adding a lecture

    def add(self, filename: str, data: bytes) -> dict:
        """Stores the file and returns at once. Reading it happens later, in read()."""
        if len(data) > MAX_BYTES:
            raise Refused("This file is larger than 20 MB. Export it with smaller images and try again.")
        if b"%PDF-" not in data[:1024]:
            raise Refused("This file is not a PDF. Export your slides as PDF first.")
        # The id comes from the content, so uploading the same file twice gives the same lecture.
        lecture = hashlib.sha256(data).hexdigest()[:16]
        known = self.library.lecture(lecture)
        if known and known["status"] == "ready":
            return _public(known)
        if not known and len(self.library.lectures()) >= MAX_LECTURES:
            raise Refused(f"Recap holds {MAX_LECTURES} lectures. Delete one you no longer need first.")
        record = {
            "id": lecture,
            "kind": "lecture",
            "title": filename.rsplit(".", 1)[0][:120] or "Untitled lecture",
            "file": filename[:200],
            "status": "waiting",
            "added": self._now(),
            "attempts": 0,
        }
        # The record goes first: storing the file is what starts the reading, and that needs the record.
        self.library.save_lecture(record)
        try:
            self.files.save(f"{lecture}.pdf", data)
        except Exception:
            self.library.delete(lecture)
            raise
        return _public(record)

    def read(self, lecture: str) -> None:
        """Turns a stored PDF into notes, searchable pages and cards. Safe to run twice for the same file."""
        record = self.library.lecture(lecture)
        if not record or record["status"] in ("ready", "failed"):
            return  # deleted in the meantime, or the event came twice
        now = self.clock()
        if record["status"] == "reading" and _stamp(now - READING_LIMIT) < record["started"]:
            raise TryLater("Another copy is reading this lecture.")
        if record["attempts"] >= MAX_ATTEMPTS:
            self._fail(record, "Reading this PDF took too long. Split it into smaller files and upload those.")
            return
        record |= {"status": "reading", "started": _stamp(now), "attempts": record["attempts"] + 1}
        self.library.save_lecture(record)

        data = self.files.load(f"{lecture}.pdf")
        if data is None:
            self._fail(record, "The file did not arrive. Upload it again.")
            return
        try:
            made = build(lecture, data, record["file"], self._now())
        except reader.Unreadable as problem:
            self._fail(record, str(problem))
            return
        except Exception:
            log.exception("Could not make notes from lecture %s", lecture)
            self._fail(record, "Recap could not make sense of this PDF. Try exporting it again.")
            return
        details, pages, deck = made
        if not self.library.lecture(lecture):
            return  # deleted while it was being read
        try:
            self.library.fill(record | details | {"status": "ready"}, pages, deck)
        except Exception as error:
            # Let the next delivery start at once instead of waiting for the five minutes to pass.
            self.library.save_lecture(record | {"status": "waiting"})
            raise TryLater("The database refused the notes.") from error
        log.info("Read lecture %s: %d pages, %d cards", lecture, len(pages), len(deck))

    def _fail(self, record: dict, problem: str) -> None:
        self.library.save_lecture(record | {"status": "failed", "problem": problem})

    # Looking at lectures

    def lectures(self) -> list[dict]:
        return [_public(record) for record in self.library.lectures()]

    def lecture(self, lecture: str) -> dict | None:
        record = self.library.lecture(lecture)
        if not record or record["kind"] != "lecture":
            return None
        now = self._now()
        deck = self.library.cards(lecture) if record["status"] == "ready" else []
        return _public(record) | {"due": sum(card["due"] <= now for card in deck), "known": sum(card["step"] >= 3 for card in deck)}

    def rename(self, lecture: str, title: str) -> dict | None:
        record = self.library.lecture(lecture)
        if not record or record["kind"] != "lecture":
            return None
        title = " ".join(title.split())[:120]
        if not title:
            raise Refused("Give the lecture a name.")
        if record["status"] != "ready":
            raise Refused("Wait until the lecture has been read, then rename it.")
        record["title"] = title
        self.library.save_lecture(record)
        return _public(record)

    def delete(self, lecture: str) -> None:
        record = self.library.lecture(lecture)
        if record and record["kind"] == "lecture":
            self.files.delete(f"{lecture}.pdf")
            self.library.delete(lecture)

    def file(self, lecture: str) -> bytes | None:
        return self.files.load(f"{lecture}.pdf") if self.library.lecture(lecture) else None

    # Searching

    def search(self, query: str) -> list[dict]:
        query = query[:200]
        lectures = {record["id"]: record for record in self.library.lectures() if record["status"] == "ready"}
        total = sum(record["pages"] for record in lectures.values())
        average = sum(record["words"] for record in lectures.values()) / (total or 1)
        pages = [page for page in self.library.matching_pages(query) if page["lecture"] in lectures]
        return [
            {
                "lecture": page["lecture"],
                "title": lectures[page["lecture"]]["title"],
                "page": page["page"],
                "snippet": search.snippet(page["text"], query),
            }
            for page in search.rank(query, pages, total, average)[:30]
        ]

    # Practising

    def due(self) -> int:
        return self.library.count_due(self._now())

    def practice(self, lecture: str | None = None, size: int = 10) -> list[dict]:
        """Cards that are due, oldest first. For one lecture, cards that are not due fill up the round."""
        found = self.library.cards(lecture, due=self._now(), limit=200)
        if lecture and len(found) < size:
            seen = {card["id"] for card in found}
            found += [card for card in self.library.cards(lecture) if card["id"] not in seen]
        titles = {record["id"]: record["title"] for record in self.library.lectures()}
        # Cards that were due at the same moment are mixed, so a round isn't one chapter after the other.
        found.sort(key=lambda card: (card["due"], hashlib.sha256((card["id"] + self._now()[:13]).encode()).digest()))
        keep = ("id", "type", "question", "choices", "answer", "page", "source", "lecture", "step")
        return [{key: card[key] for key in keep} | {"title": titles.get(card["lecture"], "")} for card in found[:size]]

    def answer(self, card: str, correct: bool) -> dict | None:
        record = self.library.card(card)
        if not record:
            return None
        record["step"], due = review.answered(record["step"], correct, self.clock())
        record["due"] = _stamp(due)
        self.library.save_card(record)
        return {"step": record["step"], "due": record["due"]}

    def drop_card(self, card: str) -> None:
        if self.library.card(card):
            self.library.delete_card(card)


def build(lecture: str, data: bytes, filename: str, now: str) -> tuple[dict, list[dict], list[dict]]:
    """The whole path from PDF to records, without storing anything."""
    document = reader.read(data, filename)
    written = notes.write(document)
    deck = [
        {
            "id": f"{lecture}-{card.id}",
            "kind": "card",
            "lecture": lecture,
            "step": 0,
            "due": now,
            "type": card.kind,
            **{key: value for key, value in asdict(card).items() if key not in ("id", "kind")},
        }
        for card in cards.make(written)
    ]
    pages = [
        {"id": f"{lecture}-p{number}", "kind": "page", "lecture": lecture, "page": number, "text": text}
        | search.index(text, written.language)
        for number, text in enumerate(document.pages, 1)
        if text
    ]
    details = {
        "title": document.title,
        "language": written.language,
        "pages": len(document.pages),
        "words": sum(page["length"] for page in pages),
        "cards": len(deck),
        "terms": len(written.terms),
        "sections": [asdict(section) for section in written.sections],
        "glossary": [asdict(term) for term in written.terms],
    }
    return details, pages, deck


def _public(record: dict) -> dict:
    return {key: value for key, value in record.items() if key not in ("kind", "attempts", "started", "words")}


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
