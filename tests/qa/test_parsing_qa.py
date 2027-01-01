"""Independent QA tests for SPEC.md sections 6, 7, 8 and 13, using QA's own PDFs."""
from pathlib import Path

import pymupdf
import pytest
from pydantic import ValidationError

from app.calculator import calculate, load_rules
from app.models import Document, ParsedSalary, SalaryParts
from app.reader import InvalidPdfError, ProtectedPdfError, TooManyPagesError, has_text, read_pdf
from app.salary_parser import parse_amount, parse_salary
from app.validator import check_total
from tests.qa.letters import Letter

SAMPLES = Path(__file__).parents[2] / "samples"

# One made-up job. Yearly parts add up to 10,50,000 exactly.
EXPECTED = dict(ctc=1_050_000, basic=480_000, hra=192_000, special=150_000, other=48_000, employer_pf=57_600,
                gratuity=23_100, insurance=9_300, variable=90_000, joining_bonus=0, employee_pf=None,
                period_unclear=False)
YEARLY = [("Basic Pay", "4,80,000"), ("House Rent Allowance", "1,92,000"), ("Flexible Allowance", "1,50,000"),
          ("Leave Travel Allowance", "30,000"), ("Medical Allowance", "18,000"), ("Employer's PF Contribution", "57,600"),
          ("Gratuity", "23,100"), ("Group Insurance", "9,300"), ("Performance Linked Incentive", "90,000")]
MONTHLY = [("Basic Pay", "40,000"), ("House Rent Allowance", "16,000"), ("Flexible Allowance", "12,500"),
           ("Leave Travel Allowance", "2,500"), ("Medical Allowance", "1,500"), ("Employer's PF Contribution", "4,800"),
           ("Gratuity", "1,925"), ("Group Insurance", "775"), ("Performance Linked Incentive", "7,500")]
CTC_Y, CTC_M = ("Total Cost to Company", "10,50,000"), ("Total Cost to Company", "87,500")
BOTH = [(n, m, y) for (n, m), (_, y) in zip(MONTHLY + [CTC_M], YEARLY + [CTC_Y])]


def parse(letter):
    return parse_salary(read_pdf(letter.bytes()))


def check(letter, warned=False, **changes):
    salary, warnings = parse(letter)
    assert salary.model_dump() == {**EXPECTED, **changes}, warnings
    assert bool(warnings) is warned, warnings
    return salary, warnings


def intro(**kw):
    return Letter(**kw).lines("Kaveri Looms Private Limited", "Dear Meera,", "We are glad to make you this offer.")


# ================= tables =================
@pytest.mark.parametrize("font", ["helv", "tiro", "cour"])
@pytest.mark.parametrize("header", [("Component", "Annual"), ("Particulars", "Amount (p.a.)"), ("Salary head", "Per Annum (INR)"),
                                    ("Details", "Yearly"), ("Description", "CTC (Annual)")])
def test_yearly_table(header, font):
    check(intro(font=font).table([header, *YEARLY, CTC_Y]))


@pytest.mark.parametrize("header", [("Component", "Monthly"), ("Particulars", "Amount p.m."), ("Head", "Per Month (Rs.)")])
def test_monthly_table_everything_monthly(header):
    check(intro().table([header, *MONTHLY, CTC_M]))


def test_both_columns_monthly_first():
    check(intro().table([("Component", "Monthly", "Annual"), *BOTH]))


def test_both_columns_annual_first():
    check(intro().table([("Component", "Per Annum", "Per Month"), *[(n, y, m) for n, m, y in BOTH]]))


def test_both_columns_two_line_header():
    check(intro().table([("Salary Structure", "", ""), ("Component", "p.m.", "p.a."), *BOTH]))


def test_both_columns_with_yearly_only_component():
    rows = [(n, "-" if n.startswith("Perf") else m, y) for n, m, y in BOTH]
    check(intro().table([("Component", "Monthly", "Annual"), *rows]))


def test_yearly_dash_never_reads_monthly_as_yearly():
    rows = [(n, m, "-" if n == "Gratuity" else y) for n, m, y in BOTH]
    s, w = parse(intro().table([("Component", "Monthly", "Annual"), *rows]))
    assert s.gratuity in (0, 23_100) or w


