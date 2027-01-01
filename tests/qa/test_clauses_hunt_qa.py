"""Round 3 hunt: ordinary offer-letter wording, written after the spec tests. days/months/amount are read by hand."""
import pytest

from app.details import find_company, find_role
from tests.qa.test_clauses_qa import doc, flags, none, one


@pytest.mark.parametrize("sentence,severity,words", [
    ("Post confirmation, either party can terminate this contract by giving two months' notice or two months' basic salary in lieu thereof.", "info", "60"),
    ("Your employment may be terminated by either side with 90 days prior written notice or payment of salary in lieu of notice.", "warning", "90"),
    ("On confirmation, you will be required to give three months' notice in writing in case you decide to leave the services of the company.", "warning", "90"),
    ("In the event of resignation, you are required to serve a notice period of 90 days.", "warning", "90"),
    ("The notice period during probation shall be 15 days and after confirmation shall be 60 days.", "info", "60"),
    ("Notice period: 30 days during probation, 90 days post confirmation.", "warning", "90"),
    ("You are required to serve 3 months notice period, failing which the company may recover 3 months gross salary.", "warning", "90"),
    ("The company reserves the right to relieve you before the completion of your notice period of 2 months.", "info", "60"),
    ("Your services can be terminated by giving one month's notice on either side.", "info", "30"),
    ("If you are absent for 10 consecutive days without leave, your services may be terminated with 7 days notice.", "info", "7"),
    ("The notice period for your grade (L4) is ninety days.", "warning", "90"),
    ("After completing 6 months, notice required from either side will be 2 months.", "info", "60"),
    ("You shall give the company a minimum of 60 days' notice prior to your last working day.", "info", "60"),
    ("You will be on a probation of 6 months, during which either party may terminate the employment with 15 days' notice.", "info", "15"),
    ("Upon separation, you must serve the full notice period of 90 days and return all company property within 7 days.", "warning", "90"),
    ("The notice period is 1 month; the non-solicitation obligation continues for 12 months.", "info", "30"),
    ("This agreement can be ended by either party on 45 days notice, and full and final settlement will be made within 45 days thereafter.", "info", "45"),
    ("Your notice period is 60 days and will be extended by any leave taken.", "info", "60"),
    ("A notice period of 90 days shall apply irrespective of your length of service, which may be up to 5 years.", "warning", "90"),
    ("The Company may at its discretion waive off the notice period of 3 (Three) Months.", "warning", "90")])
def test_notice_and_its_number(sentence, severity, words):
    assert words + " days" in one("notice", sentence, severity).message


@pytest.mark.parametrize("sentence,severity", [
    ("You will be required to sign a bond of Rs. 2,00,000 for a period of 2 years.", "high"),
    ("You are required to serve the company for a minimum period of 18 months from your date of joining.", "high"),
    ("In case you leave the organization before completion of 24 months, you will be liable to pay Rs. 1,00,000 towards training expenses.", "high"),
    ("The company invests heavily in your training, and should you leave within 12 months, the cost of the same will be recovered from your full and final settlement.", "warning"),
    ("The joining bonus is subject to a clawback if you voluntarily leave before completing one year of service.", "warning"),
    ("If you separate from the company within 12 months of joining, the sign-on bonus will be recoverable on a pro-rata basis.", "warning"),
    ("In the event of your resignation within 18 months, the joining bonus shall be refunded by you.", "high"),
    ("You agree to pay the Company a sum of Rs. 3,00,000 as liquidated damages in the event of breach of the service agreement.", "high"),
    ("You shall not leave the services of the company for a period of two years from the date of joining.", "high"),
    ("There will be a lock-in period of 12 months from your date of joining.", "warning"),
    ("You have to execute a training agreement and commit to work with us for 24 months.", "high"),
    ("If your employment ends for any reason within the first 12 months, you will be required to return the joining bonus.", "warning"),
    ("Relocation expenses paid by the company will be recovered from you if you resign within 12 months.", "warning"),
    ("The joining bonus will be paid with your first salary and is recoverable if you exit before 12 months.", "warning"),
    ("If you resign before 1 year of service, you shall reimburse all relocation and joining expenses to the company.", "warning"),
    ("By accepting this offer you commit to a minimum tenure of 2 years.", "high"),
    ("Failure to complete the bond period will attract a penalty of INR 50,000.", "high"),
    ("The company will not recover the training cost if you complete 2 years, but the entire cost of Rs. 80,000 is payable by you if you leave earlier.", "high")])
