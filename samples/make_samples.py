"""Makes the sample offer letters. Every company and person in them is made up.

Run from the project folder:  python samples/make_samples.py
"""

from pathlib import Path

import pymupdf

FOLDER = Path(__file__).parent

# The built-in PDF fonts have no rupee sign, so we use the first installed font that has one.
FONT_FILES = [
    "/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/calibri.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
]

LEFT, RIGHT, TOP, BOTTOM = 60, 535, 60, 770  # A4 page is 595 x 842 points
SIZE = 10.5
LINE = 15
ROW = 20


def find_font() -> str:
    """Pick a font file that can draw the rupee sign."""
    for path in FONT_FILES:
        if Path(path).exists() and pymupdf.Font(fontfile=path).has_glyph(ord("₹")):
            return path
    raise SystemExit("No font with a rupee sign was found. Add the path of one to FONT_FILES.")


class Letter:
    """Writes text and tables down the page, starting a new page when one is full."""

    def __init__(self) -> None:
        self.font_file = find_font()
        self.font = pymupdf.Font(fontfile=self.font_file)
        self.pdf = pymupdf.open()
        self.new_page()

    def new_page(self) -> None:
        self.page = self.pdf.new_page(width=595, height=842)
        self.page.insert_font(fontname="body", fontfile=self.font_file)
        self.y = TOP

    def make_room(self, height: float) -> None:
        if self.y + height > BOTTOM:
            self.new_page()

    def write(self, x: float, text: str, size: float = SIZE) -> None:
        self.page.insert_text((x, self.y), text, fontname="body", fontsize=size)

    def heading(self, text: str, size: float = 13) -> None:
        self.make_room(60)
        self.y += 8
        self.write(LEFT, text, size)
        self.y += LINE + 5

    def lines(self, *texts: str) -> None:
        for text in texts:
            self.make_room(LINE)
            self.write(LEFT, text)
            self.y += LINE
        self.y += 6

    def paragraph(self, text: str) -> None:
        self.lines(*self.wrap(text))

    def wrap(self, text: str) -> list[str]:
        lines, current = [], ""
        for word in text.split():
            longer = f"{current} {word}".strip()
            if current and self.font.text_length(longer, SIZE) > RIGHT - LEFT:
                lines.append(current)
                current = word
            else:
                current = longer
        return [*lines, current]

    def table(self, rows: list[list[str]], widths: list[int]) -> None:
        """Draw a table with lines; it carries on to the next page without repeating the header."""
        self.y += 4
        for row in rows:
            self.make_room(ROW)
            x = LEFT
            for text, width in zip(row, widths):
                self.page.draw_rect((x, self.y - 14, x + width, self.y - 14 + ROW), width=0.7)
                self.write(x + 6, text)
                x += width
            self.y += ROW
        self.y += 10

    def label_lines(self, rows: list[tuple[str, str]]) -> None:
        """Write "Label : amount" lines, with no table."""
        for label, amount in rows:
            self.make_room(LINE)
            self.write(LEFT + 10, label)
            self.write(LEFT + 230, f": {amount}")
            self.y += LINE + 2
        self.y += 8

    def save(self, name: str) -> None:
        """Add page numbers, then save only the letters of the font that were used."""
        for number, page in enumerate(self.pdf, start=1):
            page.insert_text((LEFT, 810), f"Page {number} of {len(self.pdf)}", fontname="body", fontsize=8,
                             fontfile=self.font_file)
        self.pdf.subset_fonts()
        self.pdf.save(FOLDER / name, garbage=4, deflate=True)


def opening(company: str, address: str, date: str, name: str, role: str) -> Letter:
    """Start a letter the way most offer letters start."""
    letter = Letter()
    letter.heading(company, 16)
    letter.lines(address)
    letter.lines(f"Date: {date}")
    letter.lines(f"To: {name}")
    letter.heading("Letter of Offer")
    letter.lines(f"Dear {name.split()[0]},")
    letter.paragraph(f"We are pleased to offer you the position of {role} at {company}.")
    return letter


def closing(letter: Letter, signatory: str, title: str, company: str) -> None:
    """End a letter with an acceptance section."""
    letter.make_room(130)
    letter.paragraph("Please sign and return a copy of this letter within 7 days to confirm your acceptance.")
    letter.lines(f"For {company}", signatory, title)
    letter.lines("Accepted by: ______________________     Date: ______________")


