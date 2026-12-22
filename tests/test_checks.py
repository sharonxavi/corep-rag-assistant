from decimal import Decimal

import openpyxl
import pytest

from corep_rag.assistant import Assistant, Choice, Choices, Item, Items
from corep_rag.checks import (amount_in_text, check_entry, check_evidence, double_counts,
                              negative_tiers, parse_amount, roll_up, signed_amount,
                              tier_twins)
from corep_rag.config import RULES_PATH, TEMPLATE_PATH
from corep_rag.ingest import SHEET
from corep_rag.report import write_report
from corep_rag.retrieve import load_rules

if not (RULES_PATH.exists() and TEMPLATE_PATH.exists()):
    pytest.skip("Download the source documents and run ingest first (see README)",
                allow_module_level=True)

RULES = load_rules()
BY_ROW = {r["row"]: r for r in RULES}


@pytest.mark.parametrize("text, value", [
    ("£10m", 10_000_000), ("£1.5 billion", 1_500_000_000), ("GBP 250,000", 250_000),
    ("€3 million", 3_000_000), ("40k", 40_000),
])
def test_amounts_are_read(text, value):
    assert parse_amount(text) == value


@pytest.mark.parametrize("text", ["lots", "", "-£5m", "£5m to £6m"])
def test_unclear_amounts_are_refused(text):
    assert parse_amount(text) is None


def test_amount_must_be_a_whole_figure():
    assert amount_in_text("£5m", "a loss of £5m.")
    assert not amount_in_text("5m", "a loss of £25m")
    assert not amount_in_text("£5m", "a loss of £5million")
    assert not amount_in_text("£1", "a loss of £1.5m")


def entry(**changes):
    return {"row": "0060", "amount_text": "£5m",
            "quote": "Share premium has the same meaning as under the applicable "
                     "accounting standard", **changes}


@pytest.mark.parametrize("changes, reason", [
    ({}, None),
    ({"quote": "Share premium is always worth ten pounds"}, "quote is not in"),
    ({"quote": "the"}, "too short"),
    ({"row": "0130"}, "not in the search results"),
    ({"amount_text": "£6m"}, "amount is not in the scenario"),
])
def test_entries_are_checked(changes, reason):
    problems = check_entry(entry(**changes), "£5m in share premium", [BY_ROW["0060"]])
    assert (problems == []) if reason is None else any(reason in p for p in problems)


@pytest.mark.parametrize("row, is_loss, sign", [
    ("0040", False, 1), ("0160", True, -1), ("0310", False, -1),
    ("0270", True, 1), ("0270", False, -1), ("0280", False, -1),
])
def test_signs_follow_the_rulebook(row, is_loss, sign):
    value = signed_amount({"amount_text": "£1m", "is_loss": is_loss}, BY_ROW[row])
    assert value == sign * 1_000_000


def test_totals_add_up_and_skip_memorandum_rows():
    direct = {k: Decimal(v) for k, v in
              {"0040": 100, "0045": 30, "0060": 20, "0310": -10, "0771": 40}.items()}
    totals = roll_up(RULES, direct)
    assert totals["0030"] == 120
    assert totals["0020"] == totals["0015"] == 110
    assert totals["0750"] == 40
    assert totals["0010"] == 150
    assert totals["0045"] == 30


def test_warnings():
    both = {"0130": Decimal(5), "0140": Decimal(5)}
    assert "0140 is part of 0130" in double_counts(RULES, both)[0]
    assert "AT1 is negative" in negative_tiers({"0530": Decimal(-1)})[0]


@pytest.mark.parametrize("row, evidence, passes", [
    ("0060", "share premium on ordinary shares", True),
    ("0060", "share premium", False),
    ("0060", "share premium on Tier 2 notes", False),
    ("0791", "share premium on Tier 2 notes", True),
    ("0571", "share premium on Additional Tier 1 bonds", True),
    ("0160", "a net loss for the year", True),
    ("0160", "spent on salaries", False),
    ("0180", "accumulated OCI", True),
    ("0180", "words that are not there", False),
])
def test_scenario_must_support_the_row(row, evidence, passes):
    scenario = "" if "not there" in evidence else f"We have £5m: {evidence}."
    needs_tier = row in tier_twins(RULES)
    problems = check_evidence({"evidence": evidence, "tier_evidence": evidence}, BY_ROW[row], scenario, needs_tier)
    assert (problems == []) is passes


def test_rows_that_need_a_tier():
    rows = tier_twins(RULES)
    assert {"0040", "0551", "0771", "0060", "0571", "0791", "0480"} <= rows.keys()
    assert not {"0130", "0160", "0180", "0310", "0440", "0720"} & rows.keys()


def test_every_template_row_has_text_and_a_page():
    assert len(RULES) == 108
    assert all(r["text"] and 11 <= r["page_first"] <= r["page_last"] <= 28 for r in RULES)


class FakeLLM:
    def ask(self, prompt, schema):
        if schema is Items:
            return Items(items=[Item(description="share premium", amount_text="£5m"),
                                Item(description="mystery", amount_text="£1m")])
        return Choices(choices=[
            Choice(item_number=1, row="0060", is_loss=False, reason="=1+1",
                   quote="Share premium has the same meaning",
                   evidence="share premium",
                   tier_evidence="ordinary shares"),
            Choice(item_number=2, row=None, quote="", evidence="", tier_evidence="",
                   is_loss=False, reason="unclear"),
        ])


class FakeRetriever:
    rules = RULES

    def search(self, query, k):
        return [BY_ROW["0060"], BY_ROW["0571"]]


def test_whole_flow_without_a_model(tmp_path):
    result = Assistant(FakeLLM(), FakeRetriever()).run(
        "£5m share premium on ordinary shares, £1m mystery")
    assert result.direct == {"0060": 5_000_000}
    assert [e["description"] for e in result.review] == ["mystery"]

    book = openpyxl.load_workbook(write_report(result, tmp_path / "out.xlsx"))
    assert 5_000_000 in [c.value for row in book[SHEET].iter_rows() for c in row]
    assert book["Audit trail"]["G2"].value == "'=1+1"
    assert book["Needs review"].max_row == 2


def test_candidates_cover_every_tier_and_no_totals():
    class Search(FakeRetriever):
        def search(self, query, k):
            return [BY_ROW["0750"], BY_ROW["0060"]]

    rows = [r["row"] for r in Assistant(FakeLLM(), Search())._candidates("premium")]
    assert rows == ["0060", "0571", "0791"]