def test_bonds(sentence, severity):
    one("bond", sentence, severity)


@pytest.mark.parametrize("sentence", [
    "Your joining bonus of Rs. 1,00,000 will be paid after 12 months of service.",
    "On leaving the company you must return your laptop, ID card and other property.",
    "Any loan outstanding at the time of leaving will be recovered from your final settlement.",
    "You will undergo training for a period of 3 months from the date of joining.",
    "The Company will reimburse your training and certification costs on submission of bills.",
    "Income tax and provident fund will be deducted from your salary as per law.",
    "You will be eligible for gratuity on completing 5 years of continuous service.",
    "During your employment and for 12 months after leaving, you shall not solicit our clients.",
    "Stock options will vest over a period of 4 years, subject to continued employment.",
    "Your confidentiality duties continue for two years after your employment ends.",
    "You will be required to work for 9 hours a day, 5 days a week.",
    "The company will reimburse your notice period buyout from your previous employer up to Rs. 1,00,000.",
    "If you leave during the month, your salary will be paid for the days worked.",
    "You must complete all onboarding training within 30 days of joining.",
    "Your employment agreement will be shared on your date of joining.",
    "You will be covered under a health insurance of Rs. 5,00,000 from your first day.",
    "Unused leave will be paid when you leave the company after 1 year.",
    "The retirement age is 60 years, after which your employment will end.",
    "This offer will be withdrawn if you do not join on or before 5 January 2027."])
def test_ordinary_sentences_are_not_bonds(sentence):
    none("bond", sentence)


@pytest.mark.parametrize("sentence", [
    "Your initial place of posting will be Bengaluru; however, you may be transferred to any other branch, office or department.",
    "The Company reserves the right to transfer you to any of its locations, subsidiaries or associate companies.",
    "Your services are transferable to any location in India or abroad at the sole discretion of the management.",
    "You may be required to relocate to other locations as per business requirements.",
    "During the course of employment, you may be assigned, transferred or deputed to any other department, office or company of the group.",
    "The company may, at any time, transfer your services to any other city where it has or may have operations.",
    "You will be based in Pune but can be moved to any other location at short notice.",
    "Your job is transferable, and you can be posted anywhere in India.",
    "You shall be liable to be posted or transferred to any part of India."])
def test_relocations(sentence):
    one("relocation", sentence, "warning")


@pytest.mark.parametrize("sentence", [
    "Your place of posting will be Bengaluru.", "You will be posted in the Finance department at our Pune office.", "You will report to the head of the department at any time during office hours.",
    "Your salary will be transferred to any nationalised bank account given by you.", "You may not transfer this offer to any other person.",
    "The company may transfer your PF account from any previous employer.", "You can work from any location two days a week.",
    "You shall not share data with any other company or department.", "Your personal data may be transferred to any of our offices for payroll.",
    "All company data must be transferred to the IT department when you leave.", "You will be reimbursed for travel to any other office location."])
def test_ordinary_sentences_are_not_relocation(sentence):
    none("relocation", sentence)


@pytest.mark.parametrize("sentence", [
    "You are entitled to 30 days of leave in a year.", "The company may put up a notice about holidays.", "Failure to report within 7 days will lead to cancellation of this offer without notice.",
    "Your employment may be terminated without notice in case of misconduct.", "Any change in your address must be brought to our notice within 7 days.",
    "It has come to our notice that you have 5 years of experience."])
def test_ordinary_sentences_are_not_notice_clauses(sentence):
    none("notice", sentence)


