"""Checks that do not trust the language model.

An entry reaches the report only if its amount is in the user's text, its row
was one of the search results, and its quote really is in the official rule.
"""
from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal

from .retrieve import parent_id

UNITS = {
    "": 1, "k": 10**3, "thousand": 10**3, "m": 10**6, "mn": 10**6,
    "million": 10**6, "bn": 10**9, "b": 10**9, "billion": 10**9,
}
MONEY = re.compile(
    r"^\s*(?:£|€|\$|GBP|EUR|USD)?\s*(\d[\d,]*(?:\.\d+)?)\s*"
    r"(thousand|million|billion|mn|bn|k|m|b)?\s*(?:pounds|euros|GBP|EUR|USD)?\s*$",
    re.I,
)
MIN_QUOTE_WORDS = 3

# Words in a scenario that show which capital tier an item belongs to.
TIER_WORDS = {
    "CET1": r"\bcet ?1\b|common equity|\b(?:ordinary|common) (?:shares?|stock)\b",
    "AT1": r"\bat1\b|additional tier (?:1|one)\b|contingent convertible|\bcocos?\b",
    "T2": r"\bt2\b|\btier (?:2|two)\b",
}
TIER_IDS = {"CET1": "1.1.1", "AT1": "1.1.2", "T2": "1.2"}
TIER_NAMES = re.compile(r"\b(?:cet1|at1|t2|(?:common equity|additional) tier 1|tier 2)\b")
# Totals of whole tiers. The code calculates these, so nothing is posted to them.
TOTAL_ROWS = {"0010", "0015", "0020", "0530", "0750"}
PROFIT_WORDS = r"\b(?:profits?|loss(?:es)?|earnings|net income)\b"
PROFIT_ID = "1.1.1.2"  # retained earnings and everything under it


def parse_amount(text: str) -> Decimal | None:
    match = MONEY.match(text)
    if not match:
        return None
    return Decimal(match[1].replace(",", "")) * UNITS[(match[2] or "").lower()]


def normalise(text: str) -> str:
    text = text.replace("“", '"').replace("”", '"').replace("’", "'")
    return " ".join(text.lower().split())


def amount_in_text(amount_text: str, scenario: str) -> bool:
    """True if the amount appears as a whole figure, so '5m' is not in '25m'."""
    pattern = r"(?<![\d.,])" + re.escape(normalise(amount_text)) + r"(?![\w]|[.,]\d)"
    return bool(re.search(pattern, normalise(scenario)))


def is_deduction(rule: dict) -> bool:
    return rule["item"].startswith("(-)")


def in_branch(rule: dict, top: str) -> bool:
    return rule["id"] == top or rule["id"].startswith(top + ".")


def tier_of(rule: dict) -> str | None:
    return next((t for t, top in TIER_IDS.items() if in_branch(rule, top)), None)


def tier_twins(rules: list[dict]) -> dict[str, list[str]]:
    """Map rows such as 'Share premium' to the same row in every capital tier."""
    groups = defaultdict(list)
    for rule in rules:
        name = TIER_NAMES.sub("", rule["item"].lower())
        name = name.replace(", directly issued", "").replace("entites", "entities")
        if tier_of(rule) and "excess of deduction" not in name:
            groups[" ".join(name.split())].append(rule["row"])
    return {row: rows for rows in groups.values() if len(rows) > 1 for row in rows}


def check_evidence(entry: dict, rule: dict, scenario: str, needs_tier: bool) -> list[str]:
    """Check that the scenario's own words support this kind of row."""
    evidence = normalise(entry.get("evidence", ""))
    tier_words = normalise(entry.get("tier_evidence", ""))
    text = normalise(scenario)
    if not evidence or evidence not in text:
        return ["supporting words are not in the scenario"]
    if needs_tier and (tier_words not in text
                       or not re.search(TIER_WORDS[tier_of(rule)], tier_words)):
        return ["the scenario does not say which capital tier this is"]
    if in_branch(rule, PROFIT_ID) and not re.search(PROFIT_WORDS, evidence):
        return ["the scenario does not describe this as a profit, loss or earnings"]
    return []


def check_entry(entry: dict, scenario: str, candidates: list[dict]) -> list[str]:
    """Return the reasons this entry cannot be trusted. Empty means it passed."""
    problems = []
    rule = next((c for c in candidates if c["row"] == entry["row"]), None)
    if rule is None:
        problems.append("row was not in the search results")
    else:
        quote = normalise(entry["quote"])
        source = normalise(rule["item"] + " " + rule["text"])
        if len(quote.split()) < MIN_QUOTE_WORDS and quote != normalise(rule["item"]):
            problems.append("quote is too short to support the choice")
        elif quote not in source:
            problems.append("quote is not in the official rule")
    if parse_amount(entry["amount_text"]) is None:
        problems.append("amount could not be read")
    elif not amount_in_text(entry["amount_text"], scenario):
        problems.append("amount is not in the scenario")
    return problems


def sign_is_reversed(rule: dict) -> bool:
    """Rows 0270, 0280 and 0285 report a loss as positive and a gain as negative."""
    return "sign shall be contrary" in rule["text"]


def signed_amount(entry: dict, rule: dict) -> Decimal:
    amount = parse_amount(entry["amount_text"])
    if sign_is_reversed(rule):
        return amount if entry.get("is_loss") else -amount
    return -amount if is_deduction(rule) or entry.get("is_loss") else amount


def roll_up(rules: list[dict], direct: dict[str, Decimal]) -> dict[str, Decimal]:
    """Add reported rows into their parents.

    Rows marked '*' in the template are memorandum or 'of which' items, so they
    are shown but never added to a total.
    """
    counted = [r for r in rules if not r["id"].endswith("*")]
    children = defaultdict(list)
    for rule in counted:
        children[parent_id(rule["id"])].append(rule)
    totals = {row: value for row, value in direct.items()}

    def total(rule: dict) -> Decimal | None:
        parts = [total(child) for child in children[rule["id"]]]
        parts = [p for p in parts if p is not None]
        if rule["row"] in direct:
            parts.append(direct[rule["row"]])
        if not parts:
            return None
        totals[rule["row"]] = sum(parts, Decimal(0))
        return totals[rule["row"]]

    for root in children[None]:
        total(root)
    return totals


def double_counts(rules: list[dict], direct: dict[str, Decimal]) -> list[str]:
    """Warn when a total and one of its own components are both reported."""
    by_id = {r["id"]: r for r in rules}
    warnings = []
    for rule in rules:
        if rule["row"] not in direct or rule["id"].endswith("*"):
            continue
        pid = parent_id(rule["id"])
        while pid:
            parent = by_id.get(pid)
            if parent and parent["row"] in direct:
                warnings.append(
                    f"Rows {parent['row']} and {rule['row']} may count the same "
                    f"amount twice: {rule['row']} is part of {parent['row']}"
                )
            pid = parent_id(pid)
    return warnings


def negative_tiers(totals: dict[str, Decimal]) -> list[str]:
    """AT1 and T2 cannot be negative. The excess moves up a tier (rows 0740, 0970)."""
    moves = {"0530": ("AT1", "0740 and 0440"), "0750": ("T2", "0970 and 0720")}
    return [
        f"{tier} is negative. Report the excess in rows {rows}"
        for row, (tier, rows) in moves.items()
        if totals.get(row, 0) < 0
    ]
