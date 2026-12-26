"""Hybrid search over the knowledge cards and official SARS/Treasury passages (BM25 + optional dense).

Uses a built-in zero-dependency inverted-index BM25Okapi engine so retrieval runs offline with
sub-millisecond query latency and UTF-8 safety on all platforms (including Windows).
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKEN = re.compile(r"[a-z0-9]+(?:\([a-z0-9]+\))*")
_SEC_NORM = re.compile(r"\b(?:sections?|s\.)\s*(?=\d)", re.IGNORECASE)
_GROUPED_NUM = re.compile(r"(?<![\d.])\d{1,3}(?:[ ,\u00a0\u202f]\d{3})+(?![\d])")
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from",
        "has", "have", "how", "i", "if", "in", "is", "it", "its", "much", "my", "of", "on",
        "or", "that", "the", "their", "this", "to", "was", "were", "what", "when", "where",
        "which", "who", "with", "would", "you", "your",
    }
)


def tokens(text: str) -> list[str]:
    low = (text or "").lower()
    norm = _SEC_NORM.sub("s", low)
    toks = [t for t in TOKEN.findall(norm) if t not in _STOPWORDS]
    # Also emit collapsed SA Rand numbers ("R17 820" / "17,820" -> "17820") so numeric lookups match
    for m in _GROUPED_NUM.finditer(low):
        collapsed = re.sub(r"[ ,\u00a0\u202f]", "", m.group(0))
        if collapsed:
            toks.append(collapsed)
    return toks


def load_passages(root: Path = ROOT) -> list[dict]:
    out = []
    for f in sorted((root / "knowledge" / "cards").glob("*.md")):
        lines = f.read_text(encoding="utf-8").split("\n")
        title, refs = lines[0].lstrip("# ").strip(), ""
        body = []
        for ln in lines[1:]:
            if ln.startswith("Sources:"):
                refs = ln[len("Sources:") :].strip()
            elif ln.strip():
                body.append(ln.strip())
        for k, para in enumerate(body):
            out.append(
                {
                    "id": f"card:{f.stem}#{k}",
                    "source": f"card:{f.stem}",
                    "title": title,
                    "refs": refs,
                    "text": para,
                }
            )
    off = root / "corpus" / "official.jsonl"
    if off.exists():
        for line in off.read_text(encoding="utf-8").splitlines():
            if line.strip():
                p = json.loads(line)
                p.setdefault("refs", "")
                out.append(p)
    return out


class FastBM25Okapi:
    """Zero-dependency inverted-index BM25Okapi matching rank_bm25.BM25Okapi scoring."""

    def __init__(self, corpus: list[list[str]], k1: float = 1.5, b: float = 0.75, epsilon: float = 0.25):
        self.corpus_size = len(corpus)
        self.k1 = k1
        self.b = b
        self.doc_len = [len(doc) for doc in corpus]
        self.avgdl = (sum(self.doc_len) / self.corpus_size) if self.corpus_size else 1.0

        postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for doc_id, doc in enumerate(corpus):
            for tok, freq in Counter(doc).items():
                postings[tok].append((doc_id, freq))

        self.postings: dict[str, list[tuple[int, int]]] = dict(postings)
        self.idf: dict[str, float] = {}
        idf_sum = 0.0
        negative_idfs: list[str] = []
        n = self.corpus_size
        for tok, plist in self.postings.items():
            df = len(plist)
            idf = math.log((n - df + 0.5) / (df + 0.5))
            self.idf[tok] = idf
            idf_sum += idf
            if idf < 0:
                negative_idfs.append(tok)
        avg_idf = (idf_sum / len(self.idf)) if self.idf else 0.0
        eps_val = epsilon * avg_idf
        for tok in negative_idfs:
            self.idf[tok] = eps_val

        # Precompute per-doc length denominator constant: k1 * (1 - b + b * dl / avgdl)
        self._doc_norm = [k1 * (1.0 - b + b * dl / self.avgdl) for dl in self.doc_len]

    def get_scores(self, query_tokens: list[str]) -> list[float]:
        scores = [0.0] * self.corpus_size
        k1_plus_1 = self.k1 + 1.0
        doc_norm = self._doc_norm
        for tok in query_tokens:
            plist = self.postings.get(tok)
            if not plist:
                continue
            idf = self.idf[tok]
            for doc_id, tf in plist:
                scores[doc_id] += idf * (tf * k1_plus_1) / (tf + doc_norm[doc_id])
        return scores

    def top_k_indices(self, query_tokens: list[str], k: int = 50) -> list[int]:
        acc: dict[int, float] = {}
        k1_plus_1 = self.k1 + 1.0
        doc_norm = self._doc_norm
        for tok in query_tokens:
            plist = self.postings.get(tok)
            if not plist:
                continue
            idf = self.idf[tok]
            for doc_id, tf in plist:
                acc[doc_id] = acc.get(doc_id, 0.0) + idf * (tf * k1_plus_1) / (tf + doc_norm[doc_id])
        ranked = sorted(acc, key=lambda i: (-acc[i], i))[:k]
        if len(ranked) < min(k, self.corpus_size):
            seen = set(ranked)
            for i in range(self.corpus_size):
                if i not in seen:
                    ranked.append(i)
                    if len(ranked) >= k:
                        break
        return ranked


class Search:
    def __init__(self, passages: list[dict] | None = None, dense_model: str | None = None):
        self.p = passages if passages is not None else load_passages()
        tokenized = [tokens(f"{x['title']} {x['title']} {x['refs']} {x['refs']} {x['text']}") for x in self.p]
        self.bm25 = FastBM25Okapi(tokenized)
        self.enc = None
        if dense_model:
            from sentence_transformers import SentenceTransformer

            self.enc = SentenceTransformer(dense_model)
            self.emb = self.enc.encode(
                [f"{x['title']}: {x['text']}" for x in self.p],
                batch_size=64,
                normalize_embeddings=True,
                show_progress_bar=False,
            )

    def __call__(self, query: str, k: int = 5) -> list[dict]:
        top_bm = self.bm25.top_k_indices(tokens(query), k=max(50, k))
        if self.enc is None:
            return [self.p[i] for i in top_bm[:k]]
        import numpy as np

        ranks: dict[int, float] = {}
        for r, i in enumerate(top_bm):
            ranks[i] = ranks.get(i, 0.0) + 1.0 / (60 + r)
        q = self.enc.encode([query], normalize_embeddings=True)[0]
        for r, i in enumerate(np.argsort(-(self.emb @ q))[:50]):
            idx = int(i)
            ranks[idx] = ranks.get(idx, 0.0) + 1.0 / (60 + r)
        best = sorted(ranks, key=lambda i: (-ranks[i], i))[:k]
        return [self.p[i] for i in best]
