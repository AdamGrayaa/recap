"""What happens behind the buttons, with everything in memory."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pdfs import picture_only, slides

from recap import review, search
from recap.files import MemoryFiles
from recap.library import MemoryLibrary
from recap.study import MAX_BYTES, READING_LIMIT, Refused, Study, TryLater

SAMPLE = (Path(__file__).parent.parent / "samples" / "introduction-to-cloud-computing.pdf").read_bytes()


class Clock:
    def __init__(self):
        self.now = datetime(2027, 1, 10, 9, 0, tzinfo=UTC)

    def __call__(self):
        return self.now


@pytest.fixture
def study():
    return Study(MemoryLibrary(), MemoryFiles(), Clock())


@pytest.fixture
def filled(study):
    study.read(study.add("week 1.pdf", SAMPLE)["id"])
    return study


def test_an_upload_waits_until_it_is_read(study):
    lecture = study.add("week 1.pdf", SAMPLE)
    assert (lecture["status"], lecture["title"]) == ("waiting", "week 1")
    study.read(lecture["id"])
    lecture = study.lecture(lecture["id"])
    assert (lecture["status"], lecture["title"], lecture["pages"]) == ("ready", "Introduction to cloud computing", 12)
    assert lecture["due"] == lecture["cards"] > 20


def test_the_same_file_twice_is_one_lecture(filled):
    assert filled.add("copy.pdf", SAMPLE)["status"] == "ready"
    assert len(filled.lectures()) == 1


def test_a_second_event_keeps_the_progress(filled):
    lecture, card = filled.lectures()[0]["id"], filled.practice()[0]
    filled.answer(card["id"], True)
    filled.read(lecture)
    assert filled.library.card(card["id"])["step"] == 1


def test_only_one_copy_reads_at_a_time_and_a_crashed_one_is_replaced(study):
    lecture = study.add("a.pdf", SAMPLE)["id"]
    record = study.library.lecture(lecture)
    study.library.save_lecture(record | {"status": "reading", "attempts": 1, "started": "2027-01-10T08:59:00Z"})
    with pytest.raises(TryLater):
        study.read(lecture)
    study.clock.now += READING_LIMIT
    study.read(lecture)
    assert study.lecture(lecture)["status"] == "ready"


def test_a_pdf_that_keeps_crashing_is_given_up(study):
    lecture = study.add("a.pdf", SAMPLE)["id"]
    study.library.save_lecture(study.library.lecture(lecture) | {"attempts": 3})
    study.read(lecture)
    assert "too long" in study.lecture(lecture)["problem"]


def test_a_database_error_is_tried_again(study, monkeypatch):
    lecture = study.add("a.pdf", SAMPLE)["id"]
    fill = study.library.fill
    monkeypatch.setattr(study.library, "fill", lambda *_: 1 / 0)
    with pytest.raises(TryLater):
        study.read(lecture)
    monkeypatch.setattr(study.library, "fill", fill)
    study.read(lecture)
    assert study.lecture(lecture)["status"] == "ready"


def test_a_scanned_pdf_is_explained_and_can_be_removed(study):
    lecture = study.add("scan.pdf", picture_only())["id"]
    study.read(lecture)
    assert study.lecture(lecture)["status"] == "failed"
    assert "no text" in study.lecture(lecture)["problem"]
    study.delete(lecture)
    assert study.lectures() == [] and study.files.files == {}


def test_a_lecture_deleted_while_it_is_read_stays_deleted(study):
    lecture = study.add("a.pdf", SAMPLE)["id"]
    load = study.files.load

    def load_and_delete(name):
        data = load(name)
        study.delete(lecture)
        return data

    study.files.load = load_and_delete
    study.read(lecture)
    assert study.library.records == {}


def test_uploads_are_checked(study):
    with pytest.raises(Refused, match="not a PDF"):
        study.add("a.pdf", b"PK a Word file")
    with pytest.raises(Refused, match="20 MB"):
        study.add("a.pdf", b"%PDF-" + b"0" * MAX_BYTES)


def test_a_failed_upload_leaves_nothing_behind(study):
    study.files.save = lambda *_: 1 / 0
    with pytest.raises(ZeroDivisionError):
        study.add("a.pdf", SAMPLE)
    assert study.lectures() == []


def test_deleting_removes_the_file_pages_and_cards(filled):
    filled.delete(filled.lectures()[0]["id"])
    assert filled.library.records == {} and filled.files.files == {}


def test_a_card_or_page_id_is_not_a_lecture(filled):
    card = filled.practice()[0]["id"]
    assert filled.lecture(card) is None
    filled.delete(card)
    assert filled.library.card(card)


# Search


def test_search_puts_the_best_page_first(filled):
    assert filled.search("cold start")[0]["page"] == 6
    assert filled.search("storing files")[0]["page"] == 7
    assert filled.search("zebra") == [] == filled.search("the of and")


def test_search_marks_the_words_it_found(filled):
    hits = [part["text"] for part in filled.search("latency")[0]["snippet"] if part["hit"]]
    assert hits and {hit.lower() for hit in hits} == {"latency"}


def test_a_rare_word_counts_more_than_a_common_one():
    pages = [
        {"page": 1, "counts": {"cloud": 3}, "length": 50},
        {"page": 2, "counts": {"cloud": 1}, "length": 50},
        {"page": 3, "counts": {"idempot": 1}, "length": 50},
    ]
    assert [page["page"] for page in search.rank("cloud idempotent", pages, 3, 50)][0] == 3


def test_snippets_stay_short():
    parts = search.snippet("word " * 500 + "needle " + "word " * 500, "needle")
    joined = "".join(part["text"] for part in parts)
    assert "needle" in joined and len(joined) < 300


# Practice


def test_right_answers_wait_longer_and_wrong_ones_start_over():
    now = datetime(2027, 1, 1, tzinfo=UTC)
    waits, step = [], 0
    for _ in range(7):
        step, due = review.answered(step, True, now)
        waits.append((due - now).days)
    assert waits == [1, 3, 7, 14, 30, 60, 60]
    assert review.answered(5, False, now) == (0, now + timedelta(minutes=10))


def test_an_answered_card_rests_until_it_is_due(filled):
    card, total = filled.practice()[0], filled.due()
    filled.answer(card["id"], True)
    assert filled.due() == total - 1
    filled.clock.now += timedelta(days=1)
    assert filled.due() == total


def test_one_lecture_can_always_be_practised(filled):
    lecture = filled.lectures()[0]["id"]
    for card in filled.library.cards():
        filled.answer(card["id"], True)
    assert filled.practice() == []
    assert len(filled.practice(lecture)) == 10


def test_a_removed_card_is_gone(filled):
    card = filled.practice()[0]["id"]
    filled.drop_card(card)
    assert filled.answer(card, True) is None


def test_renaming(filled):
    lecture = filled.lectures()[0]["id"]
    assert filled.rename(lecture, "  Week   1 ")["title"] == "Week 1"
    with pytest.raises(Refused):
        filled.rename(lecture, "  ")


def test_a_hundred_lectures_is_the_limit(study, monkeypatch):
    monkeypatch.setattr("recap.study.MAX_LECTURES", 1)
    study.add("a.pdf", SAMPLE)
    with pytest.raises(Refused, match="Delete one"):
        study.add("b.pdf", slides(("Other", ["Another lecture entirely"])))
