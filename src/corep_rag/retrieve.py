"""Search the rules by keyword (BM25), by meaning (embeddings), or both."""
from __future__ import annotations

import hashlib
import json
import re

import numpy as np
from rank_bm25 import BM25Okapi

from .config import EMBEDDING_MODEL, ROOT, RULES_PATH

CACHE = ROOT / "data" / "embeddings.npz"
RRF_K = 60  # standard constant for reciprocal rank fusion


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def load_rules() -> list[dict]:
    return json.loads(RULES_PATH.read_text("utf-8"))


def parent_id(item_id: str) -> str | None:
    """1.1.1.10.2 -> 1.1.1.10, and 1.1 -> 1."""
    return item_id.rstrip("*").rpartition(".")[0] or None


def heading_path(rule: dict, by_id: dict[str, dict]) -> str:
    """'TIER 2 CAPITAL > ... > Share premium', so that same-named rows differ."""
    names, pid = [rule["item"]], parent_id(rule["id"])
    while pid:
        if pid in by_id:
            names.append(by_id[pid]["item"])
        pid = parent_id(pid)
    return " > ".join(reversed(names))


class Retriever:
    def __init__(self, rules: list[dict] | None = None):
        self.rules = rules or load_rules()
        by_id = {r["id"]: r for r in self.rules}
        self.docs = [f"{heading_path(r, by_id)}. {r['text']}" for r in self.rules]
        self.bm25 = BM25Okapi([tokens(d) for d in self.docs])
        self._model = None
        self._vectors = None

    @property
    def model(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(EMBEDDING_MODEL)
        return self._model

    @property
    def vectors(self) -> np.ndarray:
        if self._vectors is None:
            key = hashlib.sha256(
                (EMBEDDING_MODEL + "\n".join(self.docs)).encode()
            ).hexdigest()
            if CACHE.exists():
                with np.load(CACHE) as saved:
                    if str(saved["key"]) == key:
                        self._vectors = saved["vectors"]
            if self._vectors is None:
                self._vectors = np.array(list(self.model.embed(self.docs)))
                np.savez(CACHE, key=key, vectors=self._vectors)
        return self._vectors

    def _rank_bm25(self, query: str) -> np.ndarray:
        return np.argsort(-self.bm25.get_scores(tokens(query)), kind="stable")

    def _rank_dense(self, query: str) -> np.ndarray:
        vector = next(iter(self.model.query_embed(query)))
        return np.argsort(-(self.vectors @ vector), kind="stable")

    def search(self, query: str, k: int = 8, mode: str = "hybrid") -> list[dict]:
        if mode == "bm25":
            order = self._rank_bm25(query)
        elif mode == "dense":
            order = self._rank_dense(query)
        elif mode == "hybrid":
            score = np.zeros(len(self.rules))
            for ranking in (self._rank_bm25(query), self._rank_dense(query)):
                score[ranking] += 1 / (RRF_K + 1 + np.arange(len(ranking)))
            order = np.argsort(-score, kind="stable")
        else:
            raise ValueError(f"Unknown search mode: {mode}")
        return [self.rules[i] for i in order[:k]]
