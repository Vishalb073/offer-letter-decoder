"""Checks that the salary read from the letter adds up."""

from fractions import Fraction

from app.calculator import load_rules
from app.models import ParsedSalary


def check_total(salary: ParsedSalary) -> list[str]:
    """Catch letters we misread: the parts should add up to the CTC."""
    missing = [name for name, amount in (("CTC", salary.ctc), ("basic pay", salary.basic)) if not amount]
    if missing:
        return [f"We could not find the {' or the '.join(missing)} in the letter."]

    parts = parts_total(salary)
    if is_close(parts, salary.ctc) or is_close(parts + salary.joining_bonus, salary.ctc):
        return []
    return [
        f"The salary parts add up to {format_rupees(parts)}, "
        f"but the CTC is {format_rupees(salary.ctc)}. Please check the figures."
    ]


def parts_total(salary: ParsedSalary) -> int:
    """Add the parts that make up CTC; employee PF is a deduction, so it is left out."""
    return (
        salary.basic + salary.hra + salary.special + salary.other + salary.employer_pf
        + salary.gratuity + salary.insurance + salary.variable
    )


def is_close(total: int, ctc: int) -> bool:
    """Allow small rounding differences between the parts and the CTC."""
    tolerance = Fraction(load_rules()["total_check"]["tolerance_percent"])
    return abs(total - ctc) * 100 <= ctc * tolerance


def format_rupees(amount: int) -> str:
    """Write 1234567 as ₹12,34,567, the way Indian readers expect."""
    sign = "-" if amount < 0 else ""
    digits = str(abs(amount))
    groups = [digits[-3:]]
    digits = digits[:-3]
    while digits:
        groups.insert(0, digits[-2:])
        digits = digits[:-2]
    return f"{sign}₹{','.join(groups)}"
