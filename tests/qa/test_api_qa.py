"""Round 4 QA: SPEC.md section 11 (API). Written from the spec, before seeing app/main.py."""
import os
from concurrent.futures import ThreadPoolExecutor

import pymupdf
import pytest
from fastapi.testclient import TestClient

import app.main as main
from tests.qa.letters import Letter
from tests.qa.test_pipeline_qa import fresher_letter

client = TestClient(main.app, raise_server_exceptions=False)
LIMIT = 5 * 1024 * 1024
SCANNED = "This looks like a scanned PDF. Please upload the original PDF from your company's email."
IN_HAND_A = dict(ctc_monthly=50_000, monthly_gross=42_000, employee_pf=3_000, professional_tax=200, income_tax=0, monthly_in_hand=38_800)
PARTS_A = dict(ctc=600_000, basic=300_000, hra=120_000, special=84_000, employer_pf=36_000, variable=60_000)


def upload(data, name="offer.pdf", kind="application/pdf"):
    return client.post("/decode", files={"file": (name, data, kind)})


def refused(response, status):
    """The right status with a plain message and nothing technical in it."""
    assert response.status_code == status, response.text[:300]
    detail = response.json()["detail"]
    assert set(response.json()) == {"detail"} and isinstance(detail, str) and 5 < len(detail) < 300
    assert not any(word in detail for word in ("Traceback", "pymupdf", "Exception", "Error(", ".py"))
    return detail


def pdf_of_size(size):
    """A real, valid letter of exactly this many bytes, filled up with an attachment."""
    padding = size - 20_000
    for _ in range(10):
        doc = pymupdf.open(stream=fresher_letter().bytes(), filetype="pdf")
        doc.embfile_add("fill.bin", os.urandom(padding))
        data = doc.tobytes()
        if len(data) == size:
            return data
        padding += size - len(data)
    raise AssertionError("could not build the test file")


# ================= /decode: success =================
def test_decode_ok():
    response = upload(fresher_letter().bytes())
    body = response.json()
    assert response.status_code == 200
    assert set(body) == {"status", "company", "role", "salary", "in_hand", "stated_pay", "flags", "warnings"}
    assert body["stated_pay"] == []
    assert (body["status"], body["company"], body["role"]) == ("ok", "Nilgiri Byte Works Pvt Ltd", "Associate Engineer")
    assert body["in_hand"] == dict(ctc_monthly=50_000, monthly_gross=42_500, employee_pf=2_400, professional_tax=200, income_tax=0, monthly_in_hand=39_900)
    assert {f["type"]: f["severity"] for f in body["flags"]} == dict(variable="info", notice="info", bond="high", relocation="warning")
    assert any("read" in w.lower() for w in body["warnings"])


def test_decode_needs_review_is_still_200():
    response = upload(Letter().lines("Dear Farah, welcome to the team.", "Your notice period will be 91 days.").bytes())
    body = response.json()
    assert response.status_code == 200 and body["status"] == "needs_review" and body["in_hand"] is None
    assert [f["severity"] for f in body["flags"]] == ["high"]


@pytest.mark.parametrize("name,kind", [("offer.txt", "text/plain"), ("photo.png", "image/png"), ("offer", "application/octet-stream"), ("../../etc/offer.pdf", "application/pdf"),
                                       ("\u092a\u0924\u094d\u0930 offer.PDF", "application/pdf"), ("a" * 300 + ".pdf", ""), ("offer.pdf", "nonsense")])
def test_real_pdf_with_a_wrong_name_or_type_is_accepted(name, kind):
    assert upload(fresher_letter().bytes(), name, kind).status_code == 200


# ================= /decode: refusals =================
def image(kind):
    return pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False).tobytes(kind)


@pytest.mark.parametrize("make", [lambda: b"", lambda: b"hello", lambda: b"%PDF-1.7\n", lambda: b"<html><body>Basic 4,80,000 CTC</body></html>", lambda: image("png"),
                                  lambda: image("jpg"), lambda: b"PK\x03\x04" + b"0" * 500, lambda: fresher_letter().bytes()[:60]],
                         ids=["empty", "text", "header only", "html", "png", "jpg", "zip", "cut short"])
