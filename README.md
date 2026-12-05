# SA Tax Assistant

A small open model, fine-tuned to answer South African income tax questions for the 2026/27 tax year the way a
careful practitioner would: it retrieves the law, calls a calculator for every number, cites its sources, flags
uncertainty and declines what is out of scope. **Research and education only, not tax advice.**

## Results (frozen 338-question test set, 2026/27 tax year)

| System | Overall | All key figures right | Written answers (judge) | Cites a right section |
|---|---|---|---|---|
| Qwen3.5-4B alone (figure questions only) | n/a | 19.0% | n/a | 3.3% |
| Qwen3.5-4B + retrieval + calculator | 52.7% | 70.8% | 27.6% | 33.0% |
| **Fine-tuned (this project) + retrieval + calculator** | **78.4%** | **85.6%** | **66.1%** | **55.8%** |

Biggest gains: refusing improper requests 60% → 100%, catching wrong-tax-year questions 25% → 100%, flagging
uncertainty 18% → 77%, applying a rule 24% → 63%. Weak spot: long multi-issue adviser briefs, 0 of 7 for both.
Full breakdown and method: [results/REPORT.md](results/REPORT.md).

- **Model:** Qwen/Qwen3.5-4B (4.23 billion parameters), QLoRA r=16: 21.2 million trainable parameters (0.50%).
- **Training:** 1,673 tool-using conversations, 2 epochs, about 11 hours on one free Kaggle T4.
- **Adapter:** [huggingface.co/EmperiusG/sa-tax-assistant-lora](https://huggingface.co/EmperiusG/sa-tax-assistant-lora)
- **Judge:** Gemini 3.1 Flash-Lite marks written answers against expert references and rubrics; figures are checked by code.
- **Pipeline:** everything runs from GitHub Actions on free Kaggle GPUs (`kaggle.yml`, `eval.yml`).

The test set was frozen before any training data existed ([eval/FROZEN.md](eval/FROZEN.md)); scope in [SCOPE.md](SCOPE.md).

| Path | What |
|---|---|
| `taxcalc/y2027.py` | Reference calculator, 2027 year of assessment, figures checked against SARS ([sources](sources/SOURCES.md)) |
| `eval/` | Test-set sample and the script that computes its answers |
| `sources/` | Official sources used for retrieval (downloaded by script, not committed) |

Built with AI assistance (Claude).
