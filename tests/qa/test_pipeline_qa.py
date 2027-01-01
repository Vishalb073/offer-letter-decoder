"""Round 3 QA: SPEC.md sections 3 and 10, and complete letters. Every figure and flag was worked out by hand from the spec."""
import itertools

import pymupdf
import pytest

from app.decide import Action, decide
from app.models import ClauseHit, ParsedDetails, ParsedSalary
from app.pipeline import ScannedPdfError, decode, parse_details
from app.reader import InvalidPdfError, ProtectedPdfError, TooManyPagesError
from tests.qa.letters import Letter

GOOD = ParsedSalary(ctc=600_000, basic=600_000)


def details(salary=GOOD, clauses=(), has_text=True, **kw):
    hits = [ClauseHit(type=t, quote="q", page=1, days=None, months=None, amount=None) for t in clauses]
    return ParsedDetails(**{**dict(has_text=has_text, company=None, role=None, salary=salary, clauses=hits, warnings=[]), **kw})


# ================= decide =================
def test_no_text_asks_for_a_text_pdf_and_nothing_else():
    assert decide(details(has_text=False)) == [Action.ASK_FOR_TEXT_PDF]
    busy = ParsedSalary(ctc=600_000, basic=500_000, variable=100_000)
    assert decide(details(busy, ["notice", "bond", "relocation"], has_text=False)) == [Action.ASK_FOR_TEXT_PDF]


@pytest.mark.parametrize("ok,variable,notice,bond,move", list(itertools.product([True, False], repeat=5)))
def test_every_combination(ok, variable, notice, bond, move):
    parts = dict(ctc=600_000, basic=500_000 if ok else 300_000, variable=100_000) if variable else dict(ctc=600_000, basic=600_000 if ok else 300_000)
    clauses = [name for name, on in (("notice", notice), ("bond", bond), ("relocation", move)) if on]
    want = {Action.CALCULATE_SALARY if ok else Action.ASK_USER_TO_CHECK}
    want |= {a for a, on in ((Action.CHECK_VARIABLE, variable), (Action.CHECK_NOTICE, notice), (Action.CHECK_BOND, bond), (Action.CHECK_RELOCATION, move)) if on}
    actions = decide(details(ParsedSalary(**parts), clauses))
    assert set(actions) == want and len(actions) == len(want)


@pytest.mark.parametrize("salary", [
    ParsedSalary(), ParsedSalary(ctc=600_000), ParsedSalary(basic=600_000), ParsedSalary(ctc=600_000, basic=600_000, period_unclear=True),
    ParsedSalary(ctc=600_000, basic=593_999), ParsedSalary(ctc=0, basic=0)])
def test_ask_user_to_check(salary):
    assert decide(details(salary)) == [Action.ASK_USER_TO_CHECK]


def test_one_percent_edge_and_joining_bonus_calculate():
    for salary in (ParsedSalary(ctc=600_000, basic=594_000), ParsedSalary(ctc=600_000, basic=500_000, joining_bonus=100_000)):
        assert decide(details(salary)) == [Action.CALCULATE_SALARY]


def test_variable_without_ctc_is_not_checked():
    assert Action.CHECK_VARIABLE not in decide(details(ParsedSalary(basic=500_000, variable=50_000)))


def test_repeated_clauses_give_one_action():
    assert decide(details(clauses=["notice"] * 3)).count(Action.CHECK_NOTICE) == 1


def test_action_is_a_str_enum():
    assert all(isinstance(a, str) for a in Action)
    assert {a.name for a in Action} == {"ASK_FOR_TEXT_PDF", "CALCULATE_SALARY", "ASK_USER_TO_CHECK", "CHECK_VARIABLE", "CHECK_NOTICE", "CHECK_BOND", "CHECK_RELOCATION"}


# ================= complete letters =================
def run(letter):
    result = decode(letter.bytes())
    assert any("read" in w.lower() and "letter" in w.lower() for w in result.warnings), "the read-it-yourself warning is missing"
    by_type = {f.type: f for f in result.flags}
    assert len(by_type) == len(result.flags), "more than one flag of a type"
    return result, by_type


def salary(result):
    return {k: v for k, v in result.salary.model_dump().items() if v}


def warned(result, *words):
    return any(all(word in w.lower() for word in words) for w in result.warnings)


def fresher_letter():
    return Letter(font="helv").lines(
        "Nilgiri Byte Works Pvt Ltd", "22, Residency Road, Bengaluru 560025", "Date: 28 December 2026", "",
        "Dear Arjun Rao,", "We are pleased to offer you the position of Associate Engineer from 11 January 2027.",
        "Your annual CTC will be Rs. 6,00,000. The break-up is given in the table.").table([
            ("Component", "Annual (Rs.)"), ("Basic Salary", "2,40,000"), ("House Rent Allowance", "1,20,000"), ("Special Allowance", "1,50,000"),
            ("Employer PF Contribution", "28,800"), ("Gratuity", "11,200"), ("Performance Bonus", "50,000"), ("Total CTC", "6,00,000")]).lines(
        "Your salary will be transferred to your bank account on the last working day of every month.",
        "You will be on probation for 6 months.",
        "Your notice period will be 60 days.").new_page().lines(
        "In case you leave the company before finishing 18 months, you will have to pay back",
        "Rs. 1,00,000 towards the cost of your training.",
        "Based on business needs, you may be transferred to any location where we have an office.",
        "The company will reimburse your travel expenses for joining.", "", "For Nilgiri Byte Works Pvt Ltd", "Head of HR")


