"""Builds QA's own offer-letter PDFs in memory (made-up data). Not based on samples/."""
import pymupdf

RUPEE_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


class Letter:
    def __init__(self, font="tiro", size=10, page=(595, 842)):
        self.doc, self.font, self.size, self.page_size = pymupdf.open(), font, size, page
        self.new_page()

    def new_page(self):
        self.page = self.doc.new_page(width=self.page_size[0], height=self.page_size[1])
        self.y = 60
        return self

    def write(self, x, y, text):
        if "₹" in text:  # the built-in PDF fonts have no rupee sign
            self._rupee(x, y, text)
        else:
            self.page.insert_text((x, y), text, fontsize=self.size, fontname=self.font)

    def _rupee(self, x, y, text):
        writer = pymupdf.TextWriter(self.page.rect)
        writer.append((x, y), text, font=pymupdf.Font(fontfile=RUPEE_FONT), fontsize=self.size)
        writer.write_text(self.page)

    def lines(self, *texts, x=50):
        for text in texts:
            if self.y > self.page_size[1] - 50:
                self.new_page()
            self.write(x, self.y, text)
            self.y += self.size * 1.7
        return self

    def table(self, rows, widths=None, ruled=True, row_height=20, x=50):
        """Ruled (or unruled) grid. Moves to a new page when full, like a table split across pages."""
        widths = widths or [230] + [110] * (max(map(len, rows)) - 1)
        for row in rows:
            if self.y + row_height > self.page_size[1] - 50:
                self.new_page()
            left = x
            for i, width in enumerate(widths):
                if ruled:
                    self.page.draw_rect(pymupdf.Rect(left, self.y, left + width, self.y + row_height), width=0.7)
                cell = row[i] if i < len(row) else ""
                if cell:
                    self.write(left + 4, self.y + row_height - 7, cell)
                left += width
            self.y += row_height
        self.y += 20
        return self

    def bytes(self, **save):
        return self.doc.tobytes(**save)
