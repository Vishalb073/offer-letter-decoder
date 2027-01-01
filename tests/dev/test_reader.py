"""Developer tests for the PDF reader and the sample letters."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
import pytest

from app.models import Document
from app.reader import InvalidPdfError, ProtectedPdfError, TooManyPagesError, has_text, read_pdf
from app.salary_parser import parse_salary
from app.validator import check_total

SAMPLES = Path(__file__).parents[2] / "samples"


def make_pdf(pages=1, text="Hello, this is an offer letter.", **save_options):
    pdf = pymupdf.open()
    for _ in range(pages):
        pdf.new_page().insert_text((50, 50), text)
    return pdf.tobytes(**save_options)


@pytest.mark.parametrize("data", [b"", b"plain text", b"%PDF-1.7 rubbish", b"PK\x03\x04 a zip", make_pdf()[:300]])
def test_bad_files(data):
    with pytest.raises(InvalidPdfError):
        read_pdf(data)


@pytest.mark.parametrize("kind", ["png", "jpg"])
def test_pictures_are_not_pdfs(kind):
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 30, 30), False).tobytes(kind)
    with pytest.raises(InvalidPdfError):
        read_pdf(picture)


@pytest.mark.parametrize("text", ["<svg xmlns='http://www.w3.org/2000/svg'/>", "<html><body>Basic 5</body></html>"])
def test_web_files_are_not_pdfs(text):
    with pytest.raises(InvalidPdfError):
        read_pdf(text.encode())


def test_password_needed():
    locked = make_pdf(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="made-up", owner_pw="made-up-2")
    with pytest.raises(ProtectedPdfError):
        read_pdf(locked)


def test_pdf_that_only_limits_printing_can_be_read():
    limited = make_pdf(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="", owner_pw="made-up")
    assert "offer letter" in read_pdf(limited).pages[0]


def test_page_limit():
    assert len(read_pdf(make_pdf(pages=30)).pages) == 30
    with pytest.raises(TooManyPagesError):
        read_pdf(make_pdf(pages=31))


@pytest.mark.parametrize("pages, expected", [(["a" * 19], False), (["a " * 10, "b" * 10], True), (["  \n "], False)])
def test_has_text(pages, expected):
    assert has_text(Document(pages=pages, tables=[])) == expected


def test_many_threads_can_read_at_once():
    data = (SAMPLES / "2_monthly_and_annual_table.pdf").read_bytes()
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(read_pdf, [data] * 16))
    assert all(result == results[0] for result in results)


EXPECTED = {
    "1_yearly_table": dict(ctc=600000, basic=300000, hra=120000, special=84000, employer_pf=36000, variable=60000),
    "2_monthly_and_annual_table": dict(
        ctc=960000, basic=384000, hra=153600, special=308652, other=43200, employer_pf=46080, gratuity=18468,
        insurance=6000,
    ),
    "3_monthly_table_ctc_in_sentence": dict(
        ctc=720000, basic=288000, hra=115200, special=254952, other=26400, employer_pf=21600, gratuity=13848
    ),
    "4_label_lines": dict(
        ctc=480000, basic=192000, hra=76800, special=149929, employer_pf=23040, gratuity=9231, insurance=5000,
        variable=24000,
    ),
    "5_higher_salary": dict(
        ctc=2400000, basic=960000, hra=384000, special=462624, other=60000, employer_pf=115200, gratuity=46176,
        insurance=12000, variable=360000, joining_bonus=200000, employee_pf=115200,
    ),
}


@pytest.mark.parametrize("name", EXPECTED)
def test_sample_salary(name):
    document = read_pdf((SAMPLES / f"{name}.pdf").read_bytes())
    salary, warnings = parse_salary(document)
    assert salary.model_dump(exclude_defaults=True) == EXPECTED[name]
    assert warnings == []
    assert check_total(salary) == []


def test_samples_keep_the_rupee_sign_and_clauses():
    text = " ".join(read_pdf((SAMPLES / "1_yearly_table.pdf").read_bytes()).pages[0].split())
    assert "Your annual CTC will be ₹6,00,000." in text
    assert "either party may end this employment by giving 60 days notice in writing" in text


def test_sample_table_continues_on_the_next_page():
    tables = read_pdf((SAMPLES / "2_monthly_and_annual_table.pdf").read_bytes()).tables
    assert len(tables) == 3
    assert tables[1][0][0] == "Component" and tables[2][0][0] != "Component"


def test_sample_that_does_not_add_up():
    salary, _ = parse_salary(read_pdf((SAMPLES / "6_does_not_add_up.pdf").read_bytes()))
    message = check_total(salary)[0]
    assert "₹7,20,000" in message and "₹8,00,000" in message


def test_scanned_sample_has_no_text():
    assert not has_text(read_pdf((SAMPLES / "7_scanned.pdf").read_bytes()))
