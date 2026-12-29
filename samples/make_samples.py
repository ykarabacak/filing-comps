"""Writes the two example files. Every holding in them is invented."""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

HERE = Path(__file__).parent
HEAD = {"font": Font(name="Arial", bold=True, color="FFFFFF"), "fill": PatternFill("solid", fgColor="12355B")}


def write(sheet, row: int, values, bold=False, head=False) -> None:
    for column, value in enumerate(values, 1):
        cell = sheet.cell(row, column, value)
        cell.font = HEAD["font"] if head else Font(name="Arial", bold=bold)
        if head:
            cell.fill = HEAD["fill"]


def widths(sheet, sizes) -> None:
    for letter, size in zip("ABCDEFG", sizes, strict=False):
        sheet.column_dimensions[letter].width = size


def simple() -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Invented example"
    write(sheet, 1, ["Ticker", "Company", "Shares", "Average cost (USD)"], head=True)
    rows = [
        ("A", "Agilent Technologies", 40, 118.5),
        ("KO", "Coca-Cola", 120, 58.2),
        ("MSFT", "Microsoft", 15, 310),
        ("JPM", "JPMorgan Chase", 25, 142.75),
        ("WMT", "Walmart", 60, 71.4),
        ("TSM", "Taiwan Semiconductor", 30, None),
    ]
    for n, row in enumerate(rows, 2):
        write(sheet, n, row)
        sheet.cell(n, 4).number_format = "#,##0.00"
    widths(sheet, (10, 28, 10, 20))
    sheet.freeze_panes = "A2"
    book.save(HERE / "Sample portfolio.xlsx")


def messy() -> None:
    book = Workbook()
    notes = book.active
    notes.title = "Notes"
    write(notes, 1, ["Invented example. The holdings are on the second sheet."])
    sheet = book.create_sheet("My shares 2026")
    write(sheet, 1, ["My shares (invented example)"], bold=True)
    write(sheet, 2, ["last edited in a hurry"])
    write(sheet, 4, ["Security", "Symbol", "Qty", "Avg. price", "Remarks"], head=True)
    rows = [
        ("Agilent", "NYSE:A", "1,200", "$118.50", "text, not numbers"),
        ("Microsoft Corp.", None, 10, 300, "first purchase"),
        ("microsoft", "msft", 5, 420, "second purchase, same share"),
        (None, None, None, None, None),
        ("Ford", None, 200, "12,40", "a decimal comma, no ticker"),
        ("Coca Cola", "KO", "1.250", 58.2, "1.250 or 1,250?"),
        ("ASML", "ASML", 4, "€ 610.00", "paid in euros"),
        ("Alphabet class C", "GOOG", 12, None, "no cost known"),
        ("Walmart", "TGT", 20, 95, "name and ticker do not agree"),
        ("My cousin's bakery", None, 100, 1, "not a listed company"),
        ("JPMorgan", "JPM", -5, 150, "short position"),
        ("Cash", None, 2500, None, None),
        ("TOTAL", None, "=SUM(C5:C16)", None, None),
    ]
    for n, row in enumerate(rows, 5):
        write(sheet, n, row, bold=row[0] == "TOTAL")
    widths(sheet, (24, 12, 10, 12, 34))
    book.save(HERE / "Messy portfolio.xlsx")


if __name__ == "__main__":
    simple()
    messy()
