"""Clauses: which sentences are found, their numbers, and how serious they are."""

import time

import pytest

from app.calculator import load_rules
from app.clauses import clause_flags, find_clauses, variable_flag
from app.models import ClauseHit, Document, ParsedSalary

RULES = load_rules()


def find(*pages: str, type: str | None = None) -> list[ClauseHit]:
    hits = find_clauses(Document(pages=list(pages), tables=[]))
    return [hit for hit in hits if type in (None, hit.type)]


def flag(text: str, type: str):
    flags = clause_flags(find(text), type, RULES)
    assert len(flags) <= 1
    return flags[0] if flags else None


@pytest.mark.parametrize("text, days", [
    ("Either side can end this employment by giving sixty days' written notice.", 60),
    ("Notice period - three (3) months", 90),
    ("Notice Period      90 days", 90),
    ("During probation the notice period is 15 days and thereafter it is ninety (90) days.", 90),
    ("A notice period of 45 days applies during probation of 6 months.", 45),
    ("Upon resignation you are required to serve 3 months as notice period.", 90),
    ("Notice of termination shall be 90 days.", 90),
    ("You need to provide one hundred and twenty days notice.", 120),
    ("Within 24 months of joining, a notice period of 60 days applies.", 60),
    ("On resignation, serve the full notice period of 60 days or pay an equivalent of 3 months salary.", 60),
    ("The notice period will be 60 days and the non-compete lasts 12 months.", 60),
    ("The notice period is 60 days, and your performance will be reviewed every 6 months.", 60),
    ("No notice is needed during probation, but 90 days' notice applies after confirmation.", 90),
    ("We may terminate your employment under these terms with 75 days' notice.", 75),
    ("During the probation period of 6 months, the notice period is 30 days.", 30),
    ("The notice period is eight weeks.", 56),
    ("You will be required to serve a notice period as per company policy.", None),
    ("During the notice period you may be placed on garden leave for up to 30 days.", None),
])
def test_notice_days(text, days):
    hits = find(text)
    assert [(hit.type, hit.days) for hit in hits] == [("notice", days)]
    assert hits[0].quote == " ".join(text.split())


@pytest.mark.parametrize("text, days", [
    ("Once 3 months are over, the notice period will be 45 days.", 45),
    ("Notice period during training of 6 months: 15 days", 15),
    ("The probation is 6 months and the notice period is 30 days.", 30),
    ("The notice period for employees who have completed 2 years is 90 days.", 90),
    ("Notice to be given by you on resignation shall be 75 days.", 75),
    ("Notice period on either side, once you are confirmed, is two months.", 60),
    ("The notice period is 30 days and your settlement will take 45 days.", 30),
    ("The notice period is 30 days and the medical cover lasts 6 months.", 30),
    ("The notice period is 30 days and after confirmation your leave balance will be 24 days.", 30),
    ("The notice period must be served in full and your dues will take 45 days.", None),
    ("The notice period in probation is 15 days and on confirmation 2 months.", 60),
    ("Your notice period is 15 days, which increases to 60 days after confirmation.", 60),
    ("In your first year, the notice period is 30 days, and it becomes 60 days in the second year.", 60),
    ("The notice period is 1 month for juniors, 2 months for managers and 3 months for directors.", 90),
    ("During probation, 7 days' notice is enough, but after confirmation you must give 60 days.", 60),
])
def test_only_the_length_of_the_notice_counts(text, days):
    [hit] = find(text, type="notice")
    assert hit.days == days


@pytest.mark.parametrize("text", [
    "You will receive 7 days' notice of any meeting.",
    "The Company may change its leave policy with 30 days' notice.",
    "Leave of more than 3 days requires a notice of 2 weeks.",
    "Please check the notice board every 7 days.",
    "The Company takes notice of 5 years of your experience.",
    "Any notice under this agreement shall be deemed served 3 days after posting.",
    "No notice period applies to this role.",
    "Planned leave needs 2 days notice to your manager.",
    "Our policies may be revised by the Company with 15 days' notice.",
])
def test_other_kinds_of_notice_are_ignored(text):
    assert find(text) == []


@pytest.mark.parametrize("days, severity", [(None, "info"), (60, "info"), (61, "warning"), (90, "warning"), (91, "high")])
def test_notice_severity(days, severity):
    [result] = clause_flags([ClauseHit(type="notice", quote="q", page=1, days=days)], "notice", RULES)
    assert result.severity == severity
    assert ("Ask HR" in result.message) == (days is None)


