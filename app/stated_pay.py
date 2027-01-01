"""Reads pay that is only written in a sentence, for letters with no CTC and no salary table.

Example: "During the training phase, you will receive a stipend of INR 15K per month."
Such a letter has no basic pay, so we give an estimate: with no PF, and with the most PF that could be deducted.
"""

import re
from decimal import Decimal

from app.calculator import MONTHS, monthly, monthly_income_tax, monthly_professional_tax, percent_of, round_rupees
from app.models import Document, StatedPay
from app.salary_words import CURRENCY, NUMBER
from app.sentences import split_sentences

UNITS = {"k": 1_000, "thousand": 1_000, "l": 100_000, "lpa": 100_000, "lakh": 100_000, "lac": 100_000}
PAY_WORD = r"stipend|compensation|salary|remuneration|package|(?<=monthly )pay|(?<=gross )pay|(?<=fixed )pay"  # not "you will pay"
PER_MONTH = r"per month|a month|/ ?month|p\.? ?m\b|monthly|every month|each month"
PER_YEAR = r"per annum|a year|per year|/ ?year|p\.? ?a\b|annually|every year"

# "[monthly] compensation of INR 33.4K per month": a pay word, a few words, an amount, and perhaps the period
STATED = re.compile(
    rf"(?P<before>\b(?:monthly|annual|yearly|gross|fixed|total|consolidated) )*(?P<word>{PAY_WORD})\b(?P<between>[^.;0-9₹]{{0,40}}?)"
    rf"(?:{CURRENCY}) ?(?P<number>{NUMBER}) ?(?P<unit>k|thousand|lpa|lakhs?|lacs?|l)?\b(?:/-)?"
    rf"(?: ?\([^)]*\))? ?(?:only )?(?:(?P<month>{PER_MONTH})|(?P<year>{PER_YEAR}))?",
    re.IGNORECASE,
)
# These sentences are about other money: a penalty, a loan, an old job, or one part of the salary
OTHER_MONEY = re.compile(
    r"\b(?:bond|penalty|repay|recover\w*|liable|loan|advance|deduct\w*|notice|previous|current|last drawn|"
    r"ctc|cost to company|take[- ]home|in[- ]hand|net|minimum|maximum|up to|if|ceiling|limit)\b",
    re.IGNORECASE,
)
OTHER_PART = re.compile(r"\b(?:basic|bonus|variable|allowance|incentive|insurance|gratuity|hra|pf)\b", re.IGNORECASE)
# "During the Deployment Phase, ..."
PHASE = re.compile(r"\bduring (?:the |your )?(?P<name>(?:[\w-]+ ){0,3}(?:phase|period|training|bootcamp|internship|probation))\b", re.IGNORECASE)


def find_stated_pay(document: Document, rules: dict) -> list[StatedPay]:
    """Find each monthly or yearly pay the letter promises, with an estimate of what reaches the bank."""
    found = []
    for sentence in split_sentences(document.pages):
        if OTHER_MONEY.search(sentence.text) or not re.search(r"\byou(?:r)?\b", sentence.text, re.IGNORECASE):
            continue
        quote_start = 0  # two bullet points without a full stop arrive as one sentence, so quote each part
        for match in STATED.finditer(sentence.text):
            yearly = yearly_amount(match)
            if yearly and not OTHER_PART.search(match["between"]):
                label = pay_label(sentence.text[:match.start()], match["word"])
                quote = sentence.text[quote_start:match.end()].strip()
                found.append(estimate(yearly, label, quote, sentence.page, rules))
                quote_start = match.end()
    return found


def yearly_amount(match: re.Match[str]) -> int | None:
    """Turn "33.4K per month" into rupees a year; None if the sentence does not say monthly or yearly."""
    unit = (match["unit"] or "").lower()
    amount = Decimal(match["number"].replace(",", "")) * UNITS.get(unit.rstrip("s"), 1)
    described = (match["before"] or "").lower()
    if match["month"] or ("monthly" in described and not match["year"]):
        return round_rupees(amount * MONTHS)
    if match["year"] or unit == "lpa" or "annual" in described or "yearly" in described:
        return round_rupees(amount)
    return None


def pay_label(text_before: str, word: str) -> str:
    """Name the pay by its phase ("Training Phase"), or by the word the letter uses ("Stipend")."""
    phases = list(PHASE.finditer(text_before))
    name = phases[-1]["name"] if phases else word
    return name[0].upper() + name[1:]


def estimate(yearly: int, label: str, quote: str, page: int, rules: dict) -> StatedPay:
    """Estimate in-hand pay without PF, and with the most PF that the law could require."""
    gross = monthly(yearly)
    professional_tax, _ = monthly_professional_tax(yearly, rules["professional_tax"])
    income_tax, _ = monthly_income_tax(yearly, rules["income_tax"])
    most_pf = round_rupees(percent_of(min(gross, rules["pf"]["monthly_ceiling"]), rules["pf"]["rate_percent"]))
    in_hand = max(0, gross - professional_tax - income_tax)
    return StatedPay(
        label=label, monthly_gross=gross, professional_tax=professional_tax, income_tax=income_tax,
        monthly_in_hand=in_hand, most_pf=most_pf, in_hand_with_pf=max(0, in_hand - most_pf), quote=quote, page=page,
    )
