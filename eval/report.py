"""Build results/REPORT.md and the Hugging Face model card (results/MODEL_CARD.md) from the scored runs.
Usage: python eval/report.py --base <tag>__plain --tools <tag>__tools --ft <tag>__tools [--ceiling <tag>__tools]
         [--other <tag>__tools ...]"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
CATS = {"calc": "Calculations", "fact": "Facts", "apply": "Applying a rule", "brief": "Adviser briefs",
        "uncertain": "Uncertainty", "refuse": "Refusal and scope", "year": "Wrong-year traps",
        "pending": "Proposed vs enacted law"}


def load(tag):
    return json.loads((RES / f"{tag}.json").read_text())


def pct(x):
    return "n/a" if x is None else f"{100 * x:.1f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base"), ap.add_argument("--tools"), ap.add_argument("--ft")
    ap.add_argument("--ceiling"), ap.add_argument("--other", nargs="*", default=[])
    ap.add_argument("--model"), ap.add_argument("--hf_repo")
    a = ap.parse_args()
    systems = [("Small model alone", a.base), ("Small model + retrieval + calculator", a.tools),
               ("Fine-tuned small model + retrieval + calculator", a.ft)]
    if a.ceiling:
        systems.append(("Gemini (reference ceiling) + retrieval + calculator", a.ceiling))
    systems += [(f"Other: {t}", t) for t in a.other]
    data = {name: load(tag) for name, tag in systems if tag and (RES / f"{tag}.json").exists()}
    log = json.loads((ROOT / "runs" / "train_log.json").read_text()) if (ROOT / "runs" / "train_log.json").exists() else {}

    L = ["# SA Tax Assistant: results", "",
         f"Base model: `{a.model}`. Fine-tuned adapter: `{a.hf_repo}`. Test set: 338 questions, frozen before any "
         "training data existed (`eval/FROZEN.md`). Research and education only, not tax advice. Built with AI "
         "assistance (Claude).", "",
         "## Headline", "",
         "| System | Overall | All key figures right | Written answers (judge) | Cites a right section | Uses tools |",
         "|---|---|---|---|---|---|"]
    for name, d in data.items():
        s = d["summary"]
        L.append(f"| {name} | {pct(s['overall'])} | {pct(s['figures_all_correct'])} | {pct(s['written_mean'])} | "
                 f"{pct(s['citation_rate'])} | {pct(s['tool_use_rate'])} |")
    L += ["", "## By question type", "", "| Type | " + " | ".join(data) + " |", "|---|" + "---|" * len(data)]
    for c, label in CATS.items():
        L.append(f"| {label} | " + " | ".join(pct(d["summary"]["by_category"].get(c)) for d in data.values()) + " |")
    L += ["", "## By area", "", "| Area | " + " | ".join(data) + " |", "|---|" + "---|" * len(data)]
    doms = sorted({k for d in data.values() for k in d["summary"]["by_domain"]})
    for dm in doms:
        L.append(f"| {dm} | " + " | ".join(pct(d["summary"]["by_domain"].get(dm)) for d in data.values()) + " |")
    if log:
        L += ["", "## Training", "", f"- Examples: {log.get('examples')}; epochs: {log.get('epochs')}; learning rate: "
              f"{log.get('lr')}; QLoRA r=16, alpha=32, all attention and MLP projections; loss on assistant turns only.",
              "- Hardware: Kaggle free tier, one NVIDIA T4 (16 GB), about 11 hours."]
        losses = [x["loss"] for x in log.get("log", []) if "loss" in x]
        if losses:
            L.append(f"- Training loss: {losses[0]:.3f} at the start, {losses[-1]:.3f} at the end.")
    L += ["", "## How it was measured", "",
          "- Calculation and fact questions: every key figure must appear in the answer within R1 (or 0.01 for rates).",
          f"- Written answers (rules, briefs, refusals, uncertainty, wrong year, proposed law): marked 0, 0.5 or 1 by "
          f"{next(iter(data.values()))['summary'].get('judge_model', 'a judge model')} against an expert reference and "
          "a per-question rubric.",
          "- Same retrieval index, calculator, prompt and step limit for every system.",
          "", "## Limits", "",
          "- The knowledge cards and the test set were written by the same project; the comparison between systems is "
          "fair (they share the knowledge base), but absolute scores would be lower on a different knowledge base.",
          "- The judge is a model and can be wrong; figure-based items are checked automatically.",
          "- One tax year (2026/27). Not tax advice."]
    (RES / "REPORT.md").write_text("\n".join(L) + "\n")

    ft = data.get("Fine-tuned small model + retrieval + calculator", {}).get("summary", {})
    tl = data.get("Small model + retrieval + calculator", {}).get("summary", {})
    card = f"""---
license: apache-2.0
base_model: {a.model}
library_name: peft
language: [en]
tags: [tax, south-africa, tool-use, retrieval, qlora, finance]
---

# SA Tax Assistant (LoRA adapter for {a.model})

A small open model fine-tuned to answer South African income tax questions for the **2026/27 tax year** the way a
careful practitioner would: it searches official SARS and Treasury material, calls a calculator for every number,
cites the section it relied on, says when it isn't sure, and declines improper or out-of-scope requests.

**Research and education only. Not tax advice.**

## Results on a frozen 338-question test set

| System | Overall | All key figures right |
|---|---|---|
| Base model + retrieval + calculator | {pct(tl.get('overall'))} | {pct(tl.get('figures_all_correct'))} |
| **This adapter** + retrieval + calculator | **{pct(ft.get('overall'))}** | **{pct(ft.get('figures_all_correct'))}** |

Full results, method and limits: https://github.com/sihlangu-mthembu/sa-tax-assistant/blob/main/results/REPORT.md

## How to use

The adapter expects the tool protocol and system prompt in `harness/agent.py` of the GitHub repository, with the
search index (`harness/retrieval.py`) and calculator (`taxcalc/y2027.py`). Without the tools it is not reliable.

## Scope

Individuals, retirement funds and two-pot, investments, trusts, companies and small business, VAT basics, corporate
advisory (groups, deals, cross-border, allowances), industry regimes (mining, construction, pharma, financial
services and others), private capital and non-profits.

## Training

QLoRA (r=16) on ~1,700 tool-using conversations: calculation conversations generated from templates (numbers from
the calculator), written answers drafted by Gemini from the knowledge base, and conduct examples. No test question
was used; near-duplicates of test questions were removed. Trained on Kaggle's free T4 GPUs.

Built with AI assistance (Claude).
"""
    (RES / "MODEL_CARD.md").write_text(card)
    print((RES / "REPORT.md").read_text()[:3000])


if __name__ == "__main__":
    main()
