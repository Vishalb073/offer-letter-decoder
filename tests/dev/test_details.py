"""Company and role: right when clear, None when not."""

import pytest

from app.details import find_company, find_role
from app.models import Document


def letter(*lines: str) -> Document:
    return Document(pages=["\n".join(lines)], tables=[])


@pytest.mark.parametrize("lines, company", [
    (["ACME ROBOTICS PVT. LTD.", "Offer"], "ACME ROBOTICS PVT. LTD."),
    (["Date: 3 Jan", "Kaveri Looms (India) Limited"], "Kaveri Looms (India) Limited"),
    (["Hello", "We are happy to make this offer from Lumen & Co. Pvt Ltd to you."], "Lumen & Co. Pvt Ltd"),
    (["Hello", "You will join", "Nimbus Labs Inc. as a Data Scientist."], "Nimbus Labs Inc."),
    (["Hello", "Your employment with Vela Foods Limited. It starts soon."], "Vela Foods Limited"),
    (["a", "b", "c", "d", "e", "Signed Name Limited"], "Signed Name Limited"),
    (["Hello", "This ends your previous employment with Old Place Pvt Ltd."], None),
    (["Our working time is limited"], None),
    (["Hello", "join us soon"], None),
    (["Very " * 20 + "Long Name Limited"], None),
])
def test_company(lines, company):
    assert find_company(letter(*lines)) == company


@pytest.mark.parametrize("line, role", [
    ("We offer you the role of Quality Lead in our Pune team.", "Quality Lead"),
    ("We offer you the position of Manager - Finance, reporting to the Director.", "Manager - Finance"),
    ("Designation: Senior SDET", "Senior SDET"),
    ("Position : QA Engineer   Location : Pune", "QA Engineer"),
    ("You will join us as an Associate Product Manager at a CTC of 6 LPA.", "Associate Product Manager"),
    ("As a condition of this offer, and as a Result of checks, please sign.", None),
    ("You hold a position of trust.", None),
    ("This is a Position of Trust and Confidence.", None),
    ("Please sign as a token of acceptance.", None),
    ("Accepted by: A B\nDesignation: Director", None),
])
def test_role(line, role):
    assert find_role(letter(line)) == role


def test_empty_document_gives_none():
    empty = Document(pages=[], tables=[])
    assert find_company(empty) is None and find_role(empty) is None
