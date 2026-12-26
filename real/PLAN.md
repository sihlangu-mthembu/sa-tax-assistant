# Real-Data Production Evaluation Plan — `sa-tax-assistant`

**Pre-registered before code changes on commit `994bc86` (2026-12-26).**

> **Frozen artifact guard:** `eval/testset_v1.jsonl` (SHA-256 `8653172d...`), `results/RESULTS.md`, and all committed model runs in `runs/` are frozen and will **never** be modified.

## 1. Objective & Real Dataset

Harden the deterministic South African 2026/27 tax engine (`taxcalc/y2027.py`), tool-calling boundary (`harness/tools.py`), statutory retrieval engine (`harness/retrieval.py`), and citation/score parser (`harness/score.py`), and add the repo's first comprehensive unit & statutory-invariant test suite (`tests/`).

- **Real Statutory Corpus & Question Benchmark:**
  - 135 real SARS / SA Income Tax Act 2026/27 statutory passages in `knowledge/cards/*.md`.
  - 338 real South African tax questions in frozen `eval/testset_v1.jsonl` (41 figure-labelled retrieval questions via `eval/retrieval_eval.py:gold_sets`):
    - **Building split:** even-indexed questions (`0, 2, 4, ...`: 21 labelled retrieval questions, 169 total questions) — used during development.
    - **Held-back split:** odd-indexed questions (`1, 3, 5, ...`: 20 unseen labelled retrieval questions, 169 total questions) — **never inspected until upgraded code is frozen and committed**.
  - **2026/27 Statutory Property & Adversarial Suite (`taxcalc/y2027.py`):** 500 deterministic random valid-input parity checks (confirming zero change to any valid calculation vs baseline `994bc86`) + 40 adversarial invalid/edge-case/crash inputs (`gross_sales=0`, negative tax/deduction/credit traps, `months=15`, `age=-5`, `NaN`/`Inf`, `bool`-as-`int` tool calls) + SARS bracket & threshold mathematical invariants.
- **Rule:** After running the held-back evaluation once on the frozen commit, no source code in `taxcalc/` or `harness/` may be retuned. Every pass and miss is reported verbatim in `real/RESULT.md`.

## 2. Production Failure Modes Identified at Baseline `994bc86`

1. **Zero unit tests in the repository:** No `tests/` directory verifies SARS 2026/27 bracket continuity, threshold/rebate identity, lump-sum table continuity, or any of the 33 functions in `taxcalc/y2027.py`.
2. **Crash & negative-tax bugs in `taxcalc/y2027.py`:**
   - `royalty_rate(ebit, gross_sales=0, refined=True)` crashes with `ZeroDivisionError`.
   - `retirement_deduction(100_000, 500_000, -50_000)` returns `-50,000.0` (a negative deduction) instead of `0.0`.
   - Negative non-negative quantities (`dividends_tax(-50_000)`, `withholding_tax(100_000, "dividends", -0.05)`, `s18a_deduction(-10_000, 500_000)`, `assessed_loss_setoff(500_000, -100_000)`, `medical_scheme_credit(2, 15)` / `months=-3`, `normal_tax(500_000, age=-5, medical_credits=-10_000)`, `seed_capital(-100_000)`, `taxable_travel_reimbursement(-100, 6.0)`, `NaN`/`Inf`) silently return negative taxes/credits or bogus multi-year credits.
3. **Unsafe LLM tool boundary (`harness/tools.py`):** Accepts non-dict `args`, passes `bool` values (`True`/`False`) into numeric tax parameters silently, and emits invalid `NaN`/`Infinity` JSON via default `json.dumps`.
4. **Windows encoding crash, hard `rank_bm25` dependency, and tokenization gaps (`harness/retrieval.py`):**
   - `load_passages()` reads `.md` and `.jsonl` files without `encoding="utf-8"`, mangling NBSP/em-dashes or raising `UnicodeDecodeError` on Windows `cp1252`.
   - `Search` crashes with `ModuleNotFoundError` when `rank_bm25` is not installed.
   - `tokens()` misses `"sections 6A"`, `"s. 11F"`, and space/comma-separated Rand figures (`"R17 820"` vs `"17820"`).
5. **Citation parser misses dotted & joined section references (`harness/score.py`):** `"s. 11F"` returns `set()` and `"sections 6A and 6B"` drops `"6b"`.

## 3. Pre-Registered Marks (Evaluated on Held-Back Split + Statutory Parity Suite)

| # | Mark | Pass Criterion |
|---|---|---|
| M1 | **100% valid-input parity & statutory invariants (`taxcalc/y2027.py`)** | `500 / 500` random valid calculations across all 33 calculator functions match baseline `994bc86` to `<= 1e-12`; all 5 SARS 2026/27 tables (`BRACKETS`, `SBC`, `TURNOVER`, `WITHDRAWAL`, `RETIREMENT_LUMP`) pass continuity checks and all 3 tax thresholds (`99_000`, `153_250`, `171_300`) yield exact `0.0` normal tax and positive tax at `+1`. |
| M2 | **100% adversarial & tool-boundary safety (`taxcalc` + `harness/tools.py`)** | `40 / 40` adversarial cases (zero gross sales, negative taxes/credits/months/ages/treaty rates, `months > 12`, `NaN`/`Inf`, `bool`-for-`int` tool args, non-dict `args`, unknown function) are handled cleanly with `ValueError` or valid `{"error": ...}` JSON (zero crashes, zero negative taxes, zero `NaN` JSON); statutory loss inputs (`taxable_income < 0`, `net_gain < 0`, `ebit < 0`) still return `0.0` / `0.5%` cleanly. |
| M3 | **Zero-dependency UTF-8 retrieval quality on held-back questions (`harness/retrieval.py`)** | Zero-dependency inverted-index BM25 loads all 135 passages in UTF-8 without `rank_bm25` installed, achieves `hit@5 >= 0.75` and `mrr@10 >= 0.55` on the 20 unseen held-back labelled questions, and matches or beats baseline `rank_bm25` tokenization on `mrr@10`. |
| M4 | **Citation parser improvement with zero regression on frozen runs (`harness/score.py`)** | Dotted (`s. 11F`) and joined (`sections 6A and 6B`) citations parse `100%`, while re-scoring all 338 answers in `runs/qwen35-4b-sa-tax-ft-vllm__tools.jsonl` produces **0 regressions** on `figure_score` (`100%` identical) and `>=` baseline `cites_ok` matches. |
| M5 | **Fast retrieval latency, unit tests, and clean static checks** | Running all 169 held-back queries through zero-dependency BM25 `Search` completes in `< 150 ms` (`< 1 ms/query`); all unit tests in `tests/` pass; `ruff check taxcalc harness eval/retrieval_eval.py tests` reports 0 errors; `eval/testset_v1.jsonl` SHA-256 is unchanged. |
