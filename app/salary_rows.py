"""Turns the letter's tables (or lines of text) into salary rows.

A table is read in four steps:
1. split_sides:  "Earnings | Amount | Deductions | Amount" becomes two tables.
2. split_blocks: a heading in the middle, such as "Monthly deductions", starts a new block.
3. find_layout:  work out which column holds the names and which hold yearly or monthly amounts.
4. read_row:     read one name, amount and period from each line.
Lines of text are first split into cells, and then read exactly like a table.
"""

import re
from typing import NamedTuple

from app.models import Document
from app.salary_words import (
    BARE_PF, CURRENCY, IGNORED, MAX_CELL_LENGTH, NUMBER, PERIOD_ENDING, UNIT, Period, clean, find_field, find_period,
    heading_period, heading_words, is_blank, is_not_pay, is_text, looks_like_money, parse_amount, title_period,
)

Cells = list[str]
MONTHS = 12


class Row(NamedTuple):
    """One salary line. field is None if the name is unknown; period is None if the letter does not say."""

    label: str
    field: str | None
    amount: int
    period: Period | None
    block: int  # rows with the same number were in the same block, so they share a period


class Block(NamedTuple):
    """Part of a table with one set of headings."""

    title: Period | None
    header: list[Cells]
    lines: list[Cells]


class Layout(NamedTuple):
    """Which column holds what. "plain" is the only amount column; its period is in "period"."""

    width: int
    label: int
    yearly: int | None = None
    monthly: int | None = None
    plain: int | None = None
    period: Period | None = None
    is_clear: bool = True  # False if two columns compete, such as two unnamed amounts


class Table(NamedTuple):
    """A table, with what the page says about it."""

    cells: list[Cells]
    title: Period | None
    page: int | None  # None if we could not find it in the page text


class Found(NamedTuple):
    """Everything read from the tables or lines."""

    rows: list[Row]
    warnings: list[str]
    columns_clear: bool


# ---------- choosing the source ----------


def find_rows(doc: Document) -> Found:
    """Use tables if they give a basic, otherwise lines of text."""
    from_tables = read_tables(locate_tables(doc))
    if has_basic(from_tables):
        return from_tables._replace(warnings=from_tables.warnings + employee_pf_outside(doc, from_tables.rows))
    from_lines = read_tables([Table(salary_lines(page), None, number) for number, page in enumerate(doc.pages)])
    return from_lines if has_basic(from_lines) or not from_tables.rows else from_tables


def has_basic(found: Found) -> bool:
    """A source without a basic is probably not the salary table."""
    return any(row.field == "basic" for row in found.rows)


def locate_tables(doc: Document) -> list[Table]:
    """Find each table in the page text, to learn its page and the title just above it."""
    lines = [(number, " ".join(line.split())) for number, page in enumerate(doc.pages) for line in page.splitlines()]
    lines = [(number, line) for number, line in lines if line]
    tables, start = [], 0
    for raw in doc.tables:
        cells = [[" ".join((cell or "").split()) for cell in row] for row in raw]
        first_words = [cell.strip().splitlines()[0] for cell in raw[0] if cell and cell.strip()] if raw else []
        at = next((i for i in range(start, len(lines)) if first_words and is_line_of(first_words, lines[i][1])), None)
        if at is None:
            tables.append(Table(cells, None, None))
            continue
        page = lines[at][0]
        above = [line for number, line in lines[:at] if number == page]
        tables.append(Table(cells, title_above(above), page))
        start = at + 1
    return tables


def is_line_of(first_words: Cells, line: str) -> bool:
    """Check that a line of the page is the first line of this table."""
    words = [" ".join(cell.split()) for cell in first_words]
    return line.startswith(words[0]) and all(word in line for word in words)