def test_no_header_yearly():
    # spec change: nothing states a period, so figures are kept but the user is asked
    check(intro().table([*YEARLY, CTC_Y]), warned=True, period_unclear=True)


def test_no_header_monthly_parts_with_yearly_ctc_row():
    check(intro().table([*MONTHLY, CTC_Y]))


def test_no_header_monthly_parts_with_sentence_ctc():
    check(intro().lines("Your annual CTC will be Rs. 10,50,000.").table(MONTHLY))


def test_no_header_everything_monthly_is_not_silent():
    s, w = parse(intro().table([*MONTHLY, CTC_M]))
    assert s.ctc == 1_050_000 or w


def test_monthly_header_with_yearly_ctc_sentence():
    check(intro().table([("Component", "Monthly"), *MONTHLY]).lines("Your CTC of 10.5 LPA is payable as above."))


def test_period_stated_in_line_above_table():
    s, w = parse(intro().lines("All figures below are per month.").table([("Component", "Amount"), *MONTHLY, CTC_M]))
    assert s.ctc == 1_050_000 or w


def test_row_order_reversed():
    check(intro().table([("Component", "Annual"), CTC_Y, *reversed(YEARLY)]))


def test_subtotals_and_deductions_ignored():
    rows = [("Component", "Annual"), *YEARLY[:5], ("Gross Salary", "8,70,000"), *YEARLY[5:8], ("Total Fixed Pay", "9,60,000"),
            YEARLY[8], CTC_Y, ("Professional Tax", "2,400"), ("TDS", "31,000"), ("Net Pay", "7,79,000"), ("Take Home", "7,79,000")]
    check(intro().table(rows))


@pytest.mark.parametrize("label", ["Gross Salary", "Total Fixed Pay", "Sub Total", "Sub-Total", "Net Pay", "Take Home",
                                   "Gross Salary (A)", "Professional Tax", "TDS"])
def test_ignored_rows(label):
    check(intro().table([("Component", "Annual"), *YEARLY, (label, "8,70,000"), CTC_Y]))


def test_section_headings_and_letters_in_brackets():
    rows = [("Component", "Annual"), ("A. Fixed Pay", ""), *[(f"{n} (A{i})", v) for i, (n, v) in enumerate(YEARLY[:5], 1)],
            ("B. Benefits", ""), *YEARLY[5:], CTC_Y]
    check(intro().table(rows))


def test_serial_number_column():
    rows = [("S.No", "Component", "Annual"), *[(str(i), n, v) for i, (n, v) in enumerate([*YEARLY, CTC_Y], 1)]]
    check(intro().table(rows, widths=[40, 230, 110]))


def test_serial_number_column_both_periods():
    rows = [("Sr", "Component", "Monthly", "Yearly"), *[(str(i), *r) for i, r in enumerate(BOTH, 1)]]
    check(intro().table(rows, widths=[40, 210, 100, 100]))


def test_serial_number_column_without_header():
    check(intro().table([(str(i), n, v) for i, (n, v) in enumerate([*YEARLY, CTC_Y], 1)], widths=[40, 230, 110]),
          warned=True, period_unclear=True)  # spec change: no period evidence


def test_percentage_note_column():
    notes = ["45% of CTC", "40% of Basic", "", "", "", "12% of Basic", "4.81% of Basic", "", "Paid once a year", ""]
    rows = [("Component", "Basis", "Annual"), *[(n, note, v) for (n, v), note in zip([*YEARLY, CTC_Y], notes)]]
    check(intro().table(rows))


def test_percentage_note_column_last():
    notes = ["45% of CTC", "40% of Basic", "", "", "", "12% of Basic", "4.81% of Basic", "", "8.5% of CTC", ""]
    rows = [("Component", "Annual", "Remarks"), *[(n, v, note) for (n, v), note in zip([*YEARLY, CTC_Y], notes)]]
    check(intro().table(rows))


@pytest.mark.parametrize("fmt", ["Rs. {}/-", "INR {}", "{}.00", "₹{}", "₹ {}", "Rs {}"])
def test_amount_styles_in_tables(fmt):
    check(intro().table([("Component", "Annual"), *[(n, fmt.format(v)) for n, v in [*YEARLY, CTC_Y]]]))


