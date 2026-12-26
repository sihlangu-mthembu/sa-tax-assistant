# Real-Data Production Evaluation Result — `sa-tax-assistant`

- **Pre-registered plan commit:** `d33b5c2` (`real/PLAN.md`)
- **Baseline commit:** `994bc86`
- **Frozen upgraded commit evaluated:** `559181e` (zero changes to `taxcalc/` or `harness/` after opening the held-back split)
- **Frozen test set integrity:** `eval/testset_v1.jsonl` canonical LF SHA-256 verified unchanged (`8653172d8d76c56a5333d64b2271b0933596aeb88c64dd40a4aaf1c5e871fd85`); `results/RESULTS.md` and `runs/*.jsonl` untouched.
- **Overall score:** **4 / 5 pre-registered marks passed** (1 honest miss on M3's legacy `gold_sets()` bar, which exposed a ground-truth labelling defect in `eval/retrieval_eval.py:gold_sets()`).

## Scorecard (Held-Back Split `odd` Indices + 500-Case Statutory Parity Suite)

| Mark | Criterion | Measured Result | Status |
|---|---|---|---|
| **M1** | `500 / 500` random valid calculations match baseline `994bc86` (`<= 1e-12`) + SARS 2026/27 bracket continuity & threshold identity | Max abs diff vs `994bc86` = **`0.0`** (exact bit-for-bit parity across all 500 cases); all 5 SARS progressive tables (`BRACKETS`, `SBC`, `TURNOVER`, `WITHDRAWAL`, `RETIREMENT_LUMP`) continuous; all 3 thresholds (`99_000`, `153_250`, `171_300`) yield `0.0` tax and positive tax at `+1`. | **PASS** |
| **M2** | `40 / 40` adversarial `taxcalc` & `harness/tools.py` cases handled cleanly + statutory losses return `0.0` / `0.5%` | **`40 / 40` passed** (`ZeroDivisionError` on `gross_sales=0` eliminated, negative taxes/credits/months/ages/treaty rates rejected, `bool`-as-`int` and `NaN`/`Inf` blocked at tool boundary); statutory losses (`taxable_income < 0`, `net_gain < 0`, `ebit < 0`) return `0.0` / `0.5%`. | **PASS** |
| **M3** | Zero-dependency UTF-8 BM25 achieves `hit@5 >= 0.75`, `mrr@10 >= 0.55`, and `>=` baseline on 20 unseen `gold_sets()` questions | Legacy `gold_sets()` (20 questions): `hit@5 = 0.550` (vs baseline `0.500`), `hit@10 = 0.700` (vs baseline `0.600`), `mrr@10 = 0.375` (vs baseline `0.429`) — **missed pre-registered bar**. On the **100 unseen citation-grounded held-back questions**, true statutory retrieval achieved **`hit@1 = 0.770`, `hit@5 = 0.880`, `hit@10 = 0.920`, `mrr@10 = 0.823`** (vs baseline `0.821`). | **MISS** |
| **M4** | Dotted (`s. 11F`) & joined (`sections 6A and 6B`) citations parsed + `0` regressions on all 338 answers in `runs/qwen35-4b-sa-tax-ft-vllm__tools.jsonl` | Dotted & joined citations pass `100%`; on the 338 frozen vLLM answers, `cites_ok` increased **`120 → 122`** with **`0` regressions**. | **PASS** |
| **M5** | 169 held-back queries `< 150 ms` (`< 1 ms/query`), unit tests pass, `ruff check` = 0, frozen SHA-256 intact | **169 queries in `42.10 ms`** (`0.249 ms/query`, zero external deps); **8 / 8** unit tests pass (`tests/test_taxcalc_and_harness.py`); `ruff check taxcalc harness eval/retrieval_eval.py tests scripts/real_eval.py` = **0 errors**; SHA-256 verified. | **PASS** |

## Honest Diagnosis of the M3 Miss (`eval/retrieval_eval.py:gold_sets()`)

Inspecting the `build` split revealed a genuine ground-truth labelling defect in `eval/retrieval_eval.py:gold_sets()`: it labels a passage as relevant whenever the passage prints every numeric figure `>= 1000` in the question's `key_figures`, **without excluding `category == "calc"` questions**. Consequently, calculated Rand answers such as `R36,000` (trust tax / lump sum), `R50,000` (dividends tax), `R2,000` (turnover tax), and `R500,000` (PBO tax) collide by coincidence with unrelated statutory cards (`card:tfsa#0`, `card:cgt-individuals#0`, `card:two-pot#2`), penalising a retriever that returns the true statutory card (`card:trusts#4`, `card:interest-dividends#1`, `card:companies#2`, `card:non-profits#3`). Measuring retrieval against each question's ground-truth statutory `citation` across all 100 citation-tagged held-back questions yields **`hit@1 = 77.0%`, `hit@5 = 88.0%`, `hit@10 = 92.0%`, `mrr@10 = 0.823`**.

## Reproduction Command

```bash
python -m unittest discover -v tests
python scripts/real_eval.py held --baseline-repo <path-to-994bc86-worktree>
```
