"""Finds lengths of time such as "ninety (90) days" or "18 months" in a sentence."""

import re
from decimal import Decimal
from typing import NamedTuple

UNITS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
         "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
VALUES = {word: value for value, word in enumerate(UNITS, start=1)}
VALUES |= {word: value for value, word in zip(range(20, 100, 10), TENS)}
VALUES |= {"a": 1, "an": 1}

SMALL_NUMBER = rf"(?:(?:{'|'.join(TENS)})(?:[ -](?:{'|'.join(UNITS[:9])}))?|{'|'.join(sorted(UNITS, key=len, reverse=True))})"
NUMBER_WORDS = rf"(?:(?:one|a) hundred(?: (?:and )?{SMALL_NUMBER})?|{SMALL_NUMBER}|an?)"

# "90 days", "ninety (90) days", "90 (ninety) calendar days", "one month's", "a 60-day"
DURATION = re.compile(
    rf"(?<![0-9.,])\b(?P<number>[0-9]{{1,4}}(?:\.[0-9]+)?|{NUMBER_WORDS})"
    rf"(?: ?\((?P<bracket>[a-z0-9 -]{{1,30}})\))?"
    r"[ -]?(?:calendar |working |business |clear |full |consecutive |continuous |completed )?"
    r"(?P<unit>day|week|month|year)s?\b[’']?s?",
    re.IGNORECASE,
)
DAYS_PER_WEEK = 7
MONTHS_PER_YEAR = 12


class Duration(NamedTuple):
    """A length of time and where it is in the sentence."""

    number: Decimal
    unit: str
    start: int
    end: int

    def days(self, days_per_month: int) -> int:
        """Convert to days, counting a month as days_per_month days."""
        per_unit = {"day": 1, "week": DAYS_PER_WEEK, "month": days_per_month, "year": days_per_month * MONTHS_PER_YEAR}
        return int(self.number * per_unit[self.unit])

    def months(self, days_per_month: int) -> int:
        """Convert to whole months."""
        if self.unit in ("month", "year"):
            return int(self.number * (MONTHS_PER_YEAR if self.unit == "year" else 1))
        return self.days(days_per_month) // days_per_month


def find_durations(text: str) -> list[Duration]:
    """List every length of time in the text."""
    return [
        Duration(to_number(match["number"], match["bracket"]), match["unit"].lower(), match.start(), match.end())
        for match in DURATION.finditer(text)
    ]


def to_number(number: str, bracket: str | None) -> Decimal:
    """Read digits or words; when both are given, as in "ninety (90)", use the digits."""
    for text in (number, bracket or ""):
        if re.fullmatch(r"[0-9]+(\.[0-9]+)?", text.strip()):
            return Decimal(text.strip())
    total = 0
    for word in re.split("[ -]", number.lower()):
        total = 100 if word == "hundred" else total + VALUES.get(word, 0)
    return Decimal(total)
