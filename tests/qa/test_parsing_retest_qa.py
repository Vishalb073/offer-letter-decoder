"""Round 2 retest: a freshly worded variant of each fixed bug, a second hunt, and false-alarm checks."""
import pymupdf
import pytest

from app.models import Document
from app.reader import InvalidPdfError, read_pdf
from app.salary_parser import parse_salary
from app.validator import check_total
from tests.qa.letters import Letter
from tests.qa.test_parsing_qa import BOTH, CTC_M, CTC_Y, EXPECTED, MONTHLY, YEARLY, check, intro, parse
from tests.qa.test_parsing_silent_errors_qa import BIG, BIG_MONTHLY, as_lines, exact, safe

BIG_YEARLY = [("Basic", "12,00,000"), ("HRA", "6,00,000"), ("Special Allowance", "4,56,000"), ("Employer PF", "1,44,000"), ("CTC", "24,00,000")]
YEARLY_LINES = as_lines([*YEARLY, ("CTC", "10,50,000")])


def clean(letter, **changes):
    """Right figures, no warning, not sent to review."""
    s, w = parse(letter)
    assert s.model_dump() == {**EXPECTED, **changes}, w
    assert w == [] and check_total(s) == []


# ================= variants of the 11 fixed bugs =================
@pytest.mark.parametrize("prose", [
    ["Increments are decided in the month of April"], ["You will be on probation for six months", "Your remuneration"],
    ["A one month notice applies during training", "Remuneration details"], ["Payroll closes on the 25th of every month"],
    ["Your leave balance is credited monthly", "Salary details"]])
def test_v1_month_in_prose(prose):
    safe(intro().lines(*prose, *YEARLY_LINES))


@pytest.mark.parametrize("prose", [["Bonus is reviewed annually", "Salary details"], ["Effective for the year 2027"], ["FY 2026-27 salary details"],
                                   ["You get 24 days of leave in a year", "Remuneration"]])
def test_v1_year_in_prose(prose):
    safe(intro().lines(*prose, *as_lines(BIG_MONTHLY)), **BIG)
    safe(intro().lines(*prose).table([("Head", "Rs."), *BIG_MONTHLY]), **BIG)
    safe(intro().table([(prose[0], ""), ("Head", "Rs."), *BIG_MONTHLY]), **BIG)


@pytest.mark.parametrize("after", ["Per month leave accrual is 1.5 days.", "Monthly pay day is the 28th.", "p.m. shift allowance is extra.",
                                   "Month end payroll applies."])
@pytest.mark.parametrize("head", [[], [("Component", "Amount")], [("Component", "Annual")]])
def test_v2_monthly_after_the_ctc_row(after, head):
    safe(intro().table([*head, *YEARLY, CTC_Y]).lines(after))
    safe(intro().lines(*YEARLY_LINES, after))


@pytest.mark.parametrize("head", [("Component", "Amount (INR)"), ("Particulars", "Value"), ("Head", "Rs.")])
def test_v3_no_period_stated(head):
    s, w = parse(intro().table([head, *BIG_MONTHLY]))
    assert s.period_unclear and w
    s, w = parse(intro().lines(*as_lines(BIG_MONTHLY)))
    assert s.period_unclear and w


@pytest.mark.parametrize("head", [("Recoveries", "Rs."), ("Statutory deductions per month", "Amount"), ("Deduction", "p.m.")])
def test_v4_employee_pf_in_deductions(head):
    safe(intro().table([("Particulars", "Per annum"), *YEARLY, CTC_Y]).table([head, ("PF (Employee share)", "4,800")]), employee_pf=57_600)


def test_v4_employee_pf_only_in_text_beside_a_table():
    letter = intro().table([("Particulars", "Per annum"), *YEARLY, CTC_Y]).lines("Employee PF: Rs. 4,800")
    s, w = parse(letter)
    assert s.employee_pf is None and any("pf" in x.lower() for x in w)


@pytest.mark.parametrize("label", ["Flexi Allowance (PF not deducted)", "Balancing Allowance (non-PF)", "Special Allowance (after employer PF)",
                                   "Special Allowance (Basic and HRA excluded)"])
def test_v5_brackets(label):
    s, w = parse(intro().table([("Component", "Annual"), ("Basic", "4,80,000"), ("HRA", "1,92,000"), (label, "1,50,000"), ("CTC", "8,22,000")]))
    assert (s.basic, s.hra, s.special, s.employer_pf) == (480_000, 192_000, 150_000, 0)


