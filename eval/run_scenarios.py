"""Score the whole assistant on scenarios with known answers.

Usage: python eval/run_scenarios.py dev|test
"""
import hashlib
import json
import sys
import time
from pathlib import Path

from corep_rag.assistant import Assistant, Gemini
from corep_rag.checks import normalise
from corep_rag.config import ROOT, RULES_PATH
from corep_rag.retrieve import Retriever

HERE = Path(__file__).parent
PAUSE = 8  # seconds between scenarios, for the free tier's per-minute limit


def score(assistant: Assistant, case: dict) -> dict:
    for attempt in range(6):
        try:
            result = assistant.run(case["scenario"])
            break
        except Exception as error:  # rate limits and brief outages
            print("  retrying:", str(error)[:120], flush=True)
            if attempt == 5:
                return {**case, "error": f"{type(error).__name__}: {str(error)[:200]}"}
            time.sleep(15 * (attempt + 1))
    got = {row: int(value) for row, value in result.direct.items()}
    correct = [r for r, v in case["expect"].items() if got.get(r) == v]
    accepted = {normalise(e["amount_text"]) for e in result.accepted}
    return {
        **case, "got": got, "correct": correct,
        "wrong": {r: v for r, v in got.items() if case["expect"].get(r) != v},
        "held_correctly": [h for h in case.get("hold", []) if normalise(h) not in accepted],
        "review": [[e["amount_text"], e.get("row"), e["problems"]] for e in result.review],
    }


def main(split: str) -> None:
    lines = (HERE / "scenarios.jsonl").read_text("utf-8").splitlines()
    cases = [c for c in map(json.loads, lines) if c["split"] == split]
    retriever = Retriever()
    llm = Gemini()
    assistant = Assistant(llm, retriever)
    # Finished scenarios are kept, so an interrupted run can resume. They are only
    # reused while the code and rules are unchanged.
    sources = [*sorted((ROOT / "src").rglob("*.py")), RULES_PATH]
    version = hashlib.sha256(b"".join(f.read_bytes() for f in sources)).hexdigest()
    partial = HERE / f"partial_{split}.json"
    saved = json.loads(partial.read_text("utf-8")) if partial.exists() else {}
    finished = saved.get("finished", {}) if saved.get("version") == version else {}
    for case in cases:
        if case["scenario"] in finished:
            continue
        detail = score(assistant, case)
        if "error" not in detail:
            finished[case["scenario"]] = detail
            partial.write_text(json.dumps({"version": version, "finished": finished}), "utf-8")
        print(f"{len(finished)}/{len(cases)} done", flush=True)
        time.sleep(PAUSE)
    if len(finished) < len(cases):
        sys.exit("Some scenarios failed. Run the same command again to resume.")
    details = [finished[case["scenario"]] for case in cases]
    done = [d for d in details if "error" not in d]
    summary = {
        "model": llm.model, "scenarios": len(cases), "errors": len(cases) - len(done),
        "entries_expected": sum(len(d["expect"]) for d in done),
        "entries_correct": sum(len(d["correct"]) for d in done),
        "wrong_entries_accepted": sum(len(d["wrong"]) for d in done),
        "should_hold": sum(len(d.get("hold", [])) for d in done),
        "held_correctly": sum(len(d["held_correctly"]) for d in done),
    }
    print(json.dumps(summary, indent=2))
    for d in details:
        if "error" in d or d["wrong"] or len(d["correct"]) < len(d["expect"]) \
                or len(d["held_correctly"]) < len(d.get("hold", [])):
            print(json.dumps(d, ensure_ascii=False))
    (HERE / f"results_scenarios_{split}.json").write_text(
        json.dumps({"summary": summary, "details": details}, indent=2, ensure_ascii=False)
        + "\n", "utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "test")
