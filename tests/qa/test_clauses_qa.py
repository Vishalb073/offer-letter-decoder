"""Round 3 QA: SPEC.md sections 9 (clauses) and 7 (company and role). Written from the spec, before seeing the code."""
import time

import pytest

from app.calculator import load_rules
from app.clauses import clause_flags, find_clauses, variable_flag
from app.details import find_company, find_role
from app.models import ClauseHit, Document, ParsedSalary
from app.reader import read_pdf
from tests.qa.letters import Letter

BEFORE = "We are happy to have you with us. "
AFTER = " Please carry two photographs on your first day."


def doc(*pages):
    return Document(pages=list(pages), tables=[])


def flags(kind, *pages):
    return clause_flags(find_clauses(doc(*pages)), kind, load_rules())


def one(kind, sentence, severity):
    """The sentence, placed inside a normal paragraph, gives exactly one flag of this severity."""
    found = flags(kind, BEFORE + sentence + AFTER)
    assert [f.severity for f in found] == [severity], found
    assert found[0].type == kind and found[0].page == 1 and found[0].message
    assert found[0].quote.rstrip(".") == sentence.rstrip(".")
    return found[0]


def none(kind, sentence):
    assert flags(kind, BEFORE + sentence + AFTER) == []


# ================= notice =================
@pytest.mark.parametrize("length,severity", [
    ("7 days", "info"), ("30 days", "info"), ("60 days", "info"), ("61 days", "warning"), ("90 days", "warning"), ("91 days", "high"), ("120 days", "high"),
    ("1 month", "info"), ("2 months", "info"), ("3 months", "warning"), ("4 months", "high"), ("6 months", "high"),
    ("one month", "info"), ("two months", "info"), ("three months", "warning"), ("four months", "high"),
    ("thirty days", "info"), ("sixty days", "info"), ("ninety days", "warning"), ("ninety (90) days", "warning"), ("90 (ninety) days", "warning"),
    ("three (3) months", "warning"), ("2 (two) months", "info"), ("sixty (60) days", "info"), ("3 calendar months", "warning")])
def test_notice_limits(length, severity):
    one("notice", f"Your notice period will be {length} from the date of resignation.", severity)


@pytest.mark.parametrize("sentence,severity", [
    ("Either party may end this employment by giving 90 days notice in writing.", "warning"),
    ("Either side can end the contract with 90 days' written notice.", "warning"),
    ("You must give three months\u2019 notice before leaving.", "warning"),
    ("A notice of 60 days is needed from both sides.", "info"),
    ("Resignation needs a written notice of four months.", "high"),
    ("The notice period applicable to you is 3 months or salary in lieu of it.", "warning"),
    ("You will serve a 90-day notice period.", "warning"),
    ("Once confirmed, you shall serve a notice period of not less than 90 days.", "warning")])
def test_notice_wordings(sentence, severity):
    one("notice", sentence, severity)


@pytest.mark.parametrize("sentence,severity", [
    ("During the probation period of 6 months, the notice period is 30 days.", "info"),
    ("If you resign within 180 days of joining, your notice period will be 30 days.", "info"),
    ("After 6 months of probation the notice period will be 90 days.", "warning"),
    ("The notice period is 15 days during the 6 months of probation and 90 days after confirmation.", "warning"),
    ("The notice period is 60 days and unused leave up to 120 days is paid out.", "info")])
def test_other_numbers_in_a_notice_sentence(sentence, severity):
    one("notice", sentence, severity)


def test_capital_label_on_its_own_line():
    flag, = flags("notice", "Office hours: 9 to 6\nNOTICE PERIOD: 90 DAYS\nPlease carry two photographs.")
    assert (flag.severity, flag.quote) == ("warning", "NOTICE PERIOD: 90 DAYS")


def test_notice_without_a_number_says_ask_hr():
    assert "HR" in one("notice", "Your notice period will be as per company policy.", "info").message


def test_several_notice_sentences_give_one_flag_for_the_longest():
    longest = "After confirmation, your notice period will be 90 days."
    text = [f"During probation, your notice period will be 15 days. {longest} Interns have a notice period of 7 days.",
            f"{longest} During probation, your notice period will be 15 days."]
    for page in text:
        found = flags("notice", page)
        assert len(found) == 1 and found[0].severity == "warning" and found[0].quote.rstrip(".") == longest.rstrip(".")


