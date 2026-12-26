"""Retrieval benchmark: keyword (BM25), vector, hybrid (reciprocal rank fusion) and hybrid + cross-encoder reranker.

Which passages are "relevant" is decided by code, not by hand: a passage is relevant to a question when it contains
every figure the frozen test set expects in the answer (R17 820, 153 250 ...), written in any of the usual ways.
Questions whose figures are calculated (and so appear in no document), or appear in too many passages to tell
anything apart, are left out; the number kept is reported.

Writes results/retrieval.json. Run where the corpus exists (CI: the Kaggle bundle):
  python eval/retrieval_eval.py
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from harness.retrieval import Search, load_passages, tokens

DENSE = "BAAI/bge-small-en-v1.5"
RERANKER = "BAAI/bge-reranker-base"
MAX_GOLD = 8          # a figure found in more passages than this does not identify the right passage
K = 10


def digits_only(text: str) -> str:
    """'R17 820' / '17,820' / '17 820' -> '17820' (thin, non-breaking and normal spaces, commas between digits)."""
    return re.sub(r"(?<=\d)[\s  ,](?=\d{3}\b)", "", text)


def contains(text: str, figure: float) -> bool:
    if figure != int(figure):
        return False
    return re.search(rf"(?<![\d.]){int(figure)}(?![\d])", digits_only(text)) is not None


def gold_sets(questions, passages):
    out = []
    for q in questions:
        figs = [f for f in q.get("key_figures") or [] if abs(f) >= 1000]
        if not figs or len(figs) != len(q["key_figures"]):
            continue
        gold = {i for i, p in enumerate(passages) if all(contains(p["text"], f) for f in figs)}
        if 0 < len(gold) <= MAX_GOLD:
            out.append((q, gold))
    return out


def score(ranked_lists, golds):
    hit1 = hit5 = hit10 = rr = 0.0
    for ranked, gold in zip(ranked_lists, golds):
        first = next((r for r, i in enumerate(ranked[:K]) if i in gold), None)
        if first is not None:
            hit1 += first == 0
            hit5 += first < 5
            hit10 += first < 10
            rr += 1 / (first + 1)
    n = len(golds)
    return {"hit@1": round(hit1 / n, 3), "hit@5": round(hit5 / n, 3), "hit@10": round(hit10 / n, 3), "mrr@10": round(rr / n, 3)}


def qdrant_methods(passages, s):
    """The same passages and dense embeddings in a Qdrant collection, plus Qdrant BM25 sparse vectors (IDF applied
    by the server); hybrid search runs inside Qdrant (two prefetches fused with reciprocal rank fusion)."""
    import json as _json
    import urllib.request

    from fastembed import SparseTextEmbedding
    from qdrant_client import QdrantClient, models

    url = os.environ["QDRANT_URL"]
    version = _json.load(urllib.request.urlopen(url))["version"]
    qc = QdrantClient(url=url)
    name = "sa_tax_passages"
    if qc.collection_exists(name):
        qc.delete_collection(name)
    qc.create_collection(name, vectors_config={"dense": models.VectorParams(size=int(s.emb.shape[1]), distance=models.Distance.COSINE)},
                         sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)})
    sparse = SparseTextEmbedding("Qdrant/bm25")
    docs = list(sparse.embed([f"{p['title']} {p['refs']} {p['text']}" for p in passages]))
    qc.upsert(name, points=[models.PointStruct(id=i, vector={"dense": s.emb[i].tolist(), "bm25": models.SparseVector(
        indices=docs[i].indices.tolist(), values=docs[i].values.tolist())}) for i in range(len(passages))], wait=True)

    def dense_q(q):
        v = s.enc.encode([q], normalize_embeddings=True)[0].tolist()
        return [p.id for p in qc.query_points(name, query=v, using="dense", limit=50).points]

    def hybrid_q(q):
        v = s.enc.encode([q], normalize_embeddings=True)[0].tolist()
        sv = next(iter(sparse.query_embed(q)))
        pre = [models.Prefetch(query=v, using="dense", limit=50),
               models.Prefetch(query=models.SparseVector(indices=sv.indices.tolist(), values=sv.values.tolist()), using="bm25", limit=50)]
        return [p.id for p in qc.query_points(name, prefetch=pre, query=models.FusionQuery(fusion=models.Fusion.RRF), limit=50).points]

    return dense_q, hybrid_q, version


def main():
    passages = load_passages()
    with (ROOT / "eval" / "testset_v1.jsonl").open(encoding="utf-8") as f:
        questions = [json.loads(line) for line in f]
    labelled = gold_sets(questions, passages)
    qs, golds = [q["question"] for q, _ in labelled], [g for _, g in labelled]
    print(f"{len(passages)} passages; {len(labelled)} of {len(questions)} questions have a passage that prints their figures")

    s = Search(passages, dense_model=DENSE)
    index = {id(p): i for i, p in enumerate(passages)}

    def bm25(q):
        return list(np.argsort(-s.bm25.get_scores(tokens(q)))[:50])

    def dense(q):
        v = s.enc.encode([q], normalize_embeddings=True)[0]
        return list(np.argsort(-(s.emb @ v))[:50])

    def hybrid(q, k=K):
        return [index[id(p)] for p in s(q, k=k)]

    from sentence_transformers import CrossEncoder
    ce = CrossEncoder(RERANKER, max_length=512)

    def reranked(q):
        cand = hybrid(q, k=30)
        scores = ce.predict([(q, passages[i]["text"]) for i in cand], batch_size=16, show_progress_bar=False)
        return [cand[j] for j in np.argsort(-np.asarray(scores))]

    methods = {"keyword (BM25)": bm25, f"vector ({DENSE})": dense, "hybrid (BM25 + vector, RRF)": hybrid,
               f"hybrid + reranker ({RERANKER}, top 30)": reranked}
    qdrant_version = None
    if os.environ.get("QDRANT_URL"):
        q_dense, q_hybrid, qdrant_version = qdrant_methods(passages, s)
        methods["Qdrant: vector (HNSW index)"] = q_dense
        methods["Qdrant: hybrid (BM25 sparse + vector, fused in Qdrant with RRF)"] = q_hybrid
    results = {}
    for name, fn in methods.items():
        times, ranked = [], []
        for q in qs:
            t = time.perf_counter()
            ranked.append(fn(q))
            times.append((time.perf_counter() - t) * 1000)
        results[name] = {**score(ranked, golds), "median_ms_per_query": round(statistics.median(times), 1)}
        print(f"{name:55} {results[name]}")

    examples = []
    for (q, gold), r in zip(labelled[:3], [reranked(x) for x in qs[:3]]):
        examples.append({"question": q["question"], "expected_figures": q["key_figures"],
                         "top_passage": passages[r[0]]["id"], "top_is_relevant": r[0] in gold})
    out = {"passages": len(passages), "questions_total": len(questions), "questions_labelled": len(labelled),
           "relevance_rule": "passage contains every expected figure (>= 1000) of the question; at most "
                             f"{MAX_GOLD} such passages", "k": K, "methods": results, "examples": examples,
           "hardware": "GitHub Actions runner, CPU only", "qdrant_server": qdrant_version}
    (ROOT / "results" / "retrieval.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
