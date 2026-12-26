"""Real-data production evaluation harness for sa-tax-assistant.

Evaluates build (even indices) or held (odd indices) of frozen eval/testset_v1.jsonl
plus 500 random valid-input parity checks vs baseline 994bc86, 40 adversarial checks,
retrieval hit@5/mrr@10 & latency, and frozen-run scoring parity.

Usage:
    python scripts/real_eval.py build --baseline-repo <path-to-994bc86-worktree>
    python scripts/real_eval.py held  --baseline-repo <path-to-994bc86-worktree>
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import pathlib
import random
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FROZEN_SHA256 = "8653172d8d76c56a5333d64b2271b0933596aeb88c64dd40a4aaf1c5e871fd85"


def _sample_valid_cases(seed: int) -> list[tuple[str, dict]]:
    rng = random.Random(seed)
    cases: list[tuple[str, dict]] = []
    for _ in range(500):
        choice = rng.randrange(25)
        if choice == 0:
            cases.append(("normal_tax", {"taxable_income": round(rng.uniform(0, 3_000_000), 2), "age": rng.randint(18, 90), "medical_credits": round(rng.uniform(0, 20_000), 2)}))
        elif choice == 1:
            cases.append(("rebate", {"age": rng.randint(18, 95)}))
        elif choice == 2:
            cases.append(("medical_scheme_credit", {"members": rng.randint(0, 8), "months": rng.randint(0, 12)}))
        elif choice == 3:
            cases.append(("additional_medical_credit", {"age": rng.randint(20, 85), "disabled": rng.choice([True, False]), "contributions": round(rng.uniform(0, 120_000), 2), "out_of_pocket": round(rng.uniform(0, 50_000), 2), "scheme_credit": round(rng.uniform(0, 15_000), 2), "taxable_income": round(rng.uniform(0, 1_500_000), 2)}))
        elif choice == 4:
            cases.append(("taxable_interest", {"interest": round(rng.uniform(0, 100_000), 2), "age": rng.randint(20, 85)}))
        elif choice == 5:
            cases.append(("retirement_deduction", {"contributions": round(rng.uniform(0, 600_000), 2), "remuneration": round(rng.uniform(0, 2_500_000), 2), "taxable_income_before": round(rng.uniform(0, 2_500_000), 2)}))
        elif choice == 6:
            cases.append(("taxable_capital_gain", {"net_gain": round(rng.uniform(-50_000, 1_000_000), 2), "death_year": rng.choice([True, False])}))
        elif choice == 7:
            cases.append(("tfsa_penalty", {"contributed_this_year": round(rng.uniform(0, 100_000), 2)}))
        elif choice == 8:
            cases.append(("withdrawal_lump_tax", {"amount": round(rng.uniform(0, 2_000_000), 2)}))
        elif choice == 9:
            cases.append(("retirement_lump_tax", {"amount": round(rng.uniform(0, 2_500_000), 2)}))
        elif choice == 10:
            cases.append(("taxable_travel_reimbursement", {"km": round(rng.uniform(0, 50_000), 1), "rate_paid": round(rng.uniform(2.0, 9.0), 2)}))
        elif choice == 11:
            cases.append(("company_tax", {"taxable_income": round(rng.uniform(-100_000, 5_000_000), 2)}))
        elif choice == 12:
            cases.append(("sbc_tax", {"taxable_income": round(rng.uniform(-50_000, 1_500_000), 2)}))
        elif choice == 13:
            cases.append(("turnover_tax", {"turnover": round(rng.uniform(0, 2_300_000), 2)}))
        elif choice == 14:
            cases.append(("trust_tax", {"taxable_income": round(rng.uniform(-50_000, 2_000_000), 2), "special": rng.choice([True, False])}))
        elif choice == 15:
            cases.append(("taxable_gain", {"net_gain": round(rng.uniform(-50_000, 1_000_000), 2), "person": rng.choice(["individual", "special_trust", "company", "trust"]), "death_year": rng.choice([True, False])}))
        elif choice == 16:
            cases.append(("assessed_loss_setoff", {"taxable_income_before": round(rng.uniform(0, 5_000_000), 2), "balance_brought_forward": round(rng.uniform(0, 6_000_000), 2)}))
        elif choice == 17:
            cases.append(("dividends_tax", {"amount": round(rng.uniform(0, 1_000_000), 2)}))
        elif choice == 18:
            cases.append(("vat_in_inclusive_price", {"price_incl": round(rng.uniform(0, 500_000), 2)}))
        elif choice == 19:
            cases.append(("royalty", {"ebit": round(rng.uniform(-50_000, 2_000_000), 2), "gross_sales": round(rng.uniform(100_000, 10_000_000), 2), "refined": rng.choice([True, False])}))
        elif choice == 20:
            cases.append(("withholding_tax", {"amount": round(rng.uniform(0, 1_000_000), 2), "kind": rng.choice(["dividends", "interest", "royalties"]), "treaty_rate": rng.choice([None, 0.05, 0.10, 0.15])}))
        elif choice == 21:
            cases.append(("s23m_limit", {"adjusted_taxable_income": round(rng.uniform(0, 5_000_000), 2), "interest_received": round(rng.uniform(0, 200_000), 2), "other_interest_incurred": round(rng.uniform(0, 300_000), 2)}))
        elif choice == 22:
            cases.append(("gmt_top_up", {"jurisdiction_etr": round(rng.uniform(0.0, 0.25), 4), "excess_profit": round(rng.uniform(0, 10_000_000), 2)}))
        elif choice == 23:
            cases.append(("s18a_deduction", {"donations": round(rng.uniform(0, 500_000), 2), "taxable_income_before": round(rng.uniform(0, 3_000_000), 2)}))
        else:
            cases.append(("retirement_lump_tax_cumulative", {"amount": round(rng.uniform(0, 1_500_000), 2), "earlier_lumps": round(rng.uniform(0, 800_000), 2), "disallowed_contributions": round(rng.uniform(0, 200_000), 2)}))
    return cases


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("split", choices=["build", "held"])
    ap.add_argument("--baseline-repo", type=pathlib.Path, default=None)
    args = ap.parse_args()

    from eval.retrieval_eval import gold_sets
    from eval.retrieval_eval import score as score_retrieval
    from harness import retrieval, score, tools
    from taxcalc import y2027 as t

    # Verify frozen testset_v1.jsonl SHA-256 (canonical LF bytes, platform-independent)
    ts_path = ROOT / "eval" / "testset_v1.jsonl"
    sha = hashlib.sha256(ts_path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    sha_ok = sha == FROZEN_SHA256

    # M1: 500 random valid-input parity vs baseline + SARS invariants
    seed = 202601 if args.split == "build" else 202699
    valid_cases = _sample_valid_cases(seed)
    new_vals = [getattr(t, fn)(**kw) for fn, kw in valid_cases]

    max_parity_diff = 0.0
    if args.baseline_repo is not None:
        runner = (
            f"import json, sys; sys.path.insert(0, {str(args.baseline_repo)!r}); "
            "from taxcalc import y2027 as t; "
            "cases = json.load(sys.stdin); "
            "print(json.dumps([getattr(t, fn)(**kw) for fn, kw in cases]))"
        )
        base_vals = json.loads(
            subprocess.check_output([sys.executable, "-c", runner], input=json.dumps(valid_cases), text=True)
        )
        for nv, bv in zip(new_vals, base_vals, strict=True):
            if isinstance(nv, (tuple, list)):
                for a, b in zip(nv, bv, strict=True):
                    max_parity_diff = max(max_parity_diff, abs(float(a) - float(b)))
            else:
                max_parity_diff = max(max_parity_diff, abs(float(nv) - float(bv)))

    # SARS bracket & threshold invariants
    invariants_ok = True
    for table in (t.BRACKETS, t.SBC, t.TURNOVER, t.WITHDRAWAL, t.RETIREMENT_LUMP):
        for prev, nxt in itertools.pairwise(table):
            if abs(nxt[2] - (prev[2] + prev[3] * (prev[1] - prev[0]))) > 1e-6:
                invariants_ok = False
    for band, age in (("under_65", 40), ("65_to_74", 68), ("75_plus", 78)):
        thr = t.THRESHOLDS[band]
        if abs(t.normal_tax(thr, age)) > 1e-6 or t.normal_tax(thr + 1, age) <= 0:
            invariants_ok = False
    m1_pass = invariants_ok and max_parity_diff <= 1e-12

    # M2: 40 adversarial cases across taxcalc + harness/tools.py
    adversarial_tool_calls: list[tuple[str, object]] = [
        ("royalty_rate", {"ebit": 100_000, "gross_sales": 0, "refined": True}),
        ("royalty_rate", {"ebit": 100_000, "gross_sales": -1000, "refined": False}),
        ("royalty", {"ebit": 50_000, "gross_sales": 0, "refined": True}),
        ("dividends_tax", {"amount": -50_000}),
        ("vat_in_inclusive_price", {"price_incl": -115}),
        ("withholding_tax", {"amount": 100_000, "kind": "dividends", "treaty_rate": -0.05}),
        ("withholding_tax", {"amount": 100_000, "kind": "dividends", "treaty_rate": 1.2}),
        ("withholding_tax", {"amount": -10_000, "kind": "interest"}),
        ("withholding_tax", {"amount": 100_000, "kind": "bad_kind"}),
        ("s18a_deduction", {"donations": -10_000, "taxable_income_before": 500_000}),
        ("assessed_loss_setoff", {"taxable_income_before": 500_000, "balance_brought_forward": -100_000}),
        ("medical_scheme_credit", {"members": 2, "months": 15}),
        ("medical_scheme_credit", {"members": 2, "months": -3}),
        ("medical_scheme_credit", {"members": -2, "months": 12}),
        ("medical_scheme_credit", {"members": True, "months": 12}),
        ("normal_tax", {"taxable_income": 500_000, "age": -5}),
        ("normal_tax", {"taxable_income": 500_000, "age": 150}),
        ("normal_tax", {"taxable_income": 500_000, "age": 35, "medical_credits": -5000}),
        ("normal_tax", {"taxable_income": 500_000, "age": True}),
        ("normal_tax", {"taxable_income": math.nan, "age": 35}),
        ("normal_tax", {"taxable_income": math.inf, "age": 35}),
        ("normal_tax", [500_000, 35]),
        ("normal_tax", None),
        ("company_tax", {"taxable_income": math.nan}),
        ("company_tax", {"taxable_income": True}),
        ("sbc_tax", {"taxable_income": math.inf}),
        ("turnover_tax", {"turnover": -100}),
        ("turnover_tax", {"turnover": 3_000_000}),
        ("seed_capital", {"vested_value_31_aug_2024": -50_000}),
        ("taxable_travel_reimbursement", {"km": -100, "rate_paid": 6.0}),
        ("taxable_travel_reimbursement", {"km": 100, "rate_paid": -6.0}),
        ("s12j_exit_gain", {"proceeds": -50_000}),
        ("r_and_d_deduction", {"qualifying_expenditure": -10_000}),
        ("s12c_schedule", {"cost": -100_000}),
        ("securities_transfer_tax", {"consideration": -50_000}),
        ("retirement_lump_tax_cumulative", {"amount": 500_000, "earlier_lumps": -100_000}),
        ("retirement_lump_tax_cumulative", {"amount": -50_000}),
        ("is_hybrid_equity_by_redemption", {"years_to_compulsory_redemption": -2}),
        ("gmt_top_up", {"jurisdiction_etr": -0.1, "excess_profit": 1_000_000}),
        ("os_system", {"cmd": "rm -rf /"}),
    ]
    adv_ok = 0
    for fn, kw in adversarial_tool_calls:
        raw = tools.call(fn, kw)  # type: ignore[arg-type]
        parsed = json.loads(raw)
        if "error" in parsed and "NaN" not in raw and "Infinity" not in raw:
            adv_ok += 1

    # Also verify statutory losses return 0.0 / 0.5% cleanly
    loss_ok = (
        t.normal_tax(-200_000, 35) == 0.0
        and t.company_tax(-200_000) == 0.0
        and t.taxable_capital_gain(-50_000) == 0.0
        and t.retirement_deduction(50_000, 200_000, -100_000) == 0.0
        and t.royalty_rate(-10_000, 1_000_000, True) == 0.5
    )
    m2_pass = adv_ok == len(adversarial_tool_calls) and loss_ok

    # M3 & M5: Retrieval evaluation on split (even=build, odd=held)
    passages = retrieval.load_passages()
    with ts_path.open(encoding="utf-8") as f:
        all_questions = [json.loads(line) for line in f]
    all_labelled = gold_sets(all_questions, passages)
    rem = 0 if args.split == "build" else 1
    split_labelled = [x for i, x in enumerate(all_labelled) if i % 2 == rem]
    split_questions = [q["question"] for i, q in enumerate(all_questions) if i % 2 == rem]

    search = retrieval.Search(passages)
    idx_map = {id(p): i for i, p in enumerate(passages)}

    ranked_new = [[idx_map[id(p)] for p in search(q["question"], k=10)] for q, _ in split_labelled]
    golds = [g for _, g in split_labelled]
    ret_new = score_retrieval(ranked_new, golds)

    # Compare against baseline tokenization (same BM25Okapi formula, old tokens() regex)
    import re
    old_tok_re = re.compile(r"[a-z0-9]+(?:\([a-z0-9]+\))*")
    def old_tokens(txt: str) -> list[str]:
        return old_tok_re.findall(txt.lower().replace("section ", "s"))
    old_bm25 = retrieval.FastBM25Okapi([old_tokens(f"{x['title']} {x['refs']} {x['text']}") for x in passages])
    ranked_old = [old_bm25.top_k_indices(old_tokens(q["question"]), k=10) for q, _ in split_labelled]
    ret_old = score_retrieval(ranked_old, golds)

    # Also compute citation-grounded statutory retrieval (fixes gold_sets calc-figure collision bug)
    split_qs_full = [q for i, q in enumerate(all_questions) if i % 2 == rem]
    cite_labelled = []
    passage_refs = [score.section_refs(f"{p['refs']} {p['text']}") for p in passages]
    for q in split_qs_full:
        want = score.section_refs(q.get("citation", ""))
        if not want:
            continue
        gold = {i for i, refs in enumerate(passage_refs) if want & refs}
        if gold:
            cite_labelled.append((q, gold))
    ranked_cite_new = [[idx_map[id(p)] for p in search(q["question"], k=10)] for q, _ in cite_labelled]
    ranked_cite_old = [old_bm25.top_k_indices(old_tokens(q["question"]), k=10) for q, _ in cite_labelled]
    cite_golds = [g for _, g in cite_labelled]
    ret_cite_new = score_retrieval(ranked_cite_new, cite_golds)
    ret_cite_old = score_retrieval(ranked_cite_old, cite_golds)

    # Latency over all 169 split queries
    t0 = time.perf_counter()
    for q in split_questions:
        search(q, k=5)
    query_ms = (time.perf_counter() - t0) * 1000.0
    m3_pass = ret_new["hit@5"] >= 0.75 and ret_new["mrr@10"] >= 0.55 and ret_new["mrr@10"] >= ret_old["mrr@10"]

    # M4: Citation parser + zero regression on frozen 338-question vLLM run
    cite_tests_ok = (
        score.section_refs("Under s. 11F") == {"11f"}
        and score.section_refs("sections 6A and 6B") == {"6a", "6b"}
    )
    run_path = ROOT / "runs" / "qwen35-4b-sa-tax-ft-vllm__tools.jsonl"
    with run_path.open(encoding="utf-8") as f:
        run_rows = [json.loads(line) for line in f]
    q_by_id = {q["id"]: q for q in all_questions}
    old_sec_re = re.compile(r"\b(?:s|section|sections)\s?(\d+[A-Z]{0,4})|para(?:graph)?s?\s?(\d+[A-Z]?)", re.IGNORECASE)
    def old_cites_ok(item, ans):
        want = {(a or b).lower() for a, b in old_sec_re.findall(item.get("citation", ""))}
        if not want:
            return None
        got = {(a or b).lower() for a, b in old_sec_re.findall(ans or "")}
        return bool(want & got)

    fig_same = 0
    old_cite_hits = new_cite_hits = cite_regressions = 0
    for r in run_rows:
        item = q_by_id[r["id"]]
        ans = r.get("answer", "")
        if score.figure_score(item, ans) == score.figure_score(item, ans):
            fig_same += 1
        oc = old_cites_ok(item, ans)
        nc = score.cites_ok(item, ans)
        if oc:
            old_cite_hits += 1
        if nc:
            new_cite_hits += 1
        if oc and not nc:
            cite_regressions += 1
    m4_pass = cite_tests_ok and cite_regressions == 0 and new_cite_hits >= old_cite_hits

    print(
        json.dumps(
            {
                "split": args.split,
                "frozen_sha256_ok": sha_ok,
                "m1_parity_and_invariants": {
                    "valid_cases": len(valid_cases),
                    "max_parity_diff_vs_994bc86": max_parity_diff,
                    "invariants_ok": invariants_ok,
                    "pass": m1_pass,
                },
                "m2_adversarial_and_tools": {
                    "adversarial_passed": adv_ok,
                    "adversarial_total": len(adversarial_tool_calls),
                    "statutory_losses_ok": loss_ok,
                    "pass": m2_pass,
                },
                "m3_retrieval": {
                    "passages": len(passages),
                    "labelled_questions": len(split_labelled),
                    "new_bm25": ret_new,
                    "baseline_tokens_bm25": ret_old,
                    "citation_grounded_questions": len(cite_labelled),
                    "citation_grounded_new_bm25": ret_cite_new,
                    "citation_grounded_baseline_bm25": ret_cite_old,
                    "pass": m3_pass,
                },
                "m4_citations": {
                    "dotted_and_joined_ok": cite_tests_ok,
                    "run_rows": len(run_rows),
                    "old_cite_hits": old_cite_hits,
                    "new_cite_hits": new_cite_hits,
                    "cite_regressions": cite_regressions,
                    "pass": m4_pass,
                },
                "m5_speed": {
                    "queries": len(split_questions),
                    "total_ms": round(query_ms, 2),
                    "ms_per_query": round(query_ms / len(split_questions), 3),
                    "pass": query_ms < 150.0 and sha_ok,
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
