"""Developer tests for the calculator. Expected values are worked out by hand from SPEC.md."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.calculator import calculate, load_rules, round_rupees, tax_on_taxable_income
from app.models import SalaryParts

RULES = load_rules()


def run(**amounts):
    """Calculate with a default ctc, so each test only names the amounts it cares about."""
    return calculate(SalaryParts(**{"ctc": 1_000_000, **amounts}), RULES)


def has_warning(warnings, text):
    return any(text in warning for warning in warnings)


def test_example_a():
    in_hand, warnings = run(
        ctc=600000, basic=300000, hra=120000, special=84000, employer_pf=36000, variable=60000
    )
    assert in_hand.model_dump() == {
        "ctc_monthly": 50000,
        "monthly_gross": 42000,
        "employee_pf": 3000,
        "professional_tax": 200,
        "income_tax": 0,
        "monthly_in_hand": 38800,
    }
    assert len(warnings) == 2
    assert has_warning(warnings, "February") and has_warning(warnings, "taxable too")


@pytest.mark.parametrize(
    "taxable, expected",
    [
        (0, "0"),
        (1_200_000, "0"),  # example C
        (1_200_001, "1.04"),
        (1_210_000, "10400"),  # example B
        (1_270_000, "72800"),  # relief 70,000 is still below slab tax 70,500
        (1_271_000, "73476"),  # slab tax 70,650 is now below relief 71,000
        (1_600_000, "124800"),
        (2_000_000, "208000"),
        (2_400_000, "312000"),
        (3_000_000, "499200"),
    ],
)
def test_yearly_tax(taxable, expected):
    assert tax_on_taxable_income(taxable, RULES["income_tax"]) == Decimal(expected)


def test_standard_deduction_and_monthly_tax():
    assert run(basic=1_275_000)[0].income_tax == 0
    assert run(basic=1_285_000)[0].income_tax == 867  # 10,400 / 12 = 866.67


@pytest.mark.parametrize("amount, expected", [("2.4", 2), ("2.5", 3), ("3.5", 4), ("0", 0)])
def test_round_half_up(amount, expected):
    assert round_rupees(Decimal(amount)) == expected


def test_monthly_amounts_round_half_up():
    in_hand, _ = run(ctc=600_006, basic=120_006, employee_pf=30)
    assert (in_hand.ctc_monthly, in_hand.monthly_gross, in_hand.employee_pf) == (50001, 10001, 3)


@pytest.mark.parametrize(
    "amounts, expected",
    [
        ({"basic": 600000, "employee_pf": 21600, "employer_pf": 72000}, 1800),  # stated wins
        ({"basic": 600000, "employee_pf": 0, "employer_pf": 72000}, 0),  # stated as zero
        ({"basic": 600000, "employer_pf": 36000}, 3000),  # employer amount is lower
        ({"basic": 300000, "employer_pf": 72000}, 3000),  # 12% of basic is lower
        ({"basic": 240000}, 2400),  # assumed, under the ceiling
        ({"basic": 600000}, 3000),  # assumed, capped at the ceiling
    ],
)
def test_employee_pf(amounts, expected):
    in_hand, warnings = run(**amounts)
    assert in_hand.employee_pf == expected
    was_assumed = "employee_pf" not in amounts and "employer_pf" not in amounts
    assert has_warning(warnings, "assumed") == was_assumed


@pytest.mark.parametrize(
    "basic, employer_pf, expected",
    [(180_001, 21600, True), (180_000, 21600, False), (300_000, 21601, False)],
)
def test_old_pf_ceiling_warning(basic, employer_pf, expected):
    _, warnings = run(basic=basic, employer_pf=employer_pf)
    assert has_warning(warnings, "old PF ceiling") == expected


@pytest.mark.parametrize("gross, expected", [(299_999, 0), (300_000, 200)])
def test_professional_tax_limit(gross, expected):
    in_hand, warnings = run(basic=gross)
    assert in_hand.professional_tax == expected
    assert has_warning(warnings, "February") == (expected > 0)


@pytest.mark.parametrize("gross, expected", [(5_075_000, False), (5_075_001, True)])
def test_surcharge_warning(gross, expected):
    assert has_warning(run(basic=gross)[1], "surcharge") == expected


def test_other_is_paid_monthly_but_company_costs_are_not():
    base = run(basic=300000, employer_pf=36000)[0]
    with_costs = run(
        basic=300000, employer_pf=36000, gratuity=1, insurance=2, variable=3, joining_bonus=4
    )[0]
    assert with_costs == base
    assert run(basic=300000, employer_pf=36000, other=12000)[0].monthly_gross == base.monthly_gross + 1000


def test_old_pf_ceiling_warning_is_skipped_when_employee_pf_is_stated():
    _, warnings = run(basic=300_000, employer_pf=21600, employee_pf=21600)
    assert not has_warning(warnings, "old PF ceiling")


@pytest.mark.parametrize("extra, expected", [({}, False), ({"variable": 1}, True), ({"joining_bonus": 1}, True)])
def test_extra_pay_warning(extra, expected):
    assert has_warning(run(basic=300_000, **extra)[1], "taxable too") == expected


@pytest.mark.parametrize("employee_pf, expected", [(12000, False), (12012, True), (120000, True)])
def test_in_hand_is_never_negative_and_warns(employee_pf, expected):
    in_hand, warnings = run(basic=12000, employee_pf=employee_pf)
    assert in_hand.monthly_in_hand == 0
    assert has_warning(warnings, "more than the monthly gross") == expected


@pytest.mark.parametrize(
    "bad", [{"ctc": 0}, {"ctc": 1_000_000_001}, {"basic": 0}, {"hra": -1}, {"employee_pf": -1},
     {"hra": True}, {"basic": True}, {"employee_pf": False}, {"bonus": 5}]
)
def test_salary_parts_rejects_bad_amounts(bad):
    with pytest.raises(ValidationError):
        SalaryParts(**{"ctc": 600000, "basic": 300000, **bad})


@pytest.mark.parametrize("field", SalaryParts.model_fields)
def test_every_amount_is_capped_at_100_crore(field):
    amounts = {"ctc": 600000, "basic": 300000}
    SalaryParts(**{**amounts, field: 1_000_000_000})
    with pytest.raises(ValidationError):
        SalaryParts(**{**amounts, field: 1_000_000_001})