@pytest.mark.parametrize("old,new,settled", [("Existing (Annual)", "Proposed (Annual)", True), ("Old CTC p.a.", "New CTC p.a.", True),
                                             ("Year 1 (Annual)", "Year 2 (Annual)", False)])
@pytest.mark.parametrize("swap", [False, True])
def test_v6_two_yearly_columns(old, new, settled, swap):
    was = ["4,00,000", "1,60,000", "1,00,000", "20,000", "10,000", "48,000", "19,000", "8,000", "35,000", "8,00,000"]
    rows = [("Component", old, new), *[(n, o, v) for (n, v), o in zip([*YEARLY, CTC_Y], was)]]
    if swap:
        rows = [(a, c, b) for a, b, c in rows]
    s, w = parse(intro().table(rows))
    if settled:
        assert s.model_dump() == EXPECTED, w
    else:
        assert s.period_unclear and w


@pytest.mark.parametrize("head", ["%", "Percentage", "% share", "Percent of CTC"])
def test_v7_percentage_column(head):
    share = ["45.7", "18.3", "14.3", "2.9", "1.7", "5.5", "2.2", "0.9", "8.5", "100"]
    clean(intro().table([("Component", "Annual", head), *[(n, v, p) for (n, v), p in zip([*YEARLY, CTC_Y], share)]]))
    clean(intro().table([("Component", head, "Annual"), *[(n, p, v) for (n, v), p in zip([*YEARLY, CTC_Y], share)]]))


def test_v8_two_sided_yearly_table():
    left = [("Earnings", "Annual"), *YEARLY, CTC_Y]
    right = [("Deductions", "Annual"), ("Professional Tax", "2,400"), ("PF - Employee", "57,600"), ("TDS", "12,000")]
    rows = [(*l, *(right[i] if i < len(right) else ("", ""))) for i, l in enumerate(left)]
    safe(intro().table(rows, widths=[170, 80, 130, 80]), employee_pf=57_600)


@pytest.mark.parametrize("category", ["Total Fixed Pay", "CTC", "Variable", "Allowances", "Gross"])
def test_v9_category_column(category):
    rows = [("Group", "Component", "Annual"), *[(category, n, v) for n, v in YEARLY], ("", *CTC_Y)]
    exact(intro().table(rows, widths=[90, 210, 100]))


@pytest.mark.parametrize("label,amount", [("Telephone Allowance", "max 6,000"), ("Food Allowance", "500 per week"), ("LTA", "Rs 6000 approx"),
                                          ("Employee PF", "1,800 x 12"), ("Mediclaim", "6,000 (max 2 claims) yearly")])
def test_v10_unreadable_amount_is_warned(label, amount):
    s, w = parse(intro().table([("Component", "Annual"), *YEARLY, (label, amount), ("CTC", "10,56,000")]))
    assert w, s


@pytest.mark.parametrize("data", [
    b"<?xml version='1.0'?><html xmlns='http://www.w3.org/1999/xhtml'><body><p>Basic pay 4,80,000 a year</p></body></html>",
    b"<!DOCTYPE html><html><p>Basic 4,80,000</p></html>",
    pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False).tobytes("ppm"),
    b"\xef\xbb\xbf<svg xmlns='http://www.w3.org/2000/svg'><text>Basic pay CTC salary</text></svg>",
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"],
    ids=["xhtml", "html5", "ppm", "svg-bom", "gif"])
def test_v11_other_types(data):
    with pytest.raises(InvalidPdfError):
        read_pdf(data)


# ================= false alarms: clearly labelled letters must pass cleanly =================
@pytest.mark.parametrize("title", ["Annual Salary Structure", "Annexure A: Annual Compensation", "Salary break-up (per annum)", "Yearly CTC break-up",
                                   "Compensation Details (Annual, in INR)", "Annexure - Annual CTC Break-up"])
def test_title_above_or_inside_the_table_is_enough(title):
    clean(intro().lines(title).table([("Component", "Amount (Rs.)"), *YEARLY, CTC_Y]))
    clean(intro().table([(title, ""), ("Component", "Amount (Rs.)"), *YEARLY, CTC_Y]))
    clean(intro().lines(title, *YEARLY_LINES))


