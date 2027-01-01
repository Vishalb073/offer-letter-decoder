"""Finds the salary in a letter and returns it as yearly amounts.

How it works:
1. salary_rows reads the tables or lines into rows: name, field, amount, period.
2. ctc_sentences finds amounts such as "your annual CTC will be ₹6,00,000".
3. settle_periods makes every amount yearly, using the CTC where the letter does not say.
4. add_up puts the rows into one ParsedSalary.
A wrong figure without a warning is the worst result, so when we are not sure we say so.
"""

import re
from typing import NamedTuple

from app.calculator import load_rules
from app.models import Document, ParsedSalary
from app.salary_rows import MONTHS, Row, find_rows, has_amount, join_label_and_amounts, split_line, to_yearly
from app.salary_words import (
    BARE_PF, CURRENCY, IGNORED, NUMBER, PERIOD_ENDING, UNIT, find_field, find_period, is_not_pay, parse_amount,
)
from app.validator import check_total, format_rupees, is_close

PERIOD_WARNING = "We could not tell if the salary figures are monthly or yearly. Please check them."
PF_PERIOD_WARNING = "We could not tell if the employee PF is monthly or yearly. Please check it."
COLUMNS_WARNING = "The salary table has more than one amount column and we could not tell which one applies. Please check."


class Settled(NamedTuple):
    """Rows after the period step, and whether any period is still unknown."""

    rows: list[Row]
    warnings: list[str]


def parse_salary(doc: Document) -> tuple[ParsedSalary, list[str]]:
    """Find the salary in the letter; warnings say what the user should check."""
    found = find_rows(doc)
    sentences = ctc_sentences(doc.pages)
    rows = settle_bare_pf(found.rows)

    settled = settle_periods(rows, sentences)
    unclear = settled.warnings + ([] if found.columns_clear else [COLUMNS_WARNING])
    salary = add_up(settled.rows).model_copy(update={"period_unclear": bool(unclear)})

    conflict, is_period_conflict = compare_with_sentences(salary, rows, sentences)
    if is_period_conflict:
        salary.period_unclear = True
    warnings = unclear + found.warnings + unknown_row_warnings(rows) + conflict + low_ctc_warning(salary)
    return salary, warnings


def add_up(rows: list[Row]) -> ParsedSalary:
    """Add rows that share a field; for CTC keep the largest, as part of the CTC can be listed too."""
    totals: dict[str, int] = {}
    for row in rows:
        if row.field == "ctc":
            totals["ctc"] = max(row.amount, totals.get("ctc", 0))
        elif row.field not in (None, IGNORED):
            totals[row.field] = totals.get(row.field, 0) + row.amount
    return ParsedSalary(**totals)


def settle_bare_pf(rows: list[Row]) -> list[Row]:
    """Decide whose share a plain "PF" row is, from the other PF rows in the letter."""
    fields = {row.field for row in rows}
    if "employer_pf" not in fields:
        meaning = "employer_pf"
    elif "employee_pf" not in fields:
        meaning = "employee_pf"
    else:
        meaning = IGNORED  # both shares have their own row already
    return [row._replace(field=meaning) if row.field == BARE_PF else row for row in rows]


# ---------- monthly or yearly ----------


def settle_periods(rows: list[Row], sentences: list[Row]) -> Settled:
    """Make every row yearly. Rows without a period are compared with the CTC; if that fails, we warn."""
    ctc_rows = [row for row in rows if row.field == "ctc"]
    parts = [row for row in rows if row.field not in (None, "ctc", "employee_pf", "joining_bonus", IGNORED)]
    others = [to_yearly(row) for row in rows if row.field in ("joining_bonus", IGNORED, None)]
    employee_pf = [row for row in rows if row.field == "employee_pf"]
    ctc = choose_ctc(ctc_rows, sentences)

    unclear_blocks = {row.block for row in parts if row.period is None}
    period = None
    if unclear_blocks:
        period = period_from_ctc(parts + others, ctc)
    if ctc and ctc.period is None and (period or not unclear_blocks):
        ctc = settle_ctc(ctc, with_period(parts, period) + others)

    warnings = [PERIOD_WARNING] if unclear_blocks and not period else []
    # Employee PF is not part of the CTC, so only the rest of its own block can tell us its period.
    employee_pf = [
        row._replace(period=period) if row.period is None and row.block in unclear_blocks else row for row in employee_pf
    ]
    if not warnings and any(row.period is None and row.amount for row in employee_pf):
        warnings = [PF_PERIOD_WARNING]
    settled = with_period(parts, period) + others + [to_yearly(row) for row in employee_pf]
    return Settled(settled + ([to_yearly(ctc)] if ctc else []), warnings)


