"""Splits a letter into sentences, so that a flag can quote the exact one and say which page it is on."""

import re
from collections import Counter
from typing import NamedTuple


class Sentence(NamedTuple):
    """One sentence with single spaces, and the page it starts on (from 1)."""

    text: str
    page: int


class Line(NamedTuple):
    """One line of a page."""

    text: str
    page: int
    after_gap: bool  # an empty line came before it


# "Page 2 of 3", "- 2 -" or "2" at the edge of a page.
PAGE_NUMBER = re.compile(r"(page )?[-–]? ?[0-9]{1,3} ?[-–]?( ?(of|/) ?[0-9]{1,3})?", re.IGNORECASE)
# "•", "(a)", "4." or "4.2" at the start of a line.
LIST_MARK = re.compile(r"(?:[•●▪◦*–-]|\(?(?:[0-9]{1,2}|[a-zA-Z]|[ivx]{1,4})[.)]|[0-9]{1,2}(?:\.[0-9]{1,2})+\.?)\s+")
# A line ending in one of these words is not finished, so the next line belongs to it.
UNFINISHED = re.compile(
    r"(?:\b(?:a|an|the|of|to|in|at|by|for|from|with|and|or|is|be|any|its|our|your|this|that|rs|inr|mr|ms|mrs|dr|no)\.?|[,(₹&/-])$",
    re.IGNORECASE,
)
# "Notice period: 91 days"
LABEL_LINE = re.compile(r"[A-Z][\w()/&'’. -]{1,40}: ?\S")
LONGEST_LABEL_LINE = 60  # a longer line that starts with a label is probably a sentence that wraps
# A sentence ends at . ! or ? followed by a space and a capital letter, a number or an opening mark.
SENTENCE_END = re.compile(r"(?<=[.!?])[\"”')]* (?=[\"“'(]?[A-Z0-9₹])")
# "Rs. 50,000", "Mr. Rao", "No. 5" and "Pvt. Ltd." contain full stops that do not end a sentence.
ABBREVIATION = re.compile(r"(?:\b(?:m/s|rs|mr|mrs|ms|dr|no|nos|pvt|sr|jr|viz|approx|sec|cl|st)|e\.g|i\.e)\.$", re.IGNORECASE)
COMPANY_ENDING = re.compile(r"\b(?:ltd|inc|co|corp)\.$", re.IGNORECASE)
SENTENCE_START = re.compile(r"(?:The|You|Your|We|Our|This|If|In|It|All|During|Either|After|On|Upon|Any|Please|There|A|An)\b")


def split_sentences(pages: list[str]) -> list[Sentence]:
    """Give every sentence of the letter, joining those that wrap over lines or pages."""
    return [sentence for paragraph in join_paragraphs(read_lines(pages)) for sentence in split_paragraph(paragraph)]


def read_lines(pages: list[str]) -> list[Line]:
    """Collect the lines of all pages, without page numbers and repeated headers or footers."""
    repeated = repeated_edges(pages)
    lines, after_gap = [], False
    for number, page in enumerate(pages, start=1):
        for raw in page.splitlines():
            text = raw.strip()
            if not text:
                after_gap = True
            elif not PAGE_NUMBER.fullmatch(text) and text not in repeated:
                lines.append(Line(text, number, after_gap))
                after_gap = False
    return lines


def repeated_edges(pages: list[str]) -> set[str]:
    """Find lines printed at the top or bottom of more than one page, such as a company address."""
    edges: Counter[str] = Counter()
    for page in pages:
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        edges.update(set(lines[:3] + lines[-3:]))
    return {line for line, count in edges.items() if count > 1}


def join_paragraphs(lines: list[Line]) -> list[list[Line]]:
    """Group lines that belong together; headings, list items and table rows stand alone."""
    longest: dict[int, int] = {}  # the longest line of text on each page
    for line in lines:
        length = 0 if is_table_row(line.text) else len(line.text)
        longest[line.page] = max(length, longest.get(line.page, 0))
    paragraphs: list[list[Line]] = []
    for line in lines:
        if paragraphs and continues(paragraphs[-1][-1], line, longest[paragraphs[-1][-1].page]):
            paragraphs[-1].append(line)
        else:
            paragraphs.append([line])
    return paragraphs


def is_table_row(text: str) -> bool:
    """Table rows have wide gaps between their cells."""
    return re.search(r"\S\s{3,}\S", text) is not None


def continues(line: Line, following: Line, longest: int) -> bool:
    """Decide whether a sentence carries on from one line to the next."""
    if is_table_row(line.text) or is_table_row(following.text):
        return False
    if LABEL_LINE.match(following.text):
        return False
    if UNFINISHED.search(line.text):
        return True
    if LIST_MARK.match(following.text):
        return False
    if following.text[0].islower():
        return True
    if following.after_gap or (LABEL_LINE.match(line.text) and len(line.text) <= LONGEST_LABEL_LINE):
        return False
    # The next word would have fitted on this line, so the writer started a new line on purpose.
    next_word = following.text.split()[0]
    ended_early = len(line.text) + len(next_word) + 1 < longest * 0.85
    return not ended_early or following.text[0].isdigit()


def split_paragraph(lines: list[Line]) -> list[Sentence]:
    """Split one paragraph at its full stops, remembering the page of each sentence."""
    text, starts = "", []  # starts: where in the text each line begins, and its page
    for line in lines:
        starts.append((len(text), line.page))
        text += " ".join(line.text.split()) + " "

    sentences, start = [], 0
    for end in [*sentence_ends(text.rstrip()), len(text)]:
        sentence = text[start:end].strip()
        if sentence:
            page = [page for position, page in starts if position <= start][-1]
            sentences.append(Sentence(LIST_MARK.sub("", sentence, count=1) if LIST_MARK.match(sentence) else sentence, page))
        start = end
    return sentences


def sentence_ends(text: str) -> list[int]:
    """Find the full stops that really end a sentence."""
    ends = []
    for match in SENTENCE_END.finditer(text):
        before, after = text[max(0, match.start() - 12):match.start()], text[match.end():match.end() + 12]
        is_list_number = LIST_MARK.fullmatch(text[(ends[-1] if ends else 0):match.end()])
        if ABBREVIATION.search(before) or is_list_number:
            continue
        if COMPANY_ENDING.search(before) and not SENTENCE_START.match(after):
            continue
        ends.append(match.end())
    return ends
