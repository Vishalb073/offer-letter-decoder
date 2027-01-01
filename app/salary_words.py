"""Understands the words and numbers used in salary tables: amounts, periods and row names."""

import re
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from typing import Literal

Period = Literal["yearly", "monthly"]

MAX_CELL_LENGTH = 200  # longer text is a paragraph, not a label or an amount
IGNORED = "ignored"  # subtotals and deductions: known rows that we do not need
BARE_PF = "bare_pf"  # a PF row that does not say whose share it is

# ---------- amounts ----------

CURRENCY = r"(?:₹|`|rs\.?|inr|rupees)"  # some PDF fonts store the rupee sign as `
NUMBER = r"[0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?"
UNIT = r"lpa|lakhs?|lacs?|l|crores?|cr"
PERIOD_ENDING = r"per annum|p\.? ?a\.?|per year|annually|a year|per month|p\.? ?m\.?|a month|monthly"
AMOUNT = re.compile(
    rf"{CURRENCY}? ?(?P<number>{NUMBER}) ?(?P<unit>{UNIT})?"
    rf" ?(?:/ ?-|{CURRENCY})? ?(?:only)? ?(?:/ ?(?:month|year)|{PERIOD_ENDING})? ?(?:only)? ?[*.]?",
    re.IGNORECASE,
)
BLANK = re.compile(r"[-–—.]*|n\.?/?a\.?|nil|none|not applicable", re.IGNORECASE)


def parse_amount(text: str) -> int | None:
    """Read one amount as whole rupees, or None if the text is not simply an amount."""
    text = " ".join(text.split())
    if len(text) > MAX_CELL_LENGTH:
        return None
    text = re.sub(r"(?<=.)\([^)]*\)$", "", text).strip()  # "₹6,00,000 (Rupees Six Lakhs Only)"
    match = AMOUNT.fullmatch(text)
    if match is None:
        return None
    number = Decimal(match["number"].replace(",", ""))
    return int((number * unit_value(match["unit"])).to_integral_value(rounding=ROUND_HALF_UP))


def unit_value(unit: str | None) -> int:
    """Say how many rupees one lakh or one crore is."""
    if not unit:
        return 1
    return 10_000_000 if unit.lower().startswith("c") else 100_000


def is_blank(cell: str) -> bool:
    """Tell "no amount" (empty, -, NA) from an amount we failed to read."""
    return BLANK.fullmatch(cell.strip()) is not None


def is_text(cell: str) -> bool:
    """Tell a label from an amount, a serial number or an empty cell."""
    return len(re.findall("[a-z]", cell[:MAX_CELL_LENGTH], re.I)) > 1 and not is_blank(cell) and parse_amount(cell) is None


def looks_like_money(cell: str) -> bool:
    """Tell ₹5,000 from a phone number or an employee code."""
    return parse_amount(cell) is not None and re.search(rf"{CURRENCY}|,|{UNIT}", cell, re.I) is not None


# ---------- periods ----------

YEARLY = r"annual|annually|annuali[sz]ed|yearly|per annum|pa|per year|a year|lpa"
MONTHLY = r"monthly|per month|pm|a month"
FINANCIAL_YEAR = re.compile(r"\b(for )?(the )?(fy|financial year)( [0-9]{2,4})*\b")

# A heading only counts as evidence when every word in it is one of these. That keeps out ordinary
# sentences such as "Salary is paid on the last day of the month".
PAY_WORDS = set(
    "salary compensation ctc pay remuneration earnings deduction deductions amount amounts figures breakup break "
    "breakdown structure cost package benefits component components".split()
)
CONNECTING_WORDS = set("of the your to in and".split())
HEADING_WORDS = PAY_WORDS | CONNECTING_WORDS | set(
    "up company inr rs rupees all are below as follows annexure fixed gross total details statement summary head heads "
    "particulars description value new revised proposed offered current existing previous old".split()
)


def clean(text: str) -> str:
    """Remove case, punctuation and extra spaces, so small differences do not matter."""
    text = re.sub(r"['’‘]", "", text[:MAX_CELL_LENGTH].lower()).replace("/", " per ")
    text = " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())
    return re.sub(r"\b([a-z]) (?=[a-z]\b)", r"\1", text)  # "h r a" (from "H.R.A.") becomes "hra"


def find_period(text: str) -> Period | None:
    """Read monthly or yearly from a row name or amount; None if it says neither or both."""
    text = clean(text)
    yearly, monthly = re.search(rf"\b({YEARLY})\b", text), re.search(rf"\b({MONTHLY})\b", text)
    if bool(yearly) == bool(monthly):
        return None
    return "yearly" if yearly else "monthly"


def heading_period(text: str) -> Period | None:
    """Read the period from a column header, but only if the text really is a header."""
    return find_period(text) if len(text) <= MAX_CELL_LENGTH and heading_words(text) is not None else None


