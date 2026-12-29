"""Small language tools: words, stems, sentences, and telling English from French."""

import re
import unicodedata
from functools import lru_cache

import snowballstemmer

WORD = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*")
# French glues short words to the next one: l'architecture, d'un, qu'il.
ELISION = re.compile(r"^(?:[cdjlmnst]|qu|jusqu|lorsqu|puisqu)['’](?=\w)", re.I)

STOP = {
    "en": set(
        "a about above after again against all also although always am among an and another any anything are as at away back be "
        "became because become been before being below between both but by call called came can cannot could did do does doing "
        "done down during each either else enough etc even ever every everything example few first for from further get gets "
        "give given go goes got had has have having he her here hers him his how however i if in instead into is it its itself "
        "just keep kind last least less let like made main make makes many may me means might more most much must my near need "
        "needs neither never new next no nor not nothing now of off often on once one only or other others our out over own part "
        "per perhaps put rather really same say see several she should show since so some something still such take takes than "
        "that the their them then there these they thing things this those though three through thus to together too toward two "
        "under until up upon us use used uses using usually very via want was way we well were what when where whether which "
        "while who whole whom whose why will with within without would yet you your don't doesn't isn't can't it's that's".split()
    ),
    "fr": set(
        "à afin ai aient ainsi alors après as au aucun aussi autre autres aux avait avant avec avoir ayant beaucoup bien car ce "
        "ceci cela celle celles celui cependant ces cet cette ceux chaque chez comme comment dans de depuis des deux donc dont du "
        "elle elles en encore entre es est et était étaient étant être eu exemple faire fait fois font grâce hors ici il ils je "
        "jusque la là laquelle le lequel les lesquels leur leurs lors lorsque lui ma mais me même mêmes mes moins mon ne ni nos "
        "notre nous on ont ou où par parce pas pendant permet permettent peu peut peuvent plus plusieurs plutôt pour pourquoi "
        "premier puis quand que quel quelle quelles quels qui quoi sa sans se selon sera ses si soit son sont souvent sous sur ta "
        "tel telle telles tels tous tout toute toutes très trois trop tu un une vers via voir vos votre vous y".split()
    ),
}
STEMMERS = {"en": snowballstemmer.stemmer("english"), "fr": snowballstemmer.stemmer("french")}

# A full stop after one of these does not end a sentence.
ABBREVIATIONS = {
    "e.g", "i.e", "etc", "vs", "cf", "fig", "eq", "dr", "mr", "mrs", "ms", "prof", "st", "no", "approx", "al", "ch", "sec",
    "p", "pp", "ex", "env", "m", "mme", "resp",
}
SENTENCE_END = re.compile(r"[.!?…]+[\"'”’»)\]]*\s+(?=[\"'“‘«(\[]?[A-ZÀ-ÖØ-Þ0-9])")


def words(text: str) -> list[str]:
    """The words in the text as written, without l' or d' in front."""
    return [ELISION.sub("", word) for word in WORD.findall(text)]


def is_stop(word: str) -> bool:
    word = word.lower().replace("’", "'")
    return word in STOP["en"] or word in STOP["fr"]


def fold(text: str) -> str:
    """Lower case without accents, so "eleve" finds "élève"."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


@lru_cache(maxsize=50_000)
def stem(word: str, language: str) -> str:
    return fold(STEMMERS[language].stemWord(word.lower().replace("’", "'")))


def stems(text: str, language: str) -> list[str]:
    """The searchable form of a text: "Storing files" and "stored file" both give "store", "file"."""
    return [
        stem(word, language)
        for word in words(text)
        if word.lower() not in STOP[language] and (len(word) > 1 or word.isdigit())
    ]


def language_of(text: str) -> str:
    found = [word.lower() for word in words(text)]
    count = {code: sum(word in stop for word in found) for code, stop in STOP.items()}
    return "fr" if count["fr"] > count["en"] else "en"


def sentences(text: str) -> list[str]:
    parts, start = [], 0
    for match in SENTENCE_END.finditer(text):
        before = text[start : match.start()].rsplit(None, 1)
        last = before[-1].lower().lstrip("(\"'“") if before else ""
        if text[match.start()] == "." and (last in ABBREVIATIONS or re.fullmatch(r"[a-z]", last)):
            continue
        parts.append(text[start : match.end()].strip())
        start = match.end()
    parts.append(text[start:].strip())
    return [part for part in parts if part]