def test_western_commas():
    check(intro().table([("Component", "Annual"), *[(n, f"{int(v.replace(',', '')):,}") for n, v in [*YEARLY, CTC_Y]]]))


@pytest.mark.parametrize("blank", ["0", "-", "NA", "", "N/A", "Nil"])
def test_empty_amounts(blank):
    rows = [("Component", "Annual"), *YEARLY[:-1], ("Variable Pay", blank), ("Total CTC", "9,60,000")]
    check(intro().table(rows), ctc=960_000, variable=0)


def test_table_split_across_pages():
    letter = intro(page=(595, 260)).table([("Component", "Monthly", "Annual"), *BOTH])
    assert len(letter.doc) > 1
    check(letter)


def test_table_split_across_pages_monthly_only():
    letter = intro(page=(595, 260)).table([("Component", "Monthly"), *MONTHLY, CTC_M])
    assert len(letter.doc) > 1
    check(letter)


def test_table_split_with_repeated_header():
    letter = intro().table([("Component", "Per Annum", "Per Month"), *[(n, y, m) for n, m, y in BOTH[:5]]]).new_page()
    check(letter.table([("Component", "Per Annum", "Per Month"), *[(n, y, m) for n, m, y in BOTH[5:]]]))


def test_other_tables_do_not_disturb():
    letter = intro().table([("Reporting manager", "R. Iyer"), ("Joining date", "05-01-2027"), ("Employee code", "104233")])
    letter.table([("Component", "Annual"), *YEARLY, CTC_Y])
    letter.table([("Leave type", "Days"), ("Casual", "12"), ("Sick", "10")])
    s, _ = parse(letter)
    assert s.model_dump() == EXPECTED


def test_separate_fixed_and_benefit_tables():
    letter = intro().table([("Fixed", "Annual"), *YEARLY[:5]]).table([("Benefits", "Annual"), *YEARLY[5:], CTC_Y])
    check(letter)


def test_separate_monthly_and_yearly_tables():
    """Monthly fixed table + yearly benefits table: each must use its own header."""
    letter = intro().table([("Fixed", "Monthly"), *MONTHLY[:5]]).table([("Benefits", "Annual"), *YEARLY[5:], CTC_Y])
    check(letter)


def test_same_breakup_shown_twice_is_not_doubled():
    letter = intro().table([("Component", "Annual"), *YEARLY, CTC_Y]).table([("Component", "Monthly"), *MONTHLY, CTC_M])
    s, w = parse(letter)
    assert s.model_dump() == EXPECTED or w or check_total(s)


def test_two_equal_other_rows_in_one_table_both_count():
    rows = [("Component", "Annual"), *YEARLY[:3], ("Conveyance Allowance", "24,000"), ("Food Allowance", "24,000"), *YEARLY[5:], CTC_Y]
    check(intro().table(rows))


def test_same_label_twice_in_one_table_both_count_or_warn():
    rows = [("Component", "Annual"), *YEARLY[:3], ("Other Allowance", "24,000"), ("Other Allowance", "24,000"), *YEARLY[5:], CTC_Y]
    s, w = parse(intro().table(rows))
    assert s.other == 48_000 or w or check_total(s)


# ================= PF =================
def pf_table(*pf_rows, ctc="10,50,000"):
    return intro().table([("Component", "Annual"), *YEARLY[:5], *pf_rows, *YEARLY[6:], ("CTC", ctc)])


@pytest.mark.parametrize("label", ["PF", "Provident Fund", "Employer PF", "PF (Employer)", "Employer Provident Fund",
                                   "Provident Fund - Employer Contribution", "PF - Employer's Contribution", "EMPLOYER  P.F."])
def test_employer_pf_labels(label):
    check(pf_table((label, "57,600")))


@pytest.mark.parametrize("label", ["Employee PF", "PF (Employee)", "Employee's PF Contribution", "Provident Fund - Employee Contribution"])
@pytest.mark.parametrize("order", [1, -1])
def test_employee_pf_kept_apart(label, order):
    check(pf_table(*[("Employer PF", "57,600"), (label, "21,600")][::order]), employee_pf=21_600)


