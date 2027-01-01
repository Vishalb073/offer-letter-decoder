"""The shapes of data passed between modules. Amounts are whole rupees per year unless named monthly."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

MAX_AMOUNT = 1_000_000_000  # 100 crore


def reject_bool(value: Any) -> Any:
    """Stop true/false being read as 1/0, which pydantic does by default."""
    if isinstance(value, bool):
        raise ValueError("amount must be a number, not true or false")
    return value


Positive = Annotated[int, BeforeValidator(reject_bool), Field(gt=0, le=MAX_AMOUNT)]
NonNegative = Annotated[int, BeforeValidator(reject_bool), Field(ge=0, le=MAX_AMOUNT)]


class Document(BaseModel):
    """Text and tables pulled out of the PDF."""

    pages: list[str]
    tables: list[list[list[str | None]]]


class ParsedSalary(BaseModel):
    """Salary as found in the letter; ctc and basic may be missing."""

    ctc: int | None = None
    basic: int | None = None
    hra: int = 0
    special: int = 0
    other: int = 0
    employer_pf: int = 0
    gratuity: int = 0
    insurance: int = 0
    variable: int = 0
    joining_bonus: int = 0
    period_unclear: bool = False  # monthly or yearly could not be settled
    employee_pf: int | None = None  # only if the letter states it


class SalaryParts(BaseModel):
    """Complete, checked salary that is safe to calculate with."""

    model_config = ConfigDict(extra="forbid")  # a misspelt field name is an error

    ctc: Positive
    basic: Positive
    hra: NonNegative = 0
    special: NonNegative = 0
    other: NonNegative = 0
    employer_pf: NonNegative = 0
    gratuity: NonNegative = 0
    insurance: NonNegative = 0
    variable: NonNegative = 0
    joining_bonus: NonNegative = 0
    employee_pf: NonNegative | None = None


class ClauseHit(BaseModel):
    """A sentence in the letter that matches a clause we look for, with its numbers."""

    type: Literal["bond", "notice", "relocation"]
    quote: str
    page: int = Field(ge=1)
    days: int | None = None
    months: int | None = None
    amount: int | None = None


class StatedPay(BaseModel):
    """Pay written only in a sentence, with an estimate of what reaches the bank. All amounts are monthly."""

    label: str
    monthly_gross: int
    professional_tax: int
    income_tax: int
    monthly_in_hand: int  # if no PF is deducted
    most_pf: int
    in_hand_with_pf: int
    quote: str
    page: int


class ParsedDetails(BaseModel):
    """Everything read from the letter, before deciding what to do with it."""

    has_text: bool
    company: str | None = None
    role: str | None = None
    salary: ParsedSalary
    clauses: list[ClauseHit]
    stated_pay: list[StatedPay] = []  # used only when there is no CTC or basic pay
    warnings: list[str]


class InHand(BaseModel):
    """The monthly result, including each deduction."""

    ctc_monthly: int
    monthly_gross: int
    employee_pf: int
    professional_tax: int
    income_tax: int
    monthly_in_hand: int


class Flag(BaseModel):
    """One thing in the offer the user should look at."""

    type: Literal["bond", "notice", "variable", "relocation"]
    severity: Literal["info", "warning", "high"]
    message: str
    quote: str
    page: int | None = None


class CalculateResult(BaseModel):
    """Answer to POST /calculate."""

    in_hand: InHand
    flags: list[Flag]
    warnings: list[str]


class DecodeResult(BaseModel):
    """Answer to POST /decode."""

    status: Literal["ok", "needs_review"]
    company: str | None = None
    role: str | None = None
    salary: ParsedSalary
    in_hand: InHand | None = None
    stated_pay: list[StatedPay] = []
    flags: list[Flag]
    warnings: list[str]
