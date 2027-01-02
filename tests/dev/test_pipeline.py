"""End to end: every sample PDF, and the errors that pass up to the API."""

from pathlib import Path

import pymupdf
import pytest

from app.pipeline import READ_IT_YOURSELF, SCANNED_MESSAGE, ScannedPdfError, decode, parse_details
from app.reader import InvalidPdfError, ProtectedPdfError, TooManyPagesError

SAMPLES = Path(__file__).parents[2] / "samples"

# file: company, role, ctc / 12, in-hand, {flag: (severity, page, start of quote)}
EXPECTED = {
    "1_yearly_table.pdf": ("Zorvane Softworks Private Limited", "Software Test Engineer", 50000, 38800, {
        "variable": ("info", None, ""),
        "notice": ("info", 1, "After confirmation, either party may end"),
    }),
    "2_monthly_and_annual_table.pdf": ("Quillmere Diagnostics Private Limited", "Senior QA Engineer", 80000, 70081, {
        "notice": ("warning", 1, "The notice period applicable to you is ninety (90) days"),
        "relocation": ("warning", 1, "However, you may be transferred"),
    }),
    "3_monthly_table_ctc_in_sentence.pdf": ("Brindlefox Retail Technologies LLP", "Automation Engineer", 60000, 55046, {
        "notice": ("info", 1, "Once you are confirmed"),
        "bond": ("high", 1, "You will sign a service agreement"),
    }),
    "4_label_lines.pdf": ("Tamarind Loop Logistics Private Limited", "Operations Analyst", 40000, 32774, {
        "variable": ("info", None, ""),
        "notice": ("info", 1, "The notice period is 30 days during probation and 45 days"),
        "bond": ("warning", 1, "If you resign within one year"),
        "relocation": ("warning", 1, "The company may depute you"),
    }),
    # Tax by hand: gross 18,66,624 - 75,000 = 17,91,624; slabs 1,20,000 + 20% of 1,91,624 = 1,58,325; + 4% cess; / 12 = 13,721.
    "5_higher_salary.pdf": ("Halcyon Marrow Analytics Private Limited", "Lead Data Engineer", 200000, 132031, {
        "variable": ("warning", None, ""),
        "notice": ("warning", 1, "After confirmation, you are required to give three months"),
        "bond": ("high", 1, "Should you choose to leave within eighteen (18) months"),
        "relocation": ("warning", 1, "You will be based in Bengaluru"),
    }),
    # Gross 9,48,912 / 12 = 79,076; less PF 3,000 and professional tax 200; no income tax below 12 lakh.
    "8_every_detail.pdf": ("Marigold Byteworks Private Limited", "Senior Test Engineer", 100000, 75876, {
        "variable": ("warning", None, ""),
        "notice": ("warning", 2, "The notice period will be 90 days"),
        "bond": ("high", 1, "If you leave before completing the service bond"),
        "relocation": ("warning", 2, "You may be transferred to any office"),
    }),
}


@pytest.mark.parametrize("name", EXPECTED)
def test_good_samples(name):
    company, role, ctc_monthly, in_hand, flags = EXPECTED[name]
    result = decode((SAMPLES / name).read_bytes())
    assert (result.status, result.company, result.role) == ("ok", company, role)
    assert (result.in_hand.ctc_monthly, result.in_hand.monthly_in_hand) == (ctc_monthly, in_hand)
    assert {flag.type: (flag.severity, flag.page) for flag in result.flags} == {k: v[:2] for k, v in flags.items()}
    for flag in result.flags:
        assert flag.quote.startswith(flags[flag.type][2])
        assert flag.type == "variable" or flag.quote.endswith(".")
    assert READ_IT_YOURSELF in result.warnings


def test_sample_that_does_not_add_up_needs_review_but_keeps_flags():
    result = decode((SAMPLES / "6_does_not_add_up.pdf").read_bytes())
    assert (result.status, result.in_hand, result.salary.ctc) == ("needs_review", None, 800000)
    assert [(flag.type, flag.severity) for flag in result.flags] == [("notice", "warning")]
    assert any("₹7,20,000" in warning and "₹8,00,000" in warning for warning in result.warnings)
    assert READ_IT_YOURSELF in result.warnings


def test_scanned_sample_has_its_own_error():
    data = (SAMPLES / "7_scanned.pdf").read_bytes()
    assert parse_details(data).has_text is False
    with pytest.raises(ScannedPdfError) as error:
        decode(data)
    assert str(error.value) == SCANNED_MESSAGE


def test_every_sample_is_covered():
    names = {path.name for path in SAMPLES.glob("*.pdf")}
    assert names == {*EXPECTED, "6_does_not_add_up.pdf", "7_scanned.pdf"}


def make_pdf(pages: int = 1, **save) -> bytes:
    pdf = pymupdf.open()
    for _ in range(pages):
        pdf.new_page().insert_text((50, 50), "A letter with enough text but no salary at all.")
    return pdf.tobytes(**save)


@pytest.mark.parametrize("data, error", [
    (b"", InvalidPdfError),
    (b"hello", InvalidPdfError),
    (make_pdf(pages=31), TooManyPagesError),
    (make_pdf(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="made-up", owner_pw="made-up"), ProtectedPdfError),
])
def test_reader_errors_pass_up(data, error):
    with pytest.raises(error):
        decode(data)


def test_letter_without_salary_needs_review():
    result = decode(make_pdf())
    assert (result.status, result.in_hand, result.flags) == ("needs_review", None, [])


def test_quote_across_real_pdf_pages():
    pdf = pymupdf.open()
    for lines in (["Welcome to the company, we are glad to have you with us here.", "Your services may be transferred to any"],
                  ["other branch of the company in India. Thank you."]):
        page = pdf.new_page()
        for number, line in enumerate(lines):
            page.insert_text((50, 60 + 15 * number), line)
        page.insert_text((50, 810), f"Page {page.number + 1} of 2")
    [flag] = decode(pdf.tobytes()).flags
    assert (flag.quote, flag.page) == ("Your services may be transferred to any other branch of the company in India.", 1)