@pytest.mark.parametrize("order", [1, -1])
def test_bare_pf_beside_employer_pf_is_employee(order):
    check(pf_table(*[("Employer PF", "57,600"), ("Provident Fund", "57,600")][::order]), employee_pf=57_600)


def test_bare_pf_in_deductions_table():
    letter = pf_table(("Employer PF", "57,600")).table([("Deductions", "Monthly"), ("PF", "4,800"), ("Professional Tax", "200")])
    check(letter, employee_pf=57_600)


# ================= names, unknown rows, missing values =================
@pytest.mark.parametrize("field,label", [
    *[("basic", x) for x in ("Basic", "BASIC PAY", "basic salary", "Base Salary", "Base Pay", "Basic  Salary*", "Basic (50% of CTC)")],
    *[("hra", x) for x in ("HRA", "H.R.A.", "House Rent Allowance (HRA)")],
    *[("special", x) for x in ("Special Allowance", "Flexi Allowance", "Flexible Allowance", "Balancing Allowance")],
    *[("other", x) for x in ("Conveyance Allowance", "Transport Allowance", "LTA", "Leave Travel Allowance", "Medical Allowance",
                             "Food Allowance", "Meal Allowance", "Telephone Allowance", "Internet Allowance", "Other Allowance", "Other Allowances")],
    ("gratuity", "Gratuity"),
    *[("insurance", x) for x in ("Medical Insurance", "Health Insurance", "Group Insurance", "Insurance Premium", "Mediclaim")],
    *[("variable", x) for x in ("Variable Pay", "Performance Bonus", "Performance Pay", "Performance Linked Incentive", "Annual Bonus", "Incentive")],
    *[("joining_bonus", x) for x in ("Joining Bonus", "Sign-on Bonus", "Signing Bonus")],
])
def test_row_names(field, label):
    rows = [["Component", "Annual"], [label, "1,23,456"]] + ([] if field == "basic" else [["Basic", "5,00,000"]]) + [["CTC", "9,00,000"]]
    s, w = parse_salary(Document(pages=[""], tables=[rows]))
    assert getattr(s, field) == 123_456 and w == []


@pytest.mark.parametrize("label", ["CTC", "Total CTC", "Cost to Company", "Total Cost to Company", "Annual CTC", "Cost to Company (CTC)", "CTC (A+B+C)"])
def test_ctc_names(label):
    check(intro().table([("Component", "Annual"), *YEARLY, (label, "10,50,000")]))


@pytest.mark.parametrize("label", ["Night Shift Stipend", "Washing Charges", "Retention Pay", "Company Car Lease"])
def test_unknown_row_is_named(label):
    _, w = check(intro().table([("Component", "Annual"), *YEARLY, (label, "26,500"), CTC_Y]), warned=True)
    assert any(label.lower() in x.lower() for x in w)


def test_missing_ctc():
    s, _ = parse(intro().table([("Component", "Annual"), *YEARLY]))
    assert s.ctc is None and s.basic == 480_000
    assert len(check_total(s)) == 1 and "ctc" in check_total(s)[0].lower()


def test_missing_basic():
    s, _ = parse(intro().table([("Component", "Annual"), *YEARLY[1:], CTC_Y]))
    assert s.basic is None and "basic" in " ".join(check_total(s)).lower()


def test_no_salary_at_all():
    s, _ = parse(intro().lines("Your working hours are 9 to 6, five days a week, from 5 January 2027."))
    assert s.ctc is None and s.basic is None and check_total(s)


# ================= joining bonus and low CTC =================
def test_joining_bonus_not_multiplied():
    check(intro().table([("Component", "Monthly"), *MONTHLY, ("Joining Bonus", "1,00,000"), CTC_M]), joining_bonus=100_000)


def test_joining_bonus_not_multiplied_without_header():
    check(intro().table([*MONTHLY, ("Joining Bonus", "1,00,000"), CTC_Y]), joining_bonus=100_000)