def test_numbered_legal_page():
    page = """Annexure B - Terms and Conditions
1. Probation
You will be on probation for a period of six (6) months from the date of joining, which may be
extended by a further three (3) months.
2. Separation
2.1 During probation, either party may terminate this employment with fifteen (15) days' notice.
2.2 After confirmation, either party may terminate this employment by giving ninety (90) days'
written notice or gross salary in lieu thereof.
3. Transfer
3.1 Your initial posting is at Bengaluru. You may be transferred to any other office of the
Company, whether in India or abroad.
4. Joining bonus
(a) You will be paid a joining bonus of Rs. 75,000 with your first salary.
(b) If you resign within twelve (12) months of joining, this joining bonus is to be repaid in full.
5. Leave
You get 24 days of paid leave. Planned leave needs 7 days' notice.
"""
    n, = flags("notice", "Dear Farah, welcome.", page)
    assert (n.severity, n.page) == ("warning", 2)
    assert n.quote == "After confirmation, either party may terminate this employment by giving ninety (90) days' written notice or gross salary in lieu thereof."
    b, = flags("bond", "Dear Farah, welcome.", page)
    assert (b.severity, b.quote) == ("warning", "If you resign within twelve (12) months of joining, this joining bonus is to be repaid in full.")
    r, = flags("relocation", "Dear Farah, welcome.", page)
    assert r.quote == "You may be transferred to any other office of the Company, whether in India or abroad."


def test_page_footer_and_header_do_not_enter_the_quote():
    one_, two = "Terms\nAfter confirmation, your notice period\nPage 1 of 2", "Kaveri Looms Private Limited\nwill be 91 days.\nPage 2 of 2"
    flag, = flags("notice", "Kaveri Looms Private Limited\n" + one_, two)
    assert flag.severity == "high" and flag.page == 1 and "Page 1" not in flag.quote


@pytest.mark.parametrize("sentence,role", [
    ("We are pleased to appoint you to the position of Quality Analyst - II in the Engineering team.", "Quality Analyst - II"),
    ("You will be designated as Senior Manager, Finance.", None), ("Designation : Assistant Manager", "Assistant Manager"),
    ("We are pleased to offer you employment as a Data Scientist with Kaveri Looms Private Limited.", "Data Scientist"),
    ("You have been selected for the role of SDET-2, based at Bengaluru.", "SDET-2"),
    ("We offer you the role of \"Backend Engineer\" at an annual CTC of Rs. 9,00,000.", "Backend Engineer")])
def test_ordinary_roles(sentence, role):
    found = find_role(doc("Dear Farah,\n" + sentence))
    assert found == role or role is None and (found is None or "Senior Manager" in found)


@pytest.mark.parametrize("sentence", ["You will be treated as a full-time employee.", "Your CTC is confidential and works as a guide.", "The role of the committee is to review pay.",
                                      "The position of the company on this is final.", "You will be on probation as a condition of this offer.", "Kindly keep this as a reference."])
def test_ordinary_sentences_give_no_role(sentence):
    assert find_role(doc("Dear Farah,\n" + sentence)) is None


@pytest.mark.parametrize("page,name", [("KAVERI LOOMS PRIVATE LIMITED\nBengaluru", "KAVERI LOOMS PRIVATE LIMITED"), ("M/s Kaveri Looms Pvt Ltd\nPune", None),
                                       ("To,\nMs. Farah Khan\nPune\nDear Farah,\nWe welcome you to join Blue Kite Labs (India) Private Limited.", "Blue Kite Labs (India) Private Limited"),
                                       ("Offer Letter\nWe are pleased to extend an offer of employment with Tern & Wade LLP.", "Tern & Wade LLP")])
def test_ordinary_companies(page, name):
    found = find_company(doc(page))
    assert found == name if name else found in (None, "Kaveri Looms Pvt Ltd", "M/s Kaveri Looms Pvt Ltd")


def test_previous_employer_is_not_the_company():
    assert find_company(doc("Dear Farah,\nPlease bring your relieving letter from Oakfield Foods Limited.")) is None


# ---------- second batch: another length of time in the same sentence or line ----------
@pytest.mark.parametrize("sentence,severity,days", [
    ("After 6 months, notice period will be 2 months.", "info", 60), ("For the first 6 months, notice period will be 15 days.", "info", 15),
    ("Upon completion of 1 year, notice period shall be 60 days.", "info", 60),
    ("Your notice period is 30 days, and your probation period will be 6 months.", "info", 30),
    ("Your notice period is 60 days (probation period: 6 months).", "info", 60),
    ("Notice period: 2 months, probation: 6 months, working week: 5 days.", "info", 60),
    ("You must serve a notice period of 30 days, failing which you cannot reapply for 12 months.", "info", 30),
    ("The notice period will be 1 month in the first year and 2 months after that.", "info", 60),
    ("The notice period is 30 days for interns and 90 days for all other employees.", "warning", 90)])
