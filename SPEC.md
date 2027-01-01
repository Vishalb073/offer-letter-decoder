# Offer Letter Decoder: specification (v1)

This file is the single source of truth. The developer builds from it; the tester tests against it.
If something is unclear or contradictory, STOP and ask. Do not guess silently.

## 1. Scope

Upload one text PDF offer letter (max 5 MB, max 30 pages) and get the monthly in-hand salary plus risky-clause flags.
Rules only, NO LLM. New tax regime, Karnataka only. No database. The PDF is processed in memory, never written to disk,
and its contents are never logged. No scanned PDFs (clear message instead).

Python 3.10+. Dependencies: fastapi, uvicorn, python-multipart, pymupdf, pydantic v2; pytest and httpx for tests.
Code should be simple, readable to an intermediate Python developer who must explain it in a presentation:
short functions, type hints, a one-line docstring per function saying why it exists. No clever abstractions.

## 2. Layout

    app/details.py __init__.py main.py pipeline.py models.py reader.py salary_words.py salary_rows.py salary_parser.py validator.py
        calculator.py clauses.py decide.py rules.json
    static/index.html
    samples/make_samples.py  + generated PDFs (made-up people and companies only)
    tests/dev/   (developer's own tests)
    tests/qa/    (tester's tests; developer must not edit)
    requirements.txt  README.md  pytest.ini (pythonpath = .)

## 3. Flow

read_pdf -> parse everything (salary, clauses, company, role) into ParsedDetails -> decide() returns actions ->
pipeline runs only those actions -> DecodeResult.

## 4. Models (models.py, pydantic v2). Amounts are whole rupees PER YEAR unless the name says monthly.

    Document:      pages: list[str]; tables: list[list[list[str|None]]]
    ParsedSalary:  ctc, basic: int|None = None
                   hra, special, other, employer_pf, gratuity, insurance, variable, joining_bonus: int = 0
                   period_unclear: bool = False      # monthly/yearly could not be settled
                   employee_pf: int|None = None      # yearly, only if the letter states it
    SalaryParts:   the same amount fields (no period_unclear) but ctc and basic required and > 0; all others >= 0; EVERY amount <= 100 crore (1_000_000_000; constant in models.py is fine).
                   Booleans and unknown field names are rejected
    ClauseHit:     type: "bond"|"notice"|"relocation"; quote: str; page: int (1-based);
                   days: int|None; months: int|None; amount: int|None
    ParsedDetails: has_text: bool; company: str|None; role: str|None; salary: ParsedSalary;
                   clauses: list[ClauseHit]; warnings: list[str]
    InHand:        ctc_monthly, monthly_gross, employee_pf, professional_tax, income_tax, monthly_in_hand: int
    Flag:          type: "bond"|"notice"|"variable"|"relocation"; severity: "info"|"warning"|"high";
                   message: str; quote: str; page: int|None
    CalculateResult: in_hand: InHand; flags: list[Flag] (variable-pay flag only); warnings: list[str]
    DecodeResult:  status: "ok"|"needs_review"; company, role: str|None; salary: ParsedSalary;
                   in_hand: InHand|None; flags: list[Flag]; warnings: list[str]

"other" = other FIXED MONTHLY pay (conveyance, LTA, medical/food allowance...).

## 5. Calculator

    calculate(parts: SalaryParts, rules: dict) -> tuple[InHand, list[str]]     # list = warnings
    load_rules() -> dict      # reads rules.json

All rates and limits live in rules.json, never in code. All rounding: nearest rupee, half up (not Python's banker's round()).

    ctc_monthly      = round(ctc / 12)
    yearly_gross     = basic + hra + special + other
    monthly_gross    = round(yearly_gross / 12)
    full_pf          = 12% of basic/12
    employee_pf (monthly):
        employee_pf stated in letter -> round(stated / 12)
        else employer_pf > 0         -> round(min(full_pf, employer_pf / 12))
        else                         -> round(12% of min(basic/12, 25000)), plus a warning that PF was assumed
    professional_tax = 200 if yearly_gross/12 >= 25000 else 0       (Karnataka; it is 300 in February, mention in a warning/note)
    income_tax       = round(yearly_tax / 12)
    monthly_in_hand  = monthly_gross - employee_pf - professional_tax - income_tax   (never below 0; if deductions exceed gross, add a warning)

yearly_tax (new regime, FY 2026-27), on fixed pay only:

    taxable = max(0, yearly_gross - 75000)
    slabs: 0-4L 0%, 4-8L 5%, 8-12L 10%, 12-16L 15%, 16-20L 20%, 20-24L 25%, above 24L 30%
    taxable <= 12,00,000 -> tax 0 (rebate)
    taxable >  12,00,000 -> tax = min(slab_tax, taxable - 12,00,000)      (marginal relief)
    then add 4% cess
    taxable > 50,00,000  -> surcharge is NOT modelled; add a warning that real tax will be higher

Warning if employee PF is NOT stated in the letter, employer_pf is exactly 21,600 a year and basic/12 > 15000: the PF ceiling rose from 15,000 to 25,000 on
17 Sep 2026, so the real PF deduction may be higher.
Warning if variable or joining_bonus > 0: that money is taxable too, so tax may be higher in some months or spread over the year.
Not in monthly in-hand: employer PF, gratuity, insurance, variable pay, joining bonus.

Checked examples (yearly inputs):
- A: ctc 600000, basic 300000, hra 120000, special 84000, employer_pf 36000, variable 60000
     -> ctc_monthly 50000, gross 42000, pf 3000, pt 200, tax 0, in-hand 38800
- B: taxable income of exactly 12,10,000 -> yearly tax 10,400
- C: taxable 12,00,000 -> tax 0

## 6. Reader (reader.py)

    read_pdf(data: bytes) -> Document
Raises InvalidPdfError (not a PDF / corrupt / empty bytes), ProtectedPdfError (password needed), TooManyPagesError (>30).
Decide by content: images, SVG, HTML and other types PyMuPDF can open are InvalidPdfError.
has_text is False when all pages together hold fewer than 20 non-space characters.

## 7. Salary parser (salary_parser.py)

    parse_amount(text: str) -> int | None
    parse_salary(doc: Document) -> tuple[ParsedSalary, list[str]]

parse_amount handles: "₹3,00,000", "Rs. 3,00,000/-", "INR 300000", "3,00,000.00", "300,000", "6 LPA", "6.5 lakhs",
"1.2 crore", "-" / "NA" / "" -> None. "0" -> 0. Words with no amount -> None. Negative -> None.

Row names match ignoring case, extra spaces, punctuation and bracketed text such as "(Employer)" where that is not needed
to tell rows apart:
- basic: basic, basic pay, basic salary, base salary, base pay
- hra: hra, house rent allowance
- special: special allowance, flexi/flexible allowance, balancing allowance
- other: conveyance/transport allowance, lta/leave travel allowance, medical/food/meal/telephone/internet allowance, other allowance(s)
- employer_pf: employer pf, employer's pf contribution, employer provident fund, pf (employer), provident fund - employer contribution;
  a bare "pf"/"provident fund" row counts as employer PF, unless the letter also has an explicit employer PF row; then the bare one is employee PF
- employee_pf: the same with employee. Never part of the CTC sum
- gratuity; insurance: medical/health/group insurance, insurance premium, mediclaim
- variable: variable pay, performance bonus/pay/linked incentive, annual bonus, incentive
- joining_bonus: joining bonus, sign-on bonus, signing bonus
- ctc: ctc, total ctc, cost to company, total cost to company, annual ctc
Several rows may add into the same field (e.g. conveyance + LTA into other).
Ignore subtotal rows (gross salary, total fixed pay, sub total, net pay, take home) and deduction rows (professional tax, TDS).
An unknown row with an amount -> warning naming the row.

Yearly or monthly: use the header if there is one (annual/yearly/per annum/p.a. vs monthly/per month/p.m.). With both columns,
use the yearly one. Without a header, if parts x 12 match the CTC (and parts x 1 do not), treat parts as monthly.
A joining bonus is one-time and is never multiplied by 12. A joining bonus only mentioned in a sentence is not read (v1 limit).
If the final CTC is below ₹1,00,000 a year, warn that the figures may be monthly.
Return yearly amounts always. 
PRINCIPLE: a wrong figure with no warning is the worst possible failure. When evidence is weak or conflicts, ask the user.
Period evidence is only: a column header; a table/section title that is clearly about these amounts ("Annual salary structure", "Monthly break-up");
the row's own label ("Basic (per month)"); or a CTC sentence that says annual / per annum / LPA / per month next to the amount.
Ordinary sentences containing "month" or "year", "Financial Year", probation or pay-day text are NOT evidence.
If nothing gives the period, or evidence conflicts: keep the figures as they are, set period_unclear = True and warn (whatever the CTC size).
Each table has its own period; employee PF from a deductions table follows that table's period, or sets a warning if that is unknown.
If several value columns compete for the same period (current vs revised), prefer revised/new/proposed if so labelled, else warn and set period_unclear.
Percentage columns are never amounts. Two-sided tables (earnings | amount | deductions | amount) are read on both sides, or warned about.
Bracketed text such as "(no PF)" or "(excluded from PF wages)" never changes which component a row is. The component column beats a category column.
A recognised row whose amount cannot be read, and any unknown row with an amount, always gets a warning, even inside the 1% tolerance.
An unknown "row" that is a clause (notice period, probation, phone number) needs no warning if this is easy to tell.
"Employees' Provident Fund" / "EPF" counts as a bare PF row. If explicit employer AND employee PF rows both exist, ignore the bare row.

Sources: tables first; if no table gives a basic, read "Label : amount" or "Label    amount" lines from the text
(including the case where label and amount are extracted on consecutive lines).
If a table is used and a text line outside it states an employee PF amount, do not read it, but warn.
If no CTC row, find the CTC in sentences ("your annual CTC will be ₹6,00,000", "CTC of 12 LPA").

### Company and role (app/details.py, round 3)

    find_company(doc) -> str|None ; find_role(doc) -> str|None
Best effort, never guess, None when unsure, never causes an error or needs_review, max 80 characters.
Company: first line of page 1 (up to the first 5) that ends with Pvt Ltd / Private Limited / Limited / Ltd / LLP / Inc, else
"offer from X" / "employment with X" / "join X" with such a suffix. Role: "position of X", "role of X", "designation: X", "as a/an X".

### Pay stated only in a sentence (app/stated_pay.py)

    find_stated_pay(doc, rules) -> list[StatedPay]
Used only when the letter has neither a CTC nor a basic pay. Reads "stipend of INR 15K per month", "monthly compensation of Rs. 30,000",
"salary of 6 LPA"; units K, thousand, lakh, LPA. Ignores penalties, loans, old jobs, conditions ("if") and single components.
Each pay gets a label (its phase, or the pay word) and two estimates: no PF, and the most PF (12% of pay, at most on ₹25,000).
DecodeResult.stated_pay holds them; status stays needs_review and in_hand stays None, because nothing is certain without a break-up.
Joined letters that a PDF stored wrongly ("oàer") are repaired in reader.py. The company may also be read from the one company line
that stands alone on page 1. "Deployment at one of the following cities" is a relocation flag.

## 8. Validator

    check_total(salary: ParsedSalary) -> list[str]      # empty list = fine
Parts = basic+hra+special+other+employer_pf+gratuity+insurance+variable. Fine if parts, or parts + joining_bonus,
is within 1% of ctc (inclusive). Otherwise one message with both figures. Missing ctc or basic -> a message naming what is missing.

## 9. Clauses (clauses.py)

    find_clauses(doc: Document) -> list[ClauseHit]          # parsing: which sentences, and their numbers
    clause_flags(hits, type, rules) -> list[Flag]           # judging, one type at a time
    variable_flag(salary, rules) -> list[Flag]

quote = the exact sentence from the letter (whitespace collapsed), page = where it starts. Sentences wrap across lines.
Do not break sentences at "Rs. 50,000" or "30.5".

- notice: "notice period" / "X days/months notice" / "notice of X days". Handles "90 days", "3 months", "ninety (90) days", "three months"
  (1 month = 30 days). Several notice sentences -> one flag, for the longest.
  > 90 days high, > 60 days warning, otherwise info. No number found -> info, message says to ask HR.
- bond: service bond/agreement, minimum service period, repay/reimburse/recover/pay back training costs or joining bonus or
  liquidated damages on leaving early. "high" if longer than 12 months (years converted) or an amount is stated; else "warning".
  Must NOT flag: "there is no service bond", or the company reimbursing the employee (travel, relocation, medical expenses).
- relocation: may be transferred/relocated/posted/deputed to any location/office/department -> warning.
  Must NOT flag relocation assistance, or salary "transferred to your bank account".
- variable: variable / ctc: > 20% high, > 10% warning, > 0 info, 0 no flag. quote "" and page None.
Clarifications:
- A sentence that continues on the next page is one quote; page = where it starts. A label line without a full stop ("Notice period: 91 days") is its own quote.
- Notice in weeks: 1 week = 7 days. Leave rules ("leave needs 2 days notice"), meeting notice and policy-change notice are not the notice period.
- Recovering salary in lieu of notice is NOT a bond. Gratuity after five years of service is NOT a bond. "Service bond: Nil / Not applicable" gives no flag.
- Role is None for phrases like "position of trust" or "as a token of acceptance".
- At most one flag per type; the most severe hit wins (first one on ties).

Known limit: unusual wording can be missed. Every DecodeResult therefore carries a warning telling the user to read the letter themselves.

## 10. Decide (decide.py)

    decide(details: ParsedDetails) -> list[Action]          # Action is a str Enum
- no text -> [ASK_FOR_TEXT_PDF] only
- salary complete, period clear and check_total fine -> CALCULATE_SALARY, else ASK_USER_TO_CHECK
- ctc and variable > 0 -> CHECK_VARIABLE
- CHECK_NOTICE / CHECK_BOND / CHECK_RELOCATION only if that clause was found

On needs_review the check_total message is included in warnings.
ASK_USER_TO_CHECK -> status needs_review, in_hand None, salary holds whatever was found. Clause checks still run.

## 11. API (main.py)

- POST /decode, multipart field "file" -> 200 DecodeResult
  400 not a PDF/corrupt/empty; 413 over 5 MB; 422 scanned, password-protected, or over 30 pages. Body: {"detail": "<plain message>"}
  Scanned message: "This looks like a scanned PDF. Please upload the original PDF from your company's email."
  Decide by content, not by filename or content type. Do not read far past 5 MB into memory.
  5 MB = 5*1024*1024 bytes, exactly 5 MB is allowed. Too big and not a PDF -> 413. Missing file -> 422 with a plain-sentence detail.
  All error bodies, including validation errors, use a plain-sentence "detail" string. main.py imports `decode` and `calculate` by those names.
- POST /calculate, body SalaryParts -> 200 CalculateResult (includes a check_total warning if the parts do not match); 422 invalid
- GET / -> the page; GET /health -> {"status":"ok"}
Plain `def` endpoints, since PDF parsing is blocking work. Unexpected errors -> 500 with a generic message, no stack trace or letter text.

## 12. Web page (static/index.html)

One file, plain HTML/CSS/JS, no CDN, works on phone and desktop, keyboard usable, labelled inputs.
Upload -> loading state -> results: big "CTC / 12" versus "real in-hand" comparison, the deduction breakdown, flags with severity in
words (not colour alone) and the quoted sentence, warnings. An editable salary form, pre-filled, always available; Recalculate calls
/calculate. On needs_review, the form opens with a clear message. Indian number format (₹6,00,000). Errors shown in plain words.
The employee PF field has a hint: leave blank to estimate, enter 0 if the job has no PF. Warnings appear under a calm "Good to know" heading.
All letter text is inserted with textContent, never innerHTML. A note says it is an estimate, not tax or legal advice.

## 13. Sample letters

Five made-up letters in different formats:
1 ruled table, yearly only; 2 ruled table, monthly + annual columns; 3 monthly-only table, CTC in a sentence;
4 no table, "Label : amount" lines; 5 higher salary with subtotals, LPA wording, bond that never says "bond", 3-month notice.
Plus: a scanned-style (image only) PDF and a letter whose parts do not add up.