def title_above(lines: list[str]) -> Period | None:
    """Read the period from the nearest title, looking past a note such as "All amounts in INR"."""
    for line in reversed(lines[-2:]):
        if title_period(line):
            return title_period(line)
        if not re.search(r"\b(in|inr|rupees)\b", " ".join(heading_words(line) or [])):
            return None
    return None


# ---------- reading tables ----------


def read_tables(tables: list[Table]) -> Found:
    """Read every salary table, skipping others such as a list of documents to bring."""
    rows: list[Row] = []
    warnings: list[str] = []
    columns_clear = True
    block_number = 0
    previous: tuple[Layout, int | None] | None = None  # the last salary block and its page

    for table in tables:
        for side in split_sides(table.cells):
            for block in split_blocks(side, table.title):
                layout = find_layout(block)
                if previous and is_continued(block, layout, table.page, *previous):
                    layout = previous[0]
                new_rows, new_warnings = read_block(block, layout, block_number)
                if not is_about_pay(block, new_rows, new_warnings):
                    continue
                earlier = list(rows)
                rows += [row for row in new_rows if not any(is_repeat(row, old) for old in earlier)]
                warnings += new_warnings
                columns_clear = columns_clear and (layout.is_clear or not any(row.field for row in new_rows))
                previous = (layout, table.page)
                block_number += 1
    return Found(rows, warnings, columns_clear)


def split_sides(table: list[Cells]) -> list[list[Cells]]:
    """Cut a payslip-style table in two, so that deductions on the right are read as well."""
    width = max(map(len, table), default=0)
    for column in range(2, width):
        right_names = [cells for cells in table if find_known(cells[column:column + 1]) and has_amount(cells[column:])]
        if right_names and any(has_amount(cells[:column]) for cells in table):
            return [[cells[:column] for cells in table], *split_sides([cells[column:] for cells in table])]
    return [table]


def find_known(cells: Cells) -> bool:
    """Check whether any cell is a row name we recognise."""
    return any(find_field(cell) for cell in cells if is_text(cell))


def has_amount(cells: Cells) -> bool:
    """Check for a name followed by an amount."""
    texts = [i for i, cell in enumerate(cells) if is_text(cell)]
    return bool(texts) and any(parse_amount(cell) is not None for cell in cells[texts[0] + 1:])


def split_blocks(table: list[Cells], title: Period | None) -> list[Block]:
    """Start a new block at each heading that changes the period, because every block has its own."""
    blocks = [Block(title, [], [])]
    for cells in table:
        filled = [cell for cell in cells if cell.strip()]
        block = blocks[-1]
        if not filled:
            continue
        if not is_heading(cells, block):
            block.lines.append(cells)
            continue

        new_title = title_period(filled[0])
        has_period = bool(new_title) or any(heading_period(cell) for cell in filled[1:])
        is_deductions = clean(filled[0]).startswith(("deduction", "employee deduction", "statutory deduction"))
        if not has_period and not is_deductions:
            if not block.lines:
                block.header.append(cells)
            continue
        # A full header row replaces the old header; a title on its own leaves the columns as they were.
        header = [cells] if len(filled) > 1 else block.header
        if block.lines:
            blocks.append(Block(new_title, list(header), []))
        else:
            keep_title = None if is_deductions else block.title
            blocks[-1] = Block(new_title or keep_title, [*block.header, cells], [])
    return blocks


def is_heading(cells: Cells, block: Block) -> bool:
    """Tell a heading from a salary line, including a line whose amount we cannot read."""
    if has_amount(cells):
        return False
    texts = [i for i, cell in enumerate(cells) if is_text(cell)]
    if not texts:
        return True
    after = [cell for cell in cells[texts[0] + 1:] if not is_blank(cell)]
    if not block.lines and any(heading_period(cell) for cell in after):
        return True
    if find_known(cells) and any(cell.strip() for cell in cells[texts[0] + 1:]):
        return False
    if not block.lines and not find_known(cells) and heading_words(cells[texts[0]]) is not None:
        return True  # such as "Component | FY 2026-27"
    has_number = any(re.search("[0-9]", cell) for cell in after)
    return not has_number