def test_longest_notice_wins():
    result = flag("Notice period during probation is 15 days.\n\nThe notice period is 4 months later on.", "notice")
    assert (result.severity, result.quote) == ("high", "The notice period is 4 months later on.")


@pytest.mark.parametrize("text, months, amount", [
    ("You agree to remain with the Company for a minimum of 18 months from joining.", 18, None),
    ("You shall not resign for a period of 24 months from your date of joining.", 24, None),
    ("You are bound to serve the organisation for two (2) years after training.", 24, None),
    ("You must complete at least 24 months of service, failing which you pay the training cost of ₹90,000.", 24, 90000),
    ("Should you exit prior to completing two years, a sum of Rs. 1,50,000 will be recovered from your dues.", 24, 150000),
    ("In case you leave the organisation within one year, the sign-on bonus is recoverable in full.", 12, None),
    ("You will sign a service agreement of 2 years with a penalty of INR 2 lakhs.", 24, 200000),
    ("You will be required to sign a two-year bond.", 24, None),
    ("Leaving without completing the bond will cost you Rs. 50,000.", None, 50000),
    ("If you do not complete the bond period, you must pay Rs. 2,00,000.", None, 200000),
    ("If you do not stay 12 months you must repay the joining bonus.", 12, None),
    ("If you leave within 6 months, you must repay the joining bonus within 18 months.", 6, None),
    ("If you resign within 12 months of joining, you must repay the joining bonus of ₹50,000 within 30 days.", 12, 50000),
    ("Your CTC is Rs. 12,00,000 and if you leave within 1 year you will refund the joining bonus of Rs. 1,00,000.", 12, 100000),
    ("We will pay relocation costs, but you must repay them if you leave within 12 months.", 12, None),
    ("The employee shall pay liquidated damages of Rs. 2,00,000 if he quits.", None, 200000),
    ("Any breach of the training agreement attracts liquidated damages of Rs. 1,20,000.", None, 120000),
    ("Should your employment cease within 18 months, the joining bonus is to be refunded.", 18, None),
    ("If your services come to an end before 1 year, you are liable for the training cost of Rs. 60,000.", 12, 60000),
    ("Training fees of Rs. 45,000 shall be borne by you if you quit within 6 months.", 6, 45000),
    ("The relocation cost is not recovered unless you resign within 12 months.", 12, None),
])
def test_bond_numbers(text, months, amount):
    assert [(hit.type, hit.months, hit.amount) for hit in find(text)] == [("bond", months, amount)]


@pytest.mark.parametrize("text", [
    "There is no service bond attached to this offer.",
    "You are not required to sign any service bond.",
    "We don't ask you to sign any bond.",
    "There is no lock-in period and no bond.",
    "Service bond: Nil",
    "Service Bond - Not applicable",
    "If you leave early, the Company will recover salary of Rs. 40,000 in lieu.",
    "You are not bound to serve for a minimum of 12 months.",
    "We believe in bonding with the team, and you will build a strong bond with your peers.",
    "The Company will reimburse training costs after you complete 12 months.",
    "The cost of certification is reimbursed to the employee after leaving probation.",
    "Joining bonus and training costs are not recoverable if you leave.",
    "No part of the training cost will be recovered if you resign.",
    "Upon exit you must return your laptop and training material.",
    "We will deduct Rs. 200 a month as professional tax until you leave.",
    "Canteen charges of Rs. 500 a month will be recovered until you leave.",
    "Neither the joining bonus nor the training cost will be recovered if you leave.",
    "Liquidated damages of Rs. 5,00,000 apply to any breach of confidentiality.",
    "When your employment ends, the company will pay your dues within 2 months.",
    "Gratuity is payable after a minimum of 5 years of service.",
    "The bonus is paid if you remain with us for at least 12 months.",
    "All information must remain confidential for a period of 2 years.",
    "You must not join a competitor for at least 12 months after leaving.",
    "You will work with the platform team for 6 months.",
    "If you leave the company will not pay the joining bonus.",
    "You may resign within 6 months without any penalty.",
])
def test_not_a_bond(text):
    assert find(text) == []


def test_salary_in_lieu_of_notice_is_not_a_bond():
    text = "If you resign without serving 2 months notice, Rs. 80,000 will be recovered as salary in lieu of notice."
    assert find(text, type="bond") == []


@pytest.mark.parametrize("months, amount, severity", [
    (12, None, "warning"), (13, None, "high"), (None, None, "warning"), (6, 5000, "high"),
])
def test_bond_severity(months, amount, severity):
    [result] = clause_flags([ClauseHit(type="bond", quote="q", page=1, months=months, amount=amount)], "bond", RULES)
    assert result.severity == severity


