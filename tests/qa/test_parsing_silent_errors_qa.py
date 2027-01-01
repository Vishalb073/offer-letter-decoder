"""Hunts for the worst bug: a wrong figure that the user is not warned about (SPEC.md section 7).

safe() = the figures are right, OR there is a warning, OR check_total sends the letter to review.
"""
import io
import time
import zipfile

import pymupdf
import pytest

from app.models import Document
from app.reader import InvalidPdfError, read_pdf
from app.salary_parser import parse_salary
from app.validator import check_total
from tests.qa.letters import Letter
from tests.qa.test_parsing_qa import BOTH, CTC_M, CTC_Y, EXPECTED, MONTHLY, YEARLY, intro, parse


def safe(letter, **changes):
    s, w = parse(letter)
    wanted = {**EXPECTED, **changes}
    wrong = {k: (v, wanted[k]) for k, v in s.model_dump().items() if v != wanted[k]}
    assert w or not s.period_unclear, 'period_unclear must come with a warning'
    assert not wrong or w or check_total(s), f"SILENTLY WRONG (got, wanted): {wrong}"


def exact(letter, **changes):
    s, w = parse(letter)
    assert s.model_dump() == {**EXPECTED, **changes}, w


def as_lines(rows):
    return [f"{n}: Rs. {v}" for n, v in rows]


# A 24 LPA job in monthly figures: monthly CTC is above the 1,00,000 "low CTC" limit.
BIG = dict(ctc=2_400_000, basic=1_200_000, hra=600_000, special=456_000, other=0, employer_pf=144_000, gratuity=0,
           insurance=0, variable=0, joining_bonus=0, employee_pf=None, period_unclear=False)
BIG_MONTHLY = [("Basic", "1,00,000"), ("HRA", "50,000"), ("Special Allowance", "38,000"), ("Employer PF", "12,000"), ("CTC", "2,00,000")]


# ---------- period taken from the wrong words ----------
@pytest.mark.parametrize("wrapped", [
    ("Your salary is credited on the last working day of each month and the", "yearly break-up is given below."),
    ("Your salary will be paid on the last day of every month and the", "break-up of your pay is given below."),
    ("Please join us in the first week of the month", "Salary break-up"),
    ("The probation period is one month", "Compensation details"),
])
def test_word_month_in_nearby_prose_does_not_multiply_by_12(wrapped):
    safe(intro().lines(*wrapped, *as_lines([*YEARLY, ("CTC", "10,50,000")])))


@pytest.mark.parametrize("wrapped", [
    ("Your pay will be reviewed once every year in April and the", "break-up of your pay is given below."),
    ("Salary for the financial year 2026-27",)])
def test_word_year_in_nearby_prose_does_not_hide_monthly_figures(wrapped):
    safe(intro().lines(*wrapped, *as_lines(BIG_MONTHLY)), **BIG)


def test_big_monthly_table_with_no_period_anywhere():
    safe(intro().table([("Component", "Amount"), *BIG_MONTHLY]), **BIG)


def test_big_monthly_table_with_period_in_line_above():
    safe(intro().lines("Monthly salary structure").table([("Component", "Amount"), *BIG_MONTHLY]), **BIG)


def test_financial_year_in_table_title():
    safe(intro().table([("Compensation for Financial Year 2026-27", ""), ("Component", "Amount"), *BIG_MONTHLY]), **BIG)


# ---------- brackets that mention PF or another field ----------
@pytest.mark.parametrize("label", ["Flexible Allowance (not part of PF)", "Special Allowance (excluded from PF wages)", "Special Allowance (no PF)"])
def test_pf_in_brackets_does_not_turn_an_allowance_into_pf(label):
    safe(intro().table([("Component", "Annual"), *YEARLY[:2], (label, "1,50,000"), *YEARLY[3:], CTC_Y]))


@pytest.mark.parametrize("label", ["Basic Pay (PF wages)", "Basic (PF is calculated on this)"])
def test_pf_in_brackets_beside_basic(label):
    safe(intro().table([("Component", "Annual"), (label, "4,80,000"), *YEARLY[1:], CTC_Y]))


