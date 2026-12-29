"""Reads a PDF and works out its structure: title, sections, paragraphs and bullet points.

A PDF has no idea what a heading is. It only says "draw these letters here, this big",
so the structure has to be guessed from sizes, positions and bold type.
"""

import io
import re
from collections import Counter
from dataclasses import dataclass, field
from statistics import median

from pdfminer.high_level import extract_pages
from pdfminer.layout import LAParams, LTChar, LTTextContainer, LTTextLine
from pdfminer.pdfdocument import PDFDocument, PDFPasswordIncorrect
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfparser import PDFParser

MAX_PAGES = 300
BULLET = re.compile(r"^\s*(?:[•●○▪■□◦‣∙·➢➤►✓✔❖\uf0b7\uf0a7\uf0d8]|[-–—*o](?=\s))\s*")
NUMBERED = re.compile(r"^(?:\d{1,2}(?:\.\d{1,2}){0,3}\.?|[IVX]{1,5}\.|chapter \d+:?|chapitre \d+ ?:?)\s+(?=\S)", re.I)
PAGE_NUMBER = re.compile(r"^(?:page|slide|p\.)?\s*\d{1,4}(?:\s*(?:/|of|sur|-)\s*\d{1,4})?$", re.I)


class Unreadable(Exception):
    """The PDF can't be used. The message is shown to the student."""


@dataclass
class Line:
    text: str
    size: float
    bold: bool
    x: float
    y: float
    top: float  # 0 is the top edge of the page, 1 is the bottom
    box: int  # lines in the same block of text share a number


@dataclass
class Block:
    kind: str  # "heading", "point" or "text"
    text: str
    page: int


@dataclass
class Section:
    title: str
    first: int
    last: int
    blocks: list[Block] = field(default_factory=list)


@dataclass
class Lecture:
    title: str
    pages: list[str]  # the plain text of every page, for search
    sections: list[Section]
    slides: bool = False


def read(data: bytes, filename: str = "") -> Lecture:
    named = _check(data)
    pages, slides = _lines(data)
    _drop_repeats(pages)
    if sum(len(line.text) for page in pages for line in page) < 40 * max(1, len(pages)) ** 0.5:
        raise Unreadable(
            "This PDF has pictures of pages but no text inside. Export it again from PowerPoint or Word, "
            "or run it through a scanner app that recognises text."
        )
    body = _body_size(pages)
    blocks = [block for number, page in enumerate(pages, 1) for block in _blocks(page, number, body, slides)]
    title = _title(named, pages, filename)
    return Lecture(title, [_plain(page) for page in pages], _sections(blocks, title), slides)


def _check(data: bytes) -> str:
    """Refuses files that can't be read, and returns the title stored in the file."""
    if b"%PDF-" not in data[:1024]:
        raise Unreadable("This file is not a PDF.")
    try:
        document = PDFDocument(PDFParser(io.BytesIO(data)))
        count = sum(1 for _ in PDFPage.create_pages(document))
    except PDFPasswordIncorrect:
        raise Unreadable("This PDF is locked with a password. Save a copy without one and upload that.") from None
    except Exception as error:
        raise Unreadable("This PDF is damaged and could not be opened. Try exporting it again.") from error
    if not count:
        raise Unreadable("This PDF has no pages.")
    if count > MAX_PAGES:
        raise Unreadable(f"This PDF has {count} pages. The limit is {MAX_PAGES}, so split it into chapters first.")
    title = document.info[0].get("Title", b"") if document.info else b""
    if not isinstance(title, bytes):
        return ""
    if title.startswith(b"\xfe\xff"):
        return title[2:].decode("utf-16-be", "ignore").strip()
    return title.decode("utf-8", "ignore").strip()


def _lines(data: bytes) -> tuple[list[list[Line]], bool]:
    pages, wide = [], 0
    try:
        for page in extract_pages(io.BytesIO(data), laparams=LAParams(line_margin=0.4, boxes_flow=0.5)):
            wide += page.width > page.height
            lines = []
            for number, box in enumerate(item for item in page if isinstance(item, LTTextContainer)):
                for line in box:
                    if not isinstance(line, LTTextLine):
                        continue
                    chars = [char for char in line if isinstance(char, LTChar) and char.get_text().strip()]
                    text = _clean(line.get_text())
                    if not chars or not text:
                        continue
                    bold = sum("bold" in c.fontname.lower() or "black" in c.fontname.lower() for c in chars)
                    lines.append(
                        Line(
                            text=text,
                            size=round(median(char.size for char in chars) * 2) / 2,
                            bold=bold > 0.8 * len(chars),
                            x=line.x0,
                            y=line.y0,
                            top=1 - (line.y1 - page.y0) / (page.height or 1),
                            box=number,
                        )
                    )
            pages.append(lines)
    except Exception as error:
        raise Unreadable("This PDF is damaged and could not be read. Try exporting it again.") from error
    return pages, wide > len(pages) / 2


