"""Developer tests for reading salary figures."""

import pytest

from app.models import Document
from app.salary_parser import ctc_sentences, parse_salary
from app.salary_words import find_field, parse_amount

PARTS = [["Basic", "25,000"], ["HRA", "10,000"], ["Special Allowance", "7,000"], ["Employer PF", "3,000"],
         ["Variable Pay", "5,000"]]
YEARLY = dict(ctc=600000, basic=300000, hra=120000, special=84000, employer_pf=36000, variable=60000)


def as_text(rows):
    return "\n".join("   ".join(row) for row in rows)


def parse(text="", *tables):
    pages = [text] if isinstance(text, str) else text
    salary, warnings = parse_salary(Document(pages=pages, tables=list(tables)))
    return salary.model_dump(exclude_defaults=True), warnings


@pytest.mark.parametrize("text, expected", [
    ("₹3,00,000", 300000), ("Rs. 3,00,000/-", 300000), ("INR 300000", 300000), ("3,00,000.00", 300000),
    ("300,000", 300000), ("6 LPA", 600000), ("6.5 lakhs", 650000), ("1.2 crore", 12000000), ("0", 0), ("99.5", 100),
    ("₹\n3,00,000", 300000), ("₹6,00,000/- per annum only", 600000), ("₹6,00,000 (Rupees Six Lakhs Only)", 600000),
    ("-", None), ("NA", None), ("", None), ("as applicable", None), ("-5000", None), ("(5,000)", None),
    ("90 days", None), ("12%", None), ("2 January 2027", None),
])
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize("label, field", [
    ("BASIC  SALARY (40% of CTC)", "basic"), ("1. Basic", "basic"), ("base pay", "basic"),
    ("H.R.A.", "hra"), ("House Rent Allowance (HRA)", "hra"),
    ("Flexi Allowance", "special"), ("Balancing Allowance", "special"),
    ("LTA", "other"), ("Medical Allowance", "other"), ("Telephone & Internet Allowance", "other"),
    ("PF (Employer)", "employer_pf"), ("Employer’s PF Contribution", "employer_pf"), ("Provident Fund", "bare_pf"),
    ("Employees' Provident Fund (Employer Contribution)", "employer_pf"), ("Employees' Provident Fund", "bare_pf"),
    ("Special Allowance (no PF)", "special"), ("Basic (PF wages)", "basic"), ("PF (Employer and Employee)", None),
    ("PF (Employee)", "employee_pf"), ("Employee Provident Fund", "employee_pf"),
    ("Medical Insurance", "insurance"), ("Mediclaim", "insurance"), ("Gratuity", "gratuity"),
    ("Performance Linked Incentive", "variable"), ("Annual Bonus", "variable"), ("Sign-on Bonus", "joining_bonus"),
    ("Total Cost to Company (CTC)", "ctc"), ("Annual CTC", "ctc"),
    ("Gross Salary", "ignored"), ("Total Fixed Pay", "ignored"), ("Sub-total (A)", "ignored"),
    ("Take Home", "ignored"), ("TDS", "ignored"), ("Night Shift Allowance", None),
])
def test_row_names(label, field):
    assert find_field(label) == field


def test_no_header_uses_the_ctc_to_choose_monthly():
    assert parse("", PARTS + [["CTC", "6,00,000"]]) == (YEARLY, [])


def test_no_header_when_the_table_ctc_is_monthly_too():
    assert parse("Your CTC is 6 LPA.", PARTS + [["CTC", "50,000"]]) == (YEARLY, [])


def test_period_that_cannot_be_settled_is_kept_with_a_warning():
    salary, warnings = parse("", PARTS)
    assert salary["basic"] == 25000 and salary["period_unclear"]
    assert "monthly or yearly" in warnings[0]


def test_monthly_header_with_annual_ctc_row():
    assert parse("", [["Component", "Per month"], *PARTS, ["Annual CTC", "6,00,000"]]) == (YEARLY, [])


def test_continued_table_keeps_the_header():
    first, second = PARTS[:2], PARTS[2:]
    second = [*second, ["CTC", "50,000"]]
    pages = ["Component  Monthly\n" + as_text(first), as_text(second)]
    assert parse(pages, [["Component", "Monthly"], *first], second) == (YEARLY, [])


def test_summary_table_is_not_counted_twice():
    summary = [["Summary", "Annual"], ["Basic Salary", "3,00,000"], ["CTC", "6,00,000"]]
    assert parse("", summary, [["Component", "Monthly"], *PARTS, ["Total CTC", "50,000"]]) == (YEARLY, [])


