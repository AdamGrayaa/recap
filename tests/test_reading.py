"""From PDF to structure, notes and cards."""

from pathlib import Path

import pytest
from pdfs import picture_only, slides

from recap import cards, notes, reader, text

SAMPLES = Path(__file__).parent.parent / "samples"


@pytest.fixture(scope="module")
def cloud():
    return reader.read((SAMPLES / "introduction-to-cloud-computing.pdf").read_bytes())


@pytest.fixture(scope="module")
def databases():
    return reader.read((SAMPLES / "databases.pdf").read_bytes())


# Reading


def test_slides_become_sections_with_their_pages(cloud):
    assert cloud.title == "Introduction to cloud computing"
    assert [section.title for section in cloud.sections][1:4] == ["Why the cloud exists", "Regions and availability", "Three service models"]
    assert cloud.sections[2].first == cloud.sections[2].last == 3


def test_a_point_that_runs_over_two_lines_stays_whole(cloud):
    assert "Region: a group of data centres in one area of the world, such as France Central or West Europe." in [
        block.text for block in cloud.sections[2].blocks
    ]


def test_headings_in_a_document_are_found_by_size(databases):
    assert [section.title for section in databases.sections][:3] == ["What a database promises", "Relational databases", "Document databases"]


def test_headers_footers_and_page_numbers_are_left_out(cloud):
    assert not any("\n12" in page for page in cloud.pages)
    lecture = reader.read(slides(*[(f"Topic {n}", ["Some words that fill this page up nicely."]) for n in "ABCDE"], footer="Dr Example, week"))
    assert not any("Dr Example" in page for page in lecture.pages)


def test_the_same_title_on_two_slides_is_one_section():
    lecture = reader.read(slides(
        ("Algorithms", ["A course about putting things in order."]),
        ("Sorting", ["Bubble sort swaps neighbours until all is in order."]),
        ("Sorting (2/2)", ["Merge sort splits the list and joins the halves."]),
    ))
    assert [(section.title, section.first, section.last) for section in lecture.sections][1:] == [("Sorting", 2, 3)]


def test_a_word_cut_at_the_end_of_a_line_is_repaired():
    assert reader._join(["the data-", "base is fast"]) == "the database is fast"
    assert reader._join(["Franco-", "German"]) == "Franco- German"


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"hello", "not a PDF"),
        (b"%PDF-1.7 and then nothing useful", "damaged"),
        (picture_only(), "no text inside"),
        (slides(("Secret", ["Hidden words"]), encrypt="password"), "locked"),
        (slides(*[("Page", ["text"])] * (reader.MAX_PAGES + 1)), "limit is 300"),
    ],
    ids=["not a pdf", "damaged", "scanned", "locked", "too long"],
)
def test_unusable_files_are_explained(data, message):
    with pytest.raises(reader.Unreadable, match=message):
        reader.read(data)


def test_the_title_falls_back_to_the_file_name():
    data = slides(("", ["All the text on this page has one size."] * 4), title="Microsoft PowerPoint - final_v3.pptx")
    assert reader.read(data, "week_3 sorting.pdf").title == "week 3 sorting"


# Language


def test_sentences_survive_abbreviations_and_numbers():
    assert text.sentences("Costs fall, e.g. Storage at 0.02 euro. It adds up! Dr. Who agrees.") == [
        "Costs fall, e.g. Storage at 0.02 euro.",
        "It adds up!",
        "Dr. Who agrees.",
    ]


def test_words_match_across_endings_accents_and_elisions():
    assert text.stems("Storing stored files", "en") == ["store", "store", "file"]
    assert text.stems("l'élève", "fr") == text.stems("élèves", "fr")
    assert text.language_of("La base de données est un ensemble de tables") == "fr"
    assert text.language_of("The database is a set of tables") == "en"


# Notes


def test_definitions_are_found_in_all_their_forms(databases, cloud):
    terms = {term.name: term.meaning for term in notes.write(databases).terms}
    assert terms["Primary key"] == "A column whose value identifies exactly one row."
    assert terms["Strong consistency"].startswith("Every reader sees")
    assert "Azure Cosmos DB" in terms
    assert "Infrastructure as a Service (IaaS)" in {term.name for term in notes.write(cloud).terms}


@pytest.mark.parametrize(
    "sentence",
    [
        "This is a very important part of the whole course.",
        "It is the reason that most of these systems fail.",
        "Example: a shop that sells books over the internet.",
        "Forgotten machines are the most common surprise on a bill.",
        "The main goal is to keep the service running for everybody.",
        "Section 3 describes a general overview of the whole method.",
    ],
)
def test_ordinary_sentences_are_not_definitions(sentence):
    assert notes._terms([notes.Point(sentence, 1)], "en") == []


def test_french_lectures_work_too():
    lecture = reader.read(slides(
        ("Les bases de données", ["Cours de première année, semestre 1"]),
        ("Définitions", [
            "Une base de données est un ensemble organisé de données partagées.",
            "Une clé primaire est une colonne qui identifie chaque ligne.",
            "On appelle transaction un groupe de modifications indivisible.",
            "L'index désigne une copie triée de certaines colonnes de la table.",
            "La table contient les lignes, et chaque ligne contient les colonnes.",
        ]),
        ("Plan du cours", ["Chapitre un et chapitre deux"]),
    ))
    made = notes.write(lecture)
    assert made.language == "fr"
    assert {"Base de données", "Clé primaire", "Transaction", "Index"} <= {term.name for term in made.terms}
    assert "Plan du cours" not in [section.title for section in made.sections]
    assert len(cards.make(made)) >= 4


def test_every_point_is_a_sentence_from_its_page(cloud):
    for section in notes.write(cloud).sections:
        assert 1 <= len(section.points) <= notes.POINTS_PER_SECTION
        for point in section.points:
            assert point.text[:30] in cloud.pages[point.page - 1].replace("\n", " ")


# Cards


@pytest.mark.parametrize("name", ["introduction-to-cloud-computing.pdf", "databases.pdf"])
def test_cards_are_fair(name):
    deck = cards.make(notes.write(reader.read((SAMPLES / name).read_bytes())))
    assert len(deck) >= 20
    assert len({card.id for card in deck}) == len(deck)
    for card in deck:
        assert len(card.choices) == len({choice.lower() for choice in card.choices}) == 4
        assert card.choices.count(card.answer) == 1
        assert card.kind == "term" or card.question.count(cards.GAP) == 1
        visible = card.question.lower()
        assert card.answer.lower() not in visible, card
        if card.kind == "gap":  # another right answer would be unfair
            assert not any(f" {choice.lower()} " in f" {visible} " for choice in card.choices)


def test_reading_twice_gives_the_same_cards(cloud):
    assert cards.make(notes.write(cloud)) == cards.make(notes.write(cloud))


def test_a_lecture_with_little_text_gives_no_cards_and_no_error():
    assert cards.make(notes.write(reader.read(slides(("Hello", ["Welcome to the course, see you next week."]))))) == []