def is_continued(block: Block, layout: Layout, page: int | None, previous: Layout, previous_page: int | None) -> bool:
    """Spot a table carried over from the page before, which has no header of its own."""
    if block.header or block.title or page is None or previous_page is None:
        return False
    names = [find_field(cells[layout.label]) for cells in block.lines if layout.label < len(cells)]
    only_deductions = all(name in ("employee_pf", BARE_PF, IGNORED, None) for name in names)
    return page == previous_page + 1 and layout.width == previous.width and not only_deductions


def is_about_pay(block: Block, rows: list[Row], warnings: list[str]) -> bool:
    """Decide whether a table is about pay, so that employee codes and leave days are not reported."""
    if any(row.field for row in rows) or (warnings and any(find_known(cells) for cells in block.lines)):
        return True
    header_text = " ".join(cell for cells in block.header for cell in cells)
    has_money = any(looks_like_money(cell) for cells in block.lines for cell in cells)
    return bool(rows) and (has_money or find_period(header_text) is not None)


def is_repeat(row: Row, old: Row) -> bool:
    """Spot a row already read from another table, such as a summary shown before the full table."""
    same_name = clean(row.label) == clean(old.label)
    if row.field in ("basic", "hra", "gratuity", "employer_pf", "employee_pf", "joining_bonus", BARE_PF):
        same_name = row.field == old.field
    # Monthly figures are often rounded, so 12 of them can differ from the yearly one by a few rupees.
    return same_name and row.field == old.field and abs(to_yearly(row).amount - to_yearly(old).amount) <= MONTHS


def to_yearly(row: Row) -> Row:
    """Turn a monthly row into a yearly one; a joining bonus is paid once, so it stays as it is."""
    if row.period == "monthly" and row.field != "joining_bonus":
        return row._replace(amount=row.amount * MONTHS, period="yearly")
    return row


# ---------- finding the columns ----------


def find_layout(block: Block) -> Layout:
    """Work out which column holds the names and which hold the amounts."""
    width = max(map(len, block.header + block.lines), default=0)
    values = value_columns(block, width)
    label = label_column(block, values[0] if values else width)
    headers = {column: column_text(block.header, column) for column in values}
    periods = {column: column_period(block.header, column) for column in values}

    yearly, yearly_clear = pick_column([c for c in values if periods[c] == "yearly"], headers)
    monthly, monthly_clear = pick_column([c for c in values if periods[c] == "monthly"], headers)
    if yearly is not None and monthly is not None:  # monthly is only used where the yearly cell is empty
        return Layout(width, label, yearly, monthly, is_clear=yearly_clear)
    if yearly is not None or monthly is not None:
        column, period = (yearly, "yearly") if monthly is None else (monthly, "monthly")
        agreed = combine(period, block.title)  # None if the title and the column disagree
        return Layout(width, label, plain=column, period=agreed, is_clear=yearly_clear and monthly_clear)

    pair = twelve_times_pair(block.lines, values)
    if pair:
        return Layout(width, label, yearly=pair[1], monthly=pair[0])
    plain, plain_clear = pick_column(values, headers)
    return Layout(width, label, plain=plain, period=block.title, is_clear=plain_clear)


def value_columns(block: Block, width: int) -> list[int]:
    """Find the amount columns, leaving out serial numbers and percentages."""
    amounts = {}
    for column in range(width):
        found = [parse_amount(cells[column]) for cells in block.lines if column < len(cells)]
        found = [amount for amount in found if amount is not None]
        has_period = column_period(block.header, column) is not None
        # Without a period in its header, a column needs amounts in at least a third of the lines.
        if (found and len(found) * 3 >= len(block.lines)) or (has_period and column > 0):
            amounts[column] = max(found, default=0)
    not_percent = [c for c in amounts if not re.search("%|percent", column_text(block.header, c), re.I)]
    large = [c for c in not_percent if amounts[c] > 100]
    return large or not_percent or list(amounts)


