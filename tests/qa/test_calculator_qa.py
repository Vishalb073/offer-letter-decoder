"""Independent QA tests for SPEC.md sections 4 and 5. Expected values are derived from the spec, not from the code."""
import copy
import math
import random
from fractions import Fraction as F

import pytest
from pydantic import ValidationError

from app import models as m
from app.calculator import calculate, load_rules

CAP = 1_000_000_000
AMOUNTS = ["ctc", "basic", "hra", "special", "other", "employer_pf", "gratuity",
           "insurance", "variable", "joining_bonus", "employee_pf"]
OPTIONAL = AMOUNTS[2:]


def run(basic, ctc=1_000_000, **kw):
    return calculate(m.SalaryParts(ctc=ctc, basic=basic, **kw), load_rules())


def for_taxable(taxable):
    """Gross = taxable + 75,000; employee PF stated as 0 to isolate tax."""
    return run(taxable + 75_000, employee_pf=0)


def has(warnings, *words):
    return any(any(w in text.lower() for w in words) for text in warnings)


def ceiling(w):
    return has(w, "ceiling", "15,000", "15000")


# ---------- independent oracle (exact fractions) ----------
def half_up(x):
    return math.floor(F(x) + F(1, 2))


def oracle(p):
    gross = p["basic"] + p.get("hra", 0) + p.get("special", 0) + p.get("other", 0)
    if p.get("employee_pf") is not None:
        pf = half_up(F(p["employee_pf"], 12))
    elif p.get("employer_pf", 0) > 0:
        pf = half_up(min(F(p["basic"], 100), F(p["employer_pf"], 12)))
    else:
        pf = half_up(min(F(p["basic"], 100), F(3000)))
    pt = 200 if gross >= 300_000 else 0
    t = max(0, gross - 75_000)
    # closed-form cumulative tax: 60k at 12L, 1.2L at 16L, 2L at 20L, 3L at 24L
    if t <= 1_200_000:
        tax = F(0)
    else:
        if t <= 1_600_000:
            tax = 60_000 + F(15 * (t - 1_200_000), 100)
        elif t <= 2_000_000:
            tax = 120_000 + F(20 * (t - 1_600_000), 100)
        elif t <= 2_400_000:
            tax = 200_000 + F(25 * (t - 2_000_000), 100)
        else:
            tax = 300_000 + F(30 * (t - 2_400_000), 100)
        tax = min(tax, F(t - 1_200_000))
    it = half_up(tax * F(104, 100) / 12)
    g = half_up(F(gross, 12))
    return dict(ctc_monthly=half_up(F(p["ctc"], 12)), monthly_gross=g, employee_pf=pf,
                professional_tax=pt, income_tax=it, monthly_in_hand=max(0, g - pf - pt - it))


# ---------- spec examples ----------
def test_example_a():
    ih, w = run(300_000, ctc=600_000, hra=120_000, special=84_000, employer_pf=36_000, variable=60_000)
    assert ih.model_dump() == dict(ctc_monthly=50_000, monthly_gross=42_000, employee_pf=3_000,
                                   professional_tax=200, income_tax=0, monthly_in_hand=38_800)
    assert not has(w, "assum") and not has(w, "surcharge") and not ceiling(w) and not has(w, "exceed")


def test_example_b():
    assert for_taxable(1_210_000)[0].income_tax == 867  # 10,400 / 12 = 866.67


def test_example_c():
    assert for_taxable(1_200_000)[0].income_tax == 0


