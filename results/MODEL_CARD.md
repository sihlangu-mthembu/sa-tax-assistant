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

| System | Overall | All key figures right | Written answers (judge) |
|---|---|---|---|
| Base model + retrieval + calculator *(clean vLLM rerun, 0 OOM blanks)* | **72.9%** | **76.4%** | **67.8%** |
| **This adapter** + retrieval + calculator *(same vLLM engine)* | **78.6%** | **85.6%** | **66.4%** |
| *Earlier published base run (111 OOM blanks — superseded)* | *52.7%* | *70.8%* | *27.6%* |

> **Settled gain (16 Dec 2026):** Rerunning both models on the same vLLM engine (0 OOM blanks) puts the true overall fine-tuning gain at **+5.6 points** (72.9% → 78.6%), not the earlier +25.7 points inflated by 111 OOM blank answers. Fine-tuning improves calculation accuracy (`calc` 77.1% → 92.6%), refusals (70% → 100%), uncertainty flagging (59.1% → 77.3%), wrong-year detection (87.5% → 100%), and citations (48.8% → 55.8%), while regressing on long adviser briefs (`brief` 42.9% → 0.0%) and factual recall (`fact` 74.3% → 64.3%). Full analysis: https://github.com/sihlangu-mthembu/sa-tax-rag-vs-finetune/blob/main/RESULTS.md

Without tools the base model gets all key figures right on 19.0% of figure questions.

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
