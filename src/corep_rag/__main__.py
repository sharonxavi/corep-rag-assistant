"""Usage: python -m corep_rag "The bank has £10m of ordinary shares..." """
import argparse
from datetime import datetime
from pathlib import Path

from .assistant import Assistant, Gemini
from .report import write_report


def main() -> None:
    parser = argparse.ArgumentParser(prog="corep_rag")
    parser.add_argument("scenario", help="Bank capital position in plain English")
    parser.add_argument("--out", type=Path, help="Excel file to write")
    args = parser.parse_args()

    result = Assistant(Gemini()).run(args.scenario)
    for e in result.accepted:
        print(f"{e['row']}  {e['amount']:>16,}  {e['item']}  (PDF p.{e['page']})")
        print(f'      "{e["quote"]}"')
    for e in result.review:
        print(f"REVIEW  {e['description']} ({e['amount_text']}): "
              f"{'; '.join(e['problems'])}")
    for warning in result.warnings:
        print("WARNING ", warning)
    if "0010" in result.totals:
        print(f"Own funds total: {result.totals['0010']:,}")

    out = args.out or Path("reports") / f"C0100_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    print("Saved", write_report(result, out))


if __name__ == "__main__":
    main()