def test_other_tables_are_skipped_and_unknown_rows_are_named():
    details = [["Employee code", "4521"], ["Grade", "7"]]
    salary, warnings = parse("", details, [["Item", "Annual"], ["Basic", "1,00,000"], ["Shift Allowance", "5,000"]])
    assert salary == {"basic": 100000}
    assert len(warnings) == 1 and "Shift Allowance" in warnings[0]


def test_rows_with_the_same_field_are_added():
    table = [["Item", "Annual"], ["Basic", "1,00,000"], ["Conveyance Allowance", "19,200"], ["LTA", "24,000"]]
    assert parse("", table)[0]["other"] == 43200


def test_joining_bonus_is_not_multiplied():
    table = [["Item", "Monthly"], ["Basic", "50,000"], ["Joining Bonus", "40,000"], ["CTC", "50,000"]]
    assert parse("", table)[0] == dict(ctc=600000, basic=600000, joining_bonus=40000)


@pytest.mark.parametrize("text", [
    "Basic : ₹3,00,000\nHRA : ₹1,20,000\nCTC : ₹4,20,000",
    "Basic      3,00,000\nHRA      1,20,000\nCTC      4,20,000",
    "Basic\n3,00,000\nHRA\n1,20,000\nCTC\n4,20,000",
    "Component\nMonthly\nAnnual\nBasic\n25,000\n3,00,000\nHRA\n10,000\n1,20,000\nCTC\n35,000\n4,20,000",
    "Component   Monthly   Annual\nBasic   25,000   3,00,000\nHRA   10,000   1,20,000\nCTC   35,000   4,20,000",
    "Basic Rs. 25,000 Rs. 3,00,000\nHRA 10,000 1,20,000\nCTC 35,000 4,20,000",
    "Basic - 3,00,000\nHRA ........ 1,20,000\nCTC = Rs. 4,20,000/-",
    "Basic: Rs. 25,000 per month\nHRA: Rs. 10,000 per month\nCTC: 4.2 LPA",
])
def test_salary_in_plain_lines(text):
    assert parse("Annual salary details\n" + text) == (dict(ctc=420000, basic=300000, hra=120000), [])


@pytest.mark.parametrize("text, amount", [
    ("your annual CTC will be ₹6,00,000", 600000),
    ("We offer a CTC of 12 LPA.", 1200000),
    ("Your CTC for FY 2026-27 is\nRs. 6,00,000 only.", 600000),
    ("Variable pay will be 10% of your CTC, that is ₹60,000. Your CTC is ₹6,00,000.", 600000),
    ("₹6,00,000 per annum as your total CTC", 600000),
    ("₹50,000 joining bonus in addition to CTC", None),
    ("The CTC is confidential.", None),
])
def test_ctc_in_a_sentence(text, amount):
    assert [row.amount for row in ctc_sentences([text])][:1] == ([amount] if amount else [])


def test_bare_pf_is_employer_pf_when_it_is_the_only_pf_row():
    salary, _ = parse("", [["Item", "Annual"], ["Basic", "3,00,000"], ["PF", "36,000"]])
    assert salary == {"basic": 300000, "employer_pf": 36000}


@pytest.mark.parametrize("bare_first", [True, False])
@pytest.mark.parametrize("bare_amount", ["36,000", "21,600"])
def test_bare_pf_is_employee_pf_next_to_an_employer_row(bare_first, bare_amount):
    pay = [["Item", "Annual"], ["Basic", "3,00,000"], ["Employer PF", "36,000"]]
    deductions = [["Deduction", "Annual"], ["PF", bare_amount], ["Professional Tax", "2,400"]]
    salary, _ = parse("", *([deductions, pay] if bare_first else [pay, deductions]))
    assert salary["employer_pf"] == 36000
    assert salary["employee_pf"] == int(bare_amount.replace(",", ""))


@pytest.mark.parametrize("ctc, expected", [("99,999", True), ("1,00,000", False)])
def test_very_low_ctc_warning(ctc, expected):
    _, warnings = parse("", [["Basic", ctc], ["CTC", ctc]])
    assert any("may be monthly" in warning for warning in warnings) == expected


# ---------- a wrong figure must never be silent ----------
# The same made-up job, 12 LPA, in monthly and in yearly figures.
MONTH = [["Basic", "50,000"], ["HRA", "20,000"], ["Special Allowance", "24,000"], ["Employer PF", "6,000"]]
YEAR = [["Basic", "6,00,000"], ["HRA", "2,40,000"], ["Special Allowance", "2,88,000"], ["Employer PF", "72,000"]]
JOB = dict(ctc=1200000, basic=600000, hra=240000, special=288000, employer_pf=72000)
YEAR_TABLE = [["Component", "Annual"], *YEAR, ["CTC", "12,00,000"]]