def column_text(header: list[Cells], column: int) -> str:
    """Join a column's header cells, as a header can take more than one line."""
    return " ".join(cells[column] for cells in header if column < len(cells)).strip()


def column_period(header: list[Cells], column: int) -> Period | None:
    """Read the period from a column's header cells, together or one by one."""
    together = heading_period(column_text(header, column))
    each = {heading_period(cells[column]) for cells in header if column < len(cells)} - {None}
    return together or (each.pop() if len(each) == 1 else None)


def label_column(block: Block, first_value: int) -> int:
    """Find the column with the most known names, so "Basic" beats a category such as "Fixed Pay"."""
    def known_names(column: int) -> int:
        names = [find_field(cells[column]) for cells in block.lines if column < len(cells)]
        return sum(name not in (None, IGNORED) for name in names)

    counts = {column: known_names(column) for column in range(first_value)}
    best = max(counts.values(), default=0)
    if best == 0:
        texts = [c for c in counts if any(c < len(cells) and is_text(cells[c]) for cells in block.lines)]
        return texts[-1] if texts else 0
    return max(column for column, count in counts.items() if count == best)


def pick_column(columns: list[int], headers: dict[int, str]) -> tuple[int | None, bool]:
    """Choose between columns for the same period; the second value is False if we had to guess."""
    if len(columns) < 2:
        return (columns[0] if columns else None), True
    new = [c for c in columns if re.search(r"\b(revised|new|proposed|offered)\b", headers[c], re.I)]
    not_old = [c for c in columns if not re.search(r"\b(current|existing|previous|old|last)\b", headers[c], re.I)]
    choice = new or not_old or columns
    return choice[0], len(choice) == 1


def twelve_times_pair(lines: list[Cells], values: list[int]) -> tuple[int, int] | None:
    """With two amount columns and no header, find the one that is 12 times the other."""
    if len(values) != 2:
        return None
    pairs = [[parse_amount(cells[c]) if c < len(cells) else None for c in values] for cells in lines]
    pairs = [pair for pair in pairs if all(pair)]
    if pairs and all(abs(a * MONTHS - b) <= MONTHS for a, b in pairs):
        return values[0], values[1]
    if pairs and all(abs(b * MONTHS - a) <= MONTHS for a, b in pairs):
        return values[1], values[0]
    return None


# ---------- reading rows ----------


def read_block(block: Block, layout: Layout, number: int) -> tuple[list[Row], list[str]]:
    """Read every line of a block; a line that cannot be read gives a warning, never silence."""
    rows, warnings = [], []
    for cells in block.lines:
        label = find_label(cells, layout)
        if not label:
            continue
        row = read_row(cells, label, layout, number)
        if row:
            rows.append(row)
        elif is_unreadable(cells, label, layout):
            warnings.append(f'We could not read the amount for "{label}", so it is not counted. Please check it.')
    return rows, warnings


def find_label(cells: Cells, layout: Layout) -> str | None:
    """Take the name from the name column, or from another cell when cells were merged."""
    if layout.label < len(cells) and is_text(cells[layout.label]):
        return cells[layout.label]
    return next((cell for cell in cells if is_text(cell)), None)


def read_row(cells: Cells, label: str, layout: Layout, number: int) -> Row | None:
    """Read the yearly amount if there is one, otherwise the monthly one."""
    choices = [(layout.yearly, "yearly"), (layout.monthly, "monthly"), (layout.plain, layout.period)]
    for column, header_period in choices:
        amount = parse_amount(cells[column]) if column is not None and column < len(cells) else None
        if amount is None:
            continue
        # In lines of text an empty cell disappears, so we cannot tell which column this was.
        if layout.yearly is not None and layout.monthly is not None and len(cells) < layout.width:
            header_period = None
        period = find_period(cells[column]) or combine(header_period, find_period(label))
        return Row(label, find_field(label), amount, period, number)
    return None