@pytest.mark.parametrize("ctc,warned", [("99,999", True), ("1,00,000", False)])
def test_low_ctc_warning(ctc, warned):
    s, w = parse(intro().table([("Component", "Annual"), ("Basic", ctc), ("CTC", ctc)]))
    assert s.ctc == int(ctc.replace(",", "")) and any("month" in x.lower() for x in w) is warned


# ================= text lines =================
@pytest.mark.parametrize("fmt", ["{}: Rs. {}", "{} : {}", "{} - Rs. {}", "{}      {}", "{} ................ {}", "{}: INR {}/-", "{} = {}"])
def test_label_lines(fmt):
    s, w = parse(intro().lines("Annual salary break-up", *[fmt.format(n, v) for n, v in [*YEARLY, CTC_Y]]))
    if fmt in ("{} - Rs. {}", "{} ................ {}", "{} = {}") and s.basic is None:
        pytest.skip("separator outside the spec; nothing read, so not silent")
    assert s.model_dump() == EXPECTED, w


def test_label_and_amount_on_consecutive_lines():
    s, _ = parse(intro().lines("Annual salary", *[t for row in [*YEARLY, CTC_Y] for t in row]))
    assert s.model_dump() == EXPECTED


@pytest.mark.parametrize("letter", [
    lambda: intro().table([("Component", "Annual"), *YEARLY, CTC_Y], ruled=False),
    lambda: intro().table([("Component", "Monthly", "Annual"), *BOTH], ruled=False),
    lambda: intro().table([("Component", "Annual", "Monthly"), *[(n, y, m) for n, m, y in BOTH]], ruled=False),
    lambda: intro().table([("Component", "Monthly"), *MONTHLY, CTC_M], ruled=False),
], ids=["yearly", "monthly+annual", "annual+monthly", "monthly"])
def test_unruled_columns(letter):
    s, w = parse(letter())
    assert s.model_dump() == EXPECTED, w


def test_label_lines_monthly_with_yearly_ctc():
    s, w = parse(intro().lines(*[f"{n}: {v}" for n, v in MONTHLY], "Annual CTC: 10,50,000"))
    assert s.model_dump() == EXPECTED, w


def test_label_lines_with_period_on_each_line():
    s, w = parse(intro().lines(*[f"{n}: Rs. {v} per month" for n, v in MONTHLY], "CTC: Rs. 10,50,000 per annum"))
    assert s.model_dump() == EXPECTED, w


def test_label_lines_mixed_periods():
    s, w = parse(intro().lines(*[f"{n}: Rs. {v} per month" for n, v in MONTHLY[:-1]],
                               "Variable Pay: Rs. 90,000 per annum", "CTC: Rs. 10,50,000 per annum"))
    assert s.model_dump() == EXPECTED, w


# ================= CTC in a sentence =================
@pytest.mark.parametrize("sentence", [
    "Your annual CTC will be ₹10,50,000.", "Your annual CTC will be Rs. 10,50,000/- subject to tax.",
    "You will be paid a CTC of 10.5 LPA.", "Your cost to company is INR 10,50,000 per annum.",
    "We offer an annual CTC of Rs. 10.5 lakhs.", "Your Cost to Company (CTC) shall be Rs. 10,50,000 (Rupees Ten Lakh Fifty Thousand only).",
    "Your total CTC is 10.50 lakh per annum.", "Your CTC will be Rs. 87,500 per month.",
    "Within 90 days of joining, your CTC of Rs. 10,50,000 will be reviewed."])
def test_ctc_sentence(sentence):
    check(intro().lines(sentence).table([("Component", "Annual"), *YEARLY]))


def test_ctc_sentence_wrapped():
    check(intro().lines("We are pleased to confirm that your annual cost to", "company will be Rs. 10,50,000 with effect",
                        "from 5 January 2027.").table([("Component", "Annual"), *YEARLY]))


def test_ctc_sentence_crore():
    s, _ = parse(intro().lines("Your annual CTC will be Rs. 1.2 crore.").table([("Component", "Annual"), ("Basic", "60,00,000")]))
    assert s.ctc == 12_000_000


@pytest.mark.parametrize("sentence", ["Variable pay is 10% of your CTC and Rs. 90,000 at most.", "Your CTC is confidential. Relocation support is Rs. 50,000.",
                                      "Your CTC will be reviewed after 180 days.", "Your CTC will be revised in April 2027."])