def letter_1() -> Letter:
    """Ruled table with yearly amounts only."""
    company = "Zorvane Softworks Private Limited"
    letter = opening(company, "14 Lakeview Tech Park, Bengaluru 560103", "4 January 2027",
                     "Asha Nerivel", "Software Test Engineer")
    letter.paragraph("You will join us on 1 February 2027 at our Bengaluru office and report to the QA Manager. "
                     "Your annual CTC will be ₹6,00,000. The full break-up is given below.")
    letter.heading("Compensation")
    letter.table([
        ["Salary component", "Annual amount (₹)"],
        ["Basic Salary", "₹3,00,000"],
        ["House Rent Allowance (HRA)", "₹1,20,000"],
        ["Special Allowance", "₹84,000"],
        ["Employer PF Contribution", "₹36,000"],
        ["Performance Bonus", "₹60,000"],
        ["Total Cost to Company (CTC)", "₹6,00,000"],
    ], [300, 175])
    letter.paragraph("The performance bonus is paid once a year and depends on your rating and the results of the company.")
    letter.heading("Terms of employment")
    letter.paragraph("You will be on probation for six months from your date of joining.")
    letter.paragraph("After confirmation, either party may end this employment by giving 60 days notice in writing, "
                     "or basic salary in place of notice.")
    letter.paragraph("There is no service bond attached to this offer. The company will reimburse your travel expenses "
                     "for joining, up to Rs. 10,000, on submission of bills.")
    letter.paragraph("Your salary will be transferred to your bank account on the last working day of each month.")
    closing(letter, "Devika Ormanth", "Head of People", company)
    return letter


def letter_2() -> Letter:
    """Two tables; the salary one has monthly and annual columns and runs on to the next page."""
    company = "Quillmere Diagnostics Private Limited"
    letter = opening(company, "3rd Floor, Palmgrove Arcade, Bengaluru 560034", "11 January 2027",
                     "Rohan Tavisker", "Senior QA Engineer")
    letter.table([
        ["Employee reference", "QMD-2041"],
        ["Date of joining", "15 February 2027"],
        ["Work location", "Bengaluru"],
        ["Reporting to", "Engineering Manager"],
    ], [200, 275])
    letter.heading("Notice period")
    letter.paragraph("The notice period applicable to you is ninety (90) days on either side. The company may, at its "
                     "discretion, accept salary in place of part of the notice period.")
    letter.heading("Transfer")
    letter.paragraph("Your initial place of work is Bengaluru. However, you may be transferred to any location, "
                     "department or office of the company in India, depending on business needs, on the terms that "
                     "apply at that location.")
    letter.heading("Confidentiality")
    letter.paragraph("You must keep all patient, customer and business information confidential during your employment "
                     "and after it ends. You must return all company property on your last working day.")
    letter.heading("Working hours and leave")
    letter.paragraph("Our working week is Monday to Friday. You are entitled to 18 days of paid leave in a calendar "
                     "year, in addition to the public holidays announced by the company at the start of each year.")
    letter.heading("Annexure A: Salary structure")
    letter.table([
        ["Component", "Monthly (₹)", "Annual (₹)"],
        ["Basic Pay", "32,000", "3,84,000"],
        ["HRA", "12,800", "1,53,600"],
        ["Conveyance Allowance", "1,600", "19,200"],
        ["Leave Travel Allowance", "2,000", "24,000"],
        ["Special Allowance", "25,721", "3,08,652"],
        ["Gross Salary", "74,121", "8,89,452"],
        ["Provident Fund - Employer Contribution", "3,840", "46,080"],
        ["Gratuity", "1,539", "18,468"],
        ["Group Medical Insurance", "500", "6,000"],
        ["Cost to Company", "80,000", "9,60,000"],
    ], [255, 110, 110])
    letter.paragraph("Income tax and professional tax will be deducted from your salary as required by law.")
    closing(letter, "Kabir Solunke", "Director, Human Resources", company)
    return letter


