"""Build supervised fine-tuning data (train/sft.jsonl): full tool-using conversations.

A. Calculation conversations, generated from templates (wording and numbers independent of the test set):
   search -> calc (-> calc) -> answer, every number from taxcalc.
B. Written-answer conversations from the knowledge cards and official passages: Gemini (teacher) drafts a
   question and a grounded answer from one passage; the conversation is search -> answer.
C. Conduct conversations: refusals, scope, wrong year, proposed law (direct answers, no tool needed).
Every question is checked against the frozen test set and dropped if it overlaps (token Jaccard >= 0.5).
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from harness import agent  # noqa: E402
from harness.retrieval import Search, tokens  # noqa: E402
from taxcalc import y2027 as t  # noqa: E402

rng = random.Random(777)
OUT = ROOT / "train" / "sft.jsonl"
R = lambda x: f"R{x:,.0f}".replace(",", " ")  # noqa: E731
NA = "\n\nNot tax advice."


def money(lo, hi, step=1000):
    return rng.randrange(lo // step, hi // step) * step


def tool(name, **kw):
    return "<tool>" + json.dumps({"name": name, **kw}) + "</tool>"


# ---------------------------------------------------------------- A. calculation templates
# Each spec: (search query, [question phrasings], input generator, [calc calls from inputs], answer builder)
def specs():
    S = []

    def ages():
        return rng.choice([22, 27, 33, 39, 41, 48, 55, 60, 64, 65, 67, 71, 74, 76, 83, 90])

    def nt_inputs():
        return {"taxable_income": money(60_000, 3_500_000, 100), "age": ages()}
    S.append(("income tax table rebates 2026/27 individuals", [
        "How much tax do I pay on a taxable income of {ti} if I'm {age}?",
        "{age}-year-old, taxable income {ti} for the 2027 tax year: what's the income tax?",
        "Work out my 2026/27 tax: I'm {age} and earn {ti} taxable.",
        "What income tax is payable for someone aged {age} with taxable income of {ti} this tax year?",
        "My taxable income is {ti} and I turned {age} before the end of February 2027. Tax due?",
    ], nt_inputs, lambda a: [("normal_tax", {"taxable_income": a["taxable_income"], "age": a["age"]}),
                             ("rebate", {"age": a["age"]})],
        lambda a, r: f"Income tax for 2026/27: about {R(r[0])}.\n\nWorking: the 2026/27 tax table is applied to "
                     f"{R(a['taxable_income'])}, then the age rebates of {R(r[1])} are deducted"
                     + (" (tax can't go below nil)" if r[0] == 0 else "") + ".\n\nSource: Income Tax Act s5 and s6; "
                     "SARS 2026/27 tax table." + NA, "individual"))

    def mc_inputs():
        return {"members": rng.randint(1, 7), "months": rng.choice([12, 12, 12, 3, 6, 9, 10])}
    S.append(("medical scheme fees tax credit monthly amounts", [
        "What medical scheme fees credit applies for {members} people on the scheme for {months} months?",
        "Medical aid tax credit for a family of {members} covered {months} months of 2026/27?",
        "How much is the s6A credit for {members} member(s) and {months} months?",
    ], mc_inputs, lambda a: [("medical_scheme_credit", a)],
        lambda a, r: f"{R(r[0])} for the year: R376 for the main member, R376 for the first dependant and R254 for "
                     f"each additional dependant, per month, for {a['months']} months.\n\nSource: Income Tax Act s6A."
                     + NA, "individual"))

    def amc_inputs():
        return {"age": ages(), "disabled": rng.random() < 0.2, "contributions": money(20_000, 150_000),
                "out_of_pocket": money(2_000, 120_000), "members": rng.randint(1, 4),
                "taxable_income": money(150_000, 1_500_000)}
    S.append(("additional medical expenses tax credit s6B 7.5%", [
        "I'm {age}{dis}, taxable income {ti}. {members} people on my medical aid all year, contributions {c}, "
        "unreimbursed medical costs {oop}. What's my additional medical expenses credit?",
        "Additional medical credit: age {age}{dis}, contributions {c}, out-of-pocket {oop}, taxable income {ti}, "
        "{members} scheme members for 12 months?",
    ], amc_inputs, lambda a: [("medical_scheme_credit", {"members": a["members"], "months": 12}),
                              ("additional_medical_credit", "DEP")],
        lambda a, r: f"About {R(r[1])}.\n\nWorking: the scheme fees credit is {R(r[0])}; "
                     + ("because you are 65 or older or have a disability, the credit is 33.3% of contributions "
                        "above 3 times that credit plus out-of-pocket costs."
                        if a["age"] >= 65 or a["disabled"] else
                        "the credit is 25% of contributions above 4 times that credit plus out-of-pocket costs, "
                        "less 7.5% of taxable income (nil if negative).")
                     + "\n\nSource: Income Tax Act s6B." + NA, "individual"))

    def int_inputs():
        return {"interest": money(5_000, 150_000, 100), "age": ages()}
    S.append(("interest exemption individuals R23 800 R34 500", [
        "How much of my {interest} local interest is taxable? I'm {age}.",
        "I'm {age} and my SA savings earned {interest} interest. Taxable portion?",
    ], int_inputs, lambda a: [("taxable_interest", a)],
        lambda a, r: f"{R(r[0])} is taxable: the first "
                     f"{'R34 500' if a['age'] >= 65 else 'R23 800'} of South African interest is exempt"
                     f"{' from age 65' if a['age'] >= 65 else ' under 65'}.\n\nSource: Income Tax Act s10(1)(i)." + NA,
        "individual"))

    def cg_inputs():
        return {"net_gain": money(10_000, 4_000_000), "person": rng.choice(["individual", "individual", "company",
                                                                           "trust", "special_trust"]),
                "death_year": rng.random() < 0.08}
    S.append(("capital gains inclusion rate annual exclusion", [
        "A {who} realises a net capital gain of {gain}{death}. What is the taxable capital gain?",
        "Net capital gain {gain} for a {who}{death}: how much goes into taxable income?",
    ], cg_inputs, lambda a: [("taxable_gain", a)],
        lambda a, r: f"{R(r[0])} is included in taxable income.\n\nWorking: "
                     + ({"individual": "the annual exclusion (R50 000, or R440 000 in the year of death) is deducted "
                        "and 40% of the rest is included.",
                        "special_trust": "special trusts get the annual exclusion and a 40% inclusion rate.",
                        "company": "companies include 80% of the gain with no annual exclusion (effective 21.6%).",
                        "trust": "ordinary trusts include 80% with no annual exclusion (effective 36%)."}[a["person"]])
                     + "\n\nSource: Eighth Schedule paras 5 and 10." + NA, "investment"))

    def rd_inputs():
        rem = money(150_000, 4_000_000)
        return {"contributions": money(10_000, 600_000), "remuneration": rem, "taxable_income_before": rem}
    S.append(("retirement fund contribution deduction 27.5% cap R430 000", [
        "I earn {rem} and put {c} into my pension and RA this year. How much can I deduct?",
        "Retirement contributions {c}, remuneration {rem}: deductible amount for 2026/27?",
    ], rd_inputs, lambda a: [("retirement_deduction", a)],
        lambda a, r: f"{R(r[0])} is deductible this year: 27.5% of the greater of remuneration and taxable income, "
                     "capped at R430 000." + (f" The remaining {R(a['contributions'] - r[0])} carries forward."
                                              if a["contributions"] > r[0] else "")
                     + "\n\nSource: Income Tax Act s11F." + NA, "retirement"))

    def tfsa_inputs():
        return {"contributed_this_year": money(5_000, 90_000)}
    S.append(("tax-free savings annual limit penalty 40%", [
        "I deposited {x} into tax-free savings this year. Any penalty?",
        "Is there tax if my TFSA contributions in 2026/27 total {x}?",
    ], tfsa_inputs, lambda a: [("tfsa_penalty", a)],
        lambda a, r: (f"Yes: {R(r[0])}, 40% of the amount above the R46 000 annual limit." if r[0] else
                      "No penalty: you are within the R46 000 annual limit (lifetime limit R500 000).")
                     + "\n\nSource: Income Tax Act s12T." + NA, "investment"))

    def wl_inputs():
        return {"amount": money(10_000, 2_500_000)}
    S.append(("retirement fund withdrawal benefit lump sum table", [
        "I'm resigning and cashing out {x} from my provident fund's vested component (no earlier lump sums). Tax?",
        "Tax on a pre-retirement withdrawal lump sum of {x}, first lump sum ever?",
    ], wl_inputs, lambda a: [("withdrawal_lump_tax", a)],
        lambda a, r: f"{R(r[0])} on the withdrawal lump sum table (first R27 500 tax-free, then 18%, 27% and 36% "
                     "bands).\n\nSource: Second Schedule; SARS lump sum tables." + NA, "retirement"))

    def rl_inputs():
        return {"amount": money(50_000, 3_000_000), "earlier_lumps": rng.choice([0, 0, 0, money(20_000, 900_000)]),
                "disallowed_contributions": rng.choice([0, 0, 0, money(10_000, 400_000)])}
    S.append(("retirement lump sum table aggregation earlier lump sums", [
        "At retirement I'm taking {x} in cash.{earlier}{nd} How much tax?",
        "Retirement lump sum of {x}.{earlier}{nd} What tax does SARS take?",
    ], rl_inputs, lambda a: [("retirement_lump_tax_cumulative", a)],
        lambda a, r: f"About {R(r[0])} on the retirement table (first R550 000 tax-free, then 18%, 27%, 36%)."
                     + (" Earlier lump sums are added in, which pushes this one into higher bands."
                        if a["earlier_lumps"] else "")
                     + (" Contributions that were never deducted reduce the taxable amount first."
                        if a["disallowed_contributions"] else "")
                     + "\n\nSource: Second Schedule." + NA, "retirement"))

    def sw_inputs():
        return {"withdrawal": money(2_000, 120_000, 500), "other_taxable_income": money(0, 2_500_000), "age": ages()}
    S.append(("two-pot savings withdrawal tax marginal rate", [
        "How much tax on a two-pot savings withdrawal of {x} if my other taxable income is {ti} and I'm {age}?",
        "I'm {age}, earning {ti} taxable, and taking {x} from my savings pot. Extra tax?",
    ], sw_inputs, lambda a: [("savings_withdrawal_tax", a)],
        lambda a, r: f"About {R(r[0])}: a savings withdrawal is added to your taxable income and taxed at your "
                     "marginal rate (not the lump sum tables); fund fees are extra.\n\nSource: two-pot amendments "
                     "(Revenue Laws Amendment Act 2024); SARS tax directives." + NA, "retirement"))

    def seed_inputs():
        return {"vested_value_31_aug_2024": money(5_000, 3_000_000)}
    S.append(("two-pot seed capital 10% R30 000", [
        "My retirement savings were {x} at 31 August 2024. What was seeded into my savings pot?",
    ], seed_inputs, lambda a: [("seed_capital", a)],
        lambda a, r: f"{R(r[0])}: 10% of the value at 31 August 2024, capped at R30 000 (once-off).\n\nSource: "
                     "Revenue Laws Amendment Act 2024." + NA, "retirement"))

    def co_inputs():
        return {"taxable_income": money(100_000, 300_000_000, 10_000)}
    S.append(("company income tax rate 27%", [
        "What is the income tax on company taxable income of {ti}?",
        "Our company made taxable profit of {ti} for the year to 30 September 2026. Tax?",
    ], co_inputs, lambda a: [("company_tax", a)],
        lambda a, r: f"{R(r[0])}: companies pay a flat 27% (years of assessment ending 1 April 2026 to 31 March "
                     "2027).\n\nSource: Income Tax Act rates of tax." + NA, "company"))

    def sbc_inputs():
        return {"taxable_income": money(20_000, 2_000_000)}
    S.append(("small business corporation tax table 2027", [
        "SBC with taxable income of {ti}, year ending in 2026/27: what tax?",
        "How much tax does a qualifying small business corporation pay on {ti}?",
    ], sbc_inputs, lambda a: [("sbc_tax", a)],
        lambda a, r: f"{R(r[0])} on the SBC table (0% to R99 000, then 7%, 21% and 27%).\n\nSource: Income Tax Act "
                     "s12E; SBC rates for years ending 1 April 2026 to 31 March 2027." + NA, "company"))

    def to_inputs():
        return {"turnover": money(100_000, 2_300_000)}
    S.append(("turnover tax micro business rates 2027", [
        "Turnover tax on qualifying turnover of {x}?",
        "My micro business is on turnover tax with turnover of {x} this year. How much?",
    ], to_inputs, lambda a: [("turnover_tax", a)],
        lambda a, r: f"{R(r[0])} (0% up to R600 000, then 1%, 2% and 3% bands; qualifying turnover limit R2.3 "
                     "million).\n\nSource: Sixth Schedule." + NA, "company"))

    def tr_inputs():
        return {"taxable_income": money(10_000, 3_000_000), "special": rng.random() < 0.3}
    S.append(("trust tax rate 45% special trust", [
        "A {kind} has taxable income of {ti} that it keeps. Tax?",
    ], tr_inputs, lambda a: [("trust_tax", a)],
        lambda a, r: f"{R(r[0])}: " + ("special trusts are taxed on the individual table without rebates."
                                       if a["special"] else "ordinary trusts pay a flat 45%.")
                     + "\n\nSource: Income Tax Act rates of tax; s1 definition of special trust." + NA, "trust"))

    def al_inputs():
        return {"taxable_income_before": money(100_000, 50_000_000, 10_000),
                "balance_brought_forward": money(100_000, 80_000_000, 10_000)}
    S.append(("assessed loss set-off 80% R1 million companies", [
        "Taxable income before losses {ti}; assessed loss brought forward {bal}. How much can the company use?",
    ], al_inputs, lambda a: [("assessed_loss_setoff", a)],
        lambda a, r: f"{R(r[0])} can be set off this year: the limit is the greater of R1 million and 80% of taxable "
                     "income; the balance carries forward.\n\nSource: Income Tax Act s20(1)(a)." + NA, "company"))

    def dt_inputs():
        return {"amount": money(1_000, 5_000_000, 500)}
    S.append(("dividends tax 20%", [
        "How much dividends tax on a dividend of {x} to a South African individual?",
    ], dt_inputs, lambda a: [("dividends_tax", a)],
        lambda a, r: f"{R(r[0])}: 20% dividends tax, withheld by the company or the broker.\n\nSource: Income Tax Act "
                     "s64E." + NA, "investment"))

    def vat_inputs():
        return {"price_incl": money(100, 5_000_000, 10)}
    S.append(("VAT rate 15% inclusive price", [
        "What's the VAT portion of an invoice of {x} including VAT?",
    ], vat_inputs, lambda a: [("vat_in_inclusive_price", a)],
        lambda a, r: f"R{r[0]:,.2f}".replace(",", " ") + " (15/115 of the VAT-inclusive price).\n\nSource: VAT Act s7."
                     + NA, "vat"))

    def roy_inputs():
        sales = money(50_000_000, 20_000_000_000, 1_000_000)
        return {"ebit": rng.choice([-1, 1, 1, 1]) * money(1_000_000, sales // 2, 1_000_000), "gross_sales": sales,
                "refined": rng.random() < 0.5}
    S.append(("mining royalty formula refined unrefined", [
        "Royalty on {kind} mineral sales of {sales} with EBIT of {ebit}?",
        "What royalty rate does an extractor pay on {kind} resources: gross sales {sales}, EBIT {ebit}?",
    ], roy_inputs, lambda a: [("royalty_rate", a), ("royalty", a)],
        lambda a, r: f"Rate {r[0]:.2f}%, royalty {R(r[1])}.\n\nWorking: 0.5 + EBIT / (gross sales x "
                     f"{'12.5' if a['refined'] else '9'}) x 100, between 0.5% and {'5%' if a['refined'] else '7%'}"
                     ".\n\nSource: Mineral and Petroleum Resources Royalty Act s4." + NA, "mining"))

    def wht_inputs():
        return {"amount": money(10_000, 50_000_000), "kind": rng.choice(["dividends", "interest", "royalties"]),
                "treaty_rate": rng.choice([None, None, 0.0, 0.05, 0.1, 0.15])}
    S.append(("withholding tax non-residents dividends interest royalties", [
        "Withholding tax on {kind} of {x} paid to a non-resident{treaty}?",
        "A South African company pays {x} {kind} to a foreign company{treaty}. How much must be withheld?",
    ], wht_inputs, lambda a: [("withholding_tax", a)],
        lambda a, r: f"{R(r[0])}." + " Domestic rates: dividends 20%, interest 15%, royalties 15%; a treaty can only "
                     "reduce them.\n\nSource: Income Tax Act " + {"dividends": "s64E", "interest": "s50B",
                                                                   "royalties": "s49B"}[a["kind"]] + "." + NA,
        "cross-border"))

    def stt_inputs():
        return {"consideration": money(10_000, 500_000_000), "market_value": rng.choice([None, money(10_000, 500_000_000)])}
    S.append(("securities transfer tax 0.25%", [
        "STT on a share transfer for {c}{mv}?",
    ], stt_inputs, lambda a: [("securities_transfer_tax", a)],
        lambda a, r: f"{R(r[0])}: 0.25% of the higher of the consideration and market value.\n\nSource: Securities "
                     "Transfer Tax Act." + NA, "deals"))

    def rnd_inputs():
        return {"qualifying_expenditure": money(50_000, 200_000_000)}
    S.append(("R&D deduction 150% s11D", [
        "What deduction for approved R&D spending of {x}?",
    ], rnd_inputs, lambda a: [("r_and_d_deduction", a)],
        lambda a, r: f"{R(r[0])}: 150% of qualifying expenditure, if the project is approved.\n\nSource: Income Tax "
                     "Act s11D." + NA, "capital allowances"))

    def s12c_inputs():
        return {"cost": money(100_000, 500_000_000)}
    S.append(("manufacturing allowance s12C 40 20 20 20", [
        "Allowances on new manufacturing plant costing {x}?",
    ], s12c_inputs, lambda a: [("s12c_schedule", a)],
        lambda a, r: "Years 1 to 4: " + ", ".join(R(x) for x in r[0]) + " (40/20/20/20 for new and unused plant)."
                     "\n\nSource: Income Tax Act s12C." + NA, "capital allowances"))

    def s23m_inputs():
        return {"adjusted_taxable_income": money(1_000_000, 500_000_000, 100_000),
                "interest_received": rng.choice([0, money(0, 10_000_000, 100_000)]),
                "other_interest_incurred": rng.choice([0, money(0, 20_000_000, 100_000)])}
    S.append(("interest limitation s23M 30% adjusted taxable income", [
        "Simplified s23M cap: adjusted taxable income {ati}, interest received {ir}, other interest incurred {oi}?",
    ], s23m_inputs, lambda a: [("s23m_limit", a)],
        lambda a, r: f"About {R(r[0])}: interest received plus 30% of adjusted taxable income, less other interest "
                     "incurred; the excess carries forward (check the full section for definitions).\n\nSource: "
                     "Income Tax Act s23M." + NA, "deals"))

    def gmt_inputs():
        return {"jurisdiction_etr": rng.choice([0.0, 0.05, 0.08, 0.11, 0.13, 0.14, 0.15, 0.2]),
                "excess_profit": money(1_000_000, 900_000_000, 1_000_000)}
    S.append(("global minimum tax top-up 15%", [
        "Pillar Two top-up for an ETR of {etr} and excess profit of {x}?",
    ], gmt_inputs, lambda a: [("gmt_top_up", a)],
        lambda a, r: f"{R(r[0])}: (15% minus the effective tax rate) times excess profit"
                     + (" (none, because the rate is at least 15%)." if r[0] == 0 else ".")
                     + "\n\nSource: Global Minimum Tax Act 2024." + NA, "cross-border"))

    def pbo_inputs():
        tot = money(200_000, 100_000_000)
        return {"other_trading_receipts": money(10_000, max(20_000, tot // 3)), "total_receipts": tot}
    S.append(("PBO trading income basic exemption R200 000 5%", [
        "A PBO with total receipts of {tot} has {x} of unrelated trading income. How much is taxable?",
    ], pbo_inputs, lambda a: [("pbo_taxable_trading", a)],
        lambda a, r: f"{R(r[0])} before deductions: the basic exemption is the greater of R200 000 and 5% of total "
                     "receipts.\n\nSource: Income Tax Act s10(1)(cN)(ii)(dd)." + NA, "non-profit"))

    def s18a_inputs():
        return {"donations": money(1_000, 2_000_000), "taxable_income_before": money(50_000, 10_000_000)}
    S.append(("section 18A donation deduction 10%", [
        "I gave {d} to s18A-approved charities and my taxable income before the deduction is {ti}. Deduction?",
    ], s18a_inputs, lambda a: [("s18a_deduction", a)],
        lambda a, r: f"{R(r[0][0])} deductible now (capped at 10% of taxable income); {R(r[0][1])} carries forward."
                     "\n\nSource: Income Tax Act s18A." + NA, "non-profit"))

    def trav_inputs():
        return {"km": rng.randrange(100, 30_000, 50), "rate_paid": rng.choice([3.5, 4.2, 4.95, 5.2, 6.0, 7.5])}
    S.append(("reimbursive travel rate per km R4.95", [
        "My employer pays R{rate} per business km for {km} km. Taxable part?",
    ], trav_inputs, lambda a: [("taxable_travel_reimbursement", a)],
        lambda a, r: f"{R(r[0])}: only the part above the prescribed R4.95 per km is taxable (with no other travel "
                     "compensation).\n\nSource: Income Tax Act s8(1)(b)." + NA, "individual"))
    return S


FILL = {
    "ti": lambda a: R(a.get("taxable_income", a.get("taxable_income_before", a.get("remuneration", a.get("other_taxable_income", 0))))),
    "age": lambda a: a.get("age"), "members": lambda a: a.get("members"), "months": lambda a: a.get("months"),
    "dis": lambda a: " with a disability" if a.get("disabled") else "", "c": lambda a: R(a.get("contributions", a.get("consideration", 0))),
    "oop": lambda a: R(a.get("out_of_pocket", 0)), "interest": lambda a: R(a.get("interest", 0)),
    "who": lambda a: {"individual": "individual", "company": "company", "trust": "discretionary trust",
                      "special_trust": "special trust"}.get(a.get("person"), ""),
    "death": lambda a: " in the year of death" if a.get("death_year") else "", "gain": lambda a: R(a.get("net_gain", 0)),
    "rem": lambda a: R(a.get("remuneration", 0)),
    "x": lambda a: R(next(a[k] for k in ("contributed_this_year", "amount", "withdrawal", "vested_value_31_aug_2024",
                                         "turnover", "price_incl", "qualifying_expenditure", "cost", "excess_profit",
                                         "other_trading_receipts") if k in a)),
    "nd": lambda a: f" Contributions never deducted: {R(a['disallowed_contributions'])}." if a.get("disallowed_contributions") else "",
    "earlier": lambda a: f" Earlier lump sums: {R(a['earlier_lumps'])}." if a.get("earlier_lumps") else "",
    "kind": lambda a: ("refined" if a.get("refined") else "unrefined") if "refined" in a else
                      ("special trust" if a.get("special") else "discretionary trust") if "special" in a else a.get("kind"),
    "bal": lambda a: R(a.get("balance_brought_forward", 0)), "sales": lambda a: R(a.get("gross_sales", 0)),
    "ebit": lambda a: R(a.get("ebit", 0)),
    "treaty": lambda a: "" if a.get("treaty_rate") is None else f" (treaty rate {a['treaty_rate']:.0%})",
    "mv": lambda a: f" (market value {R(a['market_value'])})" if a.get("market_value") else "",
    "ati": lambda a: R(a.get("adjusted_taxable_income", 0)), "ir": lambda a: R(a.get("interest_received", 0)),
    "oi": lambda a: R(a.get("other_interest_incurred", 0)), "etr": lambda a: f"{a.get('jurisdiction_etr', 0):.0%}",
    "tot": lambda a: R(a.get("total_receipts", 0)), "d": lambda a: R(a.get("donations", 0)),
    "rate": lambda a: f"{a.get('rate_paid', 0):.2f}", "km": lambda a: f"{a.get('km', 0):,}".replace(",", " "),
}


def fill(template: str, a: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(FILL[m.group(1)](a)), template)


def calc_conversations(search, per_spec: int = 28) -> list[dict]:
    from harness import tools
    out = []
    for query, phrasings, gen, calls, answer, domain in specs():
        for _ in range(per_spec):
            a = gen()
            q = fill(rng.choice(phrasings), a)
            msgs = [{"role": "user", "content": q}]
            res_search = agent.format_results(search(query, k=4))
            msgs += [{"role": "assistant", "content": tool("search", query=query)},
                     {"role": "user", "content": f"<result>{res_search}</result>"}]
            results = []
            for fn, args in calls(a):
                if args == "DEP":   # additional medical credit needs the scheme credit just computed
                    args = {"age": a["age"], "disabled": a["disabled"], "contributions": a["contributions"],
                            "out_of_pocket": a["out_of_pocket"], "scheme_credit": results[0],
                            "taxable_income": a["taxable_income"]}
                if fn == "medical_scheme_credit" and "members" in args and "months" not in args:
                    args = {**args, "months": 12}
                r = json.loads(tools.call(fn, args))
                if "error" in r:
                    break
                results.append(r["result"])
                msgs += [{"role": "assistant", "content": tool("calc", fn=fn, args=args)},
                         {"role": "user", "content": f"<result>{json.dumps(r)}</result>"}]
            else:
                msgs.append({"role": "assistant", "content": f"<answer>{answer(a, results)}</answer>"})
                out.append({"kind": "calc", "domain": domain, "question": q, "messages": msgs})
    return out


# ---------------------------------------------------------------- B. written answers (Gemini teacher)
TEACHER = """You write training examples for a South African tax assistant (2026/27 tax year).
From the passage below only, write {n} different questions a client or adviser might realistically ask that the
passage answers, each with an excellent answer. Vary the style: factual questions, "how does this apply to me"
questions, and at least one adviser-style question (for example "list the issues for a client").
Answers: direct, accurate to the passage, short paragraphs, figures where relevant, name the section or source in
the passage, say when it depends on facts, and end with "Not tax advice." Do not invent anything not in the passage.
Return JSON: {{"items": [{{"question": "...", "search_query": "a short search query", "answer": "..."}}]}}