@pytest.mark.parametrize("title", ["Monthly Salary Structure", "Monthly salary break-up", "Salary details (per month)"])
def test_monthly_title(title):
    clean(intro().lines(title).table([("Component", "Amount (Rs.)"), *MONTHLY, CTC_M]))
    clean(intro().lines(title, *as_lines([*MONTHLY, CTC_M])))


@pytest.mark.parametrize("sentence", ["Your annual CTC will be Rs. 10,50,000.", "We offer you a CTC of 10.5 LPA.",
                                      "Your compensation will be Rs. 10,50,000 per annum (CTC)."])
def test_sentence_settles_a_table_without_period(sentence):
    clean(intro().lines(sentence).table([("Component", "Amount"), *YEARLY, CTC_Y]))
    clean(intro().lines(sentence).table([("Component", "Amount"), *MONTHLY]))


@pytest.mark.parametrize("label", ["Annual CTC", "CTC (per annum)", "Total CTC p.a."])
def test_ctc_label_settles_a_table_without_period(label):
    clean(intro().table([("Component", "Amount"), *YEARLY, (label, "10,50,000")]))
    clean(intro().table([("Component", "Amount"), *MONTHLY, (label, "10,50,000")]))
    clean(intro().lines("Salary details", *as_lines(YEARLY), f"{label}: Rs. 10,50,000"))


@pytest.mark.parametrize("header", [("Component", "Monthly (INR)", "Annual (INR)"), ("Salary Component", "Per Month", "Per Annum"), ("Head", "PM", "PA"),
                                    ("Particulars", "Rs. / Month", "Rs. / Year"), ("Components", "Monthly Amount", "Yearly Amount")])
def test_common_two_column_headers(header):
    clean(intro().table([header, *BOTH]))


def full_letter(extra=()):
    """A realistic letter with the usual surrounding text."""
    letter = Letter(font="helv").lines("Kaveri Looms Private Limited", "14, MG Road, Bengaluru - 560001", "Phone: 080 4012 3456", "Date: 28 December 2026", "",
        "Dear Meera Nair,", "We are pleased to offer you the position of Analyst from 5 January 2027.",
        "Your salary will be credited on the last working day of every month.", "Your annual cost to company will be Rs. 10,50,000.",
        "You will be on probation for 6 months. The notice period is 60 days.", *extra)
    return letter


def closing(letter):
    return letter.lines("Your salary will be reviewed once a year in April.", "You are entitled to 18 days of paid leave per year.",
                        "Notice period: 60 days", "Contact: 98450 12345", "Employee code: 104233", "This offer is valid for 7 days.")


@pytest.mark.parametrize("rows", [[("Component", "Annual (Rs.)"), *YEARLY, CTC_Y], [("Component", "Monthly", "Annual"), *BOTH], [("Component", "Monthly"), *MONTHLY]],
                         ids=["annual", "both", "monthly"])
@pytest.mark.parametrize("ruled", [True, False])
def test_realistic_letter(rows, ruled):
    clean(closing(full_letter().table(rows, ruled=ruled)))


def test_realistic_label_line_letter():
    clean(closing(full_letter(["", "Annual salary break-up"]).lines(*YEARLY_LINES, "")))


def test_realistic_letter_with_deductions():
    letter = full_letter().table([("Component", "Monthly", "Annual"), *BOTH]).table(
        [("Deductions", "Monthly", "Annual"), ("Employee PF", "4,800", "57,600"), ("Professional Tax", "200", "2,400")])
    clean(closing(letter), employee_pf=57_600)


def test_realistic_letter_with_gross_and_net():
    rows = [BOTH[0], *BOTH[1:5], ("Gross Salary (A)", "72,500", "8,70,000"), *BOTH[5:8], ("Total Benefits (B)", "7,500", "90,000"),
            BOTH[8], ("Total CTC (A+B+C)", "87,500", "10,50,000")]
    clean(full_letter().table([("Component", "Monthly", "Annual"), *rows]))


def test_higher_salary_realistic():
    letter = full_letter().table([("Component", "Annual"), *BIG_YEARLY])
    s, _ = parse(letter)
    assert s.model_dump() == BIG


@pytest.mark.parametrize("label", ["EPF", "Employees' Provident Fund", "EPF Contribution"])
def test_epf_is_a_bare_pf_row(label):
    clean(intro().table([("Component", "Annual"), *YEARLY[:5], (label, "57,600"), *YEARLY[6:], CTC_Y]))