def _clean(text: str) -> str:
    text = re.sub(r"\(cid:\d+\)", "", text).replace("\x00", "").replace("\u00ad", "")
    for joined, letters in {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"}.items():
        text = text.replace(joined, letters)
    return re.sub(r"\s+", " ", text).strip()


def _drop_repeats(pages: list[list[Line]]) -> None:
    """Removes page numbers, and headers and footers that come back on many pages."""

    def edge(line: Line) -> bool:
        return line.top < 0.12 or line.top > 0.86

    def shape(line: Line) -> str:
        return re.sub(r"\d+", "#", line.text.lower())

    seen = Counter(key for page in pages for key in {shape(line) for line in page if edge(line)})
    often = max(3, len(pages) * 0.4)
    for page in pages:
        page[:] = [
            line
            for line in page
            if not (edge(line) and (PAGE_NUMBER.match(line.text) or seen[shape(line)] >= often))
        ]


def _body_size(pages: list[list[Line]]) -> float:
    sizes = Counter()
    for page in pages:
        for line in page:
            sizes[line.size] += len(line.text)
    return sizes.most_common(1)[0][0] if sizes else 12


def _plain(page: list[Line]) -> str:
    """The page as plain text. A new line starts at a bullet and where the letters change size."""
    rows, last = [[]], None
    for line in page:
        marker = BULLET.match(line.text)
        text = line.text[marker.end() :] if marker else line.text
        if last and (marker or abs(last.size - line.size) >= 1 or last.box != line.box and _ends(last.text)):
            rows.append([])
        rows[-1].append(text)
        last = line
    return "\n".join(text for text in map(_join, rows) if text)


def _join(parts: list[str]) -> str:
    text = ""
    for part in parts:
        if re.search(r"\w-$", text) and part[:1].islower():
            text = text[:-1] + part  # a word that was cut at the end of a line
        else:
            text = f"{text} {part}" if text else part
    return text


def _slide_title(page: list[Line], body: float) -> list[Line]:
    top = [line for line in page if line.top < 0.45]
    if not top:
        return []
    size = max(line.size for line in top)
    if size < body * 1.12 and not any(line.size == size and line.bold for line in top):
        return []
    title = [line for line in page if line.size == size]
    # A page where everything is the same size has no title.
    if len(title) > 3 or len(title) == len(page) > 1:
        return []
    return title


def _is_heading(line: Line, body: float) -> bool:
    text = line.text
    if len(text) < 3 or len(text) > 110 or not re.search(r"[^\W\d_]{2}", text) or BULLET.match(text):
        return False
    if line.size >= body * 1.15:
        return True
    short = len(text.split()) <= 12 and text[-1] not in ".,;:"
    return short and line.size >= body * 0.98 and (line.bold or bool(re.match(r"\d{1,2}(\.\d{1,2})+\s+[A-ZÀ-Þ]", text)))


def _blocks(page: list[Line], number: int, body: float, slides: bool) -> list[Block]:
    title = _slide_title(page, body) if slides else []
    blocks: list[Block] = []
    if title:
        blocks.append(Block("heading", _join([line.text for line in title]), number))

    parts: list[str] = []
    kind, last, waiting = "text", None, False

    def finish():
        if parts:
            text = _join(parts).strip()
            if text:
                blocks.append(Block(kind, text, number))
        parts.clear()

    for line in page:
        if any(line is part for part in title):
            continue
        marker = BULLET.match(line.text)
        text = line.text[marker.end() :].strip() if marker else line.text
        if marker and not text:  # the bullet and its text were drawn separately
            waiting = True
            continue
        starts_point = bool(marker) or waiting
        waiting = False
        if not starts_point and not slides and _is_heading(line, body):
            if kind == "heading" and parts and last and last.box == line.box and last.size == line.size:
                parts.append(text)
            else:
                finish()
                kind = "heading"
                parts.append(text)
            last = line
            continue
        continues = (
            parts
            and last
            and not starts_point
            and kind != "heading"
            and abs(last.size - line.size) < 1
            and last.bold == line.bold
            and (
                last.box == line.box
                and (not slides or not _ends(last.text) or line.x > last.x + 2)
                or (not _ends(last.text) and (text[:1].islower() or kind == "point" and _just_below(line, last)))
            )
        )
        if not continues:
            finish()
            kind = "point" if starts_point or slides else "text"
        parts.append(text)
        last = line
    finish()
    return blocks


def _just_below(line: Line, last: Line) -> bool:
    return 0 < last.y - line.y < 1.9 * line.size and line.x > last.x - 2


def _ends(text: str) -> bool:
    return text.rstrip("\"'”’»)")[-1:] in ".!?:;"


def _sections(blocks: list[Block], title: str) -> list[Section]:
    sections: list[Section] = []
    for block in blocks:
        if block.kind == "heading":
            name = NUMBERED.sub("", block.text).strip() or block.text
            name = re.sub(r"\s*\(?(?:cont\.?|continued|suite|\d+/\d+)\)?$", "", name, flags=re.I) or name
            if sections and sections[-1].title.lower() == name.lower():
                sections[-1].last = block.page  # the same title on the next slide carries on the section
            else:
                sections.append(Section(name, block.page, block.page))
            continue
        if not sections:
            sections.append(Section(title, block.page, block.page))
        sections[-1].blocks.append(block)
        sections[-1].last = max(sections[-1].last, block.page)
    return [section for section in sections if section.blocks]


def _title(named: str, pages: list[list[Line]], filename: str) -> str:
    """The biggest text on the first page, or what the file calls itself."""
    if pages and pages[0]:
        size = max(line.size for line in pages[0])
        biggest = [line for line in pages[0] if line.size == size]
        text = _join([line.text for line in biggest])
        if len(biggest) < len(pages[0]) and len(biggest) <= 4 and 4 <= len(text) <= 120:
            return text
    dull = re.search(r"^(untitled|microsoft|powerpoint|presentation\d*|document\d*|\(anonymous\))|\.(docx?|pptx?|pdf|tex)$", named, re.I)
    if 4 <= len(named) <= 120 and not dull:
        return named
    return re.sub(r"[_\s]+", " ", re.sub(r"\.pdf$", "", filename, flags=re.I)).strip()[:120] or "Untitled lecture"
