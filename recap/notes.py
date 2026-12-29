"""Turns a lecture into short notes: the main points of each section, and the terms it defines.

There is no AI here. Sentences are scored by how many of the lecture's own important
words they contain, and definitions are found by the way they are written ("X is a ...").
"""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from . import text as language_tools
from .reader import Lecture, Section
from .text import ELISION, WORD, is_stop, sentences, stem, stems, words

POINTS_PER_SECTION = 6
SKIPPED = re.compile(
    r"^(agenda|outline|contents|table of contents|overview of (today|the lecture)|references|bibliography|further reading|"
    r"questions\s*\??|any questions\??|thank you.*|thanks.*|plan|plan du cours|sommaire|table des matières|"
    r"bibliographie|références|merci.*|exercises?|exercices?|homework)\W*$",
    re.I,
)

ARTICLE = r"(?:(?:the|an?|le|la|les|une?)\s+|l['’])?"
TERM = r"(?P<term>[^\W\d_][^.:;,!?()]{1,60}?)(?:\s*\((?P<short>[^()]{2,40})\))?"
DEFINITIONS = {
    "en": [
        rf"^{ARTICLE}{TERM}\s+(?:is|are)\s+(?P<meaning>(?:an?|the|any|one of the|when|where)\s.+)$",
        rf"^{ARTICLE}{TERM},?\s+(?:refers? to|means?|is defined as|are defined as|is known as|is called|describes?)\s+(?:that\s+)?(?P<meaning>.+)$",
        rf"^{TERM}\s*(?::|\s[–—-])\s+(?P<meaning>.+)$",
    ],
    "fr": [
        rf"^{ARTICLE}{TERM}\s+(?:est|sont)\s+(?P<meaning>(?:une?|le|la|les|des|l['’]|un ensemble)\s?.+)$",
        rf"^{ARTICLE}{TERM}\s+(?:désigne|désignent|signifie|correspond à|se définit comme|est défini(?:e)? comme|représente)\s+(?P<meaning>.+)$",
        rf"^on appelle\s+{ARTICLE}{TERM}\s+(?P<meaning>(?:une?|le|la|les|tout|toute)\s.+)$",
        rf"^{TERM}\s*(?::|\s[–—-])\s+(?P<meaning>.+)$",
    ],
}
# "Forgotten machines are the most common surprise" is an opinion about them, not what they are.
OPINION = re.compile(
    r"^(?:an?|the|une?|le|la|les)\s+(?:most|best|worst|poor|good|bad|great|safe|main|common|key|major|big|important|easy|hard|right|"
    r"wrong|only|same|first|last|plus|meilleure?|bonne?|mauvaise?|principale?|seule?|même|premi[eè]re?|derni[eè]re?)\b",
    re.I,
)
# A word that follows one of these is being used as a noun.
BEFORE_NOUN = {
    "en": set("a an the each every any no one this these of its their your our some many several between".split()),
    "fr": set("un une le la les des du de chaque ce cet cette ces aucun aucune son sa ses leur leurs plusieurs entre".split()),
}
# Words that point at something said earlier, so what follows is not a definition of them.
VAGUE = {
    "this", "that", "these", "those", "it", "they", "there", "here", "which", "what", "one", "we", "you", "he", "she", "our",
    "each", "every", "some", "many", "most", "all", "both", "another", "such", "if", "when", "where", "how", "why", "so", "but",
    "because", "in", "on", "at", "for", "with", "by", "as", "from", "to", "and", "or", "not", "only", "its", "their", "your",
    "ce", "cet", "cette", "ces", "il", "elle", "ils", "elles", "on", "nous", "vous", "qui", "que", "ceci", "cela", "c'est",
    "chaque", "si", "quand", "dans", "pour", "avec", "par", "son", "sa", "ses", "leur", "leurs", "tout", "tous", "où", "mais",
}
INSIDE_NAMES = set("of as a an and in the to for on by de du la le les des et à en au aux par".split())
LABELS = {
    "example", "examples", "note", "notes", "definition", "goal", "goals", "advantage", "advantages", "disadvantage",
    "disadvantages", "problem", "solution", "result", "question", "answer", "summary", "important", "tip", "warning", "pros",
    "cons", "step", "source", "figure", "table", "reason", "idea", "objective", "remember", "today", "exemple", "exemples",
    "remarque", "définition", "objectif", "objectifs", "avantage", "avantages", "inconvénient", "inconvénients", "problème",
    "résultat", "réponse", "résumé", "attention", "étape", "raison", "rappel", "but", "warnings", "key point", "main idea",
}