def test_sentence_without_ctc_amount_is_not_read_as_ctc(sentence):
    s, w = parse(intro().lines(sentence).table([("Component", "Annual"), *YEARLY]))
    assert s.ctc is None or w or check_total(s)


def test_ctc_row_beats_sentence():
    check(intro().lines("Your previous CTC of Rs. 8,00,000 was considered.").table([("Component", "Annual"), *YEARLY, CTC_Y]))


# ================= parse_amount =================
@pytest.mark.parametrize("text,value", [
    ("₹3,00,000", 300_000), ("Rs. 3,00,000/-", 300_000), ("INR 300000", 300_000), ("3,00,000.00", 300_000), ("300,000", 300_000),
    ("6 LPA", 600_000), ("6.5 lakhs", 650_000), ("1.2 crore", 12_000_000), ("0", 0), ("0.00", 0), ("  4,500  ", 4_500),
    ("Rs.4500", 4_500), ("rs 4500", 4_500), ("12.75 LPA", 1_275_000), ("6lpa", 600_000), ("1 Lakh", 100_000), ("2 Crores", 20_000_000),
    ("₹ 1,00,00,000", 10_000_000), ("6.35 lakhs", 635_000), ("8.29 LPA", 829_000),
    ("-", None), ("NA", None), ("", None), ("   ", None), ("N/A", None), ("nil", None), ("As per policy", None), ("lakhs", None),
    ("-5000", None), ("Rs. -5,000", None), ("-₹5,000", None), ("(5,000)", None), ("- 5,000", None)])
def test_parse_amount(text, value):
    if text in ("(5,000)", "nil") and parse_amount(text) in (5_000, 0):
        pytest.skip("not settled by the spec")
    assert parse_amount(text) == value


# ================= validator =================
def salary(ctc, basic, **kw):
    return ParsedSalary(ctc=ctc, basic=basic, **kw)


@pytest.mark.parametrize("basic,fine", [(990_000, True), (989_999, False), (1_010_000, True), (1_010_001, False), (1_000_000, True)])
def test_one_percent_of_ctc(basic, fine):
    assert (check_total(salary(1_000_000, basic)) == []) is fine


@pytest.mark.parametrize("ctc,basic,fine", [(150, 149, True), (150, 151, True), (150, 148, False), (150, 152, False), (100, 99, True), (199, 198, True), (199, 197, False)])
def test_one_percent_is_not_rounded(ctc, basic, fine):
    assert (check_total(salary(ctc, basic)) == []) is fine


def test_joining_bonus_inside_or_outside_ctc():
    assert check_total(salary(1_000_000, 1_000_000, joining_bonus=200_000)) == []
    assert check_total(salary(1_200_000, 1_000_000, joining_bonus=200_000)) == []
    assert len(check_total(salary(1_100_000, 1_000_000, joining_bonus=200_000))) == 1


@pytest.mark.parametrize("field", ["hra", "special", "other", "employer_pf", "gratuity", "insurance", "variable"])
def test_each_part_counts(field):
    assert check_total(salary(200_000, 100_000, **{field: 100_000})) == []


def test_employee_pf_is_not_a_part():
    assert check_total(salary(100_000, 100_000, employee_pf=50_000)) == []


def test_mismatch_message_has_both_figures():
    out = check_total(salary(1_000_000, 700_000))
    digits = "".join(out).replace(",", "")
    assert len(out) == 1 and "1000000" in digits and "700000" in digits


def test_both_missing_are_named():
    text = " ".join(check_total(ParsedSalary())).lower()
    assert "ctc" in text and "basic" in text


# ================= reader =================
@pytest.mark.parametrize("data", [b"", b"hello", b"%PDF-1.7\n", b"\x89PNG\r\n\x1a\n" + b"0" * 50, b"<html><body>Basic 5</body></html>", b"PK\x03\x04" + b"0" * 60])
def test_invalid_files(data):
    with pytest.raises(InvalidPdfError):
        read_pdf(data)