def as_lines(rows):
    return "\n".join(f"{name}: Rs. {amount}" for name, amount in rows)


@pytest.mark.parametrize("prose", [
    "Salary is paid on the last day of each month", "Salary for the financial year 2026-27",
    "Your pay is reviewed every year and the", "The probation period is six months",
])
def test_ordinary_sentences_do_not_decide_the_period(prose):
    salary, warnings = parse(f"{prose}\n{as_lines([*MONTH, ['CTC', '1,00,000']])}")
    assert salary["basic"] == 50000 and salary["period_unclear"] and "monthly or yearly" in warnings[0]


@pytest.mark.parametrize("title, rows", [
    ("Monthly break-up", [*MONTH, ["CTC", "1,00,000"]]),
    ("Annual salary structure for FY 2026-27", [*YEAR, ["CTC", "12,00,000"]]),
    ("Per annum (INR)", [*YEAR, ["CTC", "12,00,000"]]),
])
def test_title_decides_the_period(title, rows):
    assert parse(f"{title}\n{as_lines(rows)}") == (JOB, [])
    table = [["Component", "Amount"], *rows]
    assert parse(f"{title}\n{as_text(table)}", table) == (JOB, [])


def test_title_and_column_that_disagree():
    table = [["Component", "Per month"], *MONTH]
    text = f"Annual CTC structure\n{as_text(table)}\n"
    assert parse(text, table)[0]["period_unclear"]
    assert parse(text + "Your annual CTC is Rs. 12,00,000.", table) == (JOB, [])


def test_sentence_and_table_12_times_apart():
    table = [["Component", "Annual"], *MONTH, ["CTC", "1,00,000"]]
    salary, warnings = parse("Your annual CTC is Rs. 12,00,000.", table)
    assert salary["period_unclear"] and "₹12,00,000" in warnings[0]


def test_words_after_the_ctc_amount_are_not_its_period():
    text = "Total CTC 12,00,000\nMonthly payslips will be emailed to you."
    assert parse(text, [*YEAR, ["Total CTC", "12,00,000"]])[0] == {**JOB, "period_unclear": True}


@pytest.mark.parametrize("deductions, employee_pf, unclear", [
    ([["Deductions", "Monthly"], ["Employee PF", "6,000"]], 72000, False),
    ([["Monthly deductions", "Amount"], ["Employee PF", "6,000"]], 72000, False),
    ([["Deductions", "Amount"], ["Employee PF", "6,000"]], 6000, True),
    ([["Employee PF", "6,000"], ["Professional Tax", "200"]], 6000, True),
])
def test_employee_pf_uses_the_period_of_its_own_table(deductions, employee_pf, unclear):
    expected = {**JOB, "employee_pf": employee_pf, **({"period_unclear": True} if unclear else {})}
    salary, warnings = parse("", YEAR_TABLE, deductions)
    assert salary == expected and bool(warnings) == unclear
    if len(deductions[0]) == 2 and deductions[0][1] == "Monthly":
        assert parse("", YEAR_TABLE + deductions)[0] == expected  # both parts in one ruled table


def test_two_sided_table():
    table = [["Earnings", "Annual", "Deductions", "Monthly"], ["Basic", "6,00,000", "PF", "6,000"],
             ["HRA", "2,40,000", "Professional Tax", "200"], ["Special Allowance", "2,88,000", "", ""],
             ["Employer PF", "72,000", "", ""], ["CTC", "12,00,000", "", ""]]
    assert parse("", table) == ({**JOB, "employee_pf": 72000}, [])


def test_revised_column_is_preferred():
    table = [["Component", "Existing (p.a.)", "New (p.a.)"], *[[name, "1,000", amount] for name, amount in YEAR]]
    assert parse("", table)[0]["basic"] == 600000


def test_competing_columns_are_not_guessed():
    table = [["Component", "Plan A (p.a.)", "Plan B (p.a.)"], *[[name, amount, "1,000"] for name, amount in YEAR]]
    salary, warnings = parse("", table)
    assert salary["period_unclear"] and any("more than one amount column" in warning for warning in warnings)


def test_percent_and_serial_columns_are_not_amounts():
    rows = [[str(i), name, "24.5", amount] for i, (name, amount) in enumerate([*YEAR, ["Annual CTC", "12,00,000"]], 1)]
    assert parse("", rows) == (JOB, [])


