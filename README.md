# SA Tax Assistant

A small open model, fine-tuned to answer South African income tax questions for the 2026/27 tax year the way a
careful practitioner would: it retrieves the law, calls a calculator for every number, cites its sources, flags
uncertainty and declines what is out of scope. **Research and education only, not tax advice.**

## Results (frozen 338-question test set, 2026/27 tax year)

| System | Overall | All key figures right | Written answers (judge) | Cites a right section |
|---|---|---|---|---|
| Qwen3.5-4B alone (figure questions only) | n/a | 19.0% | n/a | 3.3% |
| Qwen3.5-4B + retrieval + calculator *(clean vLLM rerun, 0 OOM blanks)* | **72.9%** | **76.4%** | **67.8%** | **48.8%** |
| **Fine-tuned (this project) + retrieval + calculator** *(same vLLM engine)* | **78.6%** | **85.6%** | **66.4%** | **55.8%** |
| *Earlier published base run (affected by 111 OOM blanks — superseded)* | *52.7%* | *70.8%* | *27.6%* | *33.0%* |

> **Settled fine-tuning gain (16 Dec 2026):** Rerunning both models on the same vLLM engine (`max_model_len=16384`, 0 OOM blanks) puts the true overall gain at **+5.6 points** (**72.9% → 78.6%**), not the earlier +25.7 points inflated by 111 OOM blank answers (`kaggle/evalbase/evalbase.py:100`). Fine-tuning delivered strong real gains on calculation discipline and conduct (`calc` 77.1% → 92.6%, `refuse` 70.0% → 100%, `uncertain` 59.1% → 77.3%, `year` 87.5% → 100%, citations 48.8% → 55.8%), while regressing on open-ended synthesis and factual recall (`brief` 42.9% → 0.0%, `fact` 74.3% → 64.3%, `pending` 100% → 85.7%, `apply` 67.1% → 63.8%). Full breakdown: [results/RESULTS.md](results/RESULTS.md) and [sa-tax-rag-vs-finetune/RESULTS.md](https://github.com/sihlangu-mthembu/sa-tax-rag-vs-finetune/blob/main/RESULTS.md).

Biggest gains: refusing improper requests 60% → 100%, catching wrong-tax-year questions 25% → 100%, flagging
uncertainty 18% → 77%, applying a rule 24% → 63%. Weak spot: long multi-issue adviser briefs, 0 of 7 for both.
Full breakdown and method: [results/REPORT.md](results/REPORT.md).

- **Model:** Qwen/Qwen3.5-4B (4.23 billion parameters), QLoRA r=16: 21.2 million trainable parameters (0.50%).
- **Training:** 1,673 tool-using conversations, 2 epochs, about 11 hours on one free Kaggle T4.
- **Adapter:** [huggingface.co/EmperiusG/sa-tax-assistant-lora](https://huggingface.co/EmperiusG/sa-tax-assistant-lora)
- **Judge:** Gemini 3.1 Flash-Lite marks written answers against expert references and rubrics; figures are checked by code.
- **Pipeline:** everything runs from GitHub Actions on free Kaggle GPUs (`kaggle.yml`, `eval.yml`).

## Serving: vLLM behind a LiteLLM router

The fine-tuned model is served with **vLLM** (0.35, LoRA adapter applied at serving time, one OpenAI-compatible server
per T4 GPU) behind a **LiteLLM Router** that spreads requests across the two servers with retries
([`kaggle/vllm/vllm_eval.py`](kaggle/vllm/vllm_eval.py), [`results/serving__vllm.json`](results/serving__vllm.json)).
Same agent loop, tools and frozen test as the transformers run:

| Engine (2x Kaggle T4) | 338 questions | All key figures right | Answers identical to the transformers run |
|---|---|---|---|
| transformers `generate`, batch 4 | 2,087 s | 85.6% | - |
| **vLLM + LiteLLM Router**, 24 requests in flight | **864 s (2.4x faster)** | **85.6%** | 318 of 338 |

875 model calls (449 / 426 per server), 45 output tokens/s overall, median call 21 s (p95 45 s) while 24 requests
share two T4s.

## Retrieval: what helped, what did not

[`eval/retrieval_eval.py`](eval/retrieval_eval.py) compares retrieval methods on the frozen test set. Relevance is decided
by code: a passage counts when it prints every figure the expected answer needs (35 questions qualify; calculated
answers appear in no document). 1,126 passages, CPU only ([`results/retrieval.json`](results/retrieval.json)):

| Method | Top result relevant | Relevant in top 10 | MRR@10 | Time per query |
|---|---|---|---|---|
| Keyword (BM25) *(used in all evaluation runs)* | 25.7% | 57.1% | 0.371 | 3 ms |
| Vector (bge-small-en-v1.5) | 25.7% | 57.1% | 0.355 | 23 ms |
| **Hybrid: BM25 + vector, reciprocal rank fusion** *(benchmark winner; not yet wired into eval runs)* | **37.1%** | **62.9%** | **0.456** | 27 ms |
| Hybrid + cross-encoder reranker (bge-reranker-base) | 28.6% | 54.3% | 0.377 | 14.7 s |
| Qdrant: vector (HNSW) | 25.7% | 57.1% | 0.355 | 29 ms |
| Qdrant: hybrid (BM25 sparse + vector, fused in Qdrant) | 34.3% | 62.9% | 0.432 | 28 ms |

Hybrid beat either method alone on the offline benchmark, but every published evaluation run calls `Search()` with no dense model (BM25 only). The reranker made results worse here and is hundreds of times slower on CPU, so it is not used. Qdrant reproduces the vector results exactly; its built-in hybrid is close to ours (different BM25 tokeniser). 35 questions is a small sample; the differences of one or two questions are within noise.

## Experiment tracking

[`results/mlflow/mlflow.db`](results/mlflow/) is an MLflow experiment: the fine-tune's settings and loss curve, and a
child run per evaluated system (base, fine-tuned, fine-tuned on vLLM) and for the retrieval benchmark
([`eval/mlflow_track.py`](eval/mlflow_track.py)). The completed training run was imported from its log; new training runs
report to MLflow directly. Open it with `mlflow ui --backend-store-uri sqlite:///results/mlflow/mlflow.db`.

![MLflow: training run](results/mlflow/mlflow-training-run.png)

The test set was frozen before any training data existed ([eval/FROZEN.md](eval/FROZEN.md)); scope in [SCOPE.md](SCOPE.md).

| Path | What |
|---|---|
| `taxcalc/y2027.py` | Reference calculator, 2027 year of assessment, figures checked against SARS ([sources](sources/SOURCES.md)) |
| `tests/` | Statutory invariant, adversarial input, tool-boundary, retrieval, and citation unit tests (`python -m unittest discover -v tests`) |
| `eval/` | Test-set sample and the script that computes its answers |
| `sources/` | Official sources used for retrieval (downloaded by script, not committed) |
| `real/` | Pre-registered calculator, tool-boundary, retrieval, and citation hardening evaluation (`real/PLAN.md`, `real/RESULT.md`) |

## Calculator, retrieval & harness hardening (`real/RESULT.md`)

Evaluated on frozen commit `559181e` without modifying `eval/testset_v1.jsonl` (SHA-256 verified unchanged) or any committed run: **4 / 5 pre-registered marks passed** — exact `0.0` parity across 500 random valid calculations vs `994bc86` plus SARS 2026/27 bracket-continuity and threshold-rebate invariants; **40 / 40** adversarial/crash cases (`gross_sales=0`, negative taxes/credits/months/ages/treaty rates, `bool`-as-`int` and `NaN` tool calls) cleanly rejected while statutory losses return `0.0` / `0.5%`; zero-dependency UTF-8 inverted-index BM25 running **169 held-back queries in `42.1 ms` (`0.25 ms/query`)** (`hit@5 = 88.0%`, `mrr@10 = 0.823` on 100 unseen citation-grounded questions, while exposing a `calc`-figure collision defect in legacy `gold_sets()`); dotted/joined citation parsing improving `cites_ok` `120 → 122` with `0` regressions across all 338 frozen vLLM answers; and **8 / 8** unit tests + `ruff check` = 0 errors.

A later audit (26 December 2026) checked the calculator changes and the two extra citations (they are real), and fixed two things: a number after a citation ("section 23M, 30% of...") counted as a second section, and a whole number sent as `2.0` was refused by the medical credit. It also reads "ss 8F and 8FA" now, as South African writers cite two sections. The published citation scores are left as they were; on the same saved answers the new reading would count 123 instead of 120 for the fine-tuned model and 109 instead of 105 for the base model.

Built with AI assistance (Claude).