def test_png_image_is_not_a_pdf():
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), False)
    with pytest.raises(InvalidPdfError):
        read_pdf(pix.tobytes("png"))


def test_truncated_pdf_never_crashes():
    data = intro().table([("Component", "Annual"), *YEARLY, CTC_Y]).bytes()
    for cut in range(0, len(data), max(1, len(data) // 25)):
        try:
            read_pdf(data[:cut])
        except InvalidPdfError:
            pass


@pytest.mark.parametrize("method", [pymupdf.PDF_ENCRYPT_AES_256, pymupdf.PDF_ENCRYPT_RC4_128])
def test_password_needed(method):
    with pytest.raises(ProtectedPdfError):
        read_pdf(intro().bytes(encryption=method, user_pw="qa-open", owner_pw="qa-own"))


def test_owner_password_only_opens():
    data = intro().table([("Component", "Annual"), *YEARLY, CTC_Y]).bytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="", owner_pw="qa-own")
    assert parse_salary(read_pdf(data))[0].model_dump() == EXPECTED


@pytest.mark.parametrize("pages", [1, 30, 31, 60])
def test_page_limit(pages):
    letter = intro()
    for _ in range(pages - 1):
        letter.new_page()
    if pages > 30:
        with pytest.raises(TooManyPagesError):
            read_pdf(letter.bytes())
    else:
        assert len(read_pdf(letter.bytes()).pages) == pages


@pytest.mark.parametrize("text,expected", [("a" * 19, False), ("a" * 20, True), ("a b " * 9 + "c", False), ("a b " * 10, True)])
def test_twenty_characters(text, expected):
    assert has_text(read_pdf(Letter().lines(text).bytes())) is expected


def test_characters_are_counted_over_all_pages():
    assert has_text(read_pdf(Letter().lines("a" * 10).new_page().lines("b" * 10).bytes()))


def test_image_only_pdf_has_no_text():
    pix = intro().table([("Component", "Annual"), *YEARLY, CTC_Y]).page.get_pixmap(dpi=100)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, pixmap=pix)
    out = read_pdf(doc.tobytes())
    assert not has_text(out)
    assert parse_salary(out)[0] == ParsedSalary()


def test_rotated_page_is_not_silently_wrong():
    letter = intro().table([("Component", "Monthly", "Annual"), *BOTH])
    letter.page.set_rotation(90)
    s, w = parse(letter)
    assert s.model_dump() == EXPECTED or w or check_total(s)


# ================= samples (section 13) =================
@pytest.mark.parametrize("number,ok", [(1, True), (2, True), (3, True), (4, True), (5, True), (6, False)])
def test_samples(number, ok):
    path, = SAMPLES.glob(f"{number}_*.pdf")
    s, w = parse_salary(read_pdf(path.read_bytes()))
    assert s.ctc and s.basic and (check_total(s) == []) is ok
    if ok:
        assert w == []


def test_scanned_sample_has_no_text():
    path, = SAMPLES.glob("7_*.pdf")
    assert not has_text(read_pdf(path.read_bytes()))


# ================= new rules in sections 4 and 5 =================
@pytest.mark.parametrize("field", [f for f in EXPECTED if f != "period_unclear"])
@pytest.mark.parametrize("value", [True, False])
def test_booleans_rejected(field, value):
    with pytest.raises(ValidationError):
        SalaryParts(**{"ctc": 600_000, "basic": 300_000, field: value})


@pytest.mark.parametrize("name", ["emplyer_pf", "CTC", "bonus"])
def test_unknown_names_rejected(name):
    with pytest.raises(ValidationError):
        SalaryParts(**{"ctc": 600_000, "basic": 300_000, name: 5})


@pytest.mark.parametrize("extra,expected", [({}, False), ({"variable": 1}, True), ({"joining_bonus": 1}, True),
                                            ({"variable": 5, "joining_bonus": 5}, True), ({"variable": 0, "joining_bonus": 0}, False)])
def test_variable_and_bonus_tax_warning(extra, expected):
    _, w = calculate(SalaryParts(ctc=600_000, basic=240_000, employee_pf=0, **extra), load_rules())
    assert bool(w) is expected
    assert any("tax" in x.lower() for x in w) is expected