def test_letter_fresher():
    # gross 5,10,000/12 = 42,500; PF min(2,400, 2,400); PT 200; taxable 4,35,000 -> no tax
    r, f = run(fresher_letter())
    assert (r.status, r.company, r.role) == ("ok", "Nilgiri Byte Works Pvt Ltd", "Associate Engineer")
    assert salary(r) == dict(ctc=600_000, basic=240_000, hra=120_000, special=150_000, employer_pf=28_800, gratuity=11_200, variable=50_000)
    assert r.in_hand.model_dump() == dict(ctc_monthly=50_000, monthly_gross=42_500, employee_pf=2_400, professional_tax=200, income_tax=0, monthly_in_hand=39_900)
    assert {t: (x.severity, x.page) for t, x in f.items()} == {"variable": ("info", None), "notice": ("info", 1), "bond": ("high", 2), "relocation": ("warning", 2)}
    assert f["bond"].quote.rstrip(".") == ("In case you leave the company before finishing 18 months, you will have to pay back Rs. 1,00,000 "
                                           "towards the cost of your training")
    assert f["notice"].quote.rstrip(".") == "Your notice period will be 60 days"


def test_letter_senior():
    # gross 22,56,000/12 = 1,88,000; taxable 21,81,000 -> 2,00,000 + 25% of 1,81,000 = 2,45,250; +4% = 2,55,060; /12 = 21,255
    rows = [("Salary Component", "Per Month", "Per Annum"), ("Basic", "1,00,000", "12,00,000"), ("HRA", "50,000", "6,00,000"), ("Flexible Allowance", "33,000", "3,96,000"),
            ("LTA", "5,000", "60,000"), ("Gross Salary", "1,88,000", "22,56,000"), ("Provident Fund - Employer Contribution", "12,000", "1,44,000"),
            ("Variable Pay", "-", "6,00,000"), ("Cost to Company", "", "30,00,000")]
    r, f = run(Letter(font="tiro").lines("OFFER OF EMPLOYMENT", "Oakfield Foods Limited", "Dear Ms. Nair,", "We are glad to offer you the role of Finance Manager.").table(rows).lines(
        "There is no service bond with this offer.", "Either party may end this employment by giving three (3) months' written notice.",
        "We will give you relocation assistance of Rs. 75,000 against bills."))
    assert (r.status, r.company, r.role) == ("ok", "Oakfield Foods Limited", "Finance Manager")
    assert salary(r) == dict(ctc=3_000_000, basic=1_200_000, hra=600_000, special=396_000, other=60_000, employer_pf=144_000, variable=600_000)
    assert r.in_hand.model_dump() == dict(ctc_monthly=250_000, monthly_gross=188_000, employee_pf=12_000, professional_tax=200, income_tax=21_255, monthly_in_hand=154_545)
    assert {t: x.severity for t, x in f.items()} == {"variable": "warning", "notice": "warning"}  # exactly 20% is not above 20%


def test_letter_label_lines_with_joining_bonus():
    # gross 10,12,800/12 = 84,400; PF min(4,800, 1,800); PT 200; taxable 9,37,800 -> no tax
    r, f = run(Letter(font="cour", size=9).lines(
        "Sarayu Tools Ltd", "Dear Imran,", "Designation: Test Lead", "", "Annual salary break-up",
        "Basic Pay: Rs. 4,80,000", "HRA: Rs. 2,40,000", "Special Allowance: Rs. 2,68,800", "Medical Allowance: Rs. 24,000", "Employer PF: Rs. 21,600",
        "Gratuity: Rs. 23,100", "Group Insurance: Rs. 22,500", "Variable Pay: Rs. 1,20,000", "Joining Bonus: Rs. 1,00,000", "Total CTC: Rs. 12,00,000", "",
        "During probation, your notice period will be 30 days.", "After confirmation, your notice period will be ninety (90) days.",
        "If you leave within 12 months of joining, you must repay the joining bonus in full.", "Relocation expenses will be reimbursed against bills."))
    assert (r.status, r.company, r.role) == ("ok", "Sarayu Tools Ltd", "Test Lead")
    assert salary(r) == dict(ctc=1_200_000, basic=480_000, hra=240_000, special=268_800, other=24_000, employer_pf=21_600, gratuity=23_100,
                             insurance=22_500, variable=120_000, joining_bonus=100_000)
    assert r.in_hand.model_dump() == dict(ctc_monthly=100_000, monthly_gross=84_400, employee_pf=1_800, professional_tax=200, income_tax=0, monthly_in_hand=82_400)
    assert {t: x.severity for t, x in f.items()} == {"variable": "info", "notice": "warning", "bond": "warning"}  # exactly 10%, 90 days, 12 months
    assert f["notice"].quote.rstrip(".") == "After confirmation, your notice period will be ninety (90) days"
    assert warned(r, "ceiling") and warned(r, "tax")