def test_component_beats_category():
    table = [["Type", "Component", "Annual"], ["Variable Pay", "Joining Bonus", "90,000"],
             *[["Gross Salary", *row] for row in YEAR], ["CTC", None, "12,00,000"]]
    assert parse("", table) == ({**JOB, "joining_bonus": 90000}, [])


@pytest.mark.parametrize("amount", ["Up to 8,400", "700 x 12", "As per policy", "2% of basic"])
def test_amount_that_cannot_be_read_gives_a_warning(amount):
    _, warnings = parse("", [*YEAR_TABLE, ["Internet Allowance", amount]])
    assert len(warnings) == 1 and "Internet Allowance" in warnings[0]


@pytest.mark.parametrize("line", ["Internet Allowance: up to 8,400", "Internet Allowance up to 8,400",
                                  "Other benefits\nClub fees: Rs. 8,400"])
def test_lines_that_cannot_be_read_give_a_warning(line):
    _, warnings = parse(f"Annual salary\n{as_lines(YEAR)}\n{line}\nCTC: Rs. 12,08,400")
    assert len(warnings) == 1 and ("Internet Allowance" in warnings[0] or "Club fees" in warnings[0])


def test_unknown_pay_in_its_own_table_and_clauses():
    perks = [["Perquisites", "Annual"], ["Club Membership", "8,400"]]
    clauses = [["Notice period", "90"], ["Phone", "9876543210"], ["Employee code", "4521"]]
    _, warnings = parse("", YEAR_TABLE, perks, clauses)
    assert len(warnings) == 1 and "Club Membership" in warnings[0]


def test_bare_pf_is_ignored_when_both_shares_have_a_row():
    rows = [["Employee PF", "72,000"], ["Employees' Provident Fund", "72,000"]]
    assert parse("", [*YEAR_TABLE, *rows]) == ({**JOB, "employee_pf": 72000}, [])


@pytest.mark.parametrize("text, expected", [
    ("Employee PF: Rs. 6,000 per month", True),
    ("Employee PF\n6000", True),
    ("PF: 6,000", True),  # the table has the employer PF, so this is the employee's
    ("Rs. 6,000 will be deducted every month as the employee's contribution to PF.", True),
    ("The company deducts the employee's share of provident fund every month, which\ncomes to Rs. 6,000.", True),
    ("Employer PF: Rs. 72,000", False),
    ("You are covered by the Employees' Provident Funds Act, 1952.", False),
    ("Employee PF is deducted as per law.", False),
])
def test_employee_pf_outside_the_table_gives_a_warning(text, expected):
    salary, warnings = parse(f"{as_text(YEAR_TABLE)}\n{text}", YEAR_TABLE)
    assert salary == JOB
    assert any("outside the salary table" in warning for warning in warnings) == expected


def test_employee_pf_inside_a_table_gives_no_outside_warning():
    table = [*YEAR_TABLE, ["Employee PF", "72,000"]]
    assert parse(as_text(table), table) == ({**JOB, "employee_pf": 72000}, [])


@pytest.mark.parametrize("line", ["Per month deductions will apply as per law.", "p.m. shift allowance is extra."])
@pytest.mark.parametrize("ctc_line", ["Total CTC: Rs. 12,00,000", "Total CTC\n12,00,000", "Total CTC    12,00,000"])
def test_line_after_the_ctc_line_is_not_its_period(line, ctc_line):
    text = f"{as_lines(YEAR)}\n{ctc_line}\n{line}"
    for tables in ([], [[*YEAR, ["Total CTC", "12,00,000"]]]):
        assert parse(text, *tables)[0] == {**JOB, "period_unclear": True}


@pytest.mark.parametrize("sentence", [
    "Your annual CTC will be Rs. 12,00,000.", "Your CTC will be Rs. 12,00,000\nper annum.",
    "Your CTC will be Rs. 12,00,000 per\nannum.", "Your total annual compensation (CTC) will be Rs. 12,00,000.",
])
def test_ctc_sentence_gives_the_period_even_when_it_wraps(sentence):
    assert parse(sentence, [["Component", "Amount"], *YEAR, ["CTC", "12,00,000"]]) == (JOB, [])


@pytest.mark.parametrize("label", ["Total CTC p.a.", "Total Cost to Company per annum", "Annual CTC"])
def test_period_in_the_ctc_label(label):
    for rows in (YEAR, MONTH):
        assert parse("", [["Component", "Amount"], *rows, [label, "12,00,000"]]) == (JOB, [])
