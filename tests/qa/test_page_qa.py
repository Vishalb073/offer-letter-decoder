"""Round 4 QA: SPEC.md section 12 (the page), in a real browser against a real server. Skipped without Playwright."""
import json
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pymupdf
import pytest

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
from tests.qa.letters import Letter  # noqa: E402
from tests.qa.test_pipeline_qa import fresher_letter  # noqa: E402

ROOT = Path(__file__).parents[2]
SAMPLES = sorted((ROOT / "samples").glob("*.pdf"))
PDF = "application/pdf"


def start_server(port):
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"], cwd=ROOT)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(100):
        try:
            opener.open(f"http://127.0.0.1:{port}/health", timeout=1)
            return process
        except OSError:
            time.sleep(0.1)
    process.kill()
    raise RuntimeError("the server did not start")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server():
    port = free_port()
    process = start_server(port)
    yield f"http://127.0.0.1:{port}"
    process.terminate()
    process.wait(10)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            chromium = p.chromium.launch()
        except sync_api.Error as error:
            pytest.skip(f"Chromium is not available: {str(error)[:80]}")
        yield chromium
        chromium.close()


@pytest.fixture
def page(browser, server):
    context = browser.new_context(viewport={"width": 1200, "height": 900})
    tab = context.new_page()
    tab.problems = []
    tab.on("pageerror", lambda e: tab.problems.append(str(e)))
    tab.on("dialog", lambda d: (tab.problems.append("dialog"), d.dismiss()))
    tab.goto(server)
    yield tab
    context.close()
    assert tab.problems == []


def upload(page, data, name="offer.pdf", kind=PDF, wait="#answer"):
    page.set_input_files("#file", {"name": name, "mimeType": kind, "buffer": data})
    page.locator(wait).wait_for(state="visible")


def decode_upload(page, data):
    """Upload and return the API's own answer, to compare with what is shown."""
    with page.expect_response("**/decode") as info:
        page.set_input_files("#file", {"name": "offer.pdf", "mimeType": PDF, "buffer": data})
    page.locator("#answer").wait_for(state="visible")
    return info.value.json()


def inr(n):
    """Indian grouping, written independently of the page and the app."""
    s = str(n)
    head, tail = s[:-3], s[-3:]
    return "\u20b9" + (re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head) + "," + tail if head else tail)


def ledger(page):
    rows = {}
    for row in page.locator("#ledger tr").all():
        name = row.locator("th > span").evaluate("e => [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join('')")
        rows[name.replace("Less: ", "")] = int(re.sub(r"\D", "", row.locator("td").inner_text()))
    return rows


def fill(page, **values):
    if not page.locator("#figures").evaluate("e => e.open"):
        page.locator("summary").click()
    for name, value in values.items():
        page.fill(f"#{name}", value)


def calculate(page):
    with page.expect_response("**/calculate") as info:
        page.click("#calculate")
    page.wait_for_function("document.getElementById('loading').hidden")
    return info.value


def sent(response):
    return json.loads(response.request.post_data)


def problem(page, box="#upload-problem"):
    page.locator(f"{box} .problem").wait_for(state="visible")
    text = page.locator(box).inner_text()
    assert not re.search(r"\b(4\d\d|500|JSON|undefined|null|TypeError|\[object)", text), text
    return text


# ================= samples =================
@pytest.mark.parametrize("path", [p for p in SAMPLES if "scanned" not in p.name], ids=lambda p: p.stem)
def test_sample_shows_what_the_api_said(page, path):
    api = decode_upload(page, path.read_bytes())
    assert page.locator("#offer").inner_text() == " at ".join(x for x in (api["role"], api["company"]) if x)
    text = page.locator("main").inner_text()
    for flag in api["flags"]:
        card = page.locator(".flag", has_text=flag["message"])
        assert {"high": "High risk", "warning": "Warning", "info": "Info"}[flag["severity"]] in card.inner_text()
        assert flag["quote"] in card.inner_text()
    assert page.locator(".flag").count() == len(api["flags"])
    assert all(w in text for w in api["warnings"])
    for name, value in api["salary"].items():
        if name != "period_unclear":
            assert page.input_value(f"#{name}") == ("" if value is None else inr(value)[1:])
    money = api["in_hand"]
    if money is None:
        assert page.locator("#review").is_visible() and page.locator("#money").is_hidden() and page.locator("#ctc").is_visible()
        return
    assert page.locator("#expected").inner_text() == inr(money["ctc_monthly"])
    assert page.locator("#in-hand").inner_text() == inr(money["monthly_in_hand"])
    rows = ledger(page)
    assert rows["Monthly pay before deductions"] == money["monthly_gross"] and rows["Reaches your bank"] == money["monthly_in_hand"]
    assert rows.get("Your PF", 0) == money["employee_pf"] and rows.get("Income tax", 0) == money["income_tax"] and rows.get("Professional tax", 0) == money["professional_tax"]
    # the rows between CTC / 12 and the bank explain the whole difference, and the bar has the same parts
    parts = {k: v for k, v in rows.items() if k not in ("CTC / 12", "Monthly pay before deductions")}
    assert sum(parts.values()) == money["ctc_monthly"] == rows["CTC / 12"]
    grow = page.locator("#bar span").evaluate_all("s => s.map(e => Number(e.style.flexGrow))")
    assert sorted(grow) == sorted(parts.values())
    widths = page.locator("#bar span").evaluate_all("s => s.map(e => e.getBoundingClientRect().width)")
    biggest = max(range(len(grow)), key=grow.__getitem__)
    assert widths[biggest] == max(widths)