def combine(first: Period | None, second: Period | None) -> Period | None:
    """Use whichever is given; if the two disagree, the period stays open."""
    if first and second and first != second:
        return None
    return first or second


def is_unreadable(cells: Cells, label: str, layout: Layout) -> bool:
    """Tell a row with an odd amount ("up to 8,400") from a row that is simply empty."""
    if find_field(label) == IGNORED or is_not_pay(label):
        return False
    rest = [cell for cell in cells[cells.index(label) + 1:] if not is_blank(cell)]
    return any(re.search("[0-9]", cell) for cell in rest) if find_field(label) is None else bool(rest)


# ---------- lines of text ----------

CELL_GAP = re.compile(rf"\s*[:=|\t]\s*|\s{{2,}}|\.{{3,}}|\s+[-–]\s+(?={CURRENCY}?\s*[0-9])", re.IGNORECASE)
ONE_AMOUNT = rf" +{CURRENCY}? ?(?:{NUMBER})(?: ?(?:{UNIT})\b)?(?: ?/-)?(?: (?:{PERIOD_ENDING}))?"
AMOUNTS_AT_END = re.compile(rf"(?P<label>.*[a-z)])(?P<amounts>(?:{ONE_AMOUNT})+)", re.IGNORECASE)
HEADER_LINES = 3
MAX_LABEL_LENGTH = 60


def split_line(line: str) -> Cells:
    """Split "Label : amount" or "Label    amount" into cells, like a table row."""
    cells = [cell for cell in (part.strip() for part in CELL_GAP.split(line)) if cell]
    if len(cells) != 1 or len(line) > MAX_CELL_LENGTH or parse_amount(line) is not None:
        return cells
    match = AMOUNTS_AT_END.fullmatch(cells[0])  # "Basic 25,000 3,00,000" with single spaces
    if match is None:
        return cells
    amounts = re.findall(ONE_AMOUNT, match["amounts"], re.IGNORECASE)
    return [match["label"], *(amount.strip() for amount in amounts)]


def join_label_and_amounts(lines: list[Cells]) -> list[Cells]:
    """Put a label and its amounts back together when they came out on separate lines."""
    joined: list[Cells] = []
    for cells in lines:
        only_amounts = all(parse_amount(cell) is not None or cell in ("-", "–") for cell in cells)
        if only_amounts and joined:
            joined[-1] = joined[-1] + cells
        else:
            joined.append(cells)
    return joined


def salary_lines(page: str) -> list[Cells]:
    """Keep only the salary part of a page, so phone numbers and dates are not read as pay."""
    lines = join_label_and_amounts([cells for cells in map(split_line, page.splitlines()) if cells])
    fields = [line_field(cells) for cells in lines]
    parts = [i for i, field in enumerate(fields) if field not in (None, "ctc", IGNORED)]
    ctc_lines = [i for i, field in enumerate(fields) if field == "ctc" and has_amount(lines[i])]
    if not parts:
        return [lines[i] for i in ctc_lines]

    start, end = widen(lines, parts[0], parts[-1])
    above = lines[max(0, start - HEADER_LINES):start]
    header = [cells for cells in above if all(heading_words(cell) is not None for cell in cells)]
    inside = [split_unread_line(cells) for cells in lines[start:end + 1]]
    outside = [lines[i] for i in ctc_lines if not start <= i <= end]
    return header + inside + outside


EMPLOYEE_PF_WORDS = re.compile(
    r"\bemployees?\b.{0,30}\b(pf|provident fund)\b|\b(pf|provident fund)\b.{0,20}\bemployees?\b", re.IGNORECASE
)
OUTSIDE_PF_WARNING = (
    "The letter states an employee PF amount outside the salary table. We did not use it, so please check it."
)
MONEY_IN_TEXT = re.compile(rf"{CURRENCY} ?(?:{NUMBER})|\b[0-9]{{1,3}}(?:,[0-9]{{2,3}})+", re.IGNORECASE)