def test_longest_compares_months_with_days():
    found = flags("notice", "Your notice period is 75 days in the first year. Later, your notice period is 3 months.")
    assert len(found) == 1 and "3 months" in found[0].quote


def test_numbered_notice_beats_one_without_a_number():
    found = flags("notice", "The notice period is described below. Your notice period will be 91 days.")
    assert len(found) == 1 and found[0].severity == "high" and "91 days" in found[0].quote


@pytest.mark.parametrize("sentence", ["Holidays are put up on the notice board.", "Theft can lead to dismissal without notice.",
                                      "Please notice that the office is closed on Sunday.", "You will be on probation for 6 months.",
                                      "This offer is valid for 90 days."])
def test_not_a_notice_clause(sentence):
    none("notice", sentence)


# ================= bond =================
@pytest.mark.parametrize("length,severity", [("6 months", "warning"), ("11 months", "warning"), ("12 months", "warning"), ("13 months", "high"), ("24 months", "high"),
                                             ("1 year", "warning"), ("one year", "warning"), ("one (1) year", "warning"), ("2 years", "high"), ("two years", "high"),
                                             ("1.5 years", "high"), ("eighteen (18) months", "high"), ("three (3) years", "high")])
def test_bond_length(length, severity):
    one("bond", f"You will sign a service bond of {length} with us.", severity)


@pytest.mark.parametrize("sentence,severity", [
    ("You must sign a service agreement for a period of 2 years.", "high"),
    ("You agree to a minimum service period of 12 months.", "warning"),
    ("You agree to a minimum service period of 24 months.", "high"),
    ("If you leave within 12 months, you must repay the training costs.", "warning"),
    ("If you leave within 18 months, you must repay the training costs.", "high"),
    ("If you resign before completing one year, the company will recover the training cost of Rs. 75,000 from you.", "high"),
    ("On leaving before 12 months, you shall pay liquidated damages of INR 1,00,000.", "high"),
    ("You shall reimburse the company the expenses of your training if you leave within 1 year.", "warning"),
    ("The joining bonus must be repaid in full if you resign within 12 months.", "warning"),
    ("The joining bonus of Rs. 1,50,000 will be recovered if you leave within 12 months of joining.", "high"),
    ("You will have to pay back the joining bonus if you leave within 2 years.", "high"),
    ("Should you quit within the first year, the sum of \u20b92 lakh spent on your training is recoverable from you as liquidated damages.", "high"),
    ("You will be asked to sign a service bond on your first day.", "warning")])
def test_bond_wordings(sentence, severity):
    one("bond", sentence, severity)


def test_bond_uses_the_right_number():
    one("bond", "If you leave within 12 months, you must repay the training costs within 90 days.", "warning")


@pytest.mark.parametrize("sentence", [
    "There is no service bond.", "There is no service bond or training agreement with this offer.", "This role does not carry any service bond.",
    "You are not required to sign a service bond.", "We do not ask our employees to sign any service agreement or bond.", "This offer is free of any service bond.",
    "Service bond: Not applicable", "Service bond: Nil",
    "The company will reimburse your travel expenses for joining.", "The company will reimburse relocation costs up to Rs. 40,000.",
    "Medical expenses up to Rs. 15,000 a year will be reimbursed.", "Your relocation cost will be paid back to you within 30 days of joining.",
    "The company will bear the cost of your training.", "A joining bonus of Rs. 1,00,000 will be paid with your first salary.",
    "You will receive two weeks of training on joining.", "Gratuity is payable after five years of service.",
    "We value the strong bond between our teams.", "Internet bills will be reimbursed by us every month on submission."])
def test_must_not_flag_bond(sentence):
    none("bond", sentence)


def test_no_bond_sentence_does_not_hide_a_real_clause():
    real = "If you leave within 18 months, you must repay the training costs of Rs. 60,000."
    found = flags("bond", f"There is no service bond. {real}")
    assert [(f.severity, f.quote.rstrip(".")) for f in found] == [("high", real.rstrip("."))]


# ================= relocation =================
@pytest.mark.parametrize("sentence", [
    "You may be transferred to any location in India.", "You may be relocated to any of our offices.", "The company can post you at any office or client site.",
    "Your services may be transferred to any department or group company.", "You may be deputed to any location based on business need.",
    "You are liable to be transferred to any other office of the company.", "You may be posted at any location within or outside India.",
    "Based on business needs, the company may relocate you to another location."])
