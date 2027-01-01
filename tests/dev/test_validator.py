"""Developer tests for the check that the parts add up to the CTC."""

import pytest

from app.models import ParsedSalary
from app.validator import check_total, format_rupees


@pytest.mark.parametrize("basic, fine", [(990_000, True), (989_999, False), (1_010_000, True), (1_010_001, False)])
def test_one_percent_limit(basic, fine):
    assert (check_total(ParsedSalary(ctc=1_000_000, basic=basic)) == []) == fine


def test_joining_bonus_may_or_may_not_be_part_of_ctc():
    assert check_total(ParsedSalary(ctc=500_000, basic=500_000, joining_bonus=100_000)) == []
    assert check_total(ParsedSalary(ctc=600_000, basic=500_000, joining_bonus=100_000)) == []


def test_employee_pf_is_not_added():
    assert check_total(ParsedSalary(ctc=500_000, basic=500_000, employee_pf=60_000)) == []


def test_missing_figures_are_named():
    assert "CTC" in check_total(ParsedSalary(basic=1))[0]
    assert "basic" in check_total(ParsedSalary(ctc=1))[0]
    both = check_total(ParsedSalary())
    assert len(both) == 1 and "CTC" in both[0] and "basic" in both[0]


@pytest.mark.parametrize("amount, expected", [(0, "₹0"), (999, "₹999"), (100000, "₹1,00,000"), (12345678, "₹1,23,45,678")])
def test_format_rupees(amount, expected):
    assert format_rupees(amount) == expected