def test_scanned_sample(page):
    scanned, = [p for p in SAMPLES if "scanned" in p.name]
    upload(page, scanned.read_bytes(), wait="#upload-problem .problem")
    assert problem(page) == "This looks like a scanned PDF. Please upload the original PDF from your company's email."
    assert page.locator("#answer").is_hidden()


# ================= hostile letter =================
def test_html_in_the_letter_is_only_text(page):
    letter = Letter(font="helv", size=9).lines(
        "<img src=x onerror=alert(1)> Pvt Ltd", "Dear Farah,", "Designation: <b onmouseover=alert(2)>Boss</b>", "").table(
        [("Component", "Annual"), ("Basic", "5,40,000"), ("<script>alert(3)</script> Fee", "5,000"), ("CTC", "5,40,000")]).lines(
        "Your notice period <img src=x onerror=alert(4)> will be <script>window.hacked=1</script> 91 days.")
    api = decode_upload(page, letter.bytes())
    page.wait_for_timeout(300)
    assert page.evaluate("window.hacked") is None
    assert page.locator("main img, main script, main b").count() == 0
    quote, = [f["quote"] for f in api["flags"] if f["type"] == "notice"]
    assert "<script>" in quote and quote in page.locator("#flags").inner_text()
    assert any("alert(3)" in w for w in api["warnings"]) and "<script>alert(3)</script>" in page.locator("#notes").inner_text()
    for value in (api["company"], api["role"]):
        assert not value or value in page.locator("#offer").inner_text()


def test_html_in_the_file_name_is_only_text(page):
    name = "<img src=x onerror=alert(5)>.pdf"
    upload(page, fresher_letter().bytes(), name=name)
    assert page.locator("#file-text").inner_text() == name and page.locator("main img").count() == 0


# ================= needs review, then correct =================
def test_correct_a_letter_that_does_not_add_up(page):
    data = Letter().table([("Component", "Annual"), ("Basic", "3,00,000"), ("HRA", "1,20,000"), ("Special Allowance", "84,000"), ("Variable Pay", "60,000"), ("CTC", "6,00,000")]).lines(
        "Your notice period will be 91 days.").bytes()
    api = decode_upload(page, data)
    assert api["status"] == "needs_review" and page.locator("#review").is_visible() and page.locator("#ctc").is_visible()
    assert page.locator("#calculate").inner_text() == "Calculate"
    fill(page, employer_pf="36,000")
    calculate(page)
    assert page.locator("#in-hand").inner_text() == "\u20b938,800" and page.locator("#expected").inner_text() == "\u20b950,000"  # spec example A
    assert page.locator("#review").is_hidden() and page.locator("#calculate").inner_text() == "Recalculate"
    assert page.locator(".flag", has_text="Notice period").count() == 1 and page.locator(".flag", has_text="Variable pay").count() == 1
    assert "do not add up" not in page.locator("main").inner_text() and "5,64,000" not in page.locator("main").inner_text()


def test_recalculate_updates_the_variable_flag_only(page):
    decode_upload(page, fresher_letter().bytes())
    before = page.locator(".flag").count()
    fill(page, variable="0", special="2,00,000")
    calculate(page)
    assert page.locator(".flag").count() == before - 1 and page.locator(".flag", has_text="Variable pay").count() == 0


