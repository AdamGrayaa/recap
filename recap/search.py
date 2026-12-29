"""Finds the pages that best match a search, with the BM25 formula that search engines are built on.

A page scores higher when it contains the word often, when few other pages contain it,
and when the page is short, so the word is a bigger part of it.
"""

import math

from .text import WORD, language_of, stems

K1, B = 1.4, 0.6
SNIPPET = 220


def index(text: str, language: str) -> dict:
    """What is stored next to a page so it can be found later."""
    found = stems(text, language)
    return {"words": sorted(set(found)), "counts": {word: found.count(word) for word in set(found)}, "length": len(found)}


def query_words(query: str) -> list[str]:
    """The search in the form pages are stored in. Both languages, because a search is too short to tell."""
    first = language_of(query)
    other = "fr" if first == "en" else "en"
    return list(dict.fromkeys(stems(query, first) + stems(query, other)))[:12]


def rank(query: str, pages: list[dict], total: int, average: float) -> list[dict]:
    """Sorts matching pages. `total` and `average` describe the whole library, not only the matches."""
    wanted = query_words(query)
    holders = {word: sum(word in page["counts"] for page in pages) for word in wanted}
    ranked = []
    for page in pages:
        score, hits = 0.0, 0
        for word in wanted:
            count = page["counts"].get(word, 0)
            if not count:
                continue
            hits += 1
            rare = math.log(1 + (total - holders[word] + 0.5) / (holders[word] + 0.5))
            score += rare * count * (K1 + 1) / (count + K1 * (1 - B + B * page["length"] / (average or 1)))
        if hits:
            ranked.append((hits, score, page))
    # A page with all the words beats a page that repeats one of them.
    ranked.sort(key=lambda item: (-item[0], -item[1], item[2]["page"]))
    return [page for _, _, page in ranked]


def snippet(text: str, query: str) -> list[dict]:
    """The part of the page around the first matches, cut into pieces that are a match or not."""
    wanted = set(query_words(query))
    # Compare in both languages, since the page may be in either.
    matches = [m for m in WORD.finditer(text) if wanted & {*stems(m[0], "en"), *stems(m[0], "fr")}]
    if not matches:
        return [{"text": text[:SNIPPET], "hit": False}]
    best = max(matches, key=lambda m: sum(m.start() <= other.start() < m.start() + SNIPPET for other in matches))
    start = max(0, best.start() - 50)
    if start:
        start = text.find(" ", start) + 1
    end = min(len(text), start + SNIPPET)
    if end < len(text):
        end = max(text.rfind(" ", start, end), best.end())
    parts, at = [("… " if start else "", False)], start
    for match in matches:
        if match.start() < at or match.end() > end:
            continue
        parts += [(text[at : match.start()], False), (match[0], True)]
        at = match.end()
    parts += [(text[at:end] + (" …" if end < len(text) else ""), False)]
    return [{"text": part, "hit": hit} for part, hit in parts if part]
