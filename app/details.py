"""Finds the company and the role. Best effort: it returns None rather than guess."""

import re

from app.models import Document

MAX_LENGTH = 80
FIRST_LINES = 5

SUFFIX = r"(?:(?:Pvt\.?|Private|PVT\.?|PRIVATE) (?:Ltd|Limited|LTD|LIMITED)|Limited|LIMITED|Ltd|LTD|LLP|Inc|INC)\b(?:(?<=[Ll]td)\.|(?<=LTD)\.|(?<=Inc)\.|(?<=INC)\.)?"
NAME_WORD = r"(?:[A-Z0-9][\w&.'’-]*|\([A-Z][\w ]*\)|of|and|&)"
COMPANY = rf"[A-Z0-9][\w&.'’-]*(?: {NAME_WORD}){{0,7}}?,? {SUFFIX}"  # "Kaveri Looms (India) Pvt. Ltd."
COMPANY_LINE = re.compile(rf"(?:M/s\.? |For |From )?(?P<name>{COMPANY})")
# Lines such as "To, ABC Limited" or "Subject: Offer from ABC Limited" are not the letterhead.
NOT_LETTERHEAD = re.compile(r"(?:to|subject|sub|re|ref|dear|c/o|offer|letter|appointment)\b", re.IGNORECASE)
# "offer from X", "employment with X", "join X"
COMPANY_IN_TEXT = re.compile(rf"\b(?i:offer from|employment with|employment from|join|joining) (?:M/s\.? )?(?P<name>{COMPANY})")
# "your previous employment with X", "not take up employment with X"
SOMEONE_ELSE = re.compile(r"\b(?:previous|current|last|past|prior|earlier|former|not|other|any|report\w*)\b", re.IGNORECASE)

JOB_WORDS = (
    "engineer|manager|analyst|developer|executive|officer|lead|leader|consultant|associate|designer|architect|tester|intern"
    "|trainee|specialist|director|head|assistant|scientist|administrator|coordinator|representative|accountant|sdet|president"
    "|supervisor|technician|programmer|writer|editor|recruiter|nurse|teacher|partner|advisor|strategist|controller"
)
TITLE_WORD = r"(?:(?:Sr|Jr|Asst)\.|[A-Z0-9][\w+#&/-]*)"
TITLE = rf"{TITLE_WORD}(?:(?: of| and| for| &| -| –|,(?= [A-Z][a-z]+ (?:at|with)\b))? {TITLE_WORD}){{0,7}}"  # "Vice President of Sales"
LOWER_TITLE = rf"(?:[a-z][\w-]* ){{0,4}}(?:{JOB_WORDS})\b"  # "software test engineer"
# "position of X", "role of X"
NOT_A_ROLE = r"(?!(?i:trust|responsib|confiden|honou?r|authority|influence|leadership\b|token))"  # "position of trust"
POSITION = re.compile(rf"\b(?i:position|role|post|designation) (?i:of|as)(?: an?)? [\"“'‘]?{NOT_A_ROLE}(?P<name>{TITLE}|{LOWER_TITLE})")
# "Designation: X", "Job title    X"
LABEL = re.compile(r"\s*(?:designation|position|role|job title)\s*(?:[:–-]\s*|\s{2,})(?P<name>[A-Za-z].*?)(?:\s{2,}.*|[.,;(].*)?", re.IGNORECASE)
# "join us as a X"
AS_A = re.compile(rf"\bas an? [\"“'‘]?(?P<name>{TITLE}|{LOWER_TITLE})")
# After these words the names and titles belong to the person who signs.
SIGNATURE = re.compile(r"authori[sz]ed signatory|yours (?:sincerely|faithfully|truly)|accepted by|signature", re.IGNORECASE)
LABEL_WORDS = re.compile(r"(?:department|grade|date|location|name|signature|band|level|description|title)\b", re.IGNORECASE)


def find_company(doc: Document) -> str | None:
    """Read the company from the letterhead, or from a sentence that names it."""
    if not doc.pages:
        return None
    lines = [line.strip() for line in doc.pages[0].splitlines() if line.strip()]
    for line in lines[:FIRST_LINES]:
        for part in re.split(r"\s{2,}|\s[|–-]\s", line[:300]):
            match = COMPANY_LINE.fullmatch(part.strip())
            if match and not NOT_LETTERHEAD.match(match["name"]):
                return short_enough(match["name"])
    return first_match(COMPANY_IN_TEXT, plain_text(doc)) or company_from_signature(lines)


def company_from_signature(lines: list[str]) -> str | None:
    """Read a company name that stands alone on a line of page 1, as under a signature; None if there are two."""
    matches = [COMPANY_LINE.fullmatch(line) for line in lines if len(line) <= MAX_LENGTH]
    names = {match["name"] for match in matches if match and not NOT_LETTERHEAD.match(match["name"])}
    return names.pop() if len(names) == 1 else None


def find_role(doc: Document) -> str | None:
    """Read the role from "position of X", a "Designation: X" line, or "as a X"."""
    text = plain_text(doc)
    return first_match(POSITION, text) or role_from_label(doc) or role_after_as(text)


def plain_text(doc: Document) -> str:
    """Join all pages, so that names which wrap onto the next line are found."""
    return " ".join(" ".join(doc.pages).split())


def first_match(names: re.Pattern[str], text: str) -> str | None:
    """Give the first name found that is about this offer, not about another job."""
    for match in names.finditer(text):
        sentence_so_far = re.split(r"[.;] ", text[max(0, match.start() - 40):match.start()])[-1]
        if not SOMEONE_ELSE.search(sentence_so_far):
            return short_enough(match["name"])
    return None


def role_from_label(doc: Document) -> str | None:
    """Read a "Designation: X" line that comes before the signature."""
    before_signature = SIGNATURE.split("\n".join(doc.pages), maxsplit=1)[0]
    for line in before_signature.splitlines():
        match = LABEL.fullmatch(line[:300].rstrip())
        if match and not LABEL_WORDS.match(match["name"]):
            return short_enough(match["name"].strip())
    return None


def role_after_as(text: str) -> str | None:
    """Accept "as a X" only if X has a job word, because "as a Condition of" is common too."""
    for match in AS_A.finditer(text):
        if re.search(rf"\b(?:{JOB_WORDS})\b", match["name"], re.IGNORECASE):
            return short_enough(match["name"])
    return None


def short_enough(name: str) -> str | None:
    """Refuse a very long name, as we probably read too much."""
    return name if len(name) <= MAX_LENGTH else None