def test_relocation(sentence):
    one("relocation", sentence, "warning")


@pytest.mark.parametrize("sentence", [
    "We will give you relocation assistance of Rs. 50,000.", "The company offers relocation support when you move to Bengaluru.",
    "Your salary will be transferred to your bank account.", "Your salary may be transferred to any bank account you choose.",
    "Relocation expenses will be reimbursed against bills.", "Your PF balance may be transferred from your previous employer.",
    "Your place of work will be our Bengaluru office.", "The offer letter will be posted to your home address.",
    "Your work location is Pune and there is no transfer."])
def test_must_not_flag_relocation(sentence):
    none("relocation", sentence)


# ================= variable =================
@pytest.mark.parametrize("ctc,variable,severity", [
    (1_000_000, 1, "info"), (1_000_000, 99_999, "info"), (1_000_000, 100_000, "info"), (1_000_000, 100_001, "warning"),
    (1_000_000, 200_000, "warning"), (1_000_000, 200_001, "high"), (1_000_000, 1_000_000, "high"), (700_000, 70_000, "info"), (700_000, 140_000, "warning")])
def test_variable_limits(ctc, variable, severity):
    flag, = variable_flag(ParsedSalary(ctc=ctc, basic=300_000, variable=variable), load_rules())
    assert (flag.type, flag.severity, flag.quote, flag.page) == ("variable", severity, "", None) and flag.message


@pytest.mark.parametrize("salary", [dict(ctc=1_000_000, variable=0), dict(ctc=None, variable=50_000), dict(ctc=None, variable=0), dict(ctc=0, variable=5)])
def test_no_variable_flag(salary):
    assert variable_flag(ParsedSalary(**salary), load_rules()) == []


# ================= one flag per type, worst wins =================
def hit(kind, quote, days=None, months=None, amount=None, page=1):
    return ClauseHit(type=kind, quote=quote, page=page, days=days, months=months, amount=amount)


def test_most_severe_wins_and_keeps_its_own_quote_and_page():
    hits = [hit("bond", "a", months=6), hit("bond", "b", months=24, page=3), hit("notice", "n", days=120), hit("bond", "c", months=36, page=4)]
    flag, = clause_flags(hits, "bond", load_rules())
    assert (flag.quote, flag.page, flag.severity) == ("b", 3, "high")


def test_first_wins_on_ties():
    for kind, extra in (("bond", dict(months=6)), ("relocation", {}), ("notice", dict(days=30))):
        flag, = clause_flags([hit(kind, "first", **extra), hit(kind, "second", page=2, **extra)], kind, load_rules())
        assert (flag.quote, flag.page) == ("first", 1)


def test_each_call_judges_only_its_type():
    hits = [hit("notice", "n", days=30), hit("bond", "b"), hit("relocation", "r")]
    for kind in ("notice", "bond", "relocation"):
        assert [f.type for f in clause_flags(hits, kind, load_rules())] == [kind]
    assert clause_flags([], "bond", load_rules()) == [] and clause_flags(hits[:1], "bond", load_rules()) == []


def test_clauses_of_every_type_in_one_text():
    page = "Your notice period is 90 days. You will sign a service bond of 2 years. You may be transferred to any location."
    assert {h.type for h in find_clauses(doc(page))} == {"notice", "bond", "relocation"}


# ================= quotes and pages =================
def test_quote_is_joined_across_wrapped_lines():
    page = "We wish you well.\nIf you leave before 18 months, the company will\n   recover Rs. 50,000 towards  your\ntraining costs. The canteen is free."
    flag, = flags("bond", page)
    assert flag.quote.rstrip(".") == "If you leave before 18 months, the company will recover Rs. 50,000 towards your training costs"


@pytest.mark.parametrize("sentence", [
    "If you leave within 18 months, you must repay Rs. 50,000 of training costs to M/s. Kaveri Looms Pvt. Ltd. without delay.",
    "If you leave within 1.5 years, you must repay training costs worth 30.5 percent of Rs. 2,00,000.",
    "If you leave within 12 months, you must repay the joining bonus of Rs.1,00,000/- in full."])
def test_dots_inside_a_sentence_do_not_break_it(sentence):
    one("bond", sentence, "high")


@pytest.mark.parametrize("position", [1, 2, 3])
def test_page_number(position):
    pages = ["Welcome to the team.", "Office hours are 9 to 6.", "We look forward to seeing you."]
    pages[position - 1] += "\nYour notice period will be 91 days."
    assert flags("notice", *pages)[0].page == position


