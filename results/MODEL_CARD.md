---
license: apache-2.0
base_model: Qwen/Qwen3.5-4B
library_name: peft
language: [en]
tags: [tax, south-africa, tool-use, retrieval, qlora, finance]
---

# SA Tax Assistant (LoRA adapter for Qwen/Qwen3.5-4B)

A small open model fine-tuned to answer South African income tax questions for the **2026/27 tax year** the way a
careful practitioner would: it searches official SARS and Treasury material, calls a calculator for every number,
cites the section it relied on, says when it isn't sure, and declines improper or out-of-scope requests.

**Research and education only. Not tax advice.**

## Results on a frozen 338-question test set

| System | Overall | All key figures right |
|---|---|---|
| Base model + retrieval + calculator *(affected by OOM bug — see note)* | 52.7% | 70.8% |
| **This adapter** + retrieval + calculator | **78.4%** | **85.6%** |

> **Correction (16 Dec 2026):** The published 25.7-point fine-tuning gain (52.7% → 78.4%) is overstated. **111 of the 338 baseline answers are blank** because of an out-of-memory retry bug (`kaggle/evalbase/evalbase.py:100`), accounting for **20.0 of the 25.7 points**. On the 227 questions the baseline answered, the gap is 8.6 points (78.4% vs 87.0%), though those are likely easier questions. The true gain awaits a clean baseline rerun. Full analysis: https://github.com/sihlangu-mthembu/sa-tax-rag-vs-finetune/blob/main/RESULTS.md

Without tools the base model gets all key figures right on 19.0% of figure questions. Weak spot: long multi-issue
adviser briefs (0 of 7 for both versions).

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