def title_period(text: str) -> Period | None:
    """Read the period from a title such as "Annual salary structure" or just "Per month"."""
    words = heading_words(text)
    if words is None or (words and not PAY_WORDS & set(words) and not set(words) <= {"rs", "inr", "in"}):
        return None
    return find_period(text)


def heading_words(text: str) -> list[str] | None:
    """Give the words of a heading without its period; None if the text is not a heading."""
    text = FINANCIAL_YEAR.sub(" ", clean(text))
    words = re.sub(rf"\b({YEARLY}|{MONTHLY})\b", " ", text).split()
    known = all(word in HEADING_WORDS or len(word) == 1 or re.fullmatch("[0-9]{1,2}", word) for word in words)
    unfinished = text.split()[-1:] and text.split()[-1] in CONNECTING_WORDS  # the first half of a sentence
    return words if known and not unfinished else None


# ---------- row names ----------

ALLOWANCE = "conveyance|transport|travel|lta|leave travel|medical|food|meal|telephone|phone|mobile|internet|other"

# The first pattern that matches the whole cleaned label wins.
ROW_NAMES = [
    ("ctc", r"((total|annual|gross) )*(ctc|cost to company)( ctc)?"),
    ("basic", r"basic( pay| salary)?|base (pay|salary)"),
    ("hra", r"hra|house rent allowance|hra house rent allowance|house rent allowance hra"),
    ("special", r"(special|flexi|flexible|balancing) allowances?"),
    ("other", rf"lta|conveyance|leave travel( concession)?|(({ALLOWANCE}|and|per) )+allowances?( lta)?"),
    ("gratuity", r"(employers? )?gratuity( contribution)?"),
    ("insurance", r"((medical|health|group|term|life|accident|personal|and) )*(insurance|mediclaim)( premium)?"),
    ("joining_bonus", r"(one time )?(joining|sign on|signing) bonus"),
    (
        "variable",
        r"((annual|target|performance|linked|variable|sales) )*"
        r"(variable|variable (pay|bonus|component)|performance (bonus|pay|incentive)|annual bonus|incentives?"
        r"|linked (bonus|pay))",
    ),
    (
        IGNORED,
        r"(sub ?total|total|gross|net|take home|in hand|fixed (pay|salary|ctc|compensation)|professional tax|pt"
        r"|tds|income tax)( .*)?|.* (sub ?total|take home|in hand)",
    ),
]
EXTRA_WORDS = re.compile(rf"\b({YEARLY}|{MONTHLY}|in rs|in inr|rs|inr|amount)\b")

PF_NAME = re.compile(r"\b(epf|pf|provident fund)\b")
PF_WORDS = set(
    "employer employers employee employees company companys contribution contributions share deduction to towards the "
    "of by at per statutory basic provident fund pf epf".split()
)
NOT_PAY = re.compile(
    r"\b(notice|probation|date|code|id|ref|reference|pin|page|days|hours|leaves?|age|grade|level)\b"
    r"|\b(phone|mobile|telephone|contact)( (number|no))?$"
)


@lru_cache(maxsize=2000)
def find_field(label: str) -> str | None:
    """Match a row name to a salary field; None means we do not know this row."""
    if len(label) > MAX_CELL_LENGTH:
        return None
    label = re.sub(r"^\s*\(?([0-9]{1,2}[.)]|[a-z][.)]\s)\s*", "", label, flags=re.I)  # "1. Basic"
    outside_brackets = clean(re.sub(r"\([^)]*\)?", " ", label)) or clean(label)
    without_extra = " ".join(EXTRA_WORDS.sub(" ", outside_brackets).split())
    names = (outside_brackets, without_extra)
    for name in names:
        pf = pf_field(name, clean(label))
        if pf:
            return pf
    # Patterns are tried in order, so "Total CTC p.a." is a CTC before it can be a "total ..." subtotal.
    for field, pattern in ROW_NAMES:
        if any(re.fullmatch(pattern, name) for name in names):
            return field
    return None


def pf_field(name: str, whole_label: str) -> str | None:
    """Recognise a PF row. Brackets may say whose share it is, but cannot make another row into PF."""
    share_only = re.fullmatch(r"(employers?|employees?) (contribution|share)", name)
    is_pf = PF_NAME.search(name) and all(word in PF_WORDS or word.isdigit() for word in name.split())
    if not is_pf and not (share_only and PF_NAME.search(whole_label)):
        return None
    # "Employees' Provident Fund" is the name of the scheme, so it does not say whose share it is.
    whole_label = re.sub(r"\bemployees (?=provident fund)", "", whole_label)
    employer = re.search(r"\b(employers?|companys?)\b", whole_label)
    employee = re.search(r"\bemployees?\b", whole_label)
    if employer and employee:
        return None  # both shares in one figure: ask the user
    if employer:
        return "employer_pf"
    return "employee_pf" if employee else BARE_PF


def is_not_pay(label: str) -> bool:
    """Spot rows such as notice period or phone number, which need no warning."""
    return NOT_PAY.search(clean(label)) is not None