# ---------- income tax ----------
@pytest.mark.parametrize("taxable,monthly_tax", [
    (400_000, 0), (400_001, 0), (800_000, 0), (800_001, 0), (1_199_999, 0),
    (1_200_001, 0),       # Rs 1.04 a year
    (1_200_005, 0),       # 5.20/12 = 0.43
    (1_200_006, 1),       # 6.24/12 = 0.52
    (1_200_075, 7),       # 78/12 = 6.5 -> half up (banker's gives 6)
    (1_270_000, 6_067),   # relief 70,000 (slab would be 70,500)
    (1_270_588, 6_118),   # last rupee of relief
    (1_270_589, 6_118),   # slab 70,588.35
    (1_272_000, 6_136),   # slab 70,800 (relief formula would give 6,240)
    (1_300_000, 6_500),   # slab 75,000
    (1_600_000, 10_400), (1_600_100, 10_402),
    (2_000_000, 17_333), (2_000_100, 17_336),
    (2_400_000, 26_000), (2_400_100, 26_003),
    (5_000_000, 93_600), (5_000_001, 93_600),
])
def test_monthly_income_tax(taxable, monthly_tax):
    assert for_taxable(taxable)[0].income_tax == monthly_tax


@pytest.mark.parametrize("gross", [1, 74_999, 75_000, 75_001])
def test_gross_around_standard_deduction_has_no_tax(gross):
    assert run(gross, employee_pf=0)[0].income_tax == 0


@pytest.mark.parametrize("taxable,expected", [(4_999_999, False), (5_000_000, False), (5_000_001, True)])
def test_surcharge_warning(taxable, expected):
    assert has(for_taxable(taxable)[1], "surcharge") is expected


# ---------- professional tax ----------
@pytest.mark.parametrize("gross,pt", [
    (299_988, 0),   # 24,999 a month
    (299_999, 0),   # rounds to 25,000 for display but is below the limit
    (300_000, 200), (300_001, 200)])
def test_professional_tax_limit(gross, pt):
    assert run(gross, employee_pf=0)[0].professional_tax == pt


def test_professional_tax_uses_all_fixed_pay_not_basic():
    ih, _ = run(100_000, hra=100_000, special=50_000, other=50_000, employee_pf=0)
    assert (ih.monthly_gross, ih.professional_tax) == (25_000, 200)


def test_february_note_when_professional_tax_applies():
    assert has(run(600_000)[1], "february")


# ---------- employee PF ----------
@pytest.mark.parametrize("stated,pf", [(0, 0), (5, 0), (6, 1), (30, 3), (21_600, 1_800), (60_000, 5_000)])
def test_pf_stated_wins(stated, pf):
    ih, w = run(600_000, employer_pf=36_000, employee_pf=stated)
    assert ih.employee_pf == pf
    assert not has(w, "assum")


@pytest.mark.parametrize("basic,employer,pf", [
    (600_000, 21_600, 1_800), (600_000, 72_000, 6_000), (600_000, 72_001, 6_000),
    (600_000, 90_000, 6_000),   # full PF is lower
    (600_000, 30, 3),           # 2.5 half up
    (600_000, 1, 0),
    (450, 1_000_000, 5),        # 4.5 half up
])
def test_pf_from_employer(basic, employer, pf):
    ih, w = run(basic, employer_pf=employer)
    assert ih.employee_pf == pf
    assert not has(w, "assum")


@pytest.mark.parametrize("basic,pf", [
    (250, 3), (180_000, 1_800), (299_900, 2_999), (300_000, 3_000), (300_100, 3_000), (1_200_000, 3_000)])
def test_pf_assumed(basic, pf):
    ih, w = run(basic)
    assert ih.employee_pf == pf
    assert has(w, "assum")


@pytest.mark.parametrize("basic,employer,stated,expected", [
    (180_001, 21_600, None, True), (600_000, 21_600, None, True),
    (180_000, 21_600, None, False), (179_999, 21_600, None, False),
    (600_000, 21_599, None, False), (600_000, 21_601, None, False), (600_000, 0, None, False),
    (600_000, 21_600, 21_600, False), (600_000, 21_600, 0, False)])
def test_pf_ceiling_warning(basic, employer, stated, expected):
    _, w = run(basic, employer_pf=employer, employee_pf=stated)
    # the "assumed" warning may legitimately mention a ceiling, so leave it out
    assert ceiling([x for x in w if "assum" not in x.lower()]) is expected