def test_bare_row_ignored_when_both_named_rows_exist():
    rows = [("Component", "Annual"), *YEARLY, CTC_Y, ("Employee PF", "21,600"), ("Provident Fund", "79,200")]
    s, _ = parse(intro().table(rows))
    assert (s.employer_pf, s.employee_pf) == (57_600, 21_600)


# ================= second hunt for silent errors =================
def test_monthly_and_yearly_words_conflict():
    s, w = parse(intro().lines("Annual salary structure").table([("Component", "Monthly"), *YEARLY, CTC_Y]).lines("Your CTC is Rs. 10,50,000 per annum."))
    assert s.model_dump() == EXPECTED or w or check_total(s)


def test_yearly_title_over_monthly_figures_with_yearly_sentence():
    safe(intro().lines("Your annual CTC will be Rs. 10,50,000.", "Annual salary structure").table([("Component", "Amount"), *MONTHLY, CTC_M]))


def test_title_of_another_section_is_not_used():
    safe(intro().lines("Monthly deductions", "Professional Tax: Rs. 200", "").table([("Component", "Amount"), *YEARLY, CTC_Y]))


@pytest.mark.parametrize("title", ["Monthly Attendance Policy", "Annual Leave Policy", "Annual Performance Review", "Monthly Allowance Policy"])
def test_title_about_something_else(title):
    if title.startswith("Annual"):
        safe(intro().lines(title).table([("Component", "Amount"), *BIG_MONTHLY]), **BIG)
        safe(intro().lines(title, *as_lines(BIG_MONTHLY)), **BIG)
    else:
        safe(intro().lines(title).table([("Component", "Amount"), *YEARLY, CTC_Y]))
        safe(intro().lines(title, *YEARLY_LINES))


@pytest.mark.xfail(strict=True, reason="Accepted v1 limit: an unrelated CTC sentence with exactly the monthly CTC figure settles the period")
@pytest.mark.parametrize("sentence", ["The average annual CTC of our analysts is Rs. 2,00,000.", "Your previous employer paid an annual CTC of Rs. 2,00,000.",
                                      "Annual CTC above Rs. 2,00,000 needs a PAN card."])
def test_unrelated_ctc_sentence_does_not_settle_monthly_figures(sentence):
    safe(intro().lines(sentence).table([("Component", "Amount"), *BIG_MONTHLY]), **BIG)


def test_ctc_row_with_different_period_than_parts():
    safe(intro().lines("Annual CTC: Rs. 24,00,000").table([("Component", "Amount"), *BIG_MONTHLY]), **BIG)


def test_one_row_label_does_not_set_the_period_for_the_others():
    rows = [("Component", "Amount"), *BIG_MONTHLY[:-1], ("Annual Bonus", "0"), BIG_MONTHLY[-1]]
    safe(intro().table(rows), **BIG)


@pytest.mark.parametrize("heads", [("Fixed (Annual)", "Variable (Annual)", "Total (Annual)"), ("Fixed", "Variable", "Total")])
def test_fixed_variable_total_columns(heads):
    rows = [("Component", *heads), ("Basic", "4,80,000", "0", "4,80,000"), ("HRA", "1,92,000", "0", "1,92,000"),
            ("Special Allowance", "50,000", "1,00,000", "1,50,000"), ("CTC", "7,22,000", "1,00,000", "8,22,000")]
    s, w = parse(intro().table(rows, widths=[180, 100, 100, 100]))
    assert w or check_total(s) or s.ctc == 822_000 and s.special + s.variable == 150_000 and s.variable == 100_000, s


@pytest.mark.parametrize("label", ["Special Allowance (Variable)", "Special Allowance - paid as variable", "Medical Allowance (one time)"])
def test_unusual_label_does_not_crash(label):
    parse(intro().table([("Component", "Annual"), *YEARLY, (label, "5,000"), CTC_Y]))


def test_amounts_in_thousands_or_lakhs():
    for head, rows in [("Annual (Rs. in lakhs)", [("Basic", "12.00"), ("HRA", "6.00"), ("Special Allowance", "4.56"), ("Employer PF", "1.44"), ("CTC", "24.00")]),
                       ("Annual (Rs. '000)", [("Basic", "1,200"), ("HRA", "600"), ("Special Allowance", "456"), ("Employer PF", "144"), ("CTC", "2,400")])]:
        safe(intro().table([("Component", head), *rows]), **BIG)


def test_dollar_amounts_are_not_read_as_rupees():
    rows = [("Component", "Annual (USD)"), ("Basic", "$60,000"), ("HRA", "$30,000"), ("CTC", "$90,000")]
    s, w = parse(intro().table(rows))
    assert s.basic is None or w