def test_only_the_notice_length_is_used(sentence, severity, days):
    assert f"{days} days" in one("notice", sentence, severity).message


@pytest.mark.parametrize("sentence", ["The training cost of Rs. 1,00,000 is payable by you if you leave within 2 years.",
                                      "Breach of the service agreement will make you liable for liquidated damages of Rs. 2,00,000."])
def test_more_bonds(sentence):
    one("bond", sentence, "high")


@pytest.mark.parametrize("sentence", ["The company may transfer you to any part of India.", "You may be transferred to any project or client location.",
                                      "You may be transferred within the group."])
def test_more_relocations(sentence):
    one("relocation", sentence, "warning")


# ================= round 3 retest: fresh variants of the fixed bugs =================
@pytest.mark.parametrize("sentence,severity,days", [
    ("After your first 3 months, notice period would be 45 days.", "info", 45),
    ("On completion of 6 months, notice of 60 days will apply.", "info", 60),
    ("Probation: 6 months, notice period: 30 days, leave: 18 days.", "info", 30),
    ("Notice period: 90 days, probation period: 180 days.", "warning", 90),
    ("Your notice period is 60 days and your appraisal cycle is 12 months.", "info", 60),
    ("The notice period is 30 days and your settlement will take 45 days.", "info", 30),
    ("A notice period of 60 days applies even if you have worked with us for 10 years.", "info", 60),
    ("Your notice period is 15 days while on probation and 91 days once confirmed.", "high", 91),
    ("Your notice period is 1 month until confirmation and 3 months thereafter.", "warning", 90),
    ("The notice period is 60 days for grades 1 to 5 and 120 days for grade 6 and above.", "high", 120)])
def test_retest_notice(sentence, severity, days):
    assert f"{days} days" in one("notice", sentence, severity).message


@pytest.mark.parametrize("sentence,severity", [
    ("If your services end within one year of joining, you will have to give back the joining bonus.", "warning"),
    ("Training costs of Rs. 60,000 are payable by you if you resign within 18 months.", "high"),
    ("On breach of the training agreement, you will owe the company Rs. 1,00,000 as liquidated damages.", "high"),
    ("If you quit before 12 months, you must reimburse all joining and relocation expenses to the company.", "warning"),
    ("The joining bonus must be returned if your employment ends before 24 months.", "high")])
def test_retest_bond(sentence, severity):
    one("bond", sentence, severity)


@pytest.mark.parametrize("sentence", ["The company can post you to any part of the world.", "You may be deputed to any client site or project.", "You may be transferred within the group of companies.",
                                      "Your services may be transferred to any part of India."])
def test_retest_relocation(sentence):
    one("relocation", sentence, "warning")


@pytest.mark.parametrize("kind,sentence", [
    ("bond", "The company will deduct Rs. 200 a month as professional tax until you leave."), ("bond", "Breach of the confidentiality agreement may lead to termination."),
    ("bond", "The cost of your training is payable by the company."), ("bond", "Your employment ends on your 60th birthday."), ("bond", "The joining bonus is payable to you after 30 days."),
    ("bond", "If your employment ends before March, your bonus for the year will be paid pro rata."), ("bond", "Gratuity is payable to you if you leave after 5 years."),
    ("bond", "Rs. 2,000 is payable by you for a lost ID card."),
    ("relocation", "You may take part in any project of your choice."), ("relocation", "Your leave balance may be transferred within the group."), ("relocation", "You may post your questions to any part of the HR portal."),
    ("relocation", "Files may be transferred to any project folder."),
    ("notice", "Any project change will be told to you with 7 days notice."), ("notice", "The canteen menu changes without notice every 2 weeks.")])
def test_fixes_cause_no_false_flags(kind, sentence):
    none(kind, sentence)