def test_not_a_pdf_is_400_whatever_it_is_called(make):
    refused(upload(make()), 400)


def test_scanned_is_422_with_the_exact_message():
    scan = pymupdf.open()
    page = scan.new_page()
    page.insert_image(page.rect, pixmap=fresher_letter().doc[0].get_pixmap(dpi=80))
    assert refused(upload(scan.tobytes()), 422) == SCANNED


def test_password_protected_is_422():
    data = fresher_letter().bytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="qa-open", owner_pw="qa-own")
    assert "password" in refused(upload(data), 422).lower()


@pytest.mark.parametrize("pages,status", [(30, 200), (31, 422)])
def test_page_limit(pages, status):
    letter = fresher_letter()
    while len(letter.doc) < pages:
        letter.new_page()
    response = upload(letter.bytes())
    assert response.status_code == status
    if status == 422:
        assert "30" in refused(response, 422)


@pytest.mark.parametrize("extra,status", [(-1, 200), (0, 200), (1, 413)])
def test_five_mb_edge(extra, status):
    data = pdf_of_size(LIMIT + extra)
    assert len(data) == LIMIT + extra
    response = upload(data)
    assert response.status_code == status
    if status == 413:
        assert "5" in refused(response, 413)


def test_too_big_wins_over_not_a_pdf():
    refused(upload(b"x" * (LIMIT + 1)), 413)
    refused(upload(b"x" * (LIMIT * 6)), 413)


@pytest.mark.parametrize("send", [dict(), dict(files={"document": ("offer.pdf", b"x", "application/pdf")}), dict(data={"file": "just text"}), dict(json={"file": "x"})])
def test_missing_file_is_a_client_error(send):
    refused(client.post("/decode", **send), 422)


def test_wrong_method():
    assert client.get("/decode").status_code == 405 and client.get("/calculate").status_code == 405


# ================= /calculate =================
def test_calculate_example_a():
    response = client.post("/calculate", json=PARTS_A)
    body = response.json()
    assert response.status_code == 200 and set(body) == {"in_hand", "flags", "warnings"}
    assert body["in_hand"] == IN_HAND_A
    assert [(f["type"], f["severity"], f["quote"], f["page"]) for f in body["flags"]] == [("variable", "info", "", None)]  # exactly 10%
    assert not any("add up" in w.lower() for w in body["warnings"])


@pytest.mark.parametrize("variable,severity", [(0, None), (60_000, "info"), (60_001, "warning"), (120_000, "warning"), (120_001, "high")])
def test_calculate_variable_flag(variable, severity):
    body = client.post("/calculate", json=dict(ctc=600_000, basic=600_000 - variable, variable=variable)).json()
    assert [f["severity"] for f in body["flags"]] == ([severity] if severity else [])


def test_calculate_mismatch_still_calculates_and_warns_with_both_figures():
    response = client.post("/calculate", json={**PARTS_A, "ctc": 900_000})
    body = response.json()
    assert response.status_code == 200 and body["in_hand"] == {**IN_HAND_A, "ctc_monthly": 75_000}
    assert any("9,00,000" in w and "6,00,000" in w for w in body["warnings"])


def test_calculate_minimum_and_maximum():
    assert client.post("/calculate", json=dict(ctc=1, basic=1)).status_code == 200
    everything = dict.fromkeys([*PARTS_A, "other", "gratuity", "insurance", "joining_bonus", "employee_pf"], 1_000_000_000)
    assert client.post("/calculate", json=everything).status_code == 200


@pytest.mark.parametrize("change", [dict(ctc=0), dict(ctc=-1), dict(ctc=None), dict(basic=0), dict(basic=None), dict(hra=-1), dict(hra=None), dict(variable=1.5), dict(basic="abc"),
                                    dict(basic="3,00,000"), dict(ctc=True), dict(hra=False), dict(employee_pf=True), dict(ctc=1_000_000_001), dict(ctc=10 ** 400),
                                    dict(emplyer_pf=5), dict(period_unclear=False), dict(hra=[1]), dict(hra={})], ids=lambda c: f"{next(iter(c))}={str(next(iter(c.values())))[:12]}")