def test_two_people_or_two_options_do_not_add_up_silently():
    letter = intro().lines("Option 1").table([("Component", "Annual"), *BIG_YEARLY]).lines("Option 2").table([("Component", "Annual"), *YEARLY, CTC_Y])
    s, w = parse(letter)
    assert w or check_total(s)


def test_empty_and_odd_documents():
    for doc in (Document(pages=[], tables=[]), Document(pages=[""], tables=[[]]), Document(pages=["CTC"], tables=[[[]], [[None, None]], [["", None], ["Basic", "5"]]]),
                Document(pages=["x"], tables=[[["Basic", "4,80,000"], ["CTC"], [None, "5"], ["a", "b", "c", "9"]]])):
        parse_salary(doc)


def test_v2_per_month_deductions_line_after_label_lines():
    safe(intro().lines(*YEARLY_LINES, "Per month deductions will apply as per law."))


def test_total_annual_compensation_ctc_sentence_settles_the_period():
    clean(intro().lines("Your total annual compensation (CTC) will be Rs. 10,50,000.").table([("Component", "Amount"), *YEARLY, CTC_Y]))


# ================= short retest of bugs 1-3 =================
@pytest.mark.parametrize("after", ["Per month recoveries are listed below.", "P.M. shift timings: 2 to 10", "a month of notice is needed.", "monthly",
                                   "Per month: 1.5 days of leave", "/ month figures are on request"])
def test_period_word_on_the_next_line_belongs_to_that_line(after):
    safe(intro().lines(*YEARLY_LINES, after))
    safe(intro().table([*YEARLY, CTC_Y]).lines(after))
    safe(intro().table([("Component", "Amount"), *YEARLY, CTC_Y], ruled=False).lines(after))


@pytest.mark.parametrize("after", ["Per month deductions will apply as per law.", "p.m. shift allowance is extra."])
def test_next_line_does_not_send_a_clear_letter_to_review(after):
    clean(intro().table([("Component", "Annual"), *YEARLY, CTC_Y]).lines(after))
    clean(intro().lines("Annual salary break-up", *YEARLY_LINES, after))


@pytest.mark.parametrize("lines", [
    ("We confirm that your CTC will be Rs. 10,50,000", "per annum, payable as shown below."),
    ("We confirm that your cost to company will be Rs. 10,50,000 per", "annum, payable as shown below."),
    ("We are pleased to offer you an", "annual CTC of", "Rs. 10,50,000 with effect from 5 January 2027."),
    ("Your CTC will be INR 10.5", "LPA from the date of joining."),
    ("Your total annual compensation", "(CTC) will be Rs. 10,50,000.")])
def test_ctc_sentence_wrapped_around_its_period(lines):
    clean(intro().lines(*lines).table([("Component", "Amount"), *YEARLY, CTC_Y]))
    clean(intro().lines(*lines).table([("Component", "Amount"), *MONTHLY]))


@pytest.mark.parametrize("lines", [("Your CTC will be Rs. 87,500", "per month, as shown below."), ("Your CTC will be Rs. 87,500 per", "month, as shown below.")])
def test_monthly_ctc_sentence_wrapped(lines):
    clean(intro().lines(*lines).table([("Component", "Monthly"), *MONTHLY]))
    safe(intro().lines(*lines).table([("Component", "Amount"), *MONTHLY]))


@pytest.mark.parametrize("sentence", ["Your annual compensation (CTC) will be Rs. 10,50,000.", "Your annual total compensation (CTC) is INR 10,50,000.",
                                      "Your total annual cost to company (CTC) will be Rs. 10,50,000/-."])
def test_annual_compensation_wordings(sentence):
    clean(intro().lines(sentence).table([("Component", "Amount"), *YEARLY, CTC_Y]))


@pytest.mark.parametrize("label", ["Total CTC p.a.", "Total CTC per annum", "Total Cost to Company p.a.", "Total Annual CTC", "TOTAL CTC P.A."])
def test_total_ctc_labels_with_period(label):
    clean(intro().table([("Component", "Amount"), *YEARLY, (label, "10,50,000")]))
    clean(intro().table([("Component", "Amount"), *MONTHLY, (label, "10,50,000")]))
    clean(intro().lines("Salary details", *as_lines(YEARLY), f"{label}: Rs. 10,50,000"))