# ---------- rounding and totals ----------
@pytest.mark.parametrize("yearly,monthly", [(5, 0), (6, 1), (17, 1), (18, 2), (30, 3), (600_005, 50_000), (600_006, 50_001)])
def test_half_up_on_ctc_and_gross(yearly, monthly):
    ih, _ = run(yearly, ctc=yearly, employee_pf=0)
    assert (ih.ctc_monthly, ih.monthly_gross) == (monthly, monthly)


def test_non_monthly_parts_do_not_change_in_hand():
    base, _ = run(600_000, employee_pf=36_000)
    more, _ = run(600_000, employee_pf=36_000, employer_pf=50_000, gratuity=28_000, insurance=9_000,
                  variable=900_000, joining_bonus=500_000)
    assert base == more


@pytest.mark.parametrize("field", ["hra", "special", "other"])
def test_fixed_parts_count_in_gross(field):
    assert run(120_000, employee_pf=0, **{field: 12_000})[0].monthly_gross == 11_000


def test_deductions_above_gross():
    ih, w = run(120_000, employee_pf=240_000)
    assert (ih.monthly_gross, ih.employee_pf, ih.monthly_in_hand) == (10_000, 20_000, 0)
    assert has(w, "exceed", "more than", "higher than", "greater than", "above")


def test_deductions_equal_to_gross_is_zero_without_warning():
    ih, w = run(120_000, employee_pf=120_000)
    assert ih.monthly_in_hand == 0 and w == []


def test_deductions_one_rupee_above_gross_warns():
    ih, w = run(120_000, employee_pf=120_012)
    assert ih.monthly_in_hand == 0 and len(w) == 1


def test_every_field_at_the_cap():
    p = dict.fromkeys(AMOUNTS, CAP)
    assert calculate(m.SalaryParts(**p), load_rules())[0].model_dump() == oracle(p)