def choose_ctc(ctc_rows: list[Row], sentences: list[Row]) -> Row | None:
    """Prefer a CTC whose period is known: first from a row, then from a sentence."""
    known = [to_yearly(row) for row in ctc_rows if row.period]
    if known:
        return max(known, key=lambda row: row.amount)
    largest = max(ctc_rows, key=lambda row: row.amount, default=None)
    for sentence in sentences:
        yearly = to_yearly(sentence).amount
        if sentence.period and (largest is None or yearly in (largest.amount, largest.amount * MONTHS)):
            return to_yearly(sentence)
    return largest or next(iter(sentences), None)


def with_period(rows: list[Row], period: str | None) -> list[Row]:
    """Give rows without a period this one, then make everything yearly."""
    return [to_yearly(row if row.period else row._replace(period=period)) for row in rows]


def period_from_ctc(rows: list[Row], ctc: Row | None) -> str | None:
    """Try both periods and see which one adds up to the CTC."""
    if ctc is None:
        return None
    fits_yearly = adds_up(with_period(rows, "yearly"), ctc)
    fits_monthly = adds_up(with_period(rows, "monthly"), ctc)
    if fits_monthly and not fits_yearly:
        return "monthly"
    # If the CTC has no period either, parts and CTC could both be monthly, so a match proves nothing.
    if fits_yearly and not fits_monthly and ctc.period:
        return "yearly"
    return None


def settle_ctc(ctc: Row, yearly_parts: list[Row]) -> Row:
    """Compare a CTC that has no period with the parts, which are yearly by now."""
    monthly = ctc._replace(period="monthly")
    return monthly if adds_up(yearly_parts, to_yearly(monthly)) else ctc


def adds_up(rows: list[Row], ctc: Row) -> bool:
    """Check whether these rows come to this CTC."""
    return not check_total(add_up([row for row in rows if row.field != "ctc"] + [ctc]))


# ---------- warnings ----------


def unknown_row_warnings(rows: list[Row]) -> list[str]:
    """Name every row we could not use, however small its amount."""
    return [
        f'We did not recognise the row "{row.label}", so its amount is not counted.'
        for row in rows
        if row.field is None and row.amount > 0 and not is_not_pay(row.label)
    ]


def low_ctc_warning(salary: ParsedSalary) -> list[str]:
    """Catch a monthly CTC that was read as yearly, because the parts still add up."""
    if salary.ctc is None or salary.ctc >= load_rules()["low_ctc_below"]:
        return []
    return [f"A CTC of {format_rupees(salary.ctc)} a year is very low. The figures in the letter may be monthly."]


def compare_with_sentences(salary: ParsedSalary, rows: list[Row], sentences: list[Row]) -> tuple[list[str], bool]:
    """Warn if a sentence gives another CTC than the table; 12 times apart means the period is in doubt."""
    stated = [to_yearly(row).amount for row in sentences if row.period]
    if not salary.ctc or not stated or not any(row.field == "ctc" for row in rows):
        return [], False
    if any(is_close(amount, salary.ctc) for amount in stated):
        return [], False
    message = (
        f"A sentence in the letter gives a CTC of {format_rupees(stated[0])}, "
        f"but the salary details give {format_rupees(salary.ctc)}. Please check."
    )
    twelve_apart = is_close(stated[0], salary.ctc * MONTHS) or is_close(stated[0] * MONTHS, salary.ctc)
    return [message], twelve_apart


# ---------- CTC in a sentence ----------