# ================= the form without a letter =================
def test_typed_figures_without_a_letter(page):
    fill(page, ctc="600000", basic="3,00,000", hra="120000", special="84000", employer_pf="36000", variable="60000")
    response = calculate(page)
    assert response.status == 200 and page.locator("#in-hand").inner_text() == "\u20b938,800"
    assert "clauses were not checked" in page.locator("#no-flags").inner_text()


def test_own_pf_blank_estimates_and_zero_means_none(page):
    fill(page, ctc="4,80,000", basic="4,80,000")
    response = calculate(page)
    assert sent(response).get("employee_pf") is None and ledger(page)["Your PF"] == 3_000  # 12% of 25,000
    fill(page, employee_pf="0")
    response = calculate(page)
    assert sent(response)["employee_pf"] == 0 and "Your PF" not in ledger(page) and page.locator("#in-hand").inner_text() == "\u20b939,800"
    fill(page, employee_pf="")
    assert sent(calculate(page)).get("employee_pf") is None and ledger(page)["Your PF"] == 3_000
    hint = page.locator("#employee_pf-hint").inner_text().lower()
    assert "blank" in hint and "0" in hint


@pytest.mark.parametrize("value", ["", "   ", "-5", "abc", "1.5", "3,00,000.50", "1e5", "0", "1000000001", "9" * 30, "3 lakh", "\u0967\u0968\u0969"])
def test_bad_basic_is_explained_and_nothing_is_sent(page, value):
    calls = []
    page.on("request", lambda r: calls.append(r.url) if "calculate" in r.url else None)
    fill(page, ctc="6,00,000", basic=value)
    page.click("#calculate")
    page.wait_for_timeout(100)
    assert calls == [] and page.locator("#basic-error").inner_text().strip() and page.locator("#answer").is_hidden()
    assert page.get_attribute("#basic", "aria-invalid") == "true"
    assert page.evaluate("document.activeElement.id") == "basic"
    fill(page, basic="6,00,000")
    assert page.locator("#basic-error").inner_text() == ""
    assert calculate(page).status == 200


@pytest.mark.parametrize("value", ["-1", "abc", "2.5", "1000000001"])
def test_bad_optional_field(page, value):
    fill(page, ctc="6,00,000", basic="6,00,000", hra=value)
    page.click("#calculate")
    assert page.locator("#hra-error").inner_text().strip() and page.locator("#answer").is_hidden()


@pytest.mark.parametrize("typed", ["600000", "6,00,000", "600,000", "\u20b96,00,000", " 6 00 000 "])
def test_ways_to_type_an_amount(page, typed):
    fill(page, ctc=typed, basic=typed)
    assert sent(calculate(page))["ctc"] == 600_000


def test_largest_amounts_and_indian_format(page):
    fill(page, ctc="1000000000", basic="1000000000")
    calculate(page)
    assert page.input_value("#ctc") == "1,00,00,00,000" and page.locator("#expected").inner_text() == "\u20b98,33,33,333"


def test_mismatch_after_calculate_hides_the_bar(page):
    fill(page, ctc="9,00,000", basic="6,00,000")
    calculate(page)
    assert page.locator("#bar").is_hidden() and "9,00,000" in page.locator("#notes").inner_text()


# ================= messages =================
@pytest.mark.parametrize("data,name", [(b"hello", "notes.txt"), (b"", "empty.pdf"), (b"%PDF-1.4 broken", "offer.pdf")])
def test_wrong_file(page, data, name):
    upload(page, data, name=name, wait="#upload-problem .problem")
    assert "PDF" in problem(page) and page.locator("#answer").is_hidden()


def test_oversized_file(page):
    upload(page, b"%PDF-1.4" + b"0" * (5 * 1024 * 1024), wait="#upload-problem .problem")
    assert "5 MB" in problem(page)


def test_password_and_page_limit(page):
    locked = fresher_letter().bytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="qa-open", owner_pw="qa-own")
    upload(page, locked, wait="#upload-problem .problem")
    assert "password" in problem(page)
    long = Letter()
    for _ in range(30):
        long.new_page()
    with page.expect_response("**/decode"):
        page.set_input_files("#file", {"name": "long.pdf", "mimeType": PDF, "buffer": long.bytes()})
    page.locator("#upload-problem", has_text="30 pages").wait_for()


