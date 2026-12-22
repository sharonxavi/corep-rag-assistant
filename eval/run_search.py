"""Score search on questions with a known correct row.

Usage: python eval/run_search.py dev|test
"""
import json
import sys
from pathlib import Path

from corep_rag.retrieve import Retriever

HERE = Path(__file__).parent


def main(split: str) -> None:
    lines = (HERE / f"search_{split}.jsonl").read_text("utf-8").splitlines()
    cases = [json.loads(line) for line in lines]
    retriever = Retriever()
    summary = {}
    for mode in ("bm25", "dense", "hybrid"):
        ranks = []
        for case in cases:
            order = [r["row"] for r in retriever.search(case["question"], len(retriever.rules), mode)]
            ranks.append(order.index(case["row"]) + 1)
        summary[mode] = {
            **{f"hit@{k}": round(sum(r <= k for r in ranks) / len(ranks), 3) for k in (1, 3, 8)},
            "mrr": round(sum(1 / r for r in ranks) / len(ranks), 3),
            "missed_top_8": [c["row"] for c, r in zip(cases, ranks) if r > 8],
        }
        print(mode, summary[mode])
    out = {"split": split, "questions": len(cases), "results": summary}
    (HERE / f"results_search_{split}.json").write_text(json.dumps(out, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "test")
