"""Makes practice cards from the notes: match a meaning to its term, or fill the gap in a sentence."""

import hashlib
import random
import re
from collections import Counter
from dataclasses import dataclass

from .notes import Notes, Point
from .text import STOP, stem, words

CHOICES = 4
MAX_CARDS = 80
GAP = "_____"


@dataclass
class Card:
    id: str
    kind: str  # "term" or "gap"
    question: str
    choices: list[str]
    answer: str
    page: int
    source: str  # the sentence from the lecture that proves the answer


def make(notes: Notes) -> list[Card]:
    gaps = _gap_cards(notes)
    terms = _term_cards(notes)
    return (terms + gaps)[:MAX_CARDS]


def _id(*parts: str) -> str:
    """The same question always gets the same id, so reading a lecture twice can't double its cards."""
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:12]


def _same(a: str, b: str, language: str) -> bool:
    """True when two terms share an important word, so one would give the other away."""
    left = {stem(word, language) for word in words(a) if word.lower() not in STOP[language]}
    right = {stem(word, language) for word in words(b) if word.lower() not in STOP[language]}
    return left == right or left < right or right < left


def _hide(text: str, name: str) -> str:
    """Takes a term, its short form and its plural out of a text."""
    full, _, short = name.partition("(")
    for part in (full.strip(), short.strip(" )")):
        if len(part) > 1:
            text = re.sub(rf"(?<!\w){re.escape(part)}(?:e?s)?(?!\w)", GAP, text, flags=re.I)
    return text


def _pick(answer: str, others: list[str], language: str, seed: str) -> list[str] | None:
    """Three wrong answers that look like the right one, shuffled together with it."""
    fitting: list[str] = []
    for other in others:
        if not any(_same(other, taken, language) for taken in [answer, *fitting]):
            fitting.append(other)
    if len(fitting) < CHOICES - 1:
        return None
    dice = random.Random(seed)
    dice.shuffle(fitting)
    length = len(words(answer))
    fitting.sort(
        key=lambda other: (
            abs(len(words(other)) - length),
            other.isupper() != answer.isupper(),
            other.endswith("s") != answer.endswith("s"),
        )
    )
    pool = fitting[: (CHOICES - 1) * 2]
    choices = [_capital(choice) for choice in [answer, *dice.sample(pool, CHOICES - 1)]]
    dice.shuffle(choices)
    return choices


def _capital(text: str) -> str:
    return text[0].upper() + text[1:]


def _term_cards(notes: Notes) -> list[Card]:
    cards = []
    names = [term.name for term in notes.terms]
    for term in notes.terms:
        others = [name for name in names if name != term.name]
        choices = _pick(term.name, others, notes.language, term.name) or _pick(term.name, others + notes.phrases, notes.language, term.name)
        if choices:
            source = f"{term.name}: {term.meaning}"
            cards.append(Card(_id("term", term.name, term.meaning), "term", _hide(term.meaning, term.name), choices, term.name, term.page, source))
    return cards


def _gap_cards(notes: Notes) -> list[Card]:
    used: Counter[str] = Counter()
    per_page: Counter[int] = Counter()
    cards = []
    defined = {term.meaning.lower().rstrip(".") for term in notes.terms}
    for statement in notes.statements:
        size = len(words(statement.text))
        if not 8 <= size <= 32 or statement.text.endswith(("?", ":")) or per_page[statement.page] >= 3:
            continue
        # A small first letter means a cut sentence, and "see figure 3" makes no sense on a card.
        if not statement.text[0].isupper() or re.search(r"\b(fig(ure)?|table|tableau|section)\b", statement.text, re.I):
            continue
        # The sentence that defines a term already has its own card.
        if any(meaning in statement.text.lower() for meaning in defined):
            continue
        card = _gap_card(statement, notes, used)
        if card:
            per_page[card.page] += 1
            cards.append(card)
    return cards


def _gap_card(statement: Point, notes: Notes, used: Counter[str]) -> Card | None:
    lowered = statement.text.lower()
    for phrase in notes.phrases[:40]:
        found = re.findall(rf"(?<!\w){re.escape(phrase.lower())}(?!\w)", lowered)
        if len(found) != 1 or used[phrase] >= 2:
            continue
        match = re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", statement.text, re.I)
        others = [other for other in notes.phrases if other.lower() not in lowered]
        choices = _pick(phrase, others, notes.language, statement.text)
        if not match or not choices or not _is_noun_here(statement.text[: match.start()], phrase, notes):
            continue
        before = re.sub(r"\b([Aa])n? $", r"\1(n) ", statement.text[: match.start()])
        question = before + GAP + statement.text[match.end() :]
        used[phrase] += 1
        return Card(_id("gap", statement.text, phrase), "gap", question, choices, _capital(phrase), statement.page, statement.text)
    return None




NOT_BEFORE_NOUN = set(
    "is are was were be been being to not can could may might must will would should it they we you he she who which that and or "
    "est sont était être peut peuvent doit doivent il elle ils elles on nous vous qui ne pas se et ou".split()
)


def _is_noun_here(before: str, phrase: str, notes: Notes) -> bool:
    """Tells "each run has a limit" from "the provider runs the servers"."""
    if " " in phrase:
        return True
    previous = words(before)
    if not previous or before.rstrip()[-1:] in ",;:(":
        return True
    last = previous[-1].lower()
    return last not in NOT_BEFORE_NOUN and (last in STOP[notes.language] or stem(last, notes.language) not in notes.nouns)