def test_server_stopped_then_started_again(browser):
    port = free_port()
    process = start_server(port)
    page = browser.new_page()
    page.goto(f"http://127.0.0.1:{port}")
    process.terminate()
    process.wait(10)
    upload(page, fresher_letter().bytes(), wait="#upload-problem .problem")
    assert "running" in problem(page) and page.locator("#loading").is_hidden()
    fill(page, ctc="6,00,000", basic="6,00,000")
    page.click("#calculate")
    assert "running" in problem(page, "#form-problem") and page.locator("#calculate").is_enabled()
    process = start_server(port)
    try:
        upload(page, fresher_letter().bytes())
        assert page.locator("#in-hand").inner_text() == "\u20b939,900" and page.locator(".problem").count() == 0
    finally:
        process.terminate()
        process.wait(10)
        page.close()


def test_server_error_answers_are_shown_in_plain_words(page):
    for body, kind in (('{"detail": "Something went wrong on our side. Please try again."}', "application/json"), ("<h1>Bad gateway</h1>", "text/html")):
        page.route("**/decode", lambda route: route.fulfill(status=500, body=body, content_type=kind))
        upload(page, fresher_letter().bytes(), wait="#upload-problem .problem")
        assert "try again" in problem(page)
        page.unroute("**/decode")


# ================= several uploads and clicks =================
def test_second_letter_replaces_everything(page):
    decode_upload(page, fresher_letter().bytes())
    assert page.locator(".flag").count() == 4
    second = Letter().table([("Component", "Annual"), ("Basic", "4,80,000"), ("CTC", "4,80,000")])
    api = decode_upload(page, second.bytes())
    assert api["flags"] == [] and page.locator(".flag").count() == 0 and page.locator("#in-hand").inner_text() == inr(api["in_hand"]["monthly_in_hand"])
    text = page.locator("main").inner_text()
    assert "Nilgiri" not in text and "Associate Engineer" not in text and page.input_value("#hra") == "0"


def test_failed_second_upload_clears_the_first_result(page):
    decode_upload(page, fresher_letter().bytes())
    upload(page, b"hello", wait="#upload-problem .problem")
    assert page.locator("#answer").is_hidden() and page.locator("#flag-section").is_hidden() and page.input_value("#ctc") == ""


def test_same_file_can_be_chosen_again(page):
    decode_upload(page, fresher_letter().bytes())
    decode_upload(page, fresher_letter().bytes())


def test_newer_upload_wins_over_a_slow_older_one(page):
    calls = []

    def slow_first(route):
        calls.append(1)
        if len(calls) == 1:
            page.wait_for_timeout(600)
        try:
            route.continue_()
        except sync_api.Error:
            pass  # the page has already cancelled this one

    page.route("**/decode", slow_first)
    page.set_input_files("#file", {"name": "old.pdf", "mimeType": PDF, "buffer": fresher_letter().bytes()})
    second = Letter().table([("Component", "Annual"), ("Basic", "4,80,000"), ("CTC", "4,80,000")]).bytes()
    page.set_input_files("#file", {"name": "new.pdf", "mimeType": PDF, "buffer": second})
    page.locator("#answer").wait_for(state="visible")
    page.wait_for_timeout(900)
    assert page.input_value("#ctc") == "4,80,000" and "new.pdf" in page.locator("#file-text").inner_text()


def test_double_click_sends_one_useful_request(page):
    fill(page, ctc="6,00,000", basic="6,00,000")
    calls = []
    page.on("request", lambda r: calls.append(1) if "calculate" in r.url else None)
    page.dblclick("#calculate")
    page.locator("#answer").wait_for(state="visible")
    assert len(calls) <= 2 and page.locator("#calculate").is_enabled() and page.locator(".problem").count() == 0


def test_loading_state_is_shown(page):
    page.route("**/decode", lambda route: (page.wait_for_timeout(300), route.continue_()))
    page.set_input_files("#file", {"name": "offer.pdf", "mimeType": PDF, "buffer": fresher_letter().bytes()})
    page.locator("#loading").wait_for(state="visible")
    page.locator("#answer").wait_for(state="visible")
    assert page.locator("#loading").is_hidden()


# ================= keyboard, labels, phone, privacy =================
def test_keyboard_only(page):
    choosers = []
    page.on("filechooser", lambda chooser: choosers.append(chooser))
    page.wait_for_timeout(300)  # Playwright needs a moment to start listening for the file window
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.id") == "file"
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    assert len(choosers) == 1
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.tagName") == "SUMMARY"
    page.keyboard.press("Enter")
    seen = []
    for _ in range(11):
        page.keyboard.press("Tab")
        seen.append(page.evaluate("document.activeElement.id"))
        if seen[-1] in ("ctc", "basic"):
            page.keyboard.type("600000")
    assert seen == ["ctc", "basic", "hra", "special", "other", "employer_pf", "gratuity", "insurance", "variable", "joining_bonus", "employee_pf"]
    page.keyboard.press("Enter")
    page.locator("#answer").wait_for(state="visible")
    assert page.evaluate("document.activeElement.id") == "answer-title"