# ---------- employee PF: it is not in the CTC sum, so check_total cannot catch it ----------
@pytest.mark.parametrize("head", [("Deductions", "Amount"), ("Deductions", "Monthly"), ("Monthly deductions", "Amount"), ("Deductions", "Rs. per month")])
@pytest.mark.parametrize("main", ["yearly", "both", "no header"])
def test_monthly_employee_pf_in_second_table(head, main):
    rows = {"yearly": [("Component", "Annual"), *YEARLY, CTC_Y], "both": [("Component", "Monthly", "Annual"), *BOTH],
            "no header": [*YEARLY, CTC_Y]}[main]
    safe(intro().table(rows).table([head, ("Employee PF", "4,800"), ("Professional Tax", "200")]), employee_pf=57_600)


def test_employee_pf_labelled_per_month_inside_yearly_table():
    safe(intro().table([("Component", "Annual"), *YEARLY, CTC_Y, ("Employee PF (per month)", "4,800")]), employee_pf=57_600)


def test_employee_pf_amount_says_per_month_inside_yearly_table():
    exact(intro().table([("Component", "Annual"), *YEARLY, CTC_Y, ("Employee PF", "4,800 p.m.")]), employee_pf=57_600)


def test_employee_pf_line_per_month():
    exact(intro().lines("Annual salary", *as_lines([*YEARLY, CTC_Y]), "Employee PF: Rs. 4,800 per month"), employee_pf=57_600)


def test_payslip_style_side_by_side():
    left = [("Earnings", "Monthly"), *MONTHLY, CTC_M]
    right = [("Deductions", "Monthly"), ("Employee PF", "4,800"), ("Professional Tax", "200")]
    rows = [(*l, *(right[i] if i < len(right) else ("", ""))) for i, l in enumerate(left)]
    safe(intro().table(rows, widths=[170, 80, 130, 80]), employee_pf=57_600)


# ---------- columns ----------
def test_percent_column_without_sign():
    share = ["45.71", "18.29", "14.29", "2.86", "1.71", "5.49", "2.20", "0.89", "8.57", "100"]
    rows = [("Component", "% of CTC", "Amount"), *[(n, p, v) for (n, v), p in zip([*YEARLY, CTC_Y], share)]]
    exact(intro().table(rows), period_unclear=True)  # spec change: "Amount" states no period


def test_percent_column_without_sign_annual_header():
    share = ["45.71", "18.29", "14.29", "2.86", "1.71", "5.49", "2.20", "0.89", "8.57", "100"]
    rows = [("Component", "% of CTC", "Annual"), *[(n, p, v) for (n, v), p in zip([*YEARLY, CTC_Y], share)]]
    exact(intro().table(rows))


def test_current_and_revised_columns():
    old = ["4,00,000", "1,60,000", "1,00,000", "20,000", "10,000", "48,000", "19,000", "8,000", "35,000", "8,00,000"]
    rows = [("Component", "Current (p.a.)", "Revised (p.a.)"), *[(n, o, v) for (n, v), o in zip([*YEARLY, CTC_Y], old)]]
    safe(intro().table(rows))


@pytest.mark.parametrize("category", ["Fixed", "Fixed Pay", "Gross Salary", "Earnings", "Part A"])
def test_category_column(category):
    rows = [("Category", "Component", "Annual"), *[(category if i == 0 else "Benefits" if i == 5 else "", n, v)
                                                  for i, (n, v) in enumerate([*YEARLY, CTC_Y])]]
    exact(intro().table(rows, widths=[90, 210, 100]))


def test_joining_bonus_under_variable_category():
    rows = [("Category", "Component", "Annual"), *[("", n, v) for n, v in YEARLY[:-1]], ("Variable Pay", "Joining Bonus", "90,000"),
            ("", *CTC_Y)]
    safe(intro().table(rows, widths=[90, 210, 100]), variable=0, joining_bonus=90_000)


def test_annualised_heading():
    exact(intro().table([("Component", "Monthly", "Annualised"), *BOTH]))


# ---------- small rows can hide inside the 1% tolerance ----------
@pytest.mark.parametrize("amount", ["8,400 (approx.)", "Up to 8,400", "700 x 12", "Rs. 700 per month"])
def test_small_row_in_odd_wording_is_not_lost_silently(amount):
    rows = [("Component", "Annual"), *YEARLY, ("Internet Allowance", amount), ("Total Cost to Company", "10,58,400")]
    safe(intro().table(rows), ctc=1_058_400, other=56_400)


