"""Letters that give pay only in a sentence. All letters here are made up."""
import pymupdf
import pytest

from app.calculator import load_rules
from app.details import find_company
from app.models import Document
from app.pipeline import decode
from app.reader import repair_letters
from app.stated_pay import find_stated_pay


def pays(text):
    found = find_stated_pay(Document(pages=[text], tables=[]), load_rules())
    return [(pay.label, pay.monthly_gross) for pay in found]


@pytest.mark.parametrize("text, expected", [
    ("You will receive a stipend of INR 12,500 per month.", [("Stipend", 12500)]),
    ("During the Training Phase, you will be paid a monthly salary of Rs. 28.5K.", [("Training Phase", 28500)]),
    ("Your compensation will be Rs. 40 thousand per month.", [("Compensation", 40000)]),
    ("Your annual salary will be INR 6,00,000.", [("Salary", 50000)]),
    ("We offer you a package of Rs. 4.8 LPA.", [("Package", 40000)]),
    ("During the internship you will get a stipend of Rs. 15,000 per month and a salary of Rs. 35,000 per month after it.",
     [("Internship", 15000), ("Internship", 35000)]),
    ("Your monthly pay will be Rs. 27,000.", [("Pay", 27000)]),
    # other money, or not clear enough
    ("Your salary will be Rs. 30,000.", []),
    ("You are liable to pay the bond, a salary of Rs. 50,000 per month.", []),
    ("Your previous salary was Rs. 20,000 per month.", []),
    ("If you leave, you pay a salary of Rs. 20,000 per month.", []),
    ("You will pay Rs. 2,000 per month for canteen food.", []),
    ("Our analysts earn a salary of Rs. 90,000 per month.", []),
])
def test_reads_stated_pay(text, expected):
    assert pays(text) == expected


def test_estimate_without_and_with_pf():
    pay = find_stated_pay(Document(pages=["You will receive a salary of Rs. 30K per month."], tables=[]), load_rules())[0]
    assert (pay.professional_tax, pay.income_tax, pay.monthly_in_hand) == (200, 0, 29800)
    assert (pay.most_pf, pay.in_hand_with_pf) == (3000, 26800)  # PF counts at most 25,000 of pay


def test_whole_letter():
    pdf = pymupdf.open()
    pdf.new_page().insert_text((50, 60), [
        "LETTER OF OFFER", "Dear Asha,", "We are pleased to invite you to join Quillfern Labs.",
        "Your deployment will be at one of the following cities: Pune and Chennai.", "",
        "During the Learning Phase, you will receive a stipend of INR 14K per month.", "",
        "During the Project Phase, you will receive a monthly compensation of INR 32.5K per month.", "",
        "Meera Rao", "Quillfern Labs Private Limited"])
    result = decode(pdf.tobytes())
    assert result.company == "Quillfern Labs Private Limited"
    assert [(pay.label, pay.monthly_gross, pay.monthly_in_hand) for pay in result.stated_pay] == [
        ("Learning Phase", 14000, 14000), ("Project Phase", 32500, 32300)]
    assert result.status == "needs_review" and result.in_hand is None
    assert [flag.type for flag in result.flags] == ["relocation"]


def test_two_company_lines_are_not_guessed():
    assert find_company(Document(pages=["a\n" * 6 + "Alder Foods Limited\nBirch Motors Limited"], tables=[])) is None


def test_repairs_joined_letters():
    assert repair_letters("the oàer, beneÕts, eÞcient, Õrst, workÖow") == "the offer, benefits, efficient, first, workflow"
    assert repair_letters("voilà, 5 Ö") == "voilà, 5 Ö"
