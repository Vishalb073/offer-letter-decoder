"""The web API: takes the upload, calls the pipeline, and turns every problem into one plain sentence.

Run it from the project folder:  uvicorn app.main:app
"""

import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.formparsers import MultiPartParser

from app.calculator import calculate, load_rules
from app.clauses import variable_flag
from app.models import MAX_AMOUNT, CalculateResult, DecodeResult, ParsedSalary, SalaryParts
from app.pipeline import ScannedPdfError, decode
from app.reader import MAX_PAGES, InvalidPdfError, ProtectedPdfError, TooManyPagesError
from app.validator import check_total, format_rupees

PAGE = Path(__file__).parent.parent / "static" / "index.html"
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_BODY_BYTES = MAX_FILE_BYTES + 64 * 1024  # an upload also carries a little text around the file

TOO_BIG = "This file is larger than 5 MB. Please upload a smaller PDF."
NOT_A_PDF = "We could not read this file as a PDF. Please choose the PDF of your offer letter."
PROTECTED = "This PDF needs a password. Please save a copy without the password and upload that."
TOO_MANY_PAGES = f"This PDF has more than {MAX_PAGES} pages. Please upload only the offer letter."
NO_FILE = "Please choose a PDF file to upload."
UNEXPECTED = "Something went wrong on our side. Please try again."

FIELD_NAMES = {
    "ctc": "CTC", "basic": "basic pay", "hra": "HRA", "special": "special allowance", "other": "other allowances",
    "employer_pf": "employer PF", "gratuity": "gratuity", "insurance": "insurance", "variable": "variable pay",
    "joining_bonus": "joining bonus", "employee_pf": "your own PF",
}

# By default an upload over 1 MB is put in a temporary file. A letter is private, so we keep it in memory.
MultiPartParser.spool_max_size = MAX_BODY_BYTES

logger = logging.getLogger(__name__)
app = FastAPI(title="Offer Letter Decoder")


class LimitBody:
    """Stops reading a request that is too big, so that a huge upload cannot fill the memory."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        """Count the bytes as they arrive."""
        received = 0

        async def counted_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_BODY_BYTES:
                raise HTTPException(413, TOO_BIG)
            return message

        await self.app(scope, counted_receive, send)


app.add_middleware(LimitBody)


@app.middleware("http")
async def hide_unexpected_errors(request: Request, call_next):
    """Answer with a general message. The error text may contain parts of the letter, so only its type is logged."""
    try:
        return await call_next(request)
    except Exception as error:
        logger.error("Unexpected error: %s", type(error).__name__)
        return JSONResponse({"detail": UNEXPECTED}, status_code=500)


@app.exception_handler(RequestValidationError)
def explain_invalid_input(request: Request, error: RequestValidationError) -> JSONResponse:
    """Replace FastAPI's technical list of errors with one sentence."""
    return JSONResponse({"detail": invalid_input_message(request.url.path, error)}, status_code=422)


def invalid_input_message(path: str, error: RequestValidationError) -> str:
    """Say which field to correct, and how."""
    if path == "/decode":
        return NO_FILE
    first = error.errors()[0]
    field = first["loc"][-1]
    if first["type"] == "extra_forbidden":
        return "The salary figures contain a field that we do not know."
    if field not in FIELD_NAMES:
        return "Please send the salary figures, with at least the CTC and basic pay."
    lowest = "above 0" if field in ("ctc", "basic") else "0 or more"
    return f"Please check the {FIELD_NAMES[field]}: it must be in whole rupees, {lowest}, and at most {format_rupees(MAX_AMOUNT)}."


@app.post("/decode")
def decode_letter(file: UploadFile) -> DecodeResult:
    """Read one offer letter."""
    data = file.file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, TOO_BIG)
    try:
        return decode(data)
    except InvalidPdfError:
        raise HTTPException(400, NOT_A_PDF)
    except ProtectedPdfError:
        raise HTTPException(422, PROTECTED)
    except TooManyPagesError:
        raise HTTPException(422, TOO_MANY_PAGES)
    except ScannedPdfError as error:
        raise HTTPException(422, str(error))


@app.post("/calculate")
def calculate_salary(parts: SalaryParts) -> CalculateResult:
    """Calculate again with figures that the user has checked."""
    rules = load_rules()
    salary = ParsedSalary(**parts.model_dump())
    in_hand, warnings = calculate(parts, rules)
    return CalculateResult(in_hand=in_hand, flags=variable_flag(salary, rules), warnings=check_total(salary) + warnings)


@app.get("/")
def home() -> FileResponse:
    """Show the page."""
    return FileResponse(PAGE)


@app.get("/health")
def health() -> dict[str, str]:
    """Let a person or a monitor check that the app is running."""
    return {"status": "ok"}
