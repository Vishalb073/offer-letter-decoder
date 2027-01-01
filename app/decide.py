"""Decides what to do with a letter, based on what was found in it. It does not do the work itself."""

from enum import Enum

from pydantic import ValidationError

from app.models import ParsedDetails, ParsedSalary, SalaryParts
from app.validator import check_total


class Action(str, Enum):
    """The steps the pipeline can run."""

    ASK_FOR_TEXT_PDF = "ask_for_text_pdf"
    CALCULATE_SALARY = "calculate_salary"
    ASK_USER_TO_CHECK = "ask_user_to_check"
    CHECK_VARIABLE = "check_variable"
    CHECK_NOTICE = "check_notice"
    CHECK_BOND = "check_bond"
    CHECK_RELOCATION = "check_relocation"


CLAUSE_ACTIONS = {
    "notice": Action.CHECK_NOTICE,
    "bond": Action.CHECK_BOND,
    "relocation": Action.CHECK_RELOCATION,
}


def decide(details: ParsedDetails) -> list[Action]:
    """Choose only the steps this letter needs."""
    if not details.has_text:
        return [Action.ASK_FOR_TEXT_PDF]

    actions = [Action.CALCULATE_SALARY if is_reliable(details.salary) else Action.ASK_USER_TO_CHECK]
    if details.salary.ctc and details.salary.variable > 0:
        actions.append(Action.CHECK_VARIABLE)
    found = {clause.type for clause in details.clauses}
    return actions + [action for clause, action in CLAUSE_ACTIONS.items() if clause in found]


def is_reliable(salary: ParsedSalary) -> bool:
    """Calculate only when the figures are complete, clear and add up."""
    return not salary.period_unclear and not check_total(salary) and to_salary_parts(salary) is not None


def to_salary_parts(salary: ParsedSalary) -> SalaryParts | None:
    """Turn the figures into checked input for the calculator; None if one is missing or out of range."""
    try:
        return SalaryParts(**salary.model_dump(exclude={"period_unclear"}))
    except ValidationError:
        return None