def test_letter_that_does_not_add_up_keeps_its_flags():
    # parts 8,50,000 against a CTC of 9,00,000; variable 22.2%
    r, f = run(Letter().lines("Tern & Wade LLP", "Dear Asha,", "We offer you the position of Counsel.").table([
        ("Component", "Annual"), ("Basic", "3,00,000"), ("HRA", "1,50,000"), ("Special Allowance", "2,00,000"), ("Variable Pay", "2,00,000"), ("CTC", "9,00,000")]).lines(
        "You agree to a minimum service period of two years.", "Your notice period will be 4 months.", "You may be posted at any location in India."))
    assert r.status == "needs_review" and r.in_hand is None
    assert salary(r) == dict(ctc=900_000, basic=300_000, hra=150_000, special=200_000, variable=200_000)
    assert {t: x.severity for t, x in f.items()} == {"variable": "high", "notice": "high", "bond": "high", "relocation": "warning"}
    assert warned(r, "9,00,000", "8,50,000")


def test_letter_monthly_without_pf():
    # gross 40,000; assumed PF 12% of 20,000; PT 200; taxable 4,05,000 -> no tax
    r, f = run(Letter(font="helv").lines("Dear Farah,", "Welcome to the team!", "Your compensation will be a CTC of 4.8 LPA.").table([
        ("Particulars", "Monthly"), ("Basic", "20,000"), ("HRA", "10,000"), ("Special Allowance", "10,000")]).lines("Your notice period will be as per company policy."))
    assert (r.status, r.company, r.role) == ("ok", None, None)
    assert r.in_hand.model_dump() == dict(ctc_monthly=40_000, monthly_gross=40_000, employee_pf=2_400, professional_tax=200, income_tax=0, monthly_in_hand=37_400)
    assert {t: x.severity for t, x in f.items()} == {"notice": "info"} and "HR" in f["notice"].message
    assert warned(r, "assum")


def test_unclear_period_goes_to_review():
    r, f = run(Letter().lines("Dear Farah,").table([("Component", "Amount"), ("Basic", "1,00,000"), ("HRA", "50,000"), ("CTC", "1,50,000")]).lines("Your notice period will be 91 days."))
    assert r.status == "needs_review" and r.in_hand is None and r.salary.period_unclear and f["notice"].severity == "high"


@pytest.mark.parametrize("rows,missing", [([("Basic", "3,00,000"), ("HRA", "1,50,000")], "ctc"), ([("HRA", "1,50,000"), ("CTC", "4,50,000")], "basic")])
def test_missing_figures_go_to_review(rows, missing):
    r, _ = run(Letter().lines("Dear Farah, welcome to the team.").table([("Component", "Annual"), *rows]))
    assert r.status == "needs_review" and r.in_hand is None and warned(r, missing)


def test_letter_without_any_salary():
    r, f = run(Letter().lines("Dear Farah, welcome to the team.", "Your notice period will be 91 days."))
    assert r.status == "needs_review" and r.in_hand is None and set(f) == {"notice"}


# ================= pipeline =================
def test_parse_details_holds_everything():
    d = parse_details(fresher_letter().bytes())
    assert d.has_text and d.company == "Nilgiri Byte Works Pvt Ltd" and d.role == "Associate Engineer" and d.salary.ctc == 600_000
    assert {"notice", "bond", "relocation"} == {c.type for c in d.clauses}


def test_scanned_pdf():
    pixmap = fresher_letter().doc[0].get_pixmap(dpi=80)
    scan = pymupdf.open()
    page = scan.new_page()
    page.insert_image(page.rect, pixmap=pixmap)
    for data in (scan.tobytes(), Letter().bytes()):
        with pytest.raises(ScannedPdfError):
            decode(data)


def test_reader_errors_pass_through():
    long = Letter()
    for _ in range(30):
        long.new_page()
    for data, error in ((b"", InvalidPdfError), (b"hello", InvalidPdfError), (long.bytes(), TooManyPagesError),
                        (fresher_letter().bytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="qa-open", owner_pw="qa-own"), ProtectedPdfError)):
        with pytest.raises(error):
            decode(data)


def test_same_letter_twice_gives_the_same_result():
    data = fresher_letter().bytes()
    assert decode(data) == decode(data)


def test_nothing_from_the_letter_is_printed_or_logged(capfd, caplog):
    caplog.set_level(0)
    decode(fresher_letter().bytes())
    out = "".join(capfd.readouterr()) + caplog.text
    assert "Arjun" not in out and "2,40,000" not in out