def test_every_input_has_a_label_and_ids_are_unique(page):
    assert page.locator("input").evaluate_all("list => list.filter(i => !i.labels.length).length") == 0
    assert page.evaluate("[...document.querySelectorAll('[id]')].map(e => e.id).filter((x, i, a) => a.indexOf(x) !== i)") == []
    assert page.evaluate("document.documentElement.lang") == "en"


@pytest.mark.parametrize("width", [360, 320, 768])
def test_narrow_screens_do_not_scroll_sideways(page, width):
    page.set_viewport_size({"width": width, "height": 740})
    letter = fresher_letter().new_page().lines("Your notice period will be 91 days for " + "x" * 90 + ".")
    decode_upload(page, letter.bytes())
    fill(page, ctc="100,00,00,000", basic="100,00,00,000")
    for _ in range(2):
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        assert page.locator("#in-hand, #expected, #ledger td").evaluate_all("l => l.every(e => e.getBoundingClientRect().right <= innerWidth + 0.5 && e.scrollWidth <= e.clientWidth + 1)")
        calculate(page)


def test_nothing_is_loaded_from_other_sites_or_kept(page, server):
    hosts = set()
    page.on("request", lambda r: hosts.add(r.url.split("/")[2]) if r.url.startswith("http") else None)
    page.reload()
    decode_upload(page, fresher_letter().bytes())
    assert hosts == {server.split("/")[2]}
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0 and page.context.cookies() == []


def test_estimate_note_and_calm_heading(page):
    assert "not tax or legal advice" in page.locator("body").inner_text()
    decode_upload(page, fresher_letter().bytes())
    assert page.locator("#notes-title").inner_text() == "Good to know"


def test_dropping_a_pdf(page):
    page.evaluate("""data => { const t = new DataTransfer(); t.items.add(new File([new Uint8Array(data)], 'drop.pdf', {type: 'application/pdf'}));
        document.getElementById('drop').dispatchEvent(new DragEvent('drop', {dataTransfer: t, bubbles: true, cancelable: true})); }""", list(fresher_letter().bytes()))
    page.locator("#answer").wait_for(state="visible")
    assert page.locator("#in-hand").inner_text() == "\u20b939,900"


def test_hostile_text_in_every_answer_field(page):
    """The API answer itself is hostile here, so company, role, messages, quotes and errors are all covered."""
    bad = "<img src=x onerror=alert(9)><script>window.hacked=1</script>"
    answer = {"status": "needs_review", "company": bad + "C", "role": bad + "R", "in_hand": None, "warnings": [bad + "W"],
              "salary": {"ctc": 600000, "basic": None}, "flags": [{"type": "bond", "severity": "high", "message": bad + "M", "quote": bad + "Q", "page": 1}]}
    page.route("**/decode", lambda r: r.fulfill(json=answer))
    upload(page, b"x")
    text = page.locator("main").inner_text()
    assert all(bad + x in text for x in "CRWMQ")
    page.unroute("**/decode")
    page.route("**/decode", lambda r: r.fulfill(status=400, json={"detail": bad + "D"}))
    upload(page, b"x", wait="#upload-problem .problem")
    assert bad + "D" in page.locator("#upload-problem").inner_text()
    page.wait_for_timeout(200)
    assert page.evaluate("window.hacked") is None and page.locator("main img, main script").count() == 0


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_text_contrast(page, scheme):
    """WCAG AA: 4.5 to 1 for the text colours on the backgrounds they are used on."""
    page.emulate_media(color_scheme=scheme)
    pairs = [("ink", "page"), ("ink", "surface"), ("ink", "sunken"), ("soft", "page"), ("soft", "surface"), ("soft", "sunken"), ("on-accent", "accent"),
             ("high", "high-soft"), ("high", "surface"), ("warning", "warning-soft"), ("ink", "warning-soft"), ("accent", "surface")]

    def light(name):
        value = page.evaluate("n => getComputedStyle(document.documentElement).getPropertyValue('--' + n).trim()", name).lstrip("#")
        channels = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    for a, b in pairs:
        high, low = sorted((light(a), light(b)), reverse=True)
        assert (high + 0.05) / (low + 0.05) >= 4.5, (scheme, a, b)