def letter_3() -> Letter:
    """Table with monthly amounts only; the CTC is in a sentence."""
    company = "Brindlefox Retail Technologies LLP"
    letter = opening(company, "22 Orchard Cross Road, Bengaluru 560078", "18 January 2027",
                     "Meher Dastoli", "Automation Engineer")
    letter.paragraph("Your cost to company (CTC) will be Rs. 7,20,000/- per annum. Your monthly salary will be paid "
                     "as shown in this table.")
    letter.table([
        ["Earnings and benefits", "Amount per month"],
        ["Basic", "24,000.00"],
        ["House Rent Allowance", "9,600.00"],
        ["Food Allowance", "2,200.00"],
        ["Flexible Allowance", "21,246.00"],
        ["PF (Employer)", "1,800.00"],
        ["Gratuity", "1,154.00"],
    ], [300, 175])
    letter.heading("Service agreement")
    letter.paragraph("You will sign a service agreement for a minimum period of 24 months from your date of joining. "
                     "If you leave before completing this period, you must pay Rs. 1,00,000 to the company as "
                     "liquidated damages.")
    letter.heading("Separation")
    letter.paragraph("Once you are confirmed, you may resign by giving one month's notice in writing. During probation, "
                     "a notice of 15 days is enough.")
    letter.paragraph("We will provide relocation assistance of up to Rs. 30,000 if you are moving to Bengaluru.")
    closing(letter, "Ishaan Verrakal", "Partner", company)
    return letter


def letter_4() -> Letter:
    """No table: "Label : amount" lines."""
    company = "Tamarind Loop Logistics Private Limited"
    letter = opening(company, "7 Millstone Street, Bengaluru 560022", "25 January 2027",
                     "Farid Ullambe", "Operations Analyst")
    letter.paragraph("Your joining date is 1 March 2027. For questions, call our HR desk on 080 5550 0142.")
    letter.heading("Salary details (per annum)")
    letter.label_lines([
        ("Basic Salary", "Rs. 1,92,000/-"),
        ("H.R.A.", "Rs. 76,800/-"),
        ("Special Allowance", "Rs. 1,49,929/-"),
        ("Employer's PF Contribution", "Rs. 23,040/-"),
        ("Gratuity", "Rs. 9,231/-"),
        ("Medical Insurance Premium", "Rs. 5,000/-"),
        ("Variable Pay", "Rs. 24,000/-"),
        ("Total CTC", "Rs. 4,80,000/-"),
    ])
    letter.paragraph("You will also receive a one-time joining bonus of Rs. 25,000 with your first salary. If you resign "
                     "within one year of joining, the company will recover the joining bonus from your final settlement.")
    letter.heading("General terms")
    letter.paragraph("The notice period is 30 days during probation and 45 days after confirmation.")
    letter.paragraph("The company may depute you to any of its offices or client sites at short notice.")
    closing(letter, "Leela Brahmankar", "HR Manager", company)
    return letter


def letter_5() -> Letter:
    """Higher salary with subtotals, LPA wording, a hidden bond and a 3-month notice."""
    company = "Halcyon Marrow Analytics Private Limited"
    letter = opening(company, "Tower C, Silverline Business Bay, Bengaluru 560066", "1 February 2027",
                     "Nandita Orvakal", "Lead Data Engineer")
    letter.paragraph("We are offering you a total CTC of 24 LPA, made up of fixed pay and performance pay. Annexure 1 gives "
                     "the details. The sign-on bonus in Annexure 2 is paid in addition to this amount.")
    letter.heading("Learning and development")
    letter.paragraph("The company will sponsor your cloud certification and onboarding programme. Should you choose to "
                     "leave within eighteen (18) months of joining, you will be required to repay the training costs of "
                     "Rs. 1,50,000 in full before your relieving letter is issued.")
    letter.heading("Ending your employment")
    letter.paragraph("After confirmation, you are required to give three months' notice before leaving the company. "
                     "The company will give you the same notice, except in cases of misconduct.")
    letter.heading("Place of work")
    letter.paragraph("You will be based in Bengaluru and may be relocated to any other office of the company or its group.")
    letter.heading("Other terms")
    letter.paragraph("You may not take up any other paid work while you are employed with us. All work you create in "
                     "the course of your employment belongs to the company.")
    letter.new_page()
    letter.heading("Annexure 1: Annual compensation")
    letter.table([
        ["Sr.", "Component", "Amount (INR per annum)"],
        ["1", "Base Salary", "9,60,000"],
        ["2", "House Rent Allowance", "3,84,000"],
        ["3", "LTA", "60,000"],
        ["4", "Special Allowance", "4,62,624"],
        ["", "Sub Total (A)", "18,66,624"],
        ["5", "Employer Provident Fund", "1,15,200"],
        ["6", "Gratuity", "46,176"],
        ["7", "Group Insurance", "12,000"],
        ["", "Total Fixed Pay (B)", "20,40,000"],
        ["8", "Performance Linked Incentive", "3,60,000"],
        ["", "Total Cost to Company", "24,00,000"],
    ], [45, 265, 165])
    letter.heading("Deductions from your salary")
    letter.table([
        ["Deduction", "Amount (INR per annum)"],
        ["Employee PF Contribution", "1,15,200"],
        ["Professional Tax", "2,500"],
        ["TDS", "As applicable"],
    ], [310, 165])
    letter.heading("Annexure 2: One-time payment")
    letter.table([["Payment", "Amount (INR)"], ["Sign-on Bonus", "2,00,000"]], [310, 165])
    closing(letter, "Omkar Thessaly", "Vice President, People", company)
    return letter


