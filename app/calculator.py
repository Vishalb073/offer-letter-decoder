"""Works out monthly in-hand salary. Every rate and limit comes from rules.json.

Money uses Decimal, not float. We keep yearly amounts exact, divide by 12 last, and round once.
"""

import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from app.models import InHand, SalaryParts

RULES_FILE = Path(__file__).with_name("rules.json")
MONTHS = 12


def load_rules() -> dict:
    """Read rules.json, so rates can change without touching code."""
    # parse_float keeps a future rate such as 4.5 exact.
    return json.loads(RULES_FILE.read_text(encoding="utf-8"), parse_float=Decimal)


def round_rupees(amount: Decimal) -> int:
    """Round half up, because Python's round() turns 2.5 into 2."""
    return int(amount.to_integral_value(rounding=ROUND_HALF_UP))


def monthly(yearly_amount: int | Decimal) -> int:
    """Turn a yearly amount into whole rupees per month."""
    return round_rupees(Decimal(yearly_amount) / MONTHS)


def percent_of(amount: int | Decimal, percent: int | Decimal) -> Decimal:
    """Take a percentage without using floats."""
    return Decimal(amount) * percent / 100


def monthly_employee_pf(parts: SalaryParts, pf_rules: dict) -> tuple[int, list[str]]:
    """Find the employee's PF deduction, using the best information the letter gives."""
    warnings = []
    rate = pf_rules["rate_percent"]

    if parts.employee_pf is not None:
        yearly_pf = parts.employee_pf
    elif parts.employer_pf > 0:
        yearly_pf = min(percent_of(parts.basic, rate), parts.employer_pf)
    else:
        ceiling = pf_rules["monthly_ceiling"]
        yearly_pf = percent_of(min(parts.basic, ceiling * MONTHS), rate)
        warnings.append(
            f"The letter does not mention PF, so we assumed {rate}% of basic pay, "
            f"counting at most ₹{ceiling:,} of basic a month."
        )

    if uses_old_pf_ceiling(parts, pf_rules):
        warnings.append(
            f"The employer PF looks based on the old PF ceiling of ₹{pf_rules['old_monthly_ceiling']:,} a month. "
            f"The ceiling rose to ₹{pf_rules['monthly_ceiling']:,} on {pf_rules['ceiling_changed_on']}, "
            "so the real PF deduction may be higher."
        )
    return monthly(yearly_pf), warnings


def uses_old_pf_ceiling(parts: SalaryParts, pf_rules: dict) -> bool:
    """Spot letters written with the PF ceiling that applied before it was raised."""
    return (
        parts.employee_pf is None
        and parts.employer_pf == pf_rules["old_ceiling_yearly_employer_pf"]
        and parts.basic > pf_rules["old_monthly_ceiling"] * MONTHS
    )


def monthly_professional_tax(yearly_gross: int, pt_rules: dict) -> tuple[int, list[str]]:
    """Find the state's professional tax, and mention that February costs more."""
    if yearly_gross < pt_rules["monthly_gross_from"] * MONTHS:
        return 0, []
    amount = pt_rules["monthly_amount"]
    february = pt_rules["february_amount"]
    note = (
        f"Professional tax is ₹{amount} a month but ₹{february} in February, "
        f"so February's in-hand pay is ₹{february - amount} lower."
    )
    return amount, [note]


def slab_tax(taxable: int, slabs: list[dict]) -> Decimal:
    """Add up the tax for each slab the income passes through."""
    tax = Decimal(0)
    for slab in slabs:
        if taxable > slab["from"]:
            top = taxable if slab["to"] is None else min(taxable, slab["to"])
            tax += percent_of(top - slab["from"], slab["rate_percent"])
    return tax


def tax_on_taxable_income(taxable: int, tax_rules: dict) -> Decimal:
    """Find yearly tax with rebate, marginal relief and cess, before any rounding."""
    limit = tax_rules["rebate_limit"]
    if taxable <= limit:
        return Decimal(0)
    # Marginal relief: tax can never be more than the income above the rebate limit.
    tax = min(slab_tax(taxable, tax_rules["slabs"]), Decimal(taxable - limit))
    return tax + percent_of(tax, tax_rules["cess_percent"])


def monthly_income_tax(yearly_gross: int, tax_rules: dict) -> tuple[int, list[str]]:
    """Find monthly income tax on fixed pay, and warn where surcharge would apply."""
    taxable = max(0, yearly_gross - tax_rules["standard_deduction"])
    warnings = []
    if taxable > tax_rules["surcharge_above"]:
        lakhs = tax_rules["surcharge_above"] // 100_000
        warnings.append(
            f"Taxable income is above ₹{lakhs} lakh. We do not include surcharge, "
            "so the real income tax will be higher."
        )
    return monthly(tax_on_taxable_income(taxable, tax_rules)), warnings


def extra_pay_warnings(parts: SalaryParts) -> list[str]:
    """Explain that pay left out of the monthly figure is still taxed."""
    if parts.variable == 0 and parts.joining_bonus == 0:
        return []
    return [
        "Variable pay and joining bonus are not in the monthly figure, but they are taxable too. "
        "Your tax may be higher in some months, or spread over the year."
    ]


def calculate(parts: SalaryParts, rules: dict) -> tuple[InHand, list[str]]:
    """Turn yearly salary parts into monthly in-hand pay, plus warnings for the user."""
    yearly_gross = parts.basic + parts.hra + parts.special + parts.other
    gross = monthly(yearly_gross)

    pf, pf_warnings = monthly_employee_pf(parts, rules["pf"])
    professional_tax, pt_warnings = monthly_professional_tax(yearly_gross, rules["professional_tax"])
    income_tax, tax_warnings = monthly_income_tax(yearly_gross, rules["income_tax"])

    left_over = gross - pf - professional_tax - income_tax
    deduction_warnings = []
    if left_over < 0:
        deduction_warnings.append(
            "The deductions are more than the monthly gross pay, so in-hand is shown as ₹0. "
            "Please check the salary figures."
        )

    in_hand = InHand(
        ctc_monthly=monthly(parts.ctc),
        monthly_gross=gross,
        employee_pf=pf,
        professional_tax=professional_tax,
        income_tax=income_tax,
        monthly_in_hand=max(0, left_over),
    )
    return in_hand, pf_warnings + pt_warnings + tax_warnings + extra_pay_warnings(parts) + deduction_warnings