def test_sentence_across_pages_starts_on_the_first():
    flag, = flags("notice", "Welcome to the team. After confirmation, your notice period", "will be ninety (90) days. Office hours are 9 to 6.")
    assert (flag.page, flag.severity) == (1, "warning")
    assert flag.quote.rstrip(".") == "After confirmation, your notice period will be ninety (90) days"


def test_heading_and_term_list():
    page = "7. NOTICE PERIOD\nYou must give 91 days notice.\n8. TERMS\nOffice hours: 9 to 6\nService bond: None\nWork location: Pune\n"
    flag, = flags("notice", page)
    assert flag.severity == "high" and "You must give 91 days notice" in flag.quote and "TERMS" not in flag.quote
    assert flags("bond", page) == [] and flags("relocation", page) == []


def test_label_line_quote_is_only_that_line():
    flag, = flags("notice", "Office hours: 9 to 6\nNotice period: 91 days\nWork location: Pune\n")
    assert flag.severity == "high" and flag.quote == "Notice period: 91 days"


def test_through_a_real_pdf():
    letter = Letter(font="helv").lines("Kaveri Looms Private Limited", "Welcome aboard.").new_page().lines(
        "Office hours are 9 to 6. In case you leave the company before finishing", "18 months, you will have to pay back Rs. 50,000 of training costs.",
        "Lunch is free.", "", "You may be transferred to any location where the company", "has an office.")
    found = find_clauses(read_pdf(letter.bytes()))
    bond, = clause_flags(found, "bond", load_rules())
    assert (bond.severity, bond.page) == ("high", 2)
    assert bond.quote.rstrip(".") == "In case you leave the company before finishing 18 months, you will have to pay back Rs. 50,000 of training costs"
    move, = clause_flags(found, "relocation", load_rules())
    assert move.quote.rstrip(".") == "You may be transferred to any location where the company has an office" and move.page == 2


# ================= company and role =================
@pytest.mark.parametrize("name", ["Nilgiri Byte Works Pvt Ltd", "Kaveri Looms Private Limited", "Tern & Wade LLP", "Oakfield Foods Limited", "Blue Kite Labs Inc", "Sarayu Tools Ltd"])
@pytest.mark.parametrize("line", [0, 1, 4])
def test_company_in_the_letterhead(name, line):
    lines = ["Offer of Employment", "Date: 28 December 2026", "Ref: HR/104", "Private and confidential"][:line] + [name, "MG Road, Bengaluru", "Dear Meera,"]
    assert find_company(doc("\n".join(lines))) == name


def test_company_with_dots():
    assert find_company(doc("Nilgiri Byte Works Pvt. Ltd.\nBengaluru")).rstrip(".") == "Nilgiri Byte Works Pvt. Ltd"


@pytest.mark.parametrize("sentence", ["We are pleased to make you this offer from Kaveri Looms Private Limited.", "Your employment with Kaveri Looms Private Limited starts soon.",
                                      "We invite you to join Kaveri Looms Private Limited as an Analyst."])
def test_company_in_a_sentence(sentence):
    assert find_company(doc("Dear Meera,\nWelcome.\n" + sentence)) == "Kaveri Looms Private Limited"


@pytest.mark.parametrize("page", ["", "Dear Meera,\nWe are glad to make you an offer.", "Dear Meera,\nSeats in the shuttle are limited",
                                  "Dear Meera,\nOur liability under this letter is limited", "Dear Meera,\nWe want you to join our growing team.",
                                  "Kaveri Looms\nBengaluru", "Offer from the desk of the HR head"])
def test_company_is_never_guessed(page):
    assert find_company(doc(page)) is None


@pytest.mark.parametrize("sentence,role", [
    ("We offer you the position of Senior Analyst.", "Senior Analyst"), ("You will take the role of QA Engineer from 5 January 2027.", "QA Engineer"),
    ("Designation: Data Engineer", "Data Engineer"), ("You will join us as a Software Engineer.", "Software Engineer"),
    ("You will join us as an Accounts Executive in our Pune office.", "Accounts Executive"),
    ("We offer you the position of Test Lead at Kaveri Looms Private Limited.", "Test Lead"),
    ("We offer you the position of Product\nManager with effect from 5 January 2027.", "Product Manager")])
