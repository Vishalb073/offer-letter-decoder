# Offer Letter Decoder

Upload the PDF of an Indian offer letter. The app shows how much reaches your bank each month and points out
clauses to ask about: a bond, a long notice period, relocation and high variable pay.

The figures are **estimates**, not tax or legal advice. The app follows fixed rules and does not use an AI model.
The PDF is read in memory. It is not saved, and its text is not logged.

## Run it

You need Python 3.10 or newer. Open a terminal in this folder, the one with `requirements.txt`.

**Windows, easiest way:** double-click `start.bat`, then open <http://127.0.0.1:8000>.

**Windows (PowerShell)**

    py -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    .venv\Scripts\python -m uvicorn app.main:app

**Mac or Linux**

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    .venv/bin/python -m uvicorn app.main:app

Then open <http://127.0.0.1:8000> and choose a letter from the `samples` folder. Press Ctrl+C in the terminal to stop.
If port 8000 is in use, add `--port 8001` and open that port instead.

**Run the tests**

    .venv\Scripts\python -m pytest        (Windows)
    .venv/bin/python -m pytest            (Mac or Linux)

## How it works

1. `reader.py` turns the PDF into text and tables.
2. `salary_parser.py`, `clauses.py` and `details.py` pull out the salary, the risky sentences, the company and the role.
3. `decide.py` looks at what was found and chooses the next steps. If the salary is missing, unclear or does not add up,
   it asks the user to check the figures instead of guessing.
4. `pipeline.py` runs only those steps and puts the answer together.
5. `main.py` sends the answer to the page.

| File | What it does |
|---|---|
| `app/main.py` | The web API, upload limits and plain error messages |
| `app/pipeline.py` | Runs the whole job from PDF to answer |
| `app/reader.py` | Reads the PDF; refuses other files, passwords and more than 30 pages |
| `app/salary_parser.py` | Finds the salary; helped by `salary_rows.py` (tables) and `salary_words.py` (names and amounts) |
| `app/stated_pay.py` | For letters with no CTC: reads "stipend of INR 15K per month" and estimates in-hand pay |
| `app/validator.py` | Checks that the salary parts add up to the CTC, within 1% |
| `app/calculator.py` | Works out PF, professional tax, income tax and in-hand pay |
| `app/rules.json` | Every rate and limit; change this file when the law changes |
| `app/clauses.py` | Finds and judges clauses; helped by `sentences.py` and `durations.py` |
| `app/details.py` | Finds the company and the role |
| `app/decide.py` | Chooses which steps to run |
| `app/models.py` | The shape of the data passed between files |
| `static/index.html` | The page: HTML, CSS and JavaScript in one file |
| `samples/` | Made-up letters, and the script that makes them |
| `tests/` | `dev` has the developer's tests, `qa` has the tester's |

While the app is running, <http://127.0.0.1:8000/docs> lists the API and lets you try it (this page needs internet).

## Known limits

- Text PDFs only, up to 5 MB and 30 pages. A scanned letter gets a clear message.
- New tax regime for FY 2026-27 and Karnataka professional tax only. Surcharge on very high income is not included.
- Tax is worked out on fixed pay. Variable pay and a joining bonus are taxable too, so tax can be higher in some months.
- Clauses are found by their wording, so unusual wording can be missed. Always read the whole letter yourself.
- A joining bonus that is only mentioned in a sentence is not added to the figures.
