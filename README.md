# COREP Own Funds Assistant

Describe a bank's capital position in plain English. The assistant finds the right
rows in COREP template C 01.00 (Own Funds), fills in the official Excel template,
and quotes the rule behind every number.

This is a prototype. It covers one template, C 01.00, and is not for real
regulatory filing.

## Example

> The bank has £10m in fully paid up ordinary shares and £5m in share premium on them.
> Goodwill on the balance sheet is £2m, and the cash flow hedge reserve shows an accounting
> loss of £800,000. It spent £14m on staff salaries.

| Row | Item | Amount |
|---|---|---|
| 0040 | Fully paid up capital instruments | 10,000,000 |
| 0060 | Share premium | 5,000,000 |
| 0310 | Goodwill (deduction) | -2,000,000 |
| 0270 | Cash flow hedge reserve | 800,000 |
| 0010 | **Own funds total** | **13,800,000** |

The £14m of salaries is not own funds, so it goes to "Needs review".

## Why it is more than a prompt

A language model can choose a plausible but wrong row or invent a rule. Here, an
entry reaches the report only if code confirms all five of these:

1. The amount appears in the user's text.
2. The row was one of the candidates offered to the model.
3. The quote appears word for word in the official rule.
4. If the same kind of row exists in several capital tiers, such as "Share premium", the
   user's text names the tier.
5. If the row is for retained earnings, the user's text mentions a profit, loss or earnings.

Anything that fails goes to a "Needs review" sheet with the reason. Code, not the
model, reads the amounts, sets the signs and adds up the totals.

## How it works

```
scenario -> split into items -> search the rules -> choose a row -> check -> Excel
              (Gemini)         (BM25 + embeddings)    (Gemini)     (code)
```

- **Rules:** 108 template rows, each matched to its official instructions and page number.
- **Search:** keyword (BM25) and embedding (bge-small) rankings, combined with
  reciprocal rank fusion.
- **Candidates:** if a search result exists in several tiers, the matching rows from the other
  tiers are offered too. Tier totals are never offered, because code calculates them.
- **Signs:** deductions are negative. Rows 0270, 0280 and 0285 are reversed, because the
  rulebook reports a loss there as a positive number.
- **Totals:** follow the template's hierarchy and leave out memorandum rows.

## Results

Measured on held-out test sets, each scored once in its final form. Settings were chosen on
separate tuning sets.

**Search**, 50 plain-English questions, each with one correct row:

| Method | Correct row first | In top 3 | In top 8 |
|---|---|---|---|
| Keywords only (BM25) | 56% | 70% | 84% |
| Embeddings only | 62% | 80% | 88% |
| **Combined** | 64% | 86% | 90% |

**Full assistant**, gemini-2.5-flash:

| | Version 1 (17 scenarios) | Version 2 (20 new scenarios) |
|---|---|---|
| Correct entries | 27 of 27 | 16 of 17 |
| Wrong entries accepted | 2 | 0 |
| Amounts correctly held back | 3 of 5 | 10 of 10 |

Version 1 accepted staff salaries as a loss and guessed a capital tier. Version 2 added
checks 4 and 5 above. It was scored on new scenarios written before the fix, so the two
columns use different questions. Its one miss was a valid entry, ineligible interim
profit, that went to "Needs review" instead of the report.

These are small test sets, so treat the scores as an indication, not a guarantee.

## Run it

You need Python 3.11 and a Gemini API key. Commands are for Windows PowerShell.

1. Download two files from the Bank of England's
   [banking reporting page](https://www.bankofengland.co.uk/prudential-regulation/regulatory-reporting/regulatory-reporting-banking-sector/banks-building-societies-and-investment-firms),
   from the own funds (COREP) entries dated 1 January 2022 to 31 December 2026. Save them as:

   | File | Save as |
   |---|---|
   | [Annex II instructions (PDF)](https://www.bankofengland.co.uk/-/media/boe/files/prudential-regulation/regulatory-reporting/banking/corep-own-funds-instructions.pdf) | `data/source/corep-own-funds-instructions.pdf` |
   | Annex I template (XLSX) | `data/source/c0100-template.xlsx` |

2. Install and run:

```powershell
pip install -r requirements.txt
copy .env.example .env        # then add your Gemini key
$env:PYTHONPATH = "src"
python -m corep_rag.ingest    # builds data/rules.json from the two files
python -m corep_rag "The bank has £10m in fully paid up ordinary shares."
```

Tests:

```powershell
python -m pytest
python eval/run_search.py test
python eval/run_scenarios.py test    # calls Gemini
```

## Limits

- It covers C 01.00 only, using instructions in force from 1 January 2022 to 31 December 2026.
  New instructions apply from 1 January 2027 and are not covered.
- The checks prove that a quote is real, not that the chosen row is the best one.
- The questions and expected answers were written from the rulebook, but no regulatory
  reporting specialist has reviewed them.
- If AT1 or Tier 2 goes negative, it warns you but does not move the excess up a tier.
- It does not calculate thresholds, such as the 17.65% limit.
- Scenario text is sent to Google's Gemini API, so do not enter confidential data.

## Source documents

The instructions and template are published by the Prudential Regulation Authority, Bank of
England. Their terms do not allow copies to be passed on, so the documents, the rule text
extracted from them and the filled-in reports are not in this repository. This project is
not affiliated with or endorsed by the Bank of England.
