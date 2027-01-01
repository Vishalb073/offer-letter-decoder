"""Runs the whole job: read the letter, decide what to do, do it, and put the answer together."""

from app.calculator import calculate, load_rules
from app.clauses import clause_flags, find_clauses, variable_flag
from app.decide import CLAUSE_ACTIONS, Action, decide, to_salary_parts
from app.details import find_company, find_role
from app.models import DecodeResult, Flag, InHand, ParsedDetails, ParsedSalary
from app.reader import has_text, read_pdf
from app.salary_parser import parse_salary
from app.stated_pay import find_stated_pay
from app.validator import check_total

SCANNED_MESSAGE = "This looks like a scanned PDF. Please upload the original PDF from your company's email."
READ_IT_YOURSELF = "This tool can miss clauses that use unusual wording. Please read the full letter yourself before you sign."
CHECK_FIGURES = "Please check the salary figures before we calculate your in-hand salary."

ONLY_STATED_PAY = (
    "This letter gives no CTC or salary break-up, so the in-hand pay is an estimate based on the pay it states. "
    "It does not show a PF amount. Ask HR whether PF will be deducted, and ask for the full salary break-up."
)


class ScannedPdfError(Exception):
    """The PDF has no text, only pictures of it."""


def decode(data: bytes) -> DecodeResult:
    """Turn PDF bytes into the full answer. Errors from the reader are passed on to the caller."""
    details = parse_details(data)
    actions = decide(details)
    if Action.ASK_FOR_TEXT_PDF in actions:
        raise ScannedPdfError(SCANNED_MESSAGE)

    rules = load_rules()
    in_hand, salary_warnings = run_salary_action(details, actions, rules)
    return DecodeResult(
        status="ok" if in_hand is not None else "needs_review",
        company=details.company,
        role=details.role,
        salary=details.salary,
        in_hand=in_hand,
        stated_pay=details.stated_pay,
        flags=run_flag_actions(details, actions, rules),
        warnings=details.warnings + salary_warnings + [READ_IT_YOURSELF],
    )


def parse_details(data: bytes) -> ParsedDetails:
    """Read everything we need from the letter in one place, before any decision."""
    document = read_pdf(data)
    if not has_text(document):
        return ParsedDetails(has_text=False, salary=ParsedSalary(), clauses=[], warnings=[])
    salary, warnings = parse_salary(document)
    no_salary = salary.ctc is None and salary.basic is None
    return ParsedDetails(
        has_text=True,
        company=find_company(document),
        role=find_role(document),
        salary=salary,
        clauses=find_clauses(document),
        stated_pay=find_stated_pay(document, load_rules()) if no_salary else [],
        warnings=warnings,
    )


def run_salary_action(details: ParsedDetails, actions: list[Action], rules: dict) -> tuple[InHand | None, list[str]]:
    """Calculate the in-hand salary, or explain what the user should check first."""
    if Action.CALCULATE_SALARY in actions:
        return calculate(to_salary_parts(details.salary), rules)
    if details.stated_pay:
        return None, [ONLY_STATED_PAY]
    return None, check_total(details.salary) + [CHECK_FIGURES]


def run_flag_actions(details: ParsedDetails, actions: list[Action], rules: dict) -> list[Flag]:
    """Judge only the clauses that decide() asked for."""
    flags = variable_flag(details.salary, rules) if Action.CHECK_VARIABLE in actions else []
    for clause, action in CLAUSE_ACTIONS.items():
        if action in actions:
            flags += clause_flags(details.clauses, clause, rules)
    return flags