def test_most_severe_bond_wins_and_first_on_ties():
    hits = [ClauseHit(type="bond", quote=quote, page=1, months=months) for quote, months in [("a", 6), ("b", 24), ("c", 36)]]
    assert clause_flags(hits, "bond", RULES)[0].quote == "b"


@pytest.mark.parametrize("text", [
    "Your services can be transferred to any of our branches in India.",
    "The Company may post you at any location in India or abroad.",
    "You are liable to be transferred from one department to another.",
    "The Company reserves the right to transfer you from Pune to Mumbai.",
    "You may be asked to relocate to Hyderabad.",
    "Depending on need, you may be posted to a customer site in Chennai.",
    "Your services are liable to transfer to any other department.",
    "Your reporting location is subject to change based on project needs.",
    "You may be required to work at any other location of the Company.",
    "Your job is transferable across India.",
    "The company may move you to any region or business unit.",
    "You may be deputed across the group.",
    "Management may order your transfer to other branches.",
    "You may be posted to any client site or project.",
])
def test_relocation_is_a_warning(text):
    result = flag(text, "relocation")
    assert (result.severity, result.quote, result.page) == ("warning", text, 1)


@pytest.mark.parametrize("text", [
    "Your salary will be transferred to your bank account on the last day of each month.",
    "The Company will pay for your relocation from Pune to Bengaluru.",
    "Relocation assistance of Rs. 50,000 will be paid on joining.",
    "If you are relocated to another city, the Company will pay for your travel.",
    "You will not be transferred to any other location without your consent.",
    "You can relocate to any city you like as this is a remote role.",
    "You may transfer your PF balance from your previous employer to any other office.",
    "Your personal data may be transferred by the Company to any of its offices abroad.",
    "You may be assigned additional duties in any project team.",
    "You can apply for a transfer to another department after 12 months.",
    "You may request your transfer to another office after 1 year.",
    "The company may cover your relocation to another city.",
    "The funds may be transferred within the group.",
])
def test_not_a_relocation(text):
    assert find(text) == []


@pytest.mark.parametrize("variable, severity", [(1, "info"), (100, "info"), (101, "warning"), (200, "warning"), (201, "high")])
def test_variable_severity(variable, severity):
    [result] = variable_flag(ParsedSalary(ctc=1000, variable=variable), RULES)
    assert (result.severity, result.quote, result.page) == (severity, "", None)


def test_no_variable_flag_without_variable_or_ctc():
    assert variable_flag(ParsedSalary(ctc=1000), RULES) == []
    assert variable_flag(ParsedSalary(variable=1000), RULES) == []


def test_quote_is_the_whole_sentence_when_it_wraps():
    page = ("We are glad to have you. If you resign before twenty-four months,\n"
            "you must repay the training costs of Rs.\n50,000 and 30.5 percent interest to the\ncompany. Lunch is free.")
    [hit] = find(page)
    assert hit.quote == ("If you resign before twenty-four months, you must repay the training costs of Rs. 50,000 "
                         "and 30.5 percent interest to the company.")
    assert (hit.months, hit.amount) == (24, 50000)


def test_label_line_is_its_own_quote():
    [hit] = find("Weekly off: Saturday and Sunday\nNotice period: 91 days\nWork location: Pune\nYou report to Asha")
    assert (hit.quote, hit.days) == ("Notice period: 91 days", 91)


def test_company_names_with_full_stops_do_not_end_a_sentence():
    text = "If you leave within 6 months, you must repay the training costs to M/s. Vela Foods Pvt. Ltd. without delay."
    assert find("Welcome. " + text + " Thank you.")[0].quote == text


def test_sentence_that_crosses_a_page_skips_header_and_page_number():
    first = "Acme Labs Pvt Ltd\nWelcome to the team, we hope that you like it here.\nYour services may be transferred to\nPage 1 of 2"
    second = "Acme Labs Pvt Ltd\nany other office of the company. Thank you.\nPage 2 of 2"
    [hit] = find(first, second)
    assert (hit.quote, hit.page) == ("Your services may be transferred to any other office of the company.", 1)


@pytest.mark.parametrize("text", [
    "notice " * 50_000, "1 month " * 40_000, "you may be " * 30_000, "transferred any " * 20_000, "A" * 300_000,
    "you must repay training if you leave " * 8_000, "Rs. 5 " * 40_000, "not required to bond " * 20_000,
])
def test_long_hostile_text_is_quick(text):
    start = time.perf_counter()
    find(text)
    assert time.perf_counter() - start < 5
