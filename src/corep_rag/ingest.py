"""Turn the official C 01.00 template and instructions into one rule per row.

The Excel template decides which rows exist. The PDF supplies the text for each
row, together with the page it came from so that every citation can be checked.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import openpyxl
import pymupdf

from .config import RULES_PATH, TEMPLATE_PATH, INSTRUCTIONS_PATH

SHEET = "C 01.00 - OWN FUNDS (CA1)"
START = re.compile(r"C 01\.00\s*-\s*OWN FUNDS \(CA1\)")
END = re.compile(r"C 02\.00\s*-\s*OWN FUNDS REQUIREMENTS \(CA2\)")
ROW_LINE = re.compile(r"^\s*(\d{4})\s*$")
FOOTER = re.compile(r"^\s*Effective from .*$")


def load_template(path: Path = TEMPLATE_PATH) -> list[dict]:
    """Return the rows of C 01.00 in template order."""
    sheet = openpyxl.load_workbook(path, read_only=True)[SHEET]
    rows = []
    for cells in sheet.iter_rows(values_only=True):
        values = [str(c).strip() for c in cells if c not in (None, "")]
        if len(values) >= 3 and re.fullmatch(r"\d{4}", values[0]):
            rows.append(
                {"row": values[0], "id": values[1], "item": " ".join(values[2].split())}
            )
    return rows


def load_section_lines(path: Path = INSTRUCTIONS_PATH) -> list[tuple[int, str]]:
    """Return (page number, line) pairs for the C 01.00 section only."""
    lines: list[tuple[int, str]] = []
    inside = False
    with pymupdf.open(path) as doc:
        for number, page in enumerate(doc, start=1):
            if number < 7:  # table of contents repeats the same headings
                continue
            for line in page.get_text().splitlines():
                if not inside and START.search(line):
                    inside = True
                    continue
                if inside and END.search(line):
                    return lines
                if inside and not FOOTER.match(line):
                    lines.append((number, line))
    raise ValueError("Could not find the end of the C 01.00 section")


def clean(lines: list[str]) -> str:
    text = " ".join(" ".join(lines).split())
    return re.sub(r"(\w)- (?=[a-z])", r"\1", text)  # words split across lines


def build_rules(template: list[dict], lines: list[tuple[int, str]]) -> list[dict]:
    order = {r["row"]: i for i, r in enumerate(template)}
    found: dict[str, dict] = {}
    current, last = None, -1
    for page, line in lines:
        match = ROW_LINE.match(line)
        # Rows appear in template order; anything else is a number in the text.
        if match and order.get(match[1], -1) > last:
            current, last = match[1], order[match[1]]
            found[current] = {"lines": [], "first": page, "last": page}
        elif current:
            found[current]["lines"].append(line)
            if line.strip():
                found[current]["last"] = page
    rules = []
    for row in template:
        hit = found.get(row["row"])
        rules.append(
            {
                **row,
                "text": clean(hit["lines"]) if hit else "",
                "page_first": hit["first"] if hit else None,
                "page_last": hit["last"] if hit else None,
            }
        )
    return rules


def main() -> None:
    rules = build_rules(load_template(), load_section_lines())
    RULES_PATH.parent.mkdir(parents=True, exist_ok=True)
    RULES_PATH.write_text(json.dumps(rules, indent=2, ensure_ascii=False), "utf-8")
    missing = [r["row"] for r in rules if not r["text"]]
    print(f"{len(rules)} template rows, {len(rules) - len(missing)} with instructions")
    print("No instructions found for:", ", ".join(missing) or "none")


if __name__ == "__main__":
    main()
