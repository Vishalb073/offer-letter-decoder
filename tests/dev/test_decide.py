"""Each letter gets only the steps it needs."""

from app.decide import Action, decide
from app.models import ClauseHit, ParsedDetails, ParsedSalary

GOOD = {"ctc": 600000, "basic": 300000, "hra": 300000}


def actions(has_text=True, clauses=(), **salary):
    hits = [ClauseHit(type=type, quote="q", page=1) for type in clauses]
    return decide(ParsedDetails(has_text=has_text, salary=ParsedSalary(**salary), clauses=hits, warnings=[]))


def test_no_text_asks_for_a_text_pdf_only():
    assert actions(has_text=False, clauses=["bond"], **GOOD) == [Action.ASK_FOR_TEXT_PDF]


def test_good_salary_is_calculated():
    assert actions(**GOOD) == [Action.CALCULATE_SALARY]


def test_doubtful_salary_goes_to_the_user():
    for change in ({"basic": None}, {"ctc": None}, {"ctc": 900000}, {"period_unclear": True}, {"hra": -1}):
        assert actions(**{**GOOD, **change})[0] == Action.ASK_USER_TO_CHECK


def test_amount_above_the_limit_goes_to_the_user():
    assert actions(ctc=2_000_000_000, basic=2_000_000_000) == [Action.ASK_USER_TO_CHECK]


def test_clause_checks_run_only_when_found_even_if_salary_is_doubtful():
    assert actions(clauses=["bond", "bond"]) == [Action.ASK_USER_TO_CHECK, Action.CHECK_BOND]
    assert set(actions(clauses=["notice", "relocation"], ctc=600000, basic=500000, variable=100000)) == {
        Action.CALCULATE_SALARY, Action.CHECK_VARIABLE, Action.CHECK_NOTICE, Action.CHECK_RELOCATION}


def test_variable_needs_a_ctc():
    assert Action.CHECK_VARIABLE not in actions(basic=1, variable=5)