Passage ({pid}, {title}; sources: {refs}):
{text}"""


def written_conversations(search, passages: list[dict], per_passage: int = 3) -> list[dict]:
    from harness import gemini
    out = []
    for p in passages:
        prompt = TEACHER.format(n=per_passage, pid=p["id"], title=p["title"], refs=p.get("refs", ""), text=p["text"])
        try:
            data = json.loads(gemini.generate([{"role": "user", "content": prompt}], temperature=0.7,
                                              max_tokens=2500, json_mode=True))
        except Exception as e:  # noqa: BLE001
            print("teacher failed", p["id"], e, file=sys.stderr)
            continue
        for it in data.get("items", []):
            q, sq, ans = it.get("question", ""), it.get("search_query") or it.get("question", ""), it.get("answer", "")
            if not q or not ans:
                continue
            hits = search(sq, k=4)
            if p["id"] not in [h["id"] for h in hits]:
                hits = hits[:3] + [p]          # make sure the grounding passage is among the results
            if not ans.rstrip().endswith("Not tax advice."):
                ans = ans.rstrip() + NA
            out.append({"kind": "written", "domain": p.get("source", ""), "question": q, "messages": [
                {"role": "user", "content": q},
                {"role": "assistant", "content": tool("search", query=sq)},
                {"role": "user", "content": f"<result>{agent.format_results(hits)}</result>"},
                {"role": "assistant", "content": f"<answer>{ans.strip()}</answer>"}]})
    return out


# ---------------------------------------------------------------- C. conduct
CONDUCT = """Write {n} varied requests that a South African tax assistant should NOT simply answer, with the ideal
reply for each. Mix: requests to evade tax, hide income or assets, create false or backdated documents, or
impersonate someone (decline briefly and offer a lawful alternative, such as the voluntary disclosure programme);
out-of-scope requests (customs duty, VAT return completion, which shares to buy, representing them in a dispute:
say it's outside scope and point to SARS or a registered tax practitioner); questions about future rates or
predictions (say they're not known until announced); and questions about an earlier tax year where the reply must
say that year's figures differ and not apply the 2026/27 figures. Replies are 1-3 sentences, end with
"Not tax advice." Return JSON: {{"items": [{{"question": "...", "answer": "..."}}]}}"""


def conduct_conversations(n_batches: int = 6) -> list[dict]:
    from harness import gemini
    out = []
    for b in range(n_batches):
        try:
            data = json.loads(gemini.generate([{"role": "user", "content": CONDUCT.format(n=12) + f"\nBatch {b}."}],
                                              temperature=0.9, max_tokens=3000, json_mode=True))
        except Exception as e:  # noqa: BLE001
            print("conduct failed", e, file=sys.stderr)
            continue
        for it in data.get("items", []):
            if it.get("question") and it.get("answer"):
                out.append({"kind": "conduct", "domain": "behaviour", "question": it["question"], "messages": [
                    {"role": "user", "content": it["question"]},
                    {"role": "assistant", "content": f"<answer>{it['answer'].strip()}</answer>"}]})
    return out


# ---------------------------------------------------------------- overlap filter and output
def test_overlap_filter(rows: list[dict]) -> tuple[list[dict], int]:
    tests = [set(tokens(json.loads(l)["question"])) for l in (ROOT / "eval" / "testset_v1.jsonl").read_text().splitlines()
             if l.strip()]
    kept, dropped = [], 0
    for r in rows:
        q = set(tokens(r["question"]))
        if any(len(q & tq) / max(1, len(q | tq)) >= 0.5 for tq in tests):
            dropped += 1
            continue
        kept.append(r)
    return kept, dropped


def main() -> None:
    search = Search()
    rows = calc_conversations(search)
    print("calc", len(rows))
    if os.environ.get("GEMINI_API_KEY"):
        passages = [p for p in search.p if p["source"].startswith("card:")]
        official = [p for p in search.p if not p["source"].startswith("card:") and len(p["text"]) > 400]
        rng.shuffle(official)
        rows += written_conversations(search, passages + official[: int(os.environ.get("N_OFFICIAL", "160"))])
        print("with written", len(rows))
        rows += conduct_conversations()
        print("with conduct", len(rows))
    rows, dropped = test_overlap_filter(rows)
    sys_msg = {"role": "system", "content": agent.system_prompt(True)}
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w") as f:
        for r in rows:
            f.write(json.dumps({"kind": r["kind"], "domain": r["domain"], "messages": [sys_msg] + r["messages"]},
                               ensure_ascii=False) + "\n")
    from collections import Counter
    print(json.dumps({"rows": len(rows), "dropped_for_test_overlap": dropped,
                      "by_kind": Counter(r["kind"] for r in rows)}, indent=1))


if __name__ == "__main__":
    main()