def test_small_unknown_row_is_named_in_its_own_table():
    letter = intro().table([("Component", "Annual"), *YEARLY, ("CTC", "10,58,400")]).table([("Perquisites", "Annual"), ("Club Membership", "8,400")])
    _, w = parse(letter)
    assert any("club membership" in x.lower() for x in w)


# ---------- CTC sentences that talk about something else ----------
@pytest.mark.parametrize("sentence", [
    "After probation your CTC may be raised to Rs. 12,00,000.", "Your current CTC of Rs. 8,00,000 was considered.",
    "The bond amount is up to 50% of CTC or Rs. 2,00,000."])
def test_other_ctc_sentences(sentence):
    safe(intro().lines(sentence).table([("Component", "Annual"), *YEARLY]))


# ---------- other file types and hostile input ----------
def docx():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   '<w:body><w:p><w:r><w:t>Basic: Rs. 4,80,000 and CTC: Rs. 10,50,000 for Meera</w:t></w:r></w:p></w:body></w:document>')
    return buffer.getvalue()


def picture(kind):
    return pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False).tobytes(kind)


@pytest.mark.parametrize("make", [docx, lambda: picture("png"), lambda: picture("jpg"),
                                  lambda: b"<svg xmlns='http://www.w3.org/2000/svg' width='9' height='9'><text>Basic pay 480000 CTC</text></svg>",
                                  lambda: b"Basic: 4,80,000\nCTC: 10,50,000\n" * 20],
                         ids=["docx", "png", "jpg", "svg", "txt"])
def test_other_file_types_are_not_pdf(make):
    with pytest.raises(InvalidPdfError):
        read_pdf(make())


@pytest.mark.parametrize("line", ["a 1" * 5_000, "Basic " + "1 " * 5_000, "1,00" * 5_000, "CTC " * 5_000, "a " * 20_000 + "CTC",
                                  "allowance and " * 3_000, "(" * 10_000, "annual performance " * 2_000, " " * 20_000 + "x", "Basic" + "." * 20_000,
                                  "medical " * 24 + "x 5,000", "CTC Rs. 5 " * 4_000])
def test_hostile_text_is_fast(line):
    start = time.perf_counter()
    parse_salary(Document(pages=[line, "\n".join([line[:190]] * 200)], tables=[[[line, line], [line[:190], "5,000"]]]))
    assert time.perf_counter() - start < 3


def test_thirty_pages_of_tables_is_reasonable():
    letter = Letter()
    for i in range(30):
        if i:
            letter.new_page()
        letter.table([("Component", "Annual"), *YEARLY, *YEARLY, *YEARLY])
    data = letter.bytes()
    start = time.perf_counter()
    parse_salary(read_pdf(data))
    assert time.perf_counter() - start < 30


# ---------- added after tracing a x12 error: "monthly" just after the CTC amount ----------
@pytest.mark.parametrize("after", ["Monthly payslips will be emailed to you.", "Monthly deductions apply as per law."])
def test_line_starting_with_monthly_after_a_table_without_header(after):
    safe(intro().table([*YEARLY, CTC_Y]).lines(after))


def test_ctc_payable_monthly_with_table_without_header():
    safe(intro().lines("Your CTC will be Rs. 10,50,000 payable monthly.").table(YEARLY))


@pytest.mark.parametrize("label", ["Special Allowance (no PF)", "Special Allowance (excluded from PF wages)"])
def test_pf_in_brackets_when_the_letter_has_no_pf_row(label):
    s, w = parse(intro().table([("Component", "Annual"), ("Basic", "4,80,000"), ("HRA", "1,92,000"), (label, "1,50,000"), ("CTC", "8,22,000")]))
    assert (s.special, s.employer_pf) == (150_000, 0) or w or check_total(s), f"silently wrong: {s}"


def test_employee_pf_line_under_monthly_deductions_heading():
    safe(intro().lines("Annual salary", *as_lines([*YEARLY, CTC_Y]), "Monthly deductions", "Employee PF: 4,800"), employee_pf=57_600)