@dataclass
class Point:
    text: str
    page: int


@dataclass
class Term:
    name: str
    meaning: str
    page: int


@dataclass
class NoteSection:
    title: str
    first: int
    last: int
    points: list[Point]


@dataclass
class Notes:
    language: str
    sections: list[NoteSection]
    terms: list[Term]
    phrases: list[str]  # the lecture's own vocabulary, most important first
    nouns: set[str]  # stems of the words it uses as nouns
    statements: list[Point]  # every full sentence, for making questions


def write(lecture: Lecture) -> Notes:
    language = language_tools.language_of(" ".join(lecture.pages))
    sections = [
        section
        for section in lecture.sections
        if not SKIPPED.match(section.title)
        # The cover repeats the title and names the speaker, which is nothing to learn.
        and not (section.title == lecture.title and section.last == 1 and len(lecture.pages) > 1 and len(section.blocks) <= 4 and lecture.slides)
    ] or lecture.sections
    statements = [
        Point(sentence, block.page)
        for section in sections
        for block in section.blocks
        for sentence in sentences(block.text)
        if "@" not in sentence  # author addresses
    ]
    weight = _weights(statements, sections, language)
    terms = _terms(statements, language)
    notes = [_summarise(section, weight, terms, language) for section in sections]
    nouns = _nouns(sections, terms, language)
    phrases = _phrases(sections, terms, nouns, language)
    return Notes(language, [n for n in notes if n.points], terms, phrases, nouns, statements)


def _nouns(sections: list[Section], terms: list[Term], language: str) -> set[str]:
    """Words that stand between "the", "each" or similar and the end of a phrase: "the region is", "each region."

    Good enough to keep verbs and adjectives out of the quiz answers.
    """
    nouns = {stem(words(term.name)[-1], language) for term in terms}
    for section in sections:
        for block in section.blocks:
            for run in re.split(r"[.,;:!?()\[\]\"“”«»/•|]", block.text):
                found = WORD.findall(run)
                for before, word, after in zip(["", *found], found, [*found[1:], ""]):
                    elided = ELISION.match(word)
                    introduced = before.lower() in BEFORE_NOUN[language] or elided and elided[0][0].lower() in "ld"
                    if introduced and (not after or is_stop(after)):
                        nouns.add(stem(ELISION.sub("", word), language))
    return nouns


def _weights(statements: list[Point], sections: list[Section], language: str) -> dict[str, float]:
    """How much each word matters: often repeated in this lecture, or used in a heading."""
    count = Counter(word for statement in statements for word in stems(statement.text, language))
    top = max(count.values(), default=1)
    weight = {word: (n / top) ** 0.5 for word, n in count.items() if not word.isdigit()}
    for section in sections:
        for word in stems(section.title, language):
            weight[word] = weight.get(word, 0) + 0.4
    return weight


def _summarise(section: Section, weight: dict[str, float], terms: list[Term], language: str) -> NoteSection:
    heading = set(stems(section.title, language))
    defined = {term.meaning for term in terms}
    found, seen = [], set()
    for block in section.blocks:
        for sentence in sentences(block.text):
            key = " ".join(stems(sentence, language))
            size = len(words(sentence))
            if not key or key in seen or size < 3 or sentence.endswith("?") or "@" in sentence:
                continue
            # A bare label such as "Advantages:" says nothing alone.
            if sentence.endswith(":") or (block.kind == "text" and size < 5):
                continue
            seen.add(key)
            keys = set(key.split())
            score = sum(weight.get(word, 0) for word in keys) / (len(keys) + 2)
            score += 0.12 * len(keys & heading)
            score += 0.35 if any(meaning.rstrip(".") in sentence for meaning in defined) else 0
            score += 0.15 if block.kind == "point" else 0
            score -= 0.02 * max(0, size - 30)
            found.append((score, len(found), Point(sentence, block.page)))
    best = sorted(sorted(found, key=lambda item: -item[0])[:POINTS_PER_SECTION], key=lambda item: item[1])
    return NoteSection(section.title, section.first, section.last, [point for _, _, point in best])