def test_random_salaries_match_oracle():
    rng, rules = random.Random(20261231), load_rules()
    for _ in range(5_000):
        top = rng.choice([1_000, 400_000, 1_500_000, 4_000_000, CAP])
        p = dict(ctc=rng.randint(1, top), basic=rng.randint(1, top), hra=rng.randint(0, top),
                 special=rng.randint(0, top // 2), other=rng.randint(0, top // 4),
                 employer_pf=rng.choice([0, 21_600, rng.randint(0, top // 5)]),
                 employee_pf=rng.choice([None, None, rng.randint(0, top // 5)]))
        assert calculate(m.SalaryParts(**p), rules)[0].model_dump() == oracle(p), p


# ---------- rules ----------
def test_calculate_does_not_change_its_inputs_and_is_repeatable():
    rules = load_rules()
    before, p = copy.deepcopy(rules), m.SalaryParts(ctc=3_000_000, basic=2_000_000)
    first = calculate(p, rules)
    assert calculate(p, rules) == first and rules == before


def test_rules_load_from_any_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert isinstance(load_rules(), dict)


# ---------- SalaryParts validation ----------
def build(**changes):
    return m.SalaryParts(**{"ctc": 600_000, "basic": 300_000, **changes})


@pytest.mark.parametrize("field", ["ctc", "basic"])
def test_required_fields(field):
    data = {"ctc": 600_000, "basic": 300_000}
    del data[field]
    with pytest.raises(ValidationError):
        m.SalaryParts(**data)


@pytest.mark.parametrize("field", ["ctc", "basic"])
@pytest.mark.parametrize("bad", [0, -1, None])
def test_ctc_and_basic_must_be_positive(field, bad):
    with pytest.raises(ValidationError):
        build(**{field: bad})


@pytest.mark.parametrize("field", OPTIONAL)
def test_other_fields_zero_ok_negative_rejected(field):
    assert getattr(build(**{field: 0}), field) == 0
    with pytest.raises(ValidationError):
        build(**{field: -1})


@pytest.mark.parametrize("field", AMOUNTS)
def test_amount_cap(field):
    assert getattr(build(**{field: CAP}), field) == CAP
    with pytest.raises(ValidationError):
        build(**{field: CAP + 1})


@pytest.mark.parametrize("field", AMOUNTS)
@pytest.mark.parametrize("bad", ["abc", "", "3,00,000", 1.5, float("nan"), float("inf"), [1], {}, 10**400])
def test_wrong_types_rejected(field, bad):
    with pytest.raises(ValidationError):
        build(**{field: bad})


def test_defaults():
    p = build()
    assert p.employee_pf is None
    assert all(getattr(p, f) == 0 for f in OPTIONAL if f != "employee_pf")


# ---------- other models ----------
def test_parsed_salary_defaults():
    s = m.ParsedSalary()
    assert s.ctc is None and s.basic is None and s.employee_pf is None
    assert all(getattr(s, f) == 0 for f in OPTIONAL if f != "employee_pf")


def test_model_fields_match_spec():
    fields = {
        m.Document: "pages tables", m.ParsedSalary: " ".join(AMOUNTS) + " period_unclear", m.SalaryParts: " ".join(AMOUNTS),
        m.ClauseHit: "type quote page days months amount",
        m.ParsedDetails: "has_text company role salary clauses stated_pay warnings",
        m.InHand: "ctc_monthly monthly_gross employee_pf professional_tax income_tax monthly_in_hand",
        m.Flag: "type severity message quote page", m.CalculateResult: "in_hand flags warnings",
        m.DecodeResult: "status company role salary in_hand stated_pay flags warnings"}
    for model, names in fields.items():
        assert set(model.model_fields) == set(names.split()), model.__name__


def test_literals_and_page_are_checked():
    m.Flag(type="variable", severity="info", message="x", quote="", page=None)
    m.ClauseHit(type="bond", quote="x", page=1, days=None, months=None, amount=None)
    for make in (lambda: m.Flag(type="other", severity="info", message="x", quote="", page=None),
                 lambda: m.Flag(type="bond", severity="low", message="x", quote="", page=None),
                 lambda: m.ClauseHit(type="variable", quote="x", page=1, days=None, months=None, amount=None),
                 lambda: m.ClauseHit(type="bond", quote="x", page=0, days=None, months=None, amount=None),
                 lambda: m.DecodeResult(status="done", company=None, role=None, salary=m.ParsedSalary(),
                                        in_hand=None, flags=[], warnings=[])):
        with pytest.raises(ValidationError):
            make()


# ---------- added after reading the rules.json layout: numbers must really come from the rules ----------
@pytest.mark.parametrize("path,value,field,expected", [
    (("pf", "rate_percent"), 10, "employee_pf", 2_500),
    (("pf", "monthly_ceiling"), 15_000, "employee_pf", 1_800),
    (("professional_tax", "monthly_amount"), 250, "professional_tax", 250),
    (("professional_tax", "monthly_gross_from"), 200_000, "professional_tax", 0),
    (("income_tax", "cess_percent"), 0, "income_tax", 6_250),
    (("income_tax", "rebate_limit"), 1_300_000, "income_tax", 0),
    (("income_tax", "standard_deduction"), 0, "income_tax", 7_475),  # 86,250 x 1.04 / 12
])
def test_changing_a_rule_changes_the_result(path, value, field, expected):
    rules = copy.deepcopy(load_rules())
    rules[path[0]][path[1]] = value
    parts = m.SalaryParts(ctc=1_500_000, basic=1_375_000)  # taxable 13,00,000
    assert getattr(calculate(parts, rules)[0], field) == expected


def test_example_b_yearly_tax_is_exact():
    from app.calculator import tax_on_taxable_income
    assert tax_on_taxable_income(1_210_000, load_rules()["income_tax"]) == 10_400