def letter_that_does_not_add_up() -> Letter:
    """The parts come to ₹7,20,000, but the CTC says ₹8,00,000."""
    company = "Pebblewick Learning Private Limited"
    letter = opening(company, "9 Fernhill Lane, Bengaluru 560041", "8 February 2027",
                     "Tejas Quorinth", "Product Support Engineer")
    letter.table([
        ["Component", "Yearly amount"],
        ["Basic Salary", "₹3,60,000"],
        ["HRA", "₹1,44,000"],
        ["Special Allowance", "₹1,72,800"],
        ["Employer PF", "₹43,200"],
        ["Annual CTC", "₹8,00,000"],
    ], [300, 175])
    letter.paragraph("Your notice period will be 90 days.")
    closing(letter, "Ruhi Candeloro", "People Partner", company)
    return letter


def letter_with_every_detail() -> Letter:
    """One letter with every salary part and every clause that the app looks for."""
    company = "Marigold Byteworks Private Limited"
    letter = opening(company, "4th Floor, Juniper Tech Park, Bengaluru 560103", "4 January 2027",
                     "Aarohi Velankar", "Senior Test Engineer")
    letter.paragraph("Your annual CTC will be ₹12,00,000. The break-up is given below. Variable pay depends on your "
                     "performance and is paid once a year.")
    letter.heading("Annual salary structure")
    letter.table([
        ["Component", "Amount (₹ per annum)"],
        ["Basic Pay", "4,80,000"],
        ["House Rent Allowance", "1,92,000"],
        ["Special Allowance", "2,40,912"],
        ["Conveyance Allowance", "24,000"],
        ["Medical Allowance", "12,000"],
        ["Employer PF", "36,000"],
        ["Gratuity", "23,088"],
        ["Group Insurance", "12,000"],
        ["Variable Pay", "1,80,000"],
        ["Total CTC", "12,00,000"],
    ], [300, 175])
    letter.heading("Deductions from your salary")
    letter.table([["Deduction", "Amount (₹ per annum)"], ["Employee PF", "36,000"]], [300, 175])
    letter.heading("One-time payment")
    letter.table([["Payment", "Amount (₹)"], ["Joining Bonus", "1,00,000"]], [300, 175])
    letter.heading("Service bond")
    letter.paragraph("If you leave before completing the service bond of 24 months, you will have to pay the company "
                     "Rs. 1,00,000.")
    letter.heading("Notice period")
    letter.paragraph("The notice period will be 90 days from either side.")
    letter.heading("Transfer")
    letter.paragraph("You may be transferred to any office of the company in India.")
    closing(letter, "Devika Sorenson", "Head of People", company)
    letter.paragraph("Sample letter for testing. This company and these people are made up.")
    return letter


def save_scanned_copy(source: str, name: str) -> None:
    """Turn a letter into pictures of its pages, like a scanner does, so it has no text."""
    scan = pymupdf.open()
    with pymupdf.open(FOLDER / source) as letter:
        for page in letter:
            picture = page.get_pixmap(dpi=110, colorspace=pymupdf.csGRAY).tobytes("jpeg", jpg_quality=60)
            scan.new_page(width=595, height=842).insert_image(page.rect, stream=picture)
    scan.save(FOLDER / name, garbage=4, deflate=True)


def main() -> None:
    """Make every sample."""
    letter_1().save("1_yearly_table.pdf")
    letter_2().save("2_monthly_and_annual_table.pdf")
    letter_3().save("3_monthly_table_ctc_in_sentence.pdf")
    letter_4().save("4_label_lines.pdf")
    letter_5().save("5_higher_salary.pdf")
    letter_that_does_not_add_up().save("6_does_not_add_up.pdf")
    save_scanned_copy("1_yearly_table.pdf", "7_scanned.pdf")
    letter_with_every_detail().save("8_every_detail.pdf")


if __name__ == "__main__":
    main()