def test_calculate_invalid_values(change):
    response = client.post("/calculate", json={**PARTS_A, **change})
    assert response.status_code == 422 and "detail" in response.json()


@pytest.mark.parametrize("send", [dict(json={}), dict(json=[]), dict(json=None), dict(json=dict(ctc=600_000)), dict(json=dict(basic=300_000)), dict(content=b"{bad json"), dict(),
                                  dict(content=b'{"ctc": NaN, "basic": 300000}'), dict(content=b'{"ctc": Infinity, "basic": 300000}')])
def test_calculate_bad_bodies(send):
    response = client.post("/calculate", headers={"content-type": "application/json"}, **send)
    assert response.status_code == 422 and "detail" in response.json()


# ================= other routes =================
def test_health():
    response = client.get("/health")
    assert response.status_code == 200 and response.json() == {"status": "ok"}


def test_home_page():
    response = client.get("/")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html") and "<html" in response.text.lower()


def test_home_page_works_from_any_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert client.get("/").status_code == 200


def test_unknown_path():
    assert client.get("/nothing").status_code == 404


# ================= privacy and unexpected errors =================
@pytest.mark.parametrize("path", ["/decode", "/calculate"])
def test_unexpected_error_is_a_generic_500(path, monkeypatch, caplog, capfd):
    """Break the function behind each endpoint; the secret stands for letter text inside an error."""
    def broken(*args, **kwargs):
        raise RuntimeError("SECRET Arjun Rao 2,40,000")

    names = ("decode", "run_decode", "decode_letter", "pipeline") if path == "/decode" else ("calculate", "calculator")
    patched = False
    for holder in (main, getattr(main, "pipeline", None), getattr(main, "calculator", None)):
        for name in names:
            target = getattr(holder, name, None)
            # do not replace the endpoint function itself, only the work it calls
            if callable(target) and getattr(target, "__module__", "") != "app.main":
                monkeypatch.setattr(holder, name, broken)
                patched = True
    assert patched, "test setup: could not find the function to break"
    caplog.set_level(0)
    response = upload(fresher_letter().bytes()) if path == "/decode" else client.post(path, json=PARTS_A)
    assert response.status_code == 500 and isinstance(response.json()["detail"], str)
    seen = response.text + caplog.text + "".join(capfd.readouterr())
    assert "SECRET" not in seen and "Traceback" not in response.text and "RuntimeError" not in response.text


def test_letter_text_is_not_logged(caplog, capfd):
    caplog.set_level(0)
    upload(fresher_letter().bytes(), name="arjun-rao.pdf")
    seen = (caplog.text + "".join(capfd.readouterr())).lower()
    assert "arjun" not in seen and "2,40,000" not in seen


def test_nothing_is_written_to_the_working_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    upload(fresher_letter().bytes())
    assert list(tmp_path.iterdir()) == []


# ================= many requests at once =================
def numbered_letter(i):
    basic = 300_000 + i * 12_000
    letter = Letter().lines("Dear Farah, welcome to the team.").table([("Component", "Annual"), ("Basic", str(basic)), ("CTC", str(basic))])
    return letter.lines(f"Your notice period will be {i + 1} days.").bytes(), basic


def test_concurrent_requests_do_not_mix_letters():
    letters = [numbered_letter(i) for i in range(24)]
    with ThreadPoolExecutor(8) as pool:
        responses = list(pool.map(lambda item: upload(item[0]), letters))
    for i, (response, (_, basic)) in enumerate(zip(responses, letters)):
        body = response.json()
        assert response.status_code == 200 and body["salary"]["basic"] == basic and body["in_hand"]["monthly_gross"] == basic // 12
        assert f"{i + 1} days" in body["flags"][0]["quote"]


def test_bad_files_among_good_ones():
    good, _ = numbered_letter(1)
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda i: upload(good if i % 2 else b"junk").status_code, range(20)))
    assert codes == [400, 200] * 10
