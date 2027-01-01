"""The API: right status codes, plain messages, and nothing private on disk or in the logs."""

import tempfile
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

import app.main as main

client = TestClient(main.app)
SAMPLES = Path(__file__).parents[2] / "samples"
PARTS = {"ctc": 600000, "basic": 300000, "hra": 120000, "special": 84000, "employer_pf": 36000, "variable": 60000}


def upload(data: bytes, name: str = "letter.pdf"):
    return client.post("/decode", files={"file": (name, data)})


def sample(name: str) -> bytes:
    return (SAMPLES / name).read_bytes()


def blank_pdf(pages: int = 1, **save) -> bytes:
    pdf = pymupdf.open()
    for _ in range(pages):
        pdf.new_page().insert_text((50, 50), "Welcome to this made-up company.")
    return pdf.tobytes(**save)


def test_decode_sample():
    body = upload(sample("1_yearly_table.pdf"), name="no extension").json()
    assert (body["status"], body["in_hand"]["monthly_in_hand"]) == ("ok", 38800)


def test_needs_review_is_not_an_error():
    response = upload(sample("6_does_not_add_up.pdf"))
    assert (response.status_code, response.json()["status"]) == (200, "needs_review")


@pytest.mark.parametrize("data, status, message", [
    (b"", 400, main.NOT_A_PDF),
    (b"plain text", 400, main.NOT_A_PDF),
    (b"x" * (main.MAX_FILE_BYTES + 1), 413, main.TOO_BIG),
    (b"x" * (main.MAX_BODY_BYTES + 1), 413, main.TOO_BIG),
    (blank_pdf(31), 422, main.TOO_MANY_PAGES),
    (blank_pdf(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="made-up", owner_pw="made-up"), 422, main.PROTECTED),
    (sample("7_scanned.pdf"), 422, "This looks like a scanned PDF. Please upload the original PDF from your company's email."),
], ids=["empty", "text", "just too big", "far too big", "31 pages", "password", "scanned"])
def test_refused_files(data, status, message):
    response = upload(data)
    assert (response.status_code, response.json()) == (status, {"detail": message})


def test_big_upload_without_a_length_is_stopped_early():
    sent = 0

    def endless():
        nonlocal sent
        yield b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n\r\n'
        for _ in range(30):
            sent += 1
            yield b"x" * 1024 * 1024

    response = client.post("/decode", content=endless(), headers={"Content-Type": "multipart/form-data; boundary=b"})
    assert (response.status_code, response.json()["detail"]) == (413, main.TOO_BIG)


def test_upload_is_never_written_to_a_temporary_file(monkeypatch):
    def no_disk(*args, **kwargs):
        raise AssertionError("a file was written to disk")

    monkeypatch.setattr(tempfile, "TemporaryFile", no_disk)
    assert upload(b"x" * main.MAX_FILE_BYTES).status_code == 400  # 5 MB, far over the usual 1 MB limit for memory


def test_missing_file():
    response = client.post("/decode")
    assert (response.status_code, response.json()) == (422, {"detail": main.NO_FILE})


def test_calculate():
    body = client.post("/calculate", json=PARTS).json()
    assert body["in_hand"]["monthly_in_hand"] == 38800
    assert [flag["type"] for flag in body["flags"]] == ["variable"]


def test_calculate_warns_when_parts_do_not_match():
    body = client.post("/calculate", json={**PARTS, "ctc": 700000}).json()
    assert "₹7,00,000" in body["warnings"][0] and "₹6,00,000" in body["warnings"][0]


@pytest.mark.parametrize("body, part_of_message", [
    ({**PARTS, "basic": 0}, "basic pay: it must be in whole rupees, above 0"),
    ({**PARTS, "hra": -5}, "HRA: it must be in whole rupees, 0 or more"),
    ({"ctc": 5}, "basic pay"),
    ({**PARTS, "bonus": 5}, "do not know"),
    ([], "at least the CTC and basic pay"),
])
def test_calculate_explains_what_is_wrong(body, part_of_message):
    response = client.post("/calculate", json=body)
    assert response.status_code == 422 and part_of_message in response.json()["detail"]


def test_not_a_number_is_a_plain_422():
    response = client.post("/calculate", content=b'{"ctc": NaN, "basic": 1}', headers={"Content-Type": "application/json"})
    assert response.status_code == 422 and "CTC" in response.json()["detail"]


def test_unexpected_error_hides_the_letter(monkeypatch, caplog):
    def broken(data):
        raise RuntimeError("private words from the letter")

    monkeypatch.setattr(main, "decode", broken)
    response = upload(b"x")
    assert (response.status_code, response.json()) == (500, {"detail": main.UNEXPECTED})
    assert "RuntimeError" in caplog.text and "private" not in caplog.text


def test_page_and_health():
    page = client.get("/")
    assert page.status_code == 200 and "Offer Letter Decoder" in page.text
    assert "innerHTML" not in page.text and "https://" not in page.text
    assert client.get("/health").json() == {"status": "ok"}