def employee_pf_outside(doc: Document, rows: list[Row]) -> list[str]:
    """Warn about employee PF stated outside the tables, because the total check cannot catch it."""
    names = ["employee_pf", BARE_PF] if any(row.field == "employer_pf" for row in rows) else ["employee_pf"]
    in_tables = {
        parse_amount(cell or "")
        for table in doc.tables
        for cells in table
        if any(find_field(name or "") in names for name in cells)
        for cell in cells
    }
    for page in doc.pages:
        lines = join_label_and_amounts([cells for cells in map(split_line, page.splitlines()) if cells])
        for i, cells in enumerate(lines):
            next_line = " ".join(lines[i + 1]) if i + 1 < len(lines) else ""
            amount = employee_pf_amount(cells, next_line, names)
            if amount and amount not in in_tables:
                return [OUTSIDE_PF_WARNING]
    return []


def employee_pf_amount(cells: Cells, next_line: str, names: list[str]) -> int | None:
    """Find an employee PF amount in a "Label : amount" line or in a sentence."""
    first = next((i for i, cell in enumerate(cells) if i > 0 and parse_amount(cell) is not None), None)
    if first and find_field(" ".join(cells[:first])) in names:
        return parse_amount(cells[first])
    text = " ".join(cells)
    if len(text) > MAX_LABEL_LENGTH and not MONEY_IN_TEXT.search(text):
        text = f"{text} {next_line}"  # a sentence that wraps onto the next line
    text = re.sub(r"['’‘]", "", text[:2 * MAX_CELL_LENGTH])
    text = re.sub(r"\bemployees (?=provident fund)", "", text, flags=re.IGNORECASE)  # the name of the scheme
    words, money = EMPLOYEE_PF_WORDS.search(text), MONEY_IN_TEXT.search(text)
    if not words or not money:
        return None
    after = MONEY_IN_TEXT.search(text, words.end())
    return parse_amount((after or money).group())


def line_field(cells: Cells) -> str | None:
    """Recognise a line that starts with a salary name and has a figure after it."""
    if len(cells[0]) > MAX_LABEL_LENGTH or not re.search("[0-9]", " ".join(cells[1:])):
        return None
    return next((find_field(cell) for cell in cells if is_text(cell) and find_field(cell)), None)


def widen(lines: list[Cells], start: int, end: int) -> tuple[int, int]:
    """Include nearby lines with money in them, so that unknown pay next to known pay is reported."""
    def is_money_line(cells: Cells) -> bool:
        return has_amount(cells) and len(cells[0]) <= MAX_LABEL_LENGTH and any(map(looks_like_money, cells[1:]))

    before = [i for i in range(max(0, start - HEADER_LINES), start) if is_money_line(lines[i])]
    while before:
        start = before[0]
        before = [i for i in range(max(0, start - HEADER_LINES), start) if is_money_line(lines[i])]
    after = [i for i in range(end + 1, min(len(lines), end + 1 + HEADER_LINES)) if is_money_line(lines[i])]
    while after:
        end = after[-1]
        after = [i for i in range(end + 1, min(len(lines), end + 1 + HEADER_LINES)) if is_money_line(lines[i])]
    return start, end


def split_unread_line(cells: Cells) -> Cells:
    """Split "Internet Allowance up to 8,400" after the name, so that it gives a warning."""
    if len(cells) != 1 or len(cells[0]) > MAX_LABEL_LENGTH or not re.search("[0-9]", cells[0]):
        return cells
    words = cells[0].split()
    for count in range(len(words) - 1, 0, -1):
        if find_field(" ".join(words[:count])):
            return [" ".join(words[:count]), " ".join(words[count:])]
    return cells