CTC_WORDS = re.compile(r"\b(?:ctc|cost[ -]to[ -]company)\b", re.IGNORECASE)
MONEY = re.compile(
    rf"(?:{CURRENCY} ?(?:{NUMBER})|\b[0-9]{{1,3}}(?:,[0-9]{{2,3}})+(?:\.[0-9]+)?"
    rf"|\b[0-9]+(?:\.[0-9]+)?(?= ?(?:{UNIT})\b))(?: ?(?:{UNIT})\b)?",
    re.IGNORECASE,
)
SENTENCE_END = re.compile(r"[.!?] (?=[A-Z])")
NEARBY = 200  # how many characters around the word CTC to look at
OTHER_PAY = re.compile(r"bonus|variable|incentive|gratuity|provident|\bpf\b|insurance|basic|allowance", re.IGNORECASE)
SHARE_OF_CTC = re.compile(r"(?:%|percent|part|portion) of (?:\w+ ){0,3}$", re.IGNORECASE)
NOT_THE_OFFER = re.compile(r"\b(?:current|previous|existing|last|earlier|present)(?: drawn)? (?:\w+ )?$", re.IGNORECASE)
MONEY_BEFORE_CTC = re.compile(
    rf"({MONEY.pattern})(?:/-)? ?(?:{PERIOD_ENDING})? ?(?:as (?:your |the )?)?(?:(?:total|annual) )*\(?$", re.IGNORECASE
)
PERIOD_BEFORE_CTC = re.compile(  # "annual CTC" or "annual compensation (CTC)"
    r"\b(annual|yearly|monthly) (?:(?:total|gross|fixed|compensation|remuneration|salary|package|pay) )*\(?[\"“]?$",
    re.IGNORECASE,
)
PERIOD_AFTER_AMOUNT = re.compile(
    r"^ ?(?:/-)? ?(?:only)? ?(?:\([^)]*\))? ?(per annum|p\.? ?a\b|per year|a year|per month|p\.? ?m\b|a month|/ ?month|/ ?year)",
    re.IGNORECASE,
)


def ctc_sentences(pages: list[str]) -> list[Row]:
    """Find every CTC stated in a sentence, such as "your annual CTC will be ₹6,00,000"."""
    found = [
        ctc_near(sentence, words.start(), words.end())
        for text in join_wrapped_lines(pages)
        for sentence in SENTENCE_END.split(text)
        for words in CTC_WORDS.finditer(sentence)
    ]
    return [row for row in found if row]


def join_wrapped_lines(pages: list[str]) -> list[str]:
    """Join the lines of sentences, but keep a "CTC : amount" line apart from whatever follows it."""
    texts = [""]
    lines = [cells for page in pages for cells in map(split_line, page.splitlines()) if cells]
    for cells in join_label_and_amounts(lines):
        line = " ".join(cells)
        if has_amount(cells) and any(find_field(cell) == "ctc" for cell in cells):
            texts += [line, ""]
        elif re.match(r"Per\b|P\.", line):  # a capital letter starts a new sentence, not "per month"
            texts.append(line)
        else:
            texts[-1] += " " + line
    return [" ".join(text.split()) for text in texts]


def ctc_near(sentence: str, start: int, end: int) -> Row | None:
    """Read the amount next to one mention of CTC, unless it belongs to something else."""
    before, after = sentence[max(0, start - NEARBY):start], sentence[end:end + NEARBY]
    if SHARE_OF_CTC.search(before) or NOT_THE_OFFER.search(before):  # "10% of your CTC, that is ₹60,000"
        return None
    money = MONEY.search(after)
    if money and not OTHER_PAY.search(after[:money.start()]):
        rest = after[money.end():]
        if re.match(rf" ?(?:/-)? ?{CURRENCY}? ?[0-9]", rest, re.IGNORECASE):
            return None  # two amounts in a row: this is a line of a table, not a sentence
        return ctc_row(money.group(), before, after[:money.start()], rest)
    money = MONEY_BEFORE_CTC.search(before)
    if money:
        return ctc_row(money.group(1), before, "", before[money.end(1):])
    return None


def ctc_row(amount: str, before: str, between: str, after: str) -> Row:
    """Use the period only if it is right next to CTC or the amount; "paid monthly" does not count."""
    word_before = PERIOD_BEFORE_CTC.search(before)
    word_after = PERIOD_AFTER_AMOUNT.search(after)
    words = [word_before.group(1) if word_before else "", word_after.group(1) if word_after else ""]
    words += re.findall(r"per annum|per month|\bp\.? ?[am]\b", between, re.IGNORECASE)
    words += re.findall("lpa", amount, re.IGNORECASE)
    return Row("CTC", "ctc", parse_amount(amount), find_period(" ".join(words)), block=-1)
