"""Hybrid search over the knowledge cards and official SARS/Treasury passages (BM25 + optional dense)."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKEN = re.compile(r"[a-z0-9]+(?:\([a-z0-9]+\))*")


def tokens(text: str) -> list[str]:
    return TOKEN.findall(text.lower().replace("section ", "s"))


def load_passages(root: Path = ROOT) -> list[dict]:
    out = []
    for f in sorted((root / "knowledge" / "cards").glob("*.md")):
        lines = f.read_text().split("\n")
        title, refs = lines[0].lstrip("# ").strip(), ""
        body = []
        for ln in lines[1:]:
            if ln.startswith("Sources:"):
                refs = ln[len("Sources:"):].strip()
            elif ln.strip():
                body.append(ln.strip())
        for k, para in enumerate(body):
            out.append({"id": f"card:{f.stem}#{k}", "source": f"card:{f.stem}", "title": title,
                        "refs": refs, "text": para})
    off = root / "corpus" / "official.jsonl"
    if off.exists():
        for line in off.read_text().splitlines():
            if line.strip():
                p = json.loads(line)
                p.setdefault("refs", "")
                out.append(p)
    return out


class Search:
    def __init__(self, passages: list[dict] | None = None, dense_model: str | None = None):
        from rank_bm25 import BM25Okapi
        self.p = passages if passages is not None else load_passages()
        self.bm25 = BM25Okapi([tokens(f"{x['title']} {x['refs']} {x['text']}") for x in self.p])
        self.enc = None
        if dense_model:
            from sentence_transformers import SentenceTransformer
            self.enc = SentenceTransformer(dense_model)
            self.emb = self.enc.encode([f"{x['title']}: {x['text']}" for x in self.p], batch_size=64,
                                       normalize_embeddings=True, show_progress_bar=False)

    def __call__(self, query: str, k: int = 5) -> list[dict]:
        import numpy as np
        bm = self.bm25.get_scores(tokens(query))
        ranks = {}
        for r, i in enumerate(np.argsort(-bm)[:50]):
            ranks[i] = ranks.get(i, 0) + 1 / (60 + r)
        if self.enc is not None:
            q = self.enc.encode([query], normalize_embeddings=True)[0]
            for r, i in enumerate(np.argsort(-(self.emb @ q))[:50]):
                ranks[i] = ranks.get(i, 0) + 1 / (60 + r)
        best = sorted(ranks, key=lambda i: -ranks[i])[:k]
        return [self.p[i] for i in best]