def _terms(statements: list[Point], language: str) -> list[Term]:
    terms: dict[str, Term] = {}
    for statement in statements:
        for pattern in DEFINITIONS[language]:
            match = re.match(pattern, statement.text, re.I)
            if not match:
                continue
            name, meaning = match["term"].strip(" \"'“”«»*-–"), match["meaning"].strip()
            if not _is_term(name) or not 4 <= len(words(meaning)) <= 45 or meaning.endswith("?") or OPINION.match(meaning):
                break
            if match["short"] and len(match["short"].split()) <= 4:
                name = f"{name} ({match['short'].strip()})"
            key = " ".join(stem(word, language) for word in words(name))
            if key not in terms:
                terms[key] = Term(name[0].upper() + name[1:], meaning[0].upper() + meaning[1:], statement.page)
            break
    return list(terms.values())


def _is_term(name: str) -> bool:
    parts = words(name)
    if not 1 <= len(parts) <= 5 or name.lower() in LABELS or parts[0].lower() in LABELS and len(parts) <= 2:
        return False
    if parts[0].lower().replace("’", "'") in VAGUE or parts[-1].lower() in VAGUE | {"is", "are", "est", "sont", "of", "de"}:
        return False
    if re.search(r"\b(is|are|was|were|has|have|can|will|est|sont|peut|a été|main|principal)\b", name, re.I):
        return False
    if parts[0].lower() in {"section", "figure", "table", "chapter", "chapitre", "slide"} or any(
        is_stop(part) and part.lower() not in INSIDE_NAMES for part in parts
    ):
        return False
    return any(len(part) > 2 or part.isupper() for part in parts) and not all(is_stop(part) for part in parts)


def _phrases(sections: list[Section], terms: list[Term], nouns: set[str], language: str) -> list[str]:
    """Repeated words and word groups. Longer ones count for more, because they say more."""
    count: Counter[str] = Counter()
    written: dict[str, Counter[str]] = defaultdict(Counter)
    for section in sections:
        for piece, worth in [(block.text, 1) for block in section.blocks] + [(section.title, 2)]:
            for run in re.split(r"[.,;:!?()\[\]\"“”«»/•|]|\s[–—-]\s", piece):
                found = words(run)
                for length in (1, 2, 3):
                    for start in range(len(found) - length + 1):
                        group = found[start : start + length]
                        if not _could_be_name(group, nouns, language):
                            continue
                        key = " ".join(stem(word, language) for word in group)
                        count[key] += worth
                        if worth == 1:  # headings have capitals that the text does not
                            written[key][_uncapital(group) if start == 0 else " ".join(group)] += 1
    names = {" ".join(stem(word, language) for word in words(re.sub(r"\(.*\)", "", term.name))) for term in terms}
    score = {}
    for key, n in count.items():
        if written[key] and (n >= 2 or key in names):
            score[key] = n * (1 + 0.7 * key.count(" ")) * (2 if key in names else 1)
    chosen: list[str] = []
    for key in sorted(score, key=lambda key: (-score[key], key)):
        # Skip "cloud" next to "cloud provider" when it is nearly always used inside it.
        if any(f" {key} " in f" {other} " and count[key] <= count[other] * 1.3 for other in chosen):
            continue
        chosen.append(key)
        if len(chosen) == 60:
            break
    return [written[key].most_common(1)[0][0] for key in chosen]


def _could_be_name(group: list[str], nouns: set[str], language: str) -> bool:
    for word in group:
        if is_stop(word) or word[0].isdigit() or len(word) < 3 and not word.isupper():
            return False
        # In English "stores records" starts with a verb, and "database records" does not.
        verb = language == "en" and word.endswith("s") and not word.endswith("ss") and not word.isupper()
        if verb and stem(word, language) not in nouns:
            return False
    return stem(group[-1], language) in nouns or group[-1].isupper()


def _uncapital(group: list[str]) -> str:
    """Undoes the capital at the start of a sentence, but leaves names such as SQL alone."""
    first = group[0]
    return " ".join([first.lower() if first[1:].islower() else first, *group[1:]])