def test_role(sentence, role):
    assert find_role(doc("Dear Meera,\n" + sentence + "\nWelcome.")) == role


@pytest.mark.parametrize("sentence", ["", "Welcome to the team.", "As a result, please reply by Friday.", "Please sign this letter as a token of acceptance.",
                                      "Treat this letter as a confidential document.", "You hold a position of trust.", "Your salary will be paid as a monthly sum."])
def test_role_is_never_guessed(sentence):
    assert find_role(doc("Dear Meera,\n" + sentence)) is None


def test_company_and_role_are_at_most_80_characters():
    page = "Very " * 40 + "Long Name Private Limited\nWe offer you the position of " + "Senior " * 40 + "Analyst."
    for value in (find_company(doc(page)), find_role(doc(page))):
        assert value is None or len(value) <= 80


# ================= hostile input =================
@pytest.mark.parametrize("text", [
    "notice period " * 5_000, "notice " + "9" * 50_000, "90 " * 20_000 + "days notice", "ninety (" * 8_000, "a" * 100_000, "Rs. " * 25_000, ". " * 50_000,
    "service bond " * 5_000, "repay " * 10_000 + "training", "if you leave within " * 5_000, "may be transferred " * 5_000, "may be " * 15_000 + "posted",
    "position of " * 8_000, "as a " * 20_000, "offer from " * 8_000 + "Ltd", "Private " * 12_000 + "Limited", " " * 100_000 + "notice", "\n" * 50_000, "one " * 25_000 + "months"])
def test_hostile_text_is_fast(text):
    start = time.perf_counter()
    d = doc(text, "\n".join([text[:300]] * 100))
    find_clauses(d), find_company(d), find_role(d)
    assert time.perf_counter() - start < 3


@pytest.mark.parametrize("pages", [[], [""], ["\n\n"], ["\u0928\u092e\u0938\u094d\u0924\u0947"], ["notice period"], ["."]])
def test_empty_and_odd_pages(pages):
    d = doc(*pages)
    find_clauses(d), find_company(d), find_role(d)


# ================= added after the spec answers =================
@pytest.mark.parametrize("length,severity", [("1 week", "info"), ("two weeks", "info"), ("8 weeks", "info"), ("9 weeks", "warning"), ("12 weeks", "warning"),
                                             ("13 weeks", "high"), ("two (2) weeks", "info")])
def test_notice_in_weeks(length, severity):  # 1 week = 7 days: 8 -> 56, 9 -> 63, 12 -> 84, 13 -> 91
    one("notice", f"Your notice period will be {length}.", severity)


def test_weeks_are_compared_with_days():
    found = flags("notice", "During probation, your notice period will be 2 weeks. Later, your notice period will be 13 days.")
    assert len(found) == 1 and "2 weeks" in found[0].quote


@pytest.mark.parametrize("sentence", ["Leave must be applied for with 2 days notice.", "Planned leave needs 15 days' prior notice to your manager.",
                                      "Any leave longer than a week requires a notice of 30 days.", "Please give 7 days notice before taking annual leave."])
def test_leave_rules_are_not_notice_clauses(sentence):
    none("notice", sentence)


def test_leave_rule_does_not_beat_the_real_notice_period():
    real = "Your notice period will be 60 days."
    flag, = flags("notice", f"Long leave needs 91 days notice. {real}")
    assert (flag.severity, flag.quote.rstrip(".")) == ("info", real.rstrip("."))


def test_leaving_the_company_is_not_a_leave_rule():
    one("notice", "If you wish to leave the company, you must give 91 days notice.", "high")


@pytest.mark.parametrize("sentence", ["The company may recover salary in lieu of notice.", "If you do not serve your notice period of 60 days, the company will recover salary for the days not served.",
                                      "Pay of Rs. 50,000 in lieu of notice may be recovered from your final settlement."])
def test_salary_in_lieu_of_notice_is_not_a_bond(sentence):
    none("bond", sentence)


def test_gratuity_service_period_is_not_a_bond():
    none("bond", "Gratuity is payable after a minimum service period of five years.")


@pytest.mark.parametrize("sentence", ["Client meetings need 2 days notice.", "Team meetings will be called with 24 hours notice.",
                                      "The company may change its policies by giving 30 days notice.", "These rules may be amended with 91 days notice to all staff."])
def test_meeting_and_policy_notice_is_not_a_notice_period(sentence):
    none("notice", sentence)
