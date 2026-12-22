"""Fill in the official template and add an audit trail."""
from __future__ import annotations

from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font

from .assistant import Result
from .config import TEMPLATE_PATH
from .ingest import SHEET


def write_report(result: Result, path: Path) -> Path:
    book = openpyxl.load_workbook(TEMPLATE_PATH)
    sheet = book[SHEET]
    amount_column = next(
        cell.column
        for row in sheet.iter_rows(max_row=6)
        for cell in row
        if str(cell.value).strip() == "Amount"
    )
    for cells in sheet.iter_rows():
        row = next((str(c.value).strip() for c in cells if c.value is not None), "")
        if row in result.totals:
            cell = sheet.cell(cells[0].row, amount_column)
            cell.value = float(result.totals[row])
            cell.number_format = "#,##0;(#,##0)"

    _table(
        book, "Audit trail",
        ["Row", "Item", "Amount", "From the scenario", "Quote from the rule",
         "PDF page", "Reason"],
        [[e["row"], e["item"], float(e["amount"]),
          f"{e['description']} ({e['amount_text']})", e["quote"], e["page"],
          e["reason"]] for e in result.accepted],
    )
    _table(
        book, "Needs review",
        ["From the scenario", "Suggested row", "Why it was held back", "Reason"],
        [[f"{e['description']} ({e['amount_text']})", e.get("row") or "",
          "; ".join(e["problems"]), e.get("reason", "")] for e in result.review]
        + [["", "", warning, ""] for warning in result.warnings],
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    return path


def _table(book, title: str, headers: list[str], rows: list[list]) -> None:
    sheet = book.create_sheet(title)
    sheet.append(headers)
    for row in rows:
        # A leading '=' would make Excel run the text as a formula.
        sheet.append(["'" + v if isinstance(v, str) and v[:1] in "=+@" and v else v
                      for v in row])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for column in sheet.columns:
        sheet.column_dimensions[column[0].column_letter].width = 32
        for cell in column:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    sheet.freeze_panes = "A2"
